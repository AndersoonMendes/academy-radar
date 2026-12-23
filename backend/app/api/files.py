"""Download de arquivos enviados (LOCAL_UPLOAD), só para matriculados na disciplina."""

from __future__ import annotations

import uuid

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, DbDep, SettingsDep
from app.core.errors import NotFound
from app.models import AcademicItem, Attachment
from app.models.enums import StorageProvider
from app.services.courses import get_enrollment

router = APIRouter(prefix="/api/files", tags=["arquivos"])


@router.get("/{attachment_id}", summary="Baixar arquivo enviado", response_class=FileResponse)
async def download(
    attachment_id: uuid.UUID, user: CurrentUser, db: DbDep, settings: SettingsDep
) -> FileResponse:
    att = await db.get(Attachment, attachment_id)
    if att is None or att.storage_provider != StorageProvider.LOCAL_UPLOAD or not att.storage_path:
        raise NotFound("Arquivo não encontrado.")
    item = await db.get(AcademicItem, att.item_id)
    if item is None or await get_enrollment(db, user.id, item.course_id) is None:
        raise NotFound("Arquivo não encontrado.")
    path = (settings.upload_path / att.storage_path).resolve()
    if settings.upload_path.resolve() not in path.parents or not path.is_file():
        raise NotFound("Arquivo não encontrado.")
    return FileResponse(
        path,
        media_type=att.mime_type or "application/octet-stream",
        filename=att.title,
        content_disposition_type="inline",
    )
