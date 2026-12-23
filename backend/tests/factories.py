"""Fábricas de dados para os testes."""

from __future__ import annotations

import math
import random
from datetime import datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import EMBEDDING_DIM, AcademicItem, Attachment, Course, User
from app.models.enums import (
    EnrollmentRole,
    FileType,
    ItemCategory,
    StorageProvider,
)
from app.services.courses import create_course, enroll


async def make_user(db: AsyncSession, email: str = "user@example.com", **kw) -> User:
    user = User(email=email, full_name=kw.pop("full_name", email.split("@")[0]), **kw)
    db.add(user)
    await db.flush()
    return user


async def make_course(
    db: AsyncSession,
    name: str = "Cálculo I",
    *,
    members: list[User] | None = None,
    role: EnrollmentRole = EnrollmentRole.STUDENT,
    **kw,
) -> Course:
    course = await create_course(db, name=name, **kw)
    for member in members or []:
        await enroll(db, member, course, role)
    return course


def unit_vector(seed: int) -> list[float]:
    rnd = random.Random(seed)
    v = [rnd.gauss(0, 1) for _ in range(EMBEDDING_DIM)]
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


def vector_with_similarity(base: list[float], similarity: float, seed: int = 99) -> list[float]:
    """Vetor unitário com similaridade de cosseno exata `similarity` em relação a `base`."""
    other = unit_vector(seed)
    dot = sum(a * b for a, b in zip(base, other, strict=True))
    ortho = [o - dot * b for o, b in zip(other, base, strict=True)]
    n = math.sqrt(sum(x * x for x in ortho))
    ortho = [x / n for x in ortho]
    s = math.sqrt(max(0.0, 1 - similarity**2))
    return [similarity * b + s * o for b, o in zip(base, ortho, strict=True)]


async def make_item(
    db: AsyncSession,
    course: Course,
    title: str = "Lista 3",
    *,
    category: ItemCategory = ItemCategory.ASSIGNMENT,
    due_date: datetime | None = None,
    is_date_inferred: bool = False,
    is_verified: bool = False,
    embedding: list[float] | None = None,
    created_at: datetime | None = None,
    summary: str = "",
    attachments: list[dict] | None = None,
) -> AcademicItem:
    item = AcademicItem(
        course_id=course.id,
        title=title,
        summary=summary,
        category=category,
        due_date=due_date,
        is_date_inferred=is_date_inferred,
        is_verified=is_verified,
        embedding=embedding,
    )
    if created_at is not None:
        item.created_at = created_at
    db.add(item)
    await db.flush()
    for a in attachments or []:
        db.add(
            Attachment(
                item_id=item.id,
                title=a.get("title", "arquivo"),
                file_type=a.get("file_type", FileType.PDF),
                storage_provider=a.get("storage_provider", StorageProvider.GOOGLE_DRIVE),
                url=a["url"],
            )
        )
    await db.flush()
    await db.refresh(item, ["attachments", "course"])
    return item
