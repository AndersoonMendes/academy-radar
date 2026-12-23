"""Models SQLAlchemy das 7 tabelas do Radar Acadêmico (ver design D5)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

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

EMBEDDING_DIM = 768


def pg_enum(enum_cls: type, name: str) -> SAEnum:
    return SAEnum(enum_cls, name=name, values_callable=lambda e: [m.value for m in e])


def uuid_pk() -> Mapped[uuid.UUID]:
    return mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


def created_at_col() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[uuid.UUID] = uuid_pk()
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False)
    full_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    # JSON do token Google cifrado com Fernet (nunca em claro). Ver design D3.
    google_oauth_token: Mapped[str | None] = mapped_column(Text)
    whatsapp_phone: Mapped[str | None] = mapped_column(String(32))
    plan_tier: Mapped[PlanTier] = mapped_column(
        pg_enum(PlanTier, "plan_tier"),
        nullable=False,
        default=PlanTier.FREE,
        server_default=PlanTier.FREE.value,
    )
    created_at: Mapped[datetime] = created_at_col()


class Course(Base):
    __tablename__ = "courses"

    id: Mapped[uuid.UUID] = uuid_pk()
    classroom_course_id: Mapped[str | None] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    code: Mapped[str | None] = mapped_column(String(64))
    term: Mapped[str | None] = mapped_column(String(64))
    invite_code: Mapped[str] = mapped_column(String(8), unique=True, nullable=False)
    # Preenchido só na disciplina pessoal "Geral" (não aceita convite).
    owner_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE")
    )
    created_at: Mapped[datetime] = created_at_col()

    __table_args__ = (
        Index(
            "uq_courses_personal_owner",
            "owner_user_id",
            unique=True,
            postgresql_where=text("owner_user_id IS NOT NULL"),
        ),
    )


class Enrollment(Base):
    __tablename__ = "enrollments"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    course_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), primary_key=True
    )
    role: Mapped[EnrollmentRole] = mapped_column(
        pg_enum(EnrollmentRole, "enrollment_role"),
        nullable=False,
        default=EnrollmentRole.STUDENT,
    )
    color_hex: Mapped[str] = mapped_column(String(7), nullable=False)
    created_at: Mapped[datetime] = created_at_col()

    course: Mapped[Course] = relationship(lazy="joined")

    __table_args__ = (Index("ix_enrollments_course_id", "course_id"),)


class RawIngest(Base):
    __tablename__ = "raw_ingests"

    id: Mapped[uuid.UUID] = uuid_pk()
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    source_type: Mapped[SourceType] = mapped_column(
        pg_enum(SourceType, "source_type"), nullable=False
    )
    external_id: Mapped[str | None] = mapped_column(String(200))
    raw_content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    processing_status: Mapped[ProcessingStatus] = mapped_column(
        pg_enum(ProcessingStatus, "processing_status"),
        nullable=False,
        default=ProcessingStatus.PENDING,
        server_default=ProcessingStatus.PENDING.value,
    )
    # Acréscimos (design D5)
    course_hint_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("courses.id", ondelete="SET NULL")
    )
    file_path: Mapped[str | None] = mapped_column(Text)
    file_mime: Mapped[str | None] = mapped_column(String(100))
    file_name: Mapped[str | None] = mapped_column(String(300))
    error_message: Mapped[str | None] = mapped_column(Text)
    result: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = created_at_col()

    __table_args__ = (
        UniqueConstraint("source_type", "external_id", name="uq_raw_ingests_source_external"),
        Index("ix_raw_ingests_user_status", "user_id", "processing_status"),
    )


class AcademicItem(Base):
    __tablename__ = "academic_items"

    id: Mapped[uuid.UUID] = uuid_pk()
    course_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("courses.id", ondelete="CASCADE"), nullable=False
    )
    ingest_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("raw_ingests.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    category: Mapped[ItemCategory] = mapped_column(
        pg_enum(ItemCategory, "item_category"), nullable=False
    )
    due_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    is_date_inferred: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    is_verified: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=text("false")
    )
    embedding: Mapped[list[float] | None] = mapped_column(Vector(EMBEDDING_DIM))
    created_at: Mapped[datetime] = created_at_col()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    course: Mapped[Course] = relationship(lazy="joined")
    attachments: Mapped[list[Attachment]] = relationship(
        back_populates="item",
        lazy="selectin",
        order_by="Attachment.created_at",
        cascade="all, delete-orphan",
    )

    __table_args__ = (
        Index("ix_items_course_created", "course_id", "created_at"),
        Index("ix_items_due_date", "due_date"),
        Index(
            "ix_items_embedding_hnsw",
            "embedding",
            postgresql_using="hnsw",
            postgresql_with={"m": 16, "ef_construction": 64},
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )


class Attachment(Base):
    __tablename__ = "attachments"

    id: Mapped[uuid.UUID] = uuid_pk()
    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_items.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(300), nullable=False)
    file_type: Mapped[FileType] = mapped_column(pg_enum(FileType, "file_type"), nullable=False)
    storage_provider: Mapped[StorageProvider] = mapped_column(
        pg_enum(StorageProvider, "storage_provider"), nullable=False
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    extracted_text: Mapped[str | None] = mapped_column(Text)
    # Acréscimos (design D5): mime e caminho do arquivo local (só LOCAL_UPLOAD).
    mime_type: Mapped[str | None] = mapped_column(String(100))
    storage_path: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = created_at_col()

    item: Mapped[AcademicItem] = relationship(back_populates="attachments")

    __table_args__ = (UniqueConstraint("item_id", "url", name="uq_attachments_item_url"),)


class UserItemState(Base):
    __tablename__ = "user_item_states"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("academic_items.id", ondelete="CASCADE"), primary_key=True
    )
    kanban_status: Mapped[KanbanStatus] = mapped_column(
        pg_enum(KanbanStatus, "kanban_status"),
        nullable=False,
        default=KanbanStatus.INBOX,
        server_default=KanbanStatus.INBOX.value,
    )
    personal_notes: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


__all__ = [
    "Base",
    "User",
    "Course",
    "Enrollment",
    "RawIngest",
    "AcademicItem",
    "Attachment",
    "UserItemState",
    "EMBEDDING_DIM",
]
