"""Consultas do painel: itens visíveis por matrícula, estado Kanban pessoal, urgência e
biblioteca (specs academic-board e materials-library)."""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import Select, and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import NotFound
from app.core.timezone import now_utc, today_bounds_utc
from app.models import AcademicItem, Attachment, Course, Enrollment, RawIngest, UserItemState
from app.models.enums import FileType, ItemCategory, KanbanStatus, ProcessingStatus
from app.schemas import (
    AttachmentOut,
    CourseRef,
    DashboardMetrics,
    DashboardOut,
    ItemOut,
    MaterialGroupOut,
    MaterialOut,
)

URGENT_DAYS = 7
OVERDUE_HOURS = 72
CLOSED = (KanbanStatus.DONE, KanbanStatus.ARCHIVED)

STATUS = func.coalesce(UserItemState.kanban_status, KanbanStatus.INBOX).label("kanban_status")


@dataclass
class Row:
    item: AcademicItem
    kanban_status: KanbanStatus
    personal_notes: str | None
    color_hex: str


def _visible(user_id: uuid.UUID) -> Select:
    """Itens das disciplinas do usuário + estado pessoal (INBOX quando não há estado)."""
    return (
        select(AcademicItem, STATUS, UserItemState.personal_notes, Enrollment.color_hex)
        .join(
            Enrollment,
            and_(Enrollment.course_id == AcademicItem.course_id, Enrollment.user_id == user_id),
        )
        .outerjoin(
            UserItemState,
            and_(UserItemState.item_id == AcademicItem.id, UserItemState.user_id == user_id),
        )
    )


def _rows(result) -> list[Row]:  # noqa: ANN001
    return [Row(r[0], KanbanStatus(r[1]), r[2], r[3]) for r in result.unique().all()]


def item_out(row: Row, *, now: datetime | None = None) -> ItemOut:
    item = row.item
    overdue = bool(
        now is not None
        and item.due_date is not None
        and item.due_date < now
        and row.kanban_status not in CLOSED
    )
    return ItemOut(
        id=item.id,
        course=CourseRef(id=item.course.id, name=item.course.name, color_hex=row.color_hex),
        title=item.title,
        summary=item.summary,
        category=item.category,
        due_date=item.due_date,
        is_date_inferred=item.is_date_inferred,
        is_verified=item.is_verified,
        kanban_status=row.kanban_status,
        personal_notes=row.personal_notes,
        attachments=[AttachmentOut.model_validate(a) for a in item.attachments],
        created_at=item.created_at,
        is_overdue=overdue,
    )


async def get_visible_row(db: AsyncSession, user_id: uuid.UUID, item_id: uuid.UUID) -> Row:
    rows = _rows(await db.execute(_visible(user_id).where(AcademicItem.id == item_id)))
    if not rows:
        raise NotFound("Item não encontrado.")
    return rows[0]


async def list_items(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    course_id: uuid.UUID | None = None,
    category: ItemCategory | None = None,
    status: KanbanStatus | None = None,
) -> list[ItemOut]:
    stmt = _visible(user_id)
    if course_id is not None:
        stmt = stmt.where(AcademicItem.course_id == course_id)
    if category is not None:
        stmt = stmt.where(AcademicItem.category == category)
    if status is not None:
        stmt = stmt.where(STATUS == status)
    else:
        stmt = stmt.where(STATUS != KanbanStatus.ARCHIVED)
    stmt = stmt.order_by(AcademicItem.due_date.asc().nulls_last(), AcademicItem.created_at.desc())
    now = now_utc()
    return [item_out(r, now=now) for r in _rows(await db.execute(stmt))]


async def set_state(
    db: AsyncSession,
    user_id: uuid.UUID,
    item_id: uuid.UUID,
    *,
    fields: dict,
) -> ItemOut:
    await get_visible_row(db, user_id, item_id)  # 404 se não visível
    values = {"user_id": user_id, "item_id": item_id, **fields, "updated_at": func.now()}
    stmt = insert(UserItemState).values(**values)
    stmt = stmt.on_conflict_do_update(
        index_elements=[UserItemState.user_id, UserItemState.item_id],
        set_={k: stmt.excluded[k] for k in (*fields.keys(), "updated_at")},
    )
    await db.execute(stmt)
    await db.commit()
    row = await get_visible_row(db, user_id, item_id)
    return item_out(row, now=now_utc())


async def verify_date(
    db: AsyncSession,
    user_id: uuid.UUID,
    item_id: uuid.UUID,
    *,
    change: bool,
    due_date: datetime | None,
) -> ItemOut:
    row = await get_visible_row(db, user_id, item_id)
    item = row.item
    if change:
        item.due_date = due_date
    item.is_verified = True
    await db.commit()
    row = await get_visible_row(db, user_id, item_id)
    return item_out(row, now=now_utc())


async def dashboard(
    db: AsyncSession, user_id: uuid.UUID, now: datetime | None = None
) -> DashboardOut:
    now = now or now_utc()
    today_start, today_end = today_bounds_utc(now)
    horizon = now + timedelta(days=URGENT_DAYS)
    overdue_from = now - timedelta(hours=OVERDUE_HOURS)
    open_ = STATUS.not_in(CLOSED)

    urgent_rows = _rows(
        await db.execute(
            _visible(user_id)
            .where(open_, AcademicItem.due_date >= overdue_from, AcademicItem.due_date <= horizon)
            .order_by(AcademicItem.due_date.asc())
        )
    )
    pending_rows = _rows(
        await db.execute(
            _visible(user_id)
            .where(
                open_,
                AcademicItem.due_date >= now,
                AcademicItem.is_date_inferred.is_(True),
                AcademicItem.is_verified.is_(False),
            )
            .order_by(AcademicItem.due_date.asc())
        )
    )

    base = _visible(user_id).with_only_columns(func.count(AcademicItem.id.distinct()))
    due_today = await db.scalar(
        base.where(open_, AcademicItem.due_date >= today_start, AcademicItem.due_date < today_end)
    )
    due_7 = await db.scalar(
        base.where(open_, AcademicItem.due_date >= now, AcademicItem.due_date <= horizon)
    )
    inbox = await db.scalar(base.where(STATUS == KanbanStatus.INBOX))
    processing = await db.scalar(
        select(func.count(RawIngest.id)).where(
            RawIngest.user_id == user_id,
            RawIngest.processing_status == ProcessingStatus.PENDING,
        )
    )
    return DashboardOut(
        metrics=DashboardMetrics(
            due_today=due_today or 0,
            due_next_7_days=due_7 or 0,
            inbox=inbox or 0,
            pending_verification=len(pending_rows),
            processing=processing or 0,
        ),
        urgent=[item_out(r, now=now) for r in urgent_rows],
        pending_verification=[item_out(r, now=now) for r in pending_rows],
    )


def _unaccent_like(column, q: str):  # noqa: ANN001, ANN202
    return func.unaccent(func.lower(column)).like(func.unaccent(func.lower(f"%{q}%")))


async def materials(
    db: AsyncSession,
    user_id: uuid.UUID,
    *,
    course_id: uuid.UUID | None = None,
    file_type: FileType | None = None,
    q: str | None = None,
) -> list[MaterialGroupOut]:
    stmt = (
        select(Attachment, AcademicItem.title, Course.id, Course.name, Enrollment.color_hex)
        .join(AcademicItem, AcademicItem.id == Attachment.item_id)
        .join(Course, Course.id == AcademicItem.course_id)
        .join(
            Enrollment,
            and_(Enrollment.course_id == Course.id, Enrollment.user_id == user_id),
        )
        .order_by(Attachment.created_at.desc(), Attachment.id)
    )
    if course_id is not None:
        stmt = stmt.where(Course.id == course_id)
    if file_type is not None:
        stmt = stmt.where(Attachment.file_type == file_type)
    if q and q.strip():
        term = q.strip().replace("%", r"\%").replace("_", r"\_")
        stmt = stmt.where(
            or_(_unaccent_like(Attachment.title, term), _unaccent_like(AcademicItem.title, term))
        )

    groups: dict[uuid.UUID, MaterialGroupOut] = {}
    seen: dict[uuid.UUID, set[str]] = {}
    for att, item_title, cid, cname, color in (await db.execute(stmt)).all():
        group = groups.get(cid)
        if group is None:
            group = groups[cid] = MaterialGroupOut(
                course=CourseRef(id=cid, name=cname, color_hex=color), materials=[]
            )
            seen[cid] = set()
        if att.url in seen[cid]:
            continue  # mesma URL uma única vez por disciplina (a mais recente)
        seen[cid].add(att.url)
        group.materials.append(
            MaterialOut(
                id=att.id,
                title=att.title,
                file_type=att.file_type,
                storage_provider=att.storage_provider,
                url=att.url,
                mime_type=att.mime_type,
                item_id=att.item_id,
                item_title=item_title,
                created_at=att.created_at,
            )
        )
    return sorted(groups.values(), key=lambda g: g.course.name.lower())


__all__: Sequence[str] = [
    "list_items",
    "set_state",
    "verify_date",
    "dashboard",
    "materials",
    "get_visible_row",
]
