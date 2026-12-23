"""Enums de domínio (mapeados para tipos ENUM do PostgreSQL)."""

from enum import StrEnum


class PlanTier(StrEnum):
    FREE = "FREE"
    PRO = "PRO"


class EnrollmentRole(StrEnum):
    STUDENT = "STUDENT"
    CURATOR = "CURATOR"


class SourceType(StrEnum):
    CLASSROOM_WORK = "CLASSROOM_WORK"
    # Materiais do Classroom (courseWorkMaterials) usam CLASSROOM_WORK com
    # external_id prefixado "material:" para manter a idempotência.
    CLASSROOM_ANNOUNCEMENT = "CLASSROOM_ANNOUNCEMENT"
    WHATSAPP = "WHATSAPP"
    MANUAL_TEXT = "MANUAL_TEXT"
    PDF_UPLOAD = "PDF_UPLOAD"


class ProcessingStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"
    IGNORED = "IGNORED"


class ItemCategory(StrEnum):
    EXAM = "EXAM"
    ASSIGNMENT = "ASSIGNMENT"
    LAB = "LAB"
    MATERIAL = "MATERIAL"
    ANNOUNCEMENT = "ANNOUNCEMENT"


class FileType(StrEnum):
    PDF = "PDF"
    SLIDE = "SLIDE"
    LINK = "LINK"
    IMAGE = "IMAGE"


class StorageProvider(StrEnum):
    GOOGLE_DRIVE = "GOOGLE_DRIVE"
    LOCAL_UPLOAD = "LOCAL_UPLOAD"
    EXTERNAL_URL = "EXTERNAL_URL"


class KanbanStatus(StrEnum):
    INBOX = "INBOX"
    TODO = "TODO"
    DOING = "DOING"
    DONE = "DONE"
    ARCHIVED = "ARCHIVED"
