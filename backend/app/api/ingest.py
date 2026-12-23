"""Inbox Mágica: captura manual de texto, imagem ou PDF (spec capture-ingestion)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, File, Form, Request, UploadFile

from app.api.deps import CurrentUser, DbDep, QueueDep, SettingsDep
from app.core.config import Settings
from app.core.errors import (
    AINotConfigured,
    AppError,
    FileTooLarge,
    Forbidden,
    InvalidState,
    NotFound,
    UnsupportedMedia,
)
from app.models import RawIngest
from app.models.enums import ProcessingStatus, SourceType
from app.schemas import IngestAcceptedOut, IngestItemOut, IngestStatusOut
from app.services.content_extraction import (
    MAX_PDF_PAGES,
    PDF_MIME,
    InvalidPdf,
    looks_like_whatsapp,
    pdf_page_count,
)
from app.services.courses import get_enrollment

router = APIRouter(prefix="/api/ingest", tags=["captura"])

MAX_FILE_BYTES = 15 * 1024 * 1024
CHUNK = 1024 * 1024
EXTENSIONS = {PDF_MIME: "pdf", "image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}


class ValidationFailed(AppError):
    status_code = 422
    code = "VALIDATION_ERROR"


def sniff_mime(head: bytes) -> str | None:
    """Tipo real pelo conteúdo (não confia só no Content-Type do cliente)."""
    if head.startswith(b"%PDF-"):
        return PDF_MIME
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    return None


async def save_upload(file: UploadFile, settings: Settings) -> tuple[str, str, bytes]:
    """Valida tipo e tamanho lendo em blocos; grava em UPLOAD_DIR. Retorna (chave, mime, bytes)."""
    head = await file.read(16)
    mime = sniff_mime(head)
    if mime is None:
        raise UnsupportedMedia(
            "Tipo de arquivo não suportado. Envie PDF, PNG, JPEG ou WEBP "
            f"(recebido: {file.content_type or 'desconhecido'})."
        )
    data = bytearray(head)
    while chunk := await file.read(CHUNK):
        data.extend(chunk)
        if len(data) > MAX_FILE_BYTES:
            raise FileTooLarge("Arquivo grande demais: o limite é 15 MB.")
    if mime == PDF_MIME:
        try:
            pages = pdf_page_count(bytes(data))
        except InvalidPdf as exc:
            raise ValidationFailed(str(exc)) from exc
        if pages > MAX_PDF_PAGES:
            raise FileTooLarge(f"O PDF tem {pages} páginas; o limite é {MAX_PDF_PAGES} páginas.")
    key = f"{uuid.uuid4()}.{EXTENSIONS[mime]}"
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    (settings.upload_path / key).write_bytes(data)
    return key, mime, bytes(data)


@router.post(
    "/manual",
    response_model=IngestAcceptedOut,
    status_code=202,
    summary="Nova captura (texto, imagem ou PDF)",
)
async def ingest_manual(
    request: Request,
    user: CurrentUser,
    db: DbDep,
    queue: QueueDep,
    settings: SettingsDep,
    text: Annotated[str | None, Form(max_length=100_000)] = None,
    file: Annotated[UploadFile | None, File()] = None,
    course_id: Annotated[uuid.UUID | None, Form()] = None,
    origin: Annotated[str | None, Form()] = None,
) -> IngestAcceptedOut:
    # Recusa cedo uploads obviamente grandes demais (antes de ler o corpo).
    length = int(request.headers.get("content-length") or 0)
    if length > MAX_FILE_BYTES + 2 * 1024 * 1024:
        raise FileTooLarge("Arquivo grande demais: o limite é 15 MB.")

    text = (text or "").strip()
    has_file = file is not None and bool(file.filename or file.size)
    if not text and not has_file:
        raise ValidationFailed("Envie um texto, uma imagem ou um PDF para capturar.")
    if not settings.ai_configured:
        raise AINotConfigured()
    if course_id is not None and await get_enrollment(db, user.id, course_id) is None:
        raise Forbidden("Você não está matriculado na disciplina sugerida.")

    file_path = file_mime = file_name = None
    if has_file:
        assert file is not None
        file_path, file_mime, _ = await save_upload(file, settings)
        file_name = (file.filename or f"arquivo.{EXTENSIONS[file_mime]}")[:300]

    if file_mime == PDF_MIME:
        source = SourceType.PDF_UPLOAD
    elif file_mime is not None:
        source = SourceType.MANUAL_TEXT  # imagem (print de quadro/aviso)
    elif origin == "share" or looks_like_whatsapp(text):
        source = SourceType.WHATSAPP
    else:
        source = SourceType.MANUAL_TEXT

    ingest = RawIngest(
        user_id=user.id,
        source_type=source,
        raw_content=text,
        course_hint_id=course_id,
        file_path=file_path,
        file_mime=file_mime,
        file_name=file_name,
    )
    db.add(ingest)
    await db.commit()
    await queue.enqueue("process_ingest_job", str(ingest.id))
    return IngestAcceptedOut(id=ingest.id, status=ingest.processing_status, source_type=source)


async def _own_ingest(db: DbDep, user_id: uuid.UUID, ingest_id: uuid.UUID) -> RawIngest:
    ingest = await db.get(RawIngest, ingest_id)
    if ingest is None or ingest.user_id != user_id:
        raise NotFound("Captura não encontrada.")
    return ingest


@router.get("/{ingest_id}", response_model=IngestStatusOut, summary="Status de uma captura")
async def ingest_status(ingest_id: uuid.UUID, user: CurrentUser, db: DbDep) -> IngestStatusOut:
    ingest = await _own_ingest(db, user.id, ingest_id)
    result = ingest.result or {}
    return IngestStatusOut(
        id=ingest.id,
        status=ingest.processing_status,
        source_type=ingest.source_type,
        created_at=ingest.created_at,
        processed_at=ingest.processed_at,
        error_message=ingest.error_message,
        reason=result.get("reason"),
        items=[IngestItemOut(**i) for i in result.get("items", [])],
    )


@router.post(
    "/{ingest_id}/retry",
    response_model=IngestAcceptedOut,
    status_code=202,
    summary="Reprocessar captura com falha",
)
async def retry_ingest(
    ingest_id: uuid.UUID, user: CurrentUser, db: DbDep, queue: QueueDep, settings: SettingsDep
) -> IngestAcceptedOut:
    ingest = await _own_ingest(db, user.id, ingest_id)
    if ingest.processing_status != ProcessingStatus.FAILED:
        raise InvalidState("Só capturas com falha podem ser reprocessadas.")
    if not settings.ai_configured:
        raise AINotConfigured()
    ingest.processing_status = ProcessingStatus.PENDING
    ingest.error_message = None
    ingest.result = None
    ingest.processed_at = None
    await db.commit()
    await queue.enqueue("process_ingest_job", str(ingest.id))
    return IngestAcceptedOut(
        id=ingest.id, status=ingest.processing_status, source_type=ingest.source_type
    )
