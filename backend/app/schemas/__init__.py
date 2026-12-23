"""Schemas Pydantic de entrada/saída da API. Datas saem em ISO 8601 com offset de Manaus."""

from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.timezone import LocalDatetime
from app.models.enums import (
    EnrollmentRole,
    FileType,
    ItemCategory,
    KanbanStatus,
    PlanTier,
    ProcessingStatus,
    SourceType,
    StorageProvider,
)

HEX_COLOR = r"^#[0-9A-Fa-f]{6}$"


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---- Auth ---------------------------------------------------------------------------------
class AuthConfigOut(BaseModel):
    google_enabled: bool
    dev_login_enabled: bool


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    plan_tier: PlanTier
    classroom_connected: bool


class DevLoginIn(BaseModel):
    # Validação simples: o login dev aceita domínios locais (ex.: dev@radar.local).
    email: str = Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=320)
    full_name: str | None = Field(default=None, max_length=200)


# ---- Disciplinas --------------------------------------------------------------------------
class CourseOut(BaseModel):
    id: uuid.UUID
    name: str
    code: str | None
    term: str | None
    invite_code: str | None = Field(description="null na disciplina pessoal 'Geral'")
    role: EnrollmentRole
    color_hex: str
    is_personal: bool
    from_classroom: bool


class CourseCreateIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    code: str | None = Field(default=None, max_length=64)
    term: str | None = Field(default=None, max_length=64)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("campo obrigatório")
        return v.strip()


class JoinIn(BaseModel):
    invite_code: str = Field(min_length=4, max_length=12)


class EnrollmentPatchIn(BaseModel):
    color_hex: str = Field(pattern=HEX_COLOR)


class CourseRef(BaseModel):
    id: uuid.UUID
    name: str
    color_hex: str


# ---- Itens --------------------------------------------------------------------------------
class AttachmentOut(ORM):
    id: uuid.UUID
    title: str
    file_type: FileType
    storage_provider: StorageProvider
    url: str
    mime_type: str | None = None


class ItemOut(BaseModel):
    id: uuid.UUID
    course: CourseRef
    title: str
    summary: str
    category: ItemCategory
    due_date: LocalDatetime | None
    is_date_inferred: bool
    is_verified: bool
    kanban_status: KanbanStatus
    personal_notes: str | None
    attachments: list[AttachmentOut]
    created_at: LocalDatetime
    is_overdue: bool = False


class ItemStateIn(BaseModel):
    kanban_status: KanbanStatus | None = None
    personal_notes: str | None = Field(default=None, max_length=5000)


class VerifyDateIn(BaseModel):
    """Sem `due_date`: confirma o prazo atual. `due_date: null`: remove o prazo.
    Data sem fuso é interpretada no horário de Manaus."""

    due_date: LocalDatetime | None = None


# ---- Painel -------------------------------------------------------------------------------
class DashboardMetrics(BaseModel):
    due_today: int
    due_next_7_days: int
    inbox: int
    pending_verification: int
    processing: int


class DashboardOut(BaseModel):
    metrics: DashboardMetrics
    urgent: list[ItemOut]
    pending_verification: list[ItemOut]


# ---- Biblioteca ---------------------------------------------------------------------------
class MaterialOut(BaseModel):
    id: uuid.UUID
    title: str
    file_type: FileType
    storage_provider: StorageProvider
    url: str
    mime_type: str | None
    item_id: uuid.UUID
    item_title: str
    created_at: LocalDatetime


class MaterialGroupOut(BaseModel):
    course: CourseRef
    materials: list[MaterialOut]


# ---- Ingestão -----------------------------------------------------------------------------
class IngestAcceptedOut(BaseModel):
    id: uuid.UUID
    status: ProcessingStatus
    source_type: SourceType


class IngestItemOut(BaseModel):
    id: uuid.UUID
    title: str
    category: ItemCategory
    course_id: uuid.UUID
    course_name: str
    due_date: str | None
    is_date_inferred: bool
    outcome: Literal["created", "merged"]


class IngestStatusOut(BaseModel):
    id: uuid.UUID
    status: ProcessingStatus
    source_type: SourceType
    created_at: LocalDatetime
    processed_at: LocalDatetime | None
    error_message: str | None
    reason: str | None
    items: list[IngestItemOut]


# ---- Sync ---------------------------------------------------------------------------------
class SyncAcceptedOut(BaseModel):
    sync_id: str
    courses_found: int


class SyncStatusOut(BaseModel):
    sync_id: str
    state: Literal["RUNNING", "DONE", "FAILED"]
    courses: int
    new: int
    existing: int
    failed: int
    error: str | None = None
