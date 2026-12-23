"""Disciplinas, matrículas, código de convite, cores e a disciplina pessoal "Geral"."""

from __future__ import annotations

import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import InviteNotFound, NotFound
from app.models import Course, Enrollment, User
from app.models.enums import EnrollmentRole

# Sem 0/O, 1/I/L para evitar ambiguidade visual.
INVITE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
INVITE_LENGTH = 6

# Paleta fixa (tons 600/700 do Tailwind), todos com contraste ≥ 4.5:1 sobre branco.
PALETTE = (
    "#2563EB",  # azul
    "#DC2626",  # vermelho
    "#059669",  # verde
    "#B45309",  # âmbar
    "#7C3AED",  # violeta
    "#DB2777",  # rosa
    "#0E7490",  # ciano
    "#4D7C0F",  # lima
    "#C2410C",  # laranja
    "#4F46E5",  # índigo
)

GENERAL_COURSE_NAME = "Geral"


def generate_invite_code() -> str:
    return "".join(secrets.choice(INVITE_ALPHABET) for _ in range(INVITE_LENGTH))


def normalize_invite_code(code: str) -> str:
    return code.strip().upper()


async def create_course(
    db: AsyncSession,
    *,
    name: str,
    code: str | None = None,
    term: str | None = None,
    classroom_course_id: str | None = None,
    owner_user_id: uuid.UUID | None = None,
) -> Course:
    """Cria a disciplina com invite_code único (retenta em colisão)."""
    for _ in range(10):
        course = Course(
            name=name.strip(),
            code=code,
            term=term,
            classroom_course_id=classroom_course_id,
            owner_user_id=owner_user_id,
            invite_code=generate_invite_code(),
        )
        try:
            async with db.begin_nested():
                db.add(course)
                await db.flush()
            return course
        except IntegrityError as exc:
            if "invite_code" not in str(exc.orig):
                raise
    raise RuntimeError("Não foi possível gerar um código de convite único.")


async def pick_color(db: AsyncSession, user_id: uuid.UUID) -> str:
    used = (
        await db.scalars(select(Enrollment.color_hex).where(Enrollment.user_id == user_id))
    ).all()
    for color in PALETTE:
        if color not in used:
            return color
    return PALETTE[len(used) % len(PALETTE)]


async def get_enrollment(
    db: AsyncSession, user_id: uuid.UUID, course_id: uuid.UUID
) -> Enrollment | None:
    return await db.get(Enrollment, (user_id, course_id))


async def require_enrollment(
    db: AsyncSession, user_id: uuid.UUID, course_id: uuid.UUID
) -> Enrollment:
    enrollment = await get_enrollment(db, user_id, course_id)
    if enrollment is None:
        raise NotFound("Disciplina não encontrada.")
    return enrollment


async def enroll(
    db: AsyncSession,
    user: User,
    course: Course,
    role: EnrollmentRole = EnrollmentRole.STUDENT,
) -> tuple[Enrollment, bool]:
    """Matricula o usuário (idempotente). Retorna (matrícula, criada_agora)."""
    existing = await get_enrollment(db, user.id, course.id)
    if existing is not None:
        return existing, False
    enrollment = Enrollment(
        user_id=user.id,
        course_id=course.id,
        role=role,
        color_hex=await pick_color(db, user.id),
    )
    db.add(enrollment)
    await db.flush()
    await db.refresh(enrollment, ["course"])
    return enrollment, True


async def list_enrollments(db: AsyncSession, user_id: uuid.UUID) -> list[Enrollment]:
    rows = await db.scalars(
        select(Enrollment)
        .join(Course, Course.id == Enrollment.course_id)
        .where(Enrollment.user_id == user_id)
        .order_by(Course.owner_user_id.is_not(None), Course.name)
    )
    return list(rows.unique().all())


async def get_or_create_general_course(db: AsyncSession, user: User) -> Course:
    course = await db.scalar(select(Course).where(Course.owner_user_id == user.id))
    if course is None:
        course = await create_course(db, name=GENERAL_COURSE_NAME, owner_user_id=user.id)
    await enroll(db, user, course, EnrollmentRole.CURATOR)
    return course


async def join_by_invite(db: AsyncSession, user: User, code: str) -> tuple[Enrollment, bool]:
    course = await db.scalar(
        select(Course).where(Course.invite_code == normalize_invite_code(code))
    )
    # Disciplinas pessoais ("Geral") não aceitam convite: tratadas como inexistentes.
    if course is None or (course.owner_user_id is not None and course.owner_user_id != user.id):
        raise InviteNotFound()
    return await enroll(db, user, course, EnrollmentRole.STUDENT)
