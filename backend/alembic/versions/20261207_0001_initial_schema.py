"""Schema inicial: 7 tabelas, enums, pgvector (HNSW) e unaccent.

Revision ID: 0001
Revises:
Create Date: 2026-12-07
"""

from collections.abc import Sequence

import pgvector.sqlalchemy
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ENUMS = {
    "plan_tier": ("FREE", "PRO"),
    "enrollment_role": ("STUDENT", "CURATOR"),
    "source_type": (
        "CLASSROOM_WORK",
        "CLASSROOM_ANNOUNCEMENT",
        "WHATSAPP",
        "MANUAL_TEXT",
        "PDF_UPLOAD",
    ),
    "processing_status": ("PENDING", "PROCESSED", "FAILED", "IGNORED"),
    "item_category": ("EXAM", "ASSIGNMENT", "LAB", "MATERIAL", "ANNOUNCEMENT"),
    "file_type": ("PDF", "SLIDE", "LINK", "IMAGE"),
    "storage_provider": ("GOOGLE_DRIVE", "LOCAL_UPLOAD", "EXTERNAL_URL"),
    "kanban_status": ("INBOX", "TODO", "DOING", "DONE", "ARCHIVED"),
}


def enum(name: str) -> postgresql.ENUM:
    return postgresql.ENUM(*ENUMS[name], name=name, create_type=False)


def uuid_pk() -> sa.Column:
    return sa.Column(
        "id",
        sa.UUID(),
        primary_key=True,
        server_default=sa.text("gen_random_uuid()"),
        nullable=False,
    )


def created_at() -> sa.Column:
    return sa.Column(
        "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
    )


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.execute("CREATE EXTENSION IF NOT EXISTS unaccent")
    bind = op.get_bind()
    for name, values in ENUMS.items():
        postgresql.ENUM(*values, name=name).create(bind, checkfirst=True)

    op.create_table(
        "users",
        uuid_pk(),
        sa.Column("email", sa.String(320), nullable=False, unique=True),
        sa.Column("full_name", sa.String(200), nullable=False),
        sa.Column("google_oauth_token", sa.Text()),
        sa.Column("whatsapp_phone", sa.String(32)),
        sa.Column("plan_tier", enum("plan_tier"), nullable=False, server_default="FREE"),
        created_at(),
    )

    op.create_table(
        "courses",
        uuid_pk(),
        sa.Column("classroom_course_id", sa.String(64), unique=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("code", sa.String(64)),
        sa.Column("term", sa.String(64)),
        sa.Column("invite_code", sa.String(8), nullable=False, unique=True),
        sa.Column("owner_user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE")),
        created_at(),
    )
    op.create_index(
        "uq_courses_personal_owner",
        "courses",
        ["owner_user_id"],
        unique=True,
        postgresql_where=sa.text("owner_user_id IS NOT NULL"),
    )

    op.create_table(
        "enrollments",
        sa.Column(
            "user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "course_id",
            sa.UUID(),
            sa.ForeignKey("courses.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("role", enum("enrollment_role"), nullable=False),
        sa.Column("color_hex", sa.String(7), nullable=False),
        created_at(),
    )
    op.create_index("ix_enrollments_course_id", "enrollments", ["course_id"])

    op.create_table(
        "raw_ingests",
        uuid_pk(),
        sa.Column(
            "user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        sa.Column("source_type", enum("source_type"), nullable=False),
        sa.Column("external_id", sa.String(200)),
        sa.Column("raw_content", sa.Text(), nullable=False),
        sa.Column(
            "processing_status",
            enum("processing_status"),
            nullable=False,
            server_default="PENDING",
        ),
        sa.Column("course_hint_id", sa.UUID(), sa.ForeignKey("courses.id", ondelete="SET NULL")),
        sa.Column("file_path", sa.Text()),
        sa.Column("file_mime", sa.String(100)),
        sa.Column("file_name", sa.String(300)),
        sa.Column("error_message", sa.Text()),
        sa.Column("result", postgresql.JSONB()),
        sa.Column("processed_at", sa.DateTime(timezone=True)),
        created_at(),
        sa.UniqueConstraint("source_type", "external_id", name="uq_raw_ingests_source_external"),
    )
    op.create_index("ix_raw_ingests_user_status", "raw_ingests", ["user_id", "processing_status"])

    op.create_table(
        "academic_items",
        uuid_pk(),
        sa.Column(
            "course_id",
            sa.UUID(),
            sa.ForeignKey("courses.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("ingest_id", sa.UUID(), sa.ForeignKey("raw_ingests.id", ondelete="SET NULL")),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("category", enum("item_category"), nullable=False),
        sa.Column("due_date", sa.DateTime(timezone=True)),
        sa.Column(
            "is_date_inferred", sa.Boolean(), nullable=False, server_default=sa.text("false")
        ),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("embedding", pgvector.sqlalchemy.Vector(768)),
        created_at(),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_items_course_created", "academic_items", ["course_id", "created_at"])
    op.create_index("ix_items_due_date", "academic_items", ["due_date"])
    op.create_index(
        "ix_items_embedding_hnsw",
        "academic_items",
        ["embedding"],
        postgresql_using="hnsw",
        postgresql_with={"m": 16, "ef_construction": 64},
        postgresql_ops={"embedding": "vector_cosine_ops"},
    )

    op.create_table(
        "attachments",
        uuid_pk(),
        sa.Column(
            "item_id",
            sa.UUID(),
            sa.ForeignKey("academic_items.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("title", sa.String(300), nullable=False),
        sa.Column("file_type", enum("file_type"), nullable=False),
        sa.Column("storage_provider", enum("storage_provider"), nullable=False),
        sa.Column("url", sa.Text(), nullable=False),
        sa.Column("extracted_text", sa.Text()),
        sa.Column("mime_type", sa.String(100)),
        sa.Column("storage_path", sa.Text()),
        created_at(),
        sa.UniqueConstraint("item_id", "url", name="uq_attachments_item_url"),
    )

    op.create_table(
        "user_item_states",
        sa.Column(
            "user_id", sa.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column(
            "item_id",
            sa.UUID(),
            sa.ForeignKey("academic_items.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("kanban_status", enum("kanban_status"), nullable=False, server_default="INBOX"),
        sa.Column("personal_notes", sa.Text()),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def downgrade() -> None:
    op.drop_table("user_item_states")
    op.drop_table("attachments")
    op.drop_table("academic_items")
    op.drop_table("raw_ingests")
    op.drop_table("enrollments")
    op.drop_index("uq_courses_personal_owner", table_name="courses")
    op.drop_table("courses")
    op.drop_table("users")
    bind = op.get_bind()
    for name in reversed(list(ENUMS)):
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
    # As extensões ficam (podem ser usadas por outros bancos/objetos).
