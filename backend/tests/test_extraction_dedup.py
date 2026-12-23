"""Extração de conteúdo (3.6) e deduplicação vetorial (3.7)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.ai.ai_parser import NormalizedItem
from app.core.timezone import now_utc
from app.models import AcademicItem
from app.models.enums import ItemCategory, StorageProvider
from app.services.content_extraction import (
    PdfTooManyPages,
    extract_pdf_text,
    looks_like_whatsapp,
)
from app.services.dedup import (
    add_attachments,
    dates_conflict,
    find_duplicate,
    identifiers_conflict,
    merge_due_date,
    title_identifiers,
)
from app.services.ingest_pipeline import store_items
from app.services.links import classify_url
from tests.factories import make_course, make_item, unit_vector, vector_with_similarity
from tests.helpers import make_scanned_pdf, make_text_pdf


# ---- 3.6 Extração -------------------------------------------------------------------------
def test_pdf_com_texto():
    pdf = extract_pdf_text(
        make_text_pdf("CRONOGRAMA DE AVALIAÇÕES DE CÁLCULO\nP1 - 14/12/2026\nP2 - 25/01/2027")
    )
    assert not pdf.is_scanned
    assert "P1 - 14/12/2026" in pdf.text
    assert pdf.text.startswith("--- Página 1 ---")


def test_pdf_digitalizado_detectado():
    pdf = extract_pdf_text(make_scanned_pdf("LISTA 3\nEntrega 17/12"))
    assert pdf.is_scanned


def test_pdf_com_paginas_demais():
    import pymupdf

    doc = pymupdf.open()
    for _ in range(51):
        doc.new_page()
    with pytest.raises(PdfTooManyPages):
        extract_pdf_text(doc.tobytes())


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[07/12/2026, 09:12] Colega A: lista pra sexta", True),
        ("07/12/26 09:12 - Fulano: prova amanhã", True),
        ("galera, a lista 3 é pra sexta", False),
        ("Prova dia 07/12 às 10:00 no bloco B", False),
    ],
)
def test_deteccao_whatsapp(text, expected):
    assert looks_like_whatsapp(text) is expected


def test_classify_url():
    assert classify_url("https://docs.google.com/presentation/d/x/edit").file_type == "SLIDE"
    assert classify_url("https://www.youtube.com/watch?v=1").file_type == "LINK"
    assert classify_url("https://x.com/f.png").file_type == "IMAGE"
    drive = classify_url("https://drive.google.com/file/d/abc/view", title="Lista.pdf")
    assert (drive.file_type, drive.storage_provider) == ("PDF", StorageProvider.GOOGLE_DRIVE)


# ---- 3.7 Dedup ----------------------------------------------------------------------------
BASE = unit_vector(1)


async def _find(db, course, vec, **kw):
    return await find_duplicate(
        db,
        course_id=course.id,
        embedding=vec,
        now=kw.pop("now", now_utc()),
        window_days=7,
        threshold=kw.pop("threshold", 0.90),
        **kw,
    )


async def test_similaridade_094_mescla(db):
    course = await make_course(db)
    item = await make_item(db, course, embedding=BASE)
    found = await _find(db, course, vector_with_similarity(BASE, 0.94))
    assert found is not None and found[0].id == item.id
    assert found[1] == pytest.approx(0.94, abs=1e-4)


async def test_similaridade_no_limite_nao_mescla(db):
    course = await make_course(db)
    await make_item(db, course, embedding=BASE)
    vec = vector_with_similarity(BASE, 0.90)
    _, sim = await _find(db, course, vec, threshold=0.0)
    # Com o limiar exatamente igual à similaridade, não há mesclagem (estritamente maior).
    assert await _find(db, course, vec, threshold=sim) is None
    assert await _find(db, course, vector_with_similarity(BASE, 0.89)) is None


async def test_outra_disciplina_nao_considerada(db):
    calc = await make_course(db, "Cálculo I")
    fis = await make_course(db, "Física I")
    await make_item(db, calc, embedding=BASE)
    assert await _find(db, fis, BASE) is None


async def test_item_de_10_dias_nao_considerado(db):
    course = await make_course(db)
    await make_item(db, course, embedding=BASE, created_at=now_utc() - timedelta(days=10))
    assert await _find(db, course, BASE) is None


# ---- Travas: identificador no título e prazo --------------------------------------------------
@pytest.mark.parametrize(
    ("a", "b", "conflict"),
    [
        ("Lista 3 de Cálculo", "Lista 4 de Cálculo", True),
        ("P1 de Cálculo I", "P2 de Cálculo I", True),
        ("P1 de Cálculo", "Prova 2 - Cálculo", True),  # prova = p
        ("P2 de Cálculo Diferencial", "Prova 2 de Cálculo I", False),
        ("Relatório do Pêndulo 2", "Relatório Pêndulo 2 (Física)", False),
        ("Lista 3 de Cálculo I", "Lista 3 Cálculo 1", False),  # "cálculo 1" só aparece num deles
        (
            "Lista 3",
            "Lista de exercícios de derivadas",
            False,
        ),  # só um tem número: decide o embedding
        (
            "Entrega da lista até 2026",
            "Entrega da lista até 2027",
            False,
        ),  # anos não são identificadores
        ("Aula 8: Regra da Cadeia", "Aula 9: Regra da Cadeia", True),
        ("Laboratório 3", "Lab 4", True),
    ],
)
def test_identificadores_do_titulo(a, b, conflict):
    assert identifiers_conflict(a, b) is conflict


def test_title_identifiers():
    assert title_identifiers("Prova P2 e Lista 5 (Laboratório 3)") == {
        "p": {2},
        "lista": {5},
        "lab": {3},
    }


def test_dates_conflict():
    d = datetime(2026, 12, 18, 22, 0, tzinfo=UTC)
    assert dates_conflict(d, d + timedelta(days=3))
    assert not dates_conflict(d, d + timedelta(hours=6))  # 18:00 oficial × 23:59 assumido
    assert not dates_conflict(d, None) and not dates_conflict(None, None)


async def test_lista_4_nao_mescla_na_lista_3(db):
    course = await make_course(db)
    await make_item(db, course, "Lista 3 de Cálculo", embedding=BASE)
    assert (
        await _find(db, course, vector_with_similarity(BASE, 0.95), title="Lista 4 de Cálculo")
        is None
    )


async def test_p2_nao_mescla_na_p1(db):
    course = await make_course(db)
    await make_item(db, course, "P1 de Cálculo I", embedding=BASE, category=ItemCategory.EXAM)
    assert (
        await _find(db, course, vector_with_similarity(BASE, 0.949), title="Prova 2 de Cálculo I")
        is None
    )


async def test_pula_candidato_vetado_e_acha_o_equivalente(db):
    course = await make_course(db)
    await make_item(db, course, "Lista 3 de Cálculo", embedding=BASE)
    lista4 = await make_item(
        db, course, "Lista 4 de Cálculo", embedding=vector_with_similarity(BASE, 0.97)
    )
    # A nova captura é mais parecida com a Lista 3, mas é a Lista 4.
    found = await _find(db, course, BASE, title="Lista 4 - integrais")
    assert found is not None and found[0].id == lista4.id


async def test_prazos_distantes_nao_mesclam(db):
    course = await make_course(db)
    due = datetime(2026, 12, 18, 22, 0, tzinfo=UTC)
    await make_item(db, course, "Relatório", embedding=BASE, due_date=due)
    vec = vector_with_similarity(BASE, 0.95)
    assert await _find(db, course, vec, title="Relatório", due_date=due + timedelta(days=7)) is None
    found = await _find(db, course, vec, title="Relatório", due_date=due + timedelta(hours=2))
    assert found is not None


async def test_mesmo_item_com_titulos_diferentes_mescla(db):
    course = await make_course(db)
    item = await make_item(
        db, course, "P2 de Cálculo Diferencial", embedding=BASE, category=ItemCategory.EXAM
    )
    found = await _find(db, course, vector_with_similarity(BASE, 0.94), title="Prova 2 - Cálculo I")
    assert found is not None and found[0].id == item.id


def _item(**kw) -> AcademicItem:
    defaults = dict(
        title="X",
        category=ItemCategory.ASSIGNMENT,
        due_date=None,
        is_date_inferred=False,
        is_verified=False,
    )
    defaults.update(kw)
    item = AcademicItem(**defaults)
    item.attachments = []
    return item


D1 = datetime(2026, 12, 12, 3, 59, tzinfo=UTC)
D2 = datetime(2026, 12, 15, 3, 59, tzinfo=UTC)


def test_oficial_substitui_inferido():
    item = _item(due_date=D1, is_date_inferred=True)
    assert merge_due_date(item, due_date=D2, is_date_inferred=False)
    assert (item.due_date, item.is_date_inferred, item.is_verified) == (D2, False, True)


def test_inferido_nao_substitui_verificado():
    item = _item(due_date=D1, is_date_inferred=False, is_verified=True)
    assert not merge_due_date(item, due_date=D2, is_date_inferred=True)
    assert item.due_date == D1


def test_inferido_preenche_item_sem_prazo():
    item = _item()
    assert merge_due_date(item, due_date=D2, is_date_inferred=True)
    assert (item.due_date, item.is_date_inferred, item.is_verified) == (D2, True, False)


def test_anexo_com_url_repetida_nao_duplica():
    item = _item()
    link = classify_url("https://x.com/a.pdf")
    assert len(add_attachments(item, [link])) == 1
    assert add_attachments(item, [link, classify_url("https://x.com/b.pdf")])[0].url.endswith(
        "b.pdf"
    )
    assert len(item.attachments) == 2


async def test_lote_p1_p2_nao_se_mesclam(db, settings):
    course = await make_course(db)
    items = [
        NormalizedItem(
            title=t,
            summary="",
            category=ItemCategory.EXAM,
            course_id=course.id,
            due_date=None,
            is_date_inferred=False,
            is_verified=False,
        )
        for t in ("P1 de Cálculo", "P2 de Cálculo")
    ]
    out = await store_items(
        db,
        items=items,
        embeddings=[BASE, vector_with_similarity(BASE, 0.97)],
        ingest_id=None,
        settings=settings,
        now=now_utc(),
    )
    assert [o.outcome for o in out] == ["created", "created"]
    assert out[0].item.id != out[1].item.id
