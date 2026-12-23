"""Seed de desenvolvimento: `uv run python -m app.scripts.seed`

Cria (de forma idempotente) o usuário dev `dev@radar.local`, 3 disciplinas com cores e itens
de todas as categorias, com datas verificadas e inferidas e anexos. Não chama a IA: os
embeddings são vetores determinísticos.
"""

from __future__ import annotations

import asyncio
from datetime import timedelta

from sqlalchemy import select

from app.ai.gateway import hash_vector
from app.core.timezone import now_utc
from app.db.session import get_sessionmaker
from app.models import AcademicItem, Attachment, Course, User
from app.models.enums import EnrollmentRole, FileType, ItemCategory, StorageProvider
from app.services.courses import create_course, enroll, get_or_create_general_course

DEV_EMAIL = "dev@radar.local"

COURSES = [
    ("seed-calc1", "Cálculo Diferencial e Integral I", "MAT101", "2026.2"),
    ("seed-fis1", "Física I", "FIS101", "2026.2"),
    ("seed-alg", "Algoritmos e Estruturas de Dados", "COMP201", "2026.2"),
]

# (curso, título, categoria, dias a partir de hoje | None, inferida, verificada, resumo, anexos)
ITEMS = [
    (
        "seed-calc1",
        "Lista 3 — Derivadas",
        ItemCategory.ASSIGNMENT,
        2,
        True,
        False,
        "Exercícios 1 a 20 do capítulo 3 (regra da cadeia).",
        [
            (
                "Lista 3.pdf",
                FileType.PDF,
                StorageProvider.GOOGLE_DRIVE,
                "https://drive.google.com/file/d/seed-lista3/view",
            )
        ],
    ),
    (
        "seed-calc1",
        "P1 de Cálculo I",
        ItemCategory.EXAM,
        6,
        False,
        True,
        "Conteúdo: limites e derivadas (cap. 1 a 3).",
        [],
    ),
    (
        "seed-calc1",
        "Slides — Aula 8: Regra da Cadeia",
        ItemCategory.MATERIAL,
        None,
        False,
        False,
        "Material da aula 8.",
        [
            (
                "Aula 8.pptx",
                FileType.SLIDE,
                StorageProvider.GOOGLE_DRIVE,
                "https://drive.google.com/file/d/seed-aula8/view",
            )
        ],
    ),
    (
        "seed-fis1",
        "Relatório da Prática 3 — Pêndulo",
        ItemCategory.LAB,
        1,
        True,
        False,
        "Entregar relatório com gráficos do período × comprimento.",
        [],
    ),
    (
        "seed-fis1",
        "Aula de quinta no auditório",
        ItemCategory.ANNOUNCEMENT,
        3,
        True,
        False,
        "A aula de quinta será no auditório central.",
        [],
    ),
    (
        "seed-fis1",
        "Cronograma do semestre",
        ItemCategory.MATERIAL,
        None,
        False,
        False,
        "Datas das provas e listas.",
        [
            (
                "Cronograma.pdf",
                FileType.PDF,
                StorageProvider.GOOGLE_DRIVE,
                "https://drive.google.com/file/d/seed-crono/view",
            )
        ],
    ),
    (
        "seed-alg",
        "Trabalho 1 — Ordenação",
        ItemCategory.ASSIGNMENT,
        10,
        False,
        True,
        "Implementar e comparar quicksort e mergesort.",
        [
            (
                "Enunciado",
                FileType.LINK,
                StorageProvider.EXTERNAL_URL,
                "https://example.com/trabalho1",
            )
        ],
    ),
    (
        "seed-alg",
        "Lista 2 — Recursão (atrasada)",
        ItemCategory.ASSIGNMENT,
        -1,
        False,
        True,
        "Lista de recursão.",
        [],
    ),
]


async def seed() -> None:
    async with get_sessionmaker()() as db:
        user = await db.scalar(select(User).where(User.email == DEV_EMAIL))
        if user is None:
            user = User(email=DEV_EMAIL, full_name="Estudante Dev")
            db.add(user)
            await db.flush()
        await get_or_create_general_course(db, user)

        courses: dict[str, Course] = {}
        for ext_id, name, code, term in COURSES:
            course = await db.scalar(select(Course).where(Course.classroom_course_id == ext_id))
            if course is None:
                course = await create_course(
                    db, name=name, code=code, term=term, classroom_course_id=ext_id
                )
            await enroll(db, user, course, EnrollmentRole.CURATOR)
            courses[ext_id] = course

        now = now_utc()
        created = 0
        for ext_id, title, cat, days, inferred, verified, summary, attachments in ITEMS:
            course = courses[ext_id]
            exists = await db.scalar(
                select(AcademicItem.id).where(
                    AcademicItem.course_id == course.id, AcademicItem.title == title
                )
            )
            if exists:
                continue
            item = AcademicItem(
                course_id=course.id,
                title=title,
                summary=summary,
                category=cat,
                due_date=(now + timedelta(days=days)) if days is not None else None,
                is_date_inferred=inferred,
                is_verified=verified,
                embedding=hash_vector(f"{cat} | {course.name} | {title} | {summary}"),
            )
            db.add(item)
            await db.flush()
            for a_title, ftype, provider, url in attachments:
                db.add(
                    Attachment(
                        item_id=item.id,
                        title=a_title,
                        file_type=ftype,
                        storage_provider=provider,
                        url=url,
                    )
                )
            created += 1
        await db.commit()
        print(
            f"Seed concluído: usuário {DEV_EMAIL}, {len(courses)} disciplinas, "
            f"{created} itens novos."
        )


if __name__ == "__main__":
    asyncio.run(seed())
