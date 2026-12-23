"""Utilitários de teste: corpus de mensagens e geração de PDFs/imagens."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pymupdf

FIXTURES = Path(__file__).parent / "fixtures" / "messages"
CORPUS_NOW_LOCAL = "2026-12-07T10:30"  # segunda-feira, Manaus


@dataclass
class Case:
    name: str
    text: str
    expected: dict[str, Any]


def load_courses() -> list[dict[str, Any]]:
    return json.loads((FIXTURES / "courses.json").read_text(encoding="utf-8"))


def load_corpus() -> list[Case]:
    cases = []
    for txt in sorted(FIXTURES.glob("*.txt")):
        exp = txt.with_suffix(".expected.json")
        cases.append(
            Case(
                name=txt.stem,
                text=txt.read_text(encoding="utf-8").strip(),
                expected=json.loads(exp.read_text(encoding="utf-8")),
            )
        )
    return cases


def make_text_pdf(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_textbox(pymupdf.Rect(50, 50, 550, 800), text, fontsize=11, fontname="helv")
    data = doc.tobytes()
    doc.close()
    return data


def make_png(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=300)
    page.insert_textbox(pymupdf.Rect(20, 20, 480, 280), text, fontsize=16, fontname="helv")
    png = page.get_pixmap(dpi=110).tobytes("png")
    doc.close()
    return png


def make_scanned_pdf(text: str) -> bytes:
    """PDF só com imagem (sem camada de texto), como um documento digitalizado."""
    png = make_png(text)
    doc = pymupdf.open()
    page = doc.new_page(width=500, height=300)
    page.insert_image(page.rect, stream=png)
    data = doc.tobytes()
    doc.close()
    return data


def render_case(case: Case) -> tuple[bytes, str] | None:
    render = case.expected.get("render")
    if render == "pdf":
        return make_text_pdf(case.text), "application/pdf"
    if render == "scanned_pdf":
        return make_scanned_pdf(case.text), "application/pdf"
    if render == "image":
        return make_png(case.text), "image/png"
    return None
