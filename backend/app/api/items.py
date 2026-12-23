"""Itens: listagem filtrada, estado Kanban pessoal e confirmação de data (spec academic-board)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbDep
from app.core.timezone import APP_TZ
from app.models.enums import ItemCategory, KanbanStatus
from app.schemas import ItemOut, ItemStateIn, VerifyDateIn
from app.services import board

router = APIRouter(prefix="/api/items", tags=["itens"])


@router.get("", response_model=list[ItemOut], summary="Listar itens das minhas disciplinas")
async def list_items(
    user: CurrentUser,
    db: DbDep,
    course_id: uuid.UUID | None = None,
    category: ItemCategory | None = None,
    status: KanbanStatus | None = None,
) -> list[ItemOut]:
    return await board.list_items(
        db, user.id, course_id=course_id, category=category, status=status
    )


@router.patch(
    "/{item_id}/state", response_model=ItemOut, summary="Atualizar meu estado Kanban e notas"
)
async def patch_state(
    item_id: uuid.UUID, body: ItemStateIn, user: CurrentUser, db: DbDep
) -> ItemOut:
    fields = body.model_dump(include=body.model_fields_set)
    if "kanban_status" in fields and fields["kanban_status"] is None:
        fields.pop("kanban_status")
    return await board.set_state(db, user.id, item_id, fields=fields)


@router.patch(
    "/{item_id}/verify-date",
    response_model=ItemOut,
    summary="Confirmar ou corrigir a data inferida",
)
async def verify_date(
    item_id: uuid.UUID, body: VerifyDateIn, user: CurrentUser, db: DbDep
) -> ItemOut:
    change = "due_date" in body.model_fields_set
    due = body.due_date
    if due is not None and due.tzinfo is None:
        due = due.replace(tzinfo=APP_TZ)  # sem fuso = horário de Manaus
    return await board.verify_date(db, user.id, item_id, change=change, due_date=due)
