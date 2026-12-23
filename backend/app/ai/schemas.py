"""Schemas da saída estruturada do Gemini (design D6).

Há dois níveis:
- `*LLM`: schema "solto" enviado como `response_schema` (sem restrições que a API não suporta);
- `ParsedCapture` / `ClassifiedWork`: validação estrita no nosso lado. Resposta que não passa
  aqui é falha da tentativa — nunca é gravada parcialmente.
"""

from __future__ import annotations

import html
from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

Category = Literal["EXAM", "ASSIGNMENT", "LAB", "MATERIAL", "ANNOUNCEMENT"]

TITLE_MAX = 120
SUMMARY_MAX = 280


# ---- Schemas enviados ao modelo ----------------------------------------------------------
class ParsedItemLLM(BaseModel):
    title: str = Field(description="Título curto em PT-BR, ex.: 'P1 de Cálculo I'")
    summary: str = Field(description="Resumo de no máximo 2 linhas (até 280 caracteres)")
    category: Category
    course_ref: str | None = Field(
        default=None, description="ref da disciplina da lista fornecida (ex.: 'c1') ou null"
    )
    due_local: str | None = Field(
        default=None,
        description="Prazo no horário local: 'YYYY-MM-DD' ou 'YYYY-MM-DDTHH:MM'; "
        "null se não houver",
    )
    date_evidence: str | None = Field(
        default=None, description="Trecho literal do texto que indica a data"
    )
    links: list[str] = Field(default_factory=list, description="URLs citadas para este item")


class ParsedCaptureLLM(BaseModel):
    is_relevant: bool
    ignore_reason: str | None = None
    items: list[ParsedItemLLM] = Field(default_factory=list)


class ClassifiedWorkLLM(BaseModel):
    category: Category
    summary: str


# ---- Validação estrita ------------------------------------------------------------------
def _truncate(value: object, limit: int) -> object:
    if isinstance(value, str):
        # Alguns modelos devolvem acentos como entidades HTML ("C&#225;lculo"); gravamos texto puro.
        value = " ".join(html.unescape(value).split())
        if len(value) > limit:
            return value[: limit - 1].rstrip() + "…"
    return value


class ParsedItem(BaseModel):
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    summary: str = Field(default="", max_length=SUMMARY_MAX)
    category: Category
    course_ref: str | None = None
    due_local: str | None = None
    date_evidence: str | None = None
    links: list[str] = Field(default_factory=list)

    @field_validator("title", mode="before")
    @classmethod
    def _title(cls, v: object) -> object:
        return _truncate(v, TITLE_MAX)

    @field_validator("summary", mode="before")
    @classmethod
    def _summary(cls, v: object) -> object:
        return _truncate(v if v is not None else "", SUMMARY_MAX)

    @field_validator("course_ref", "date_evidence", mode="before")
    @classmethod
    def _blank_none(cls, v: object) -> object:
        if isinstance(v, str) and (not v.strip() or v.strip().lower() == "null"):
            return None
        return v

    @field_validator("due_local", mode="before")
    @classmethod
    def _due_local(cls, v: object) -> object:
        if v is None or (isinstance(v, str) and not v.strip()):
            return None
        if not isinstance(v, str):
            raise ValueError("due_local deve ser texto")
        v = v.strip()
        try:
            if len(v) == 10:
                date.fromisoformat(v)
            elif len(v) == 16 and v[10] == "T":
                datetime.fromisoformat(v)
            else:
                raise ValueError
        except ValueError as exc:
            raise ValueError(f"due_local inválido: {v!r}") from exc
        return v


class ParsedCapture(BaseModel):
    is_relevant: bool
    ignore_reason: str | None = None
    items: list[ParsedItem] = Field(default_factory=list)


class ClassifiedWork(BaseModel):
    category: Category
    summary: str = Field(default="", max_length=SUMMARY_MAX)

    @field_validator("summary", mode="before")
    @classmethod
    def _summary(cls, v: object) -> object:
        return _truncate(v if v is not None else "", SUMMARY_MAX)
