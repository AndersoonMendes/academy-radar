"""Testes contra a API real do Gemini (3.9).

Rodar:  uv run pytest -m live -s
Requer GEMINI_API_KEY no .env. Sem a chave, são pulados. Imprimem um relatório de acurácia
(categoria, disciplina, data) do corpus e as similaridades usadas para calibrar DEDUP_THRESHOLD.
"""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime

import pytest

from app.ai.ai_parser import CaptureContent, EnrolledCourse, embedding_text, parse_capture
from app.ai.gateway import BinaryPart, GoogleGeminiGateway
from app.core.timezone import parse_local_iso
from app.models.enums import ItemCategory
from app.services.content_extraction import extract_pdf_text
from tests.helpers import load_corpus, load_courses, render_case

pytestmark = [
    pytest.mark.live,
    pytest.mark.skipif(
        not os.environ.get("LIVE_GEMINI_API_KEY"),
        reason="GEMINI_API_KEY não configurada: testes live pulados.",
    ),
]

NOW = datetime(2026, 12, 7, 14, 30, tzinfo=UTC)
MIN_ACCURACY = 0.8


@pytest.fixture(scope="module")
def gateway() -> GoogleGeminiGateway:
    return GoogleGeminiGateway(
        os.environ["LIVE_GEMINI_API_KEY"],
        os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        os.environ.get("GEMINI_EMBEDDING_MODEL", "gemini-embedding-001"),
    )


async def test_corpus_acuracia(gateway):
    general = uuid.uuid4()
    courses = [
        EnrolledCourse(uuid.uuid4(), c["name"], c["code"], c["term"]) for c in load_courses()
    ]
    by_name = {c.name: c.course_id for c in courses}
    stats = {"relevância": [0, 0], "categoria": [0, 0], "disciplina": [0, 0], "data": [0, 0]}
    report: list[str] = []

    for case in load_corpus():
        exp = case.expected
        content = CaptureContent(text=case.text)
        rendered = render_case(case)
        if rendered is not None:
            data, mime = rendered
            content = CaptureContent(text="", binaries=[BinaryPart(data, mime)])
            if mime == "application/pdf":
                pdf = extract_pdf_text(data)
                if not pdf.is_scanned:
                    content = CaptureContent(text=pdf.text)
        fixed = None
        if exp["source"] == "CLASSROOM_ANNOUNCEMENT":
            fixed = by_name[exp["items"][0]["course"]]
        result = await parse_capture(
            gateway,
            content=content,
            courses=courses,
            now=NOW,
            source_type=exp["source"],
            general_course_id=general,
            fixed_course_id=fixed,
        )

        ok = result.relevant == exp["relevant"]
        stats["relevância"][0] += ok
        stats["relevância"][1] += 1
        line = [f"{case.name}: relevância {'✓' if ok else '✗'}"]
        for want in exp["items"]:
            got = next(
                (
                    g
                    for g in result.items
                    if g.category == ItemCategory(want["category"])
                    and (
                        not want.get("title_contains")
                        or want["title_contains"].lower() in g.title.lower()
                    )
                ),
                result.items[0] if len(result.items) == 1 else None,
            )
            checks = {
                "categoria": got is not None and got.category == ItemCategory(want["category"]),
                "disciplina": got is not None
                and got.course_id == (by_name[want["course"]] if want["course"] else general),
            }
            if want["due_local"] != "any":
                expected_due = parse_local_iso(want["due_local"]) if want["due_local"] else None
                checks["data"] = got is not None and got.due_date == expected_due
            for k, v in checks.items():
                stats[k][0] += v
                stats[k][1] += 1
            line.append(" ".join(f"{k} {'✓' if v else '✗'}" for k, v in checks.items()))
        report.append(" | ".join(line))

    print("\n".join(["", "=== Acurácia do parser (corpus) ===", *report]))
    acc = {k: (v[0] / v[1] if v[1] else 1.0) for k, v in stats.items()}
    print("Resumo:", {k: f"{v:.0%}" for k, v in acc.items()})
    assert all(v >= MIN_ACCURACY for v in acc.values()), acc


async def test_calibracao_dedup(gateway):
    """Imprime similaridades entre pares iguais (mesmo item, redação diferente) e diferentes."""
    course = "Cálculo Diferencial e Integral I"
    pairs = {
        "igual: lista 3 Classroom × WhatsApp": (
            ("ASSIGNMENT", "Lista 3 de Cálculo", "Exercícios 1 a 20 do capítulo 3."),
            ("ASSIGNMENT", "Lista 3 de Cálculo I", "Lista 3 é pra sexta, cap 3."),
        ),
        "diferente: P1 × P2": (
            ("EXAM", "P1 de Cálculo I", "Limites e derivadas."),
            ("EXAM", "P2 de Cálculo I", "Integrais."),
        ),
        "diferente: lista 3 × lista 4": (
            ("ASSIGNMENT", "Lista 3 de Cálculo", "Derivadas."),
            ("ASSIGNMENT", "Lista 4 de Cálculo", "Integrais."),
        ),
    }
    print("\n=== Similaridade de cosseno (calibração do DEDUP_THRESHOLD) ===")
    for label, (a, b) in pairs.items():
        va, vb = await gateway.embed(
            [embedding_text(a[0], course, a[1], a[2]), embedding_text(b[0], course, b[1], b[2])]
        )
        sim = sum(x * y for x, y in zip(va, vb, strict=True))
        print(f"{label}: {sim:.3f}")
