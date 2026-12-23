"""Extração de conteúdo de PDFs e imagens e detecção de mensagens de WhatsApp (design D6/D8)."""

from __future__ import annotations

import re
from dataclasses import dataclass

import pymupdf

MAX_PDF_PAGES = 50
MAX_TEXT_CHARS = 100_000
SCANNED_THRESHOLD = 50  # menos que isso de texto no PDF inteiro → digitalizado
IMAGE_MIMES = {"image/png", "image/jpeg", "image/webp"}
PDF_MIME = "application/pdf"
ACCEPTED_MIMES = IMAGE_MIMES | {PDF_MIME}

WHATSAPP_HEADER = re.compile(
    r"^\s*\[?\d{1,2}/\d{1,2}/\d{2,4},?\s+\d{1,2}:\d{2}(?::\d{2})?\]?\s*(?:-\s*)?[^:\n]{1,60}:",
    re.MULTILINE,
)


class InvalidPdf(ValueError):
    pass


class PdfTooManyPages(ValueError):
    def __init__(self, pages: int) -> None:
        super().__init__(f"O PDF tem {pages} páginas; o limite é {MAX_PDF_PAGES}.")
        self.pages = pages


@dataclass
class PdfText:
    text: str
    pages: int
    is_scanned: bool


def pdf_page_count(data: bytes) -> int:
    try:
        with pymupdf.open(stream=data, filetype="pdf") as doc:
            return doc.page_count
    except Exception as exc:  # noqa: BLE001
        raise InvalidPdf("Arquivo PDF inválido ou corrompido.") from exc


def extract_pdf_text(data: bytes) -> PdfText:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception as exc:  # noqa: BLE001
        raise InvalidPdf("Arquivo PDF inválido ou corrompido.") from exc
    with doc:
        if doc.page_count > MAX_PDF_PAGES:
            raise PdfTooManyPages(doc.page_count)
        parts: list[str] = []
        total = 0
        for i, page in enumerate(doc, start=1):
            page_text = page.get_text("text").strip()
            if page_text:
                chunk = f"--- Página {i} ---\n{page_text}"
                parts.append(chunk)
                total += len(chunk)
            if total >= MAX_TEXT_CHARS:
                break
        text = "\n\n".join(parts)[:MAX_TEXT_CHARS]
        meaningful = len("".join(re.findall(r"\w", text.replace("Página", ""))))
        return PdfText(text=text, pages=doc.page_count, is_scanned=meaningful < SCANNED_THRESHOLD)


def looks_like_whatsapp(text: str) -> bool:
    return bool(WHATSAPP_HEADER.search(text or ""))
