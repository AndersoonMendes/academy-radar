"""Biblioteca de materiais agrupada por disciplina (spec materials-library)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Query

from app.api.deps import CurrentUser, DbDep
from app.models.enums import FileType
from app.schemas import MaterialGroupOut
from app.services import board

router = APIRouter(prefix="/api/materials", tags=["biblioteca"])


@router.get("", response_model=list[MaterialGroupOut], summary="Biblioteca por disciplina")
async def list_materials(
    user: CurrentUser,
    db: DbDep,
    course_id: uuid.UUID | None = None,
    file_type: FileType | None = None,
    q: str | None = Query(default=None, max_length=200),
) -> list[MaterialGroupOut]:
    return await board.materials(db, user.id, course_id=course_id, file_type=file_type, q=q)
