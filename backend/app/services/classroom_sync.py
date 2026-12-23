"""Sincronização do Classroom (spec classroom-sync, design D4).

- `import_courses`: síncrono na requisição (cria/reaproveita disciplinas e matrículas);
- `run_sync`: job ARQ que lê atividades, avisos e materiais, com idempotência por
  `(source_type, external_id)` e falha isolada por registro. Estado no hash Redis `sync:{id}`.
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
from redis.asyncio import Redis
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.ai_parser import NormalizedItem, classify_work, embedding_text
from app.ai.gateway import AIError, GeminiGateway, build_gateway
from app.core.config import Settings
from app.core.errors import AINotConfigured, AppError
from app.core.timezone import now_utc
from app.models import Course, Enrollment, RawIngest, User
from app.models.enums import ItemCategory, ProcessingStatus, SourceType
from app.services.classroom_client import (
    ClassroomApiError,
    ClassroomClient,
    due_datetime,
    material_links,
)
from app.services.courses import create_course, enroll
from app.services.google_auth import get_access_token
from app.services.ingest_pipeline import outcome_payload, process_ingest, store_items

logger = logging.getLogger("radar.classroom")

SYNC_TTL = 86400
MATERIAL_PREFIX = "material:"


@dataclass(frozen=True)
class CourseSnap:
    id: uuid.UUID
    name: str
    classroom_course_id: str


def sync_key(sync_id: str) -> str:
    return f"sync:{sync_id}"


def make_client(db: AsyncSession, user: User, settings: Settings, http: httpx.AsyncClient):
    user_id = user.id

    async def token(force: bool) -> str:
        # Recarrega o usuário: após rollbacks os objetos da sessão expiram.
        fresh = await db.get(User, user_id, populate_existing=True)
        assert fresh is not None
        return await get_access_token(db, fresh, settings, http, force_refresh=force)

    return ClassroomClient(http, token)


async def import_courses(db: AsyncSession, user: User, client: ClassroomClient) -> list[Course]:
    """Importa as turmas ativas em que o usuário é aluno (reaproveita classroom_course_id)."""
    imported: list[Course] = []
    for c in await client.courses():
        course = await db.scalar(select(Course).where(Course.classroom_course_id == c["id"]))
        if course is None:
            course = await create_course(
                db,
                name=c.get("name") or "Disciplina",
                term=c.get("section"),
                classroom_course_id=c["id"],
            )
        await enroll(db, user, course)
        imported.append(course)
    await db.commit()
    return imported


async def start_sync_state(redis: Redis, sync_id: str, user_id: uuid.UUID, courses: int) -> None:
    await redis.hset(
        sync_key(sync_id),
        mapping={
            "user_id": str(user_id),
            "state": "RUNNING",
            "courses": courses,
            "new": 0,
            "existing": 0,
            "failed": 0,
            "error": "",
        },
    )
    await redis.expire(sync_key(sync_id), SYNC_TTL)


async def _claim(
    db: AsyncSession, user_id: uuid.UUID, source: SourceType, external_id: str, content: str
) -> uuid.UUID | None:
    """Insere a entrada bruta se ainda não existe. None = já existia (idempotência)."""
    stmt = (
        insert(RawIngest)
        .values(
            id=uuid.uuid4(),
            user_id=user_id,
            source_type=source,
            external_id=external_id,
            raw_content=content,
            processing_status=ProcessingStatus.PENDING,
        )
        .on_conflict_do_nothing(constraint="uq_raw_ingests_source_external")
        .returning(RawIngest.id)
    )
    ingest_id = (await db.execute(stmt)).scalar_one_or_none()
    await db.commit()
    return ingest_id


async def _finish_ingest(
    db: AsyncSession,
    ingest_id: uuid.UUID,
    status: ProcessingStatus,
    *,
    result: dict | None = None,
    error: str | None = None,
) -> None:
    ingest = await db.get(RawIngest, ingest_id, populate_existing=True)
    if ingest is None:
        return
    ingest.processing_status = status
    ingest.result = result
    ingest.error_message = error
    ingest.processed_at = now_utc()
    await db.commit()


async def _embed(gateway: GeminiGateway | None, items: list[NormalizedItem], course: CourseSnap):
    if gateway is None:
        return [None] * len(items)
    return await gateway.embed(
        [embedding_text(i.category, course.name, i.title, i.summary) for i in items]
    )


async def _process_work(
    db: AsyncSession,
    ingest_id: uuid.UUID,
    work: dict[str, Any],
    course: CourseSnap,
    gateway: GeminiGateway | None,
    settings: Settings,
) -> None:
    description = work.get("description", "")
    category, summary = ItemCategory.ASSIGNMENT, " ".join(description.split())[:280]
    if gateway is not None:
        classified = await classify_work(
            gateway, title=work.get("title", ""), description=description, course_name=course.name
        )
        category, summary = ItemCategory(classified.category), classified.summary
    due = due_datetime(work)
    item = NormalizedItem(
        title=(work.get("title") or "Atividade")[:200],
        summary=summary,
        category=category,
        course_id=course.id,
        due_date=due,
        is_date_inferred=False,  # prazo oficial do Classroom
        is_verified=True,
        links=material_links(work.get("materials")),
    )
    vectors = await _embed(gateway, [item], course)
    outcomes = await store_items(
        db, items=[item], embeddings=vectors, ingest_id=ingest_id, settings=settings, now=now_utc()
    )
    await _finish_ingest(
        db,
        ingest_id,
        ProcessingStatus.PROCESSED,
        result=outcome_payload(outcomes, {course.id: course.name}),
    )


async def _process_material(
    db: AsyncSession,
    ingest_id: uuid.UUID,
    material: dict[str, Any],
    course: CourseSnap,
    gateway: GeminiGateway | None,
    settings: Settings,
) -> None:
    item = NormalizedItem(
        title=(material.get("title") or "Material")[:200],
        summary=" ".join((material.get("description") or "").split())[:280],
        category=ItemCategory.MATERIAL,
        course_id=course.id,
        due_date=None,
        is_date_inferred=False,
        is_verified=False,
        links=material_links(material.get("materials")),
    )
    vectors = await _embed(gateway, [item], course)
    outcomes = await store_items(
        db, items=[item], embeddings=vectors, ingest_id=ingest_id, settings=settings, now=now_utc()
    )
    await _finish_ingest(
        db,
        ingest_id,
        ProcessingStatus.PROCESSED,
        result=outcome_payload(outcomes, {course.id: course.name}),
    )


async def run_sync(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    sync_id: str,
    settings: Settings,
    redis: Redis,
    http: httpx.AsyncClient | None = None,
    gateway: GeminiGateway | None = None,
    use_default_gateway: bool = True,
) -> str:
    key = sync_key(sync_id)
    user = await db.get(User, user_id)
    if user is None:
        await redis.hset(key, mapping={"state": "FAILED", "error": "Usuário não encontrado."})
        return "FAILED"
    if gateway is None and use_default_gateway:
        try:
            gateway = build_gateway(settings)
        except AINotConfigured:
            gateway = None  # sem IA: atividades/materiais seguem; avisos falham com mensagem

    own_http = http is None
    http = http or httpx.AsyncClient(timeout=httpx.Timeout(20.0))
    try:
        client = make_client(db, user, settings, http)
        rows = (
            (
                await db.execute(
                    select(Course)
                    .join(Enrollment, Enrollment.course_id == Course.id)
                    .where(Enrollment.user_id == user.id, Course.classroom_course_id.is_not(None))
                )
            )
            .scalars()
            .all()
        )
        # Snapshots: objetos ORM expiram após rollback (falha isolada por registro).
        courses = [
            CourseSnap(c.id, c.name, c.classroom_course_id) for c in rows if c.classroom_course_id
        ]

        for course in courses:
            cid = course.classroom_course_id
            records: list[tuple[SourceType, str, dict[str, Any], str]] = []
            for w in await client.course_work(cid):
                text = f"{w.get('title', '')}\n\n{w.get('description', '')}".strip()
                records.append((SourceType.CLASSROOM_WORK, w["id"], w, "work"))
                w["_text"] = text
            for a in await client.announcements(cid):
                a["_text"] = a.get("text", "")
                records.append((SourceType.CLASSROOM_ANNOUNCEMENT, a["id"], a, "announcement"))
            for m in await client.materials(cid):
                m["_text"] = f"{m.get('title', '')}\n\n{m.get('description', '')}".strip()
                records.append(
                    (SourceType.CLASSROOM_WORK, MATERIAL_PREFIX + m["id"], m, "material")
                )

            for source, external_id, payload, kind in records:
                ingest_id = await _claim(db, user_id, source, external_id, payload["_text"])
                if ingest_id is None:
                    await redis.hincrby(key, "existing", 1)
                    continue
                try:
                    if kind == "work":
                        await _process_work(db, ingest_id, payload, course, gateway, settings)
                    elif kind == "material":
                        await _process_material(db, ingest_id, payload, course, gateway, settings)
                    else:
                        if gateway is None:
                            raise AINotConfigured()
                        await process_ingest(
                            db,
                            ingest_id,
                            gateway=gateway,
                            settings=settings,
                            redis=redis,
                            fixed_course_id=course.id,
                        )
                    ingest = await db.get(RawIngest, ingest_id, populate_existing=True)
                    if ingest is not None and ingest.processing_status == ProcessingStatus.FAILED:
                        await redis.hincrby(key, "failed", 1)
                    else:
                        await redis.hincrby(key, "new", 1)
                except (AIError, AppError, ClassroomApiError, ValueError) as exc:
                    await db.rollback()
                    message = getattr(exc, "message", None) or str(exc)
                    logger.warning("Falha no registro %s/%s: %s", source, external_id, message)
                    await _finish_ingest(db, ingest_id, ProcessingStatus.FAILED, error=message)
                    await redis.hincrby(key, "failed", 1)

        await redis.hset(key, "state", "DONE")
        return "DONE"
    except (AppError, ClassroomApiError, httpx.HTTPError) as exc:
        await db.rollback()
        message = getattr(exc, "message", None) or str(exc)
        await redis.hset(key, mapping={"state": "FAILED", "error": message})
        return "FAILED"
    finally:
        if own_http:
            await http.aclose()
