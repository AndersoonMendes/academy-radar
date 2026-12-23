"""Pipeline de processamento de uma entrada bruta (design D7).

PENDING → (conteúdo) → parser IA → embeddings → dedup/merge sob lock por disciplina
→ PROCESSED | IGNORED | FAILED.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.ai_parser import (
    CaptureContent,
    EnrolledCourse,
    NormalizedItem,
    embedding_text,
    parse_capture,
)
from app.ai.gateway import AIError, AIKeyInvalid, BinaryPart, GeminiGateway
from app.core.config import Settings
from app.core.queue import AI_ERROR_FLAG
from app.core.timezone import now_utc, to_api_iso
from app.models import AcademicItem, Course, RawIngest, User
from app.models.enums import FileType, ProcessingStatus
from app.services.content_extraction import (
    IMAGE_MIMES,
    PDF_MIME,
    InvalidPdf,
    PdfTooManyPages,
    extract_pdf_text,
)
from app.services.courses import get_or_create_general_course, list_enrollments
from app.services.dedup import (
    add_attachments,
    find_duplicate,
    local_upload_attachment,
    lock_course,
    merge_due_date,
)

logger = logging.getLogger("radar.ingest")

AI_ERROR_FLAG_TTL = 600


class IngestFailure(Exception):
    """Falha definitiva (não vale tentar de novo)."""


@dataclass
class UploadInfo:
    storage_path: str
    mime_type: str
    file_name: str
    extracted_text: str | None


@dataclass
class StoredOutcome:
    item: AcademicItem
    outcome: str  # "created" | "merged"


def file_api_url(attachment_id: uuid.UUID) -> str:
    return f"/api/files/{attachment_id}"


def load_content(ingest: RawIngest, settings: Settings) -> tuple[CaptureContent, UploadInfo | None]:
    text = ingest.raw_content or ""
    if not ingest.file_path:
        return CaptureContent(text=text), None

    path = settings.upload_path / ingest.file_path
    try:
        data = Path(path).read_bytes()
    except OSError as exc:
        raise IngestFailure("O arquivo enviado não foi encontrado no servidor.") from exc
    mime = ingest.file_mime or ""
    name = ingest.file_name or ingest.file_path

    if mime == PDF_MIME:
        try:
            pdf = extract_pdf_text(data)
        except (InvalidPdf, PdfTooManyPages) as exc:
            raise IngestFailure(str(exc)) from exc
        upload = UploadInfo(
            storage_path=ingest.file_path,
            mime_type=mime,
            file_name=name,
            extracted_text=None if pdf.is_scanned else pdf.text,
        )
        if pdf.is_scanned:
            # PDF digitalizado: o modelo multimodal lê o documento diretamente.
            return CaptureContent(text=text, binaries=[BinaryPart(data, PDF_MIME)]), upload
        combined = f"{text}\n\n{pdf.text}".strip() if text else pdf.text
        return CaptureContent(text=combined), upload

    if mime in IMAGE_MIMES:
        upload = UploadInfo(
            storage_path=ingest.file_path, mime_type=mime, file_name=name, extracted_text=None
        )
        return CaptureContent(text=text, binaries=[BinaryPart(data, mime)]), upload

    raise IngestFailure(f"Tipo de arquivo não suportado: {mime or 'desconhecido'}.")


async def store_items(
    db: AsyncSession,
    *,
    items: Sequence[NormalizedItem],
    embeddings: Sequence[Sequence[float] | None],
    ingest_id: uuid.UUID | None,
    settings: Settings,
    now: datetime,
    upload: UploadInfo | None = None,
) -> list[StoredOutcome]:
    """Grava itens com deduplicação. Itens do mesmo lote nunca se mesclam entre si.
    Item sem embedding (sync sem IA configurada) é inserido sem deduplicação."""
    batch_ids: set[uuid.UUID] = set()
    outcomes: list[StoredOutcome] = []

    # Locks em ordem determinística (evita deadlock entre workers).
    for course_id in sorted({i.course_id for i in items}, key=str):
        await lock_course(db, course_id)

    upload_url: str | None = None
    for normalized, vector in zip(items, embeddings, strict=True):
        extra = []
        if upload is not None:
            att_id = uuid.uuid4()
            upload_url = upload_url or file_api_url(att_id)
            extra.append(
                local_upload_attachment(
                    attachment_id=att_id,
                    url=upload_url,
                    title=upload.file_name,
                    file_type=FileType.PDF if upload.mime_type == PDF_MIME else FileType.IMAGE,
                    mime_type=upload.mime_type,
                    storage_path=upload.storage_path,
                    extracted_text=upload.extracted_text,
                )
            )

        found = None
        if vector is not None:
            found = await find_duplicate(
                db,
                course_id=normalized.course_id,
                embedding=vector,
                now=now,
                window_days=settings.dedup_window_days,
                threshold=settings.dedup_threshold,
                title=normalized.title,
                due_date=normalized.due_date,
                exclude_ids=batch_ids,
            )
        if found is not None:
            item, similarity = found
            add_attachments(item, normalized.links, extra=extra)
            merge_due_date(
                item, due_date=normalized.due_date, is_date_inferred=normalized.is_date_inferred
            )
            logger.info("Item mesclado em %s (similaridade %.3f)", item.id, similarity)
            outcomes.append(StoredOutcome(item, "merged"))
        else:
            item = AcademicItem(
                id=uuid.uuid4(),
                course_id=normalized.course_id,
                ingest_id=ingest_id,
                title=normalized.title,
                summary=normalized.summary,
                category=normalized.category,
                due_date=normalized.due_date,
                is_date_inferred=normalized.is_date_inferred,
                is_verified=normalized.is_verified,
                embedding=list(vector) if vector is not None else None,
                attachments=[],
            )
            add_attachments(item, normalized.links, extra=extra)
            db.add(item)
            outcomes.append(StoredOutcome(item, "created"))
        batch_ids.add(item.id)
        await db.flush()
    return outcomes


def outcome_payload(outcomes: Sequence[StoredOutcome], course_names: dict[uuid.UUID, str]) -> dict:
    return {
        "items": [
            {
                "id": str(o.item.id),
                "title": o.item.title,
                "category": str(o.item.category),
                "course_id": str(o.item.course_id),
                "course_name": course_names.get(o.item.course_id, ""),
                "due_date": to_api_iso(o.item.due_date),
                "is_date_inferred": o.item.is_date_inferred,
                "outcome": o.outcome,
            }
            for o in outcomes
        ]
    }


async def _finish(
    db: AsyncSession,
    ingest_id: uuid.UUID,
    status: ProcessingStatus,
    *,
    result: dict[str, Any] | None = None,
    error: str | None = None,
) -> RawIngest:
    ingest = await db.get(RawIngest, ingest_id, populate_existing=True)
    assert ingest is not None
    ingest.processing_status = status
    ingest.result = result
    ingest.error_message = error
    ingest.processed_at = now_utc()
    await db.commit()
    return ingest


async def process_ingest(
    db: AsyncSession,
    ingest_id: uuid.UUID,
    *,
    gateway: GeminiGateway,
    settings: Settings,
    redis: Redis | None = None,
    now: datetime | None = None,
    final_attempt: bool = True,
    fixed_course_id: uuid.UUID | None = None,
) -> RawIngest | None:
    """Processa a entrada. Com `final_attempt=False`, erros transitórios da IA são relançados
    (o worker reenfileira); na última tentativa viram FAILED com mensagem."""
    ingest = await db.get(RawIngest, ingest_id)
    if ingest is None or ingest.processing_status != ProcessingStatus.PENDING:
        return ingest
    now = now or now_utc()

    try:
        user = await db.get(User, ingest.user_id)
        assert user is not None
        general = await get_or_create_general_course(db, user)
        enrollments = await list_enrollments(db, user.id)
        courses = [
            EnrolledCourse(e.course_id, e.course.name, e.course.code, e.course.term)
            for e in enrollments
            if e.course.owner_user_id is None
        ]
        course_names: dict[uuid.UUID, str] = {e.course_id: e.course.name for e in enrollments}

        content, upload = load_content(ingest, settings)
        parsed = await parse_capture(
            gateway,
            content=content,
            courses=courses,
            now=now,
            source_type=str(ingest.source_type),
            general_course_id=general.id,
            course_hint_id=ingest.course_hint_id,
            fixed_course_id=fixed_course_id,
        )
        if not parsed.relevant:
            return await _finish(
                db,
                ingest_id,
                ProcessingStatus.IGNORED,
                result={"items": [], "reason": parsed.ignore_reason},
            )

        for item in parsed.items:
            if item.course_id not in course_names:
                course = await db.get(Course, item.course_id)
                course_names[item.course_id] = course.name if course else ""
        vectors = await gateway.embed(
            [
                embedding_text(i.category, course_names[i.course_id], i.title, i.summary)
                for i in parsed.items
            ]
        )
        outcomes = await store_items(
            db,
            items=parsed.items,
            embeddings=vectors,
            ingest_id=ingest_id,
            settings=settings,
            now=now,
            upload=upload,
        )
        return await _finish(
            db,
            ingest_id,
            ProcessingStatus.PROCESSED,
            result=outcome_payload(outcomes, course_names),
        )

    except AIKeyInvalid as exc:
        await db.rollback()
        if redis is not None:
            await redis.set(AI_ERROR_FLAG, "1", ex=AI_ERROR_FLAG_TTL)
        return await _finish(db, ingest_id, ProcessingStatus.FAILED, error=str(exc))
    except IngestFailure as exc:
        await db.rollback()
        return await _finish(db, ingest_id, ProcessingStatus.FAILED, error=str(exc))
    except AIError as exc:
        await db.rollback()
        if not final_attempt and exc.retryable:
            raise
        return await _finish(
            db,
            ingest_id,
            ProcessingStatus.FAILED,
            error=f"Não foi possível interpretar a captura com a IA: {exc}",
        )
