"""Disciplinas: listar, criar, entrar por convite e mudar cor (spec course-management)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbDep
from app.models import Enrollment
from app.models.enums import EnrollmentRole
from app.schemas import CourseCreateIn, CourseOut, EnrollmentPatchIn, JoinIn
from app.services import courses as svc

router = APIRouter(prefix="/api/courses", tags=["disciplinas"])


def course_out(e: Enrollment) -> CourseOut:
    c = e.course
    personal = c.owner_user_id is not None
    return CourseOut(
        id=c.id,
        name=c.name,
        code=c.code,
        term=c.term,
        invite_code=None if personal else c.invite_code,
        role=e.role,
        color_hex=e.color_hex,
        is_personal=personal,
        from_classroom=c.classroom_course_id is not None,
    )


@router.get("", response_model=list[CourseOut], summary="Minhas disciplinas")
async def list_courses(user: CurrentUser, db: DbDep) -> list[CourseOut]:
    return [course_out(e) for e in await svc.list_enrollments(db, user.id)]


@router.post("", response_model=CourseOut, status_code=201, summary="Criar disciplina")
async def create_course(body: CourseCreateIn, user: CurrentUser, db: DbDep) -> CourseOut:
    course = await svc.create_course(db, name=body.name, code=body.code, term=body.term)
    enrollment, _ = await svc.enroll(db, user, course, EnrollmentRole.CURATOR)
    await db.commit()
    return course_out(enrollment)


@router.post("/join", response_model=CourseOut, summary="Entrar na turma por código de convite")
async def join_course(body: JoinIn, user: CurrentUser, db: DbDep) -> CourseOut:
    enrollment, _ = await svc.join_by_invite(db, user, body.invite_code)
    await db.commit()
    return course_out(enrollment)


@router.patch(
    "/{course_id}/enrollment", response_model=CourseOut, summary="Alterar a minha cor da disciplina"
)
async def patch_enrollment(
    course_id: uuid.UUID, body: EnrollmentPatchIn, user: CurrentUser, db: DbDep
) -> CourseOut:
    enrollment = await svc.require_enrollment(db, user.id, course_id)
    enrollment.color_hex = body.color_hex.upper()
    await db.commit()
    return course_out(enrollment)
