"""Parser IA: conteúdo bruto → itens normalizados (design D6).

A IA só propõe; aqui o código valida o schema, resolve a disciplina pela prioridade
(sugestão do usuário > origem Classroom > course_ref da IA > "Geral"), converte a data local
de Manaus para UTC (23:59 quando sem hora) e tipa/deduplica os links.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime

from pydantic import ValidationError

from app.ai.gateway import AITransientError, BinaryPart, GeminiGateway
from app.ai.prompts import (
    CAPTURE_SYSTEM,
    CLASSIFY_SYSTEM,
    CourseOption,
    build_capture_prompt,
    build_classify_prompt,
)
from app.ai.schemas import (
    ClassifiedWork,
    ClassifiedWorkLLM,
    ParsedCapture,
    ParsedCaptureLLM,
)
from app.core.timezone import parse_local_iso
from app.models.enums import ItemCategory
from app.services.links import LinkRef, classify_url, extract_urls

SOURCE_LABELS = {
    "WHATSAPP": "mensagem encaminhada de grupo de WhatsApp",
    "MANUAL_TEXT": "texto ou imagem enviado pelo estudante",
    "PDF_UPLOAD": "PDF enviado pelo estudante (cronograma, lista ou aviso)",
    "CLASSROOM_ANNOUNCEMENT": "aviso publicado no mural do Google Classroom",
    "CLASSROOM_WORK": "atividade do Google Classroom",
}


@dataclass(frozen=True)
class EnrolledCourse:
    course_id: uuid.UUID
    name: str
    code: str | None = None
    term: str | None = None


@dataclass
class CaptureContent:
    text: str = ""
    binaries: list[BinaryPart] = field(default_factory=list)


@dataclass
class NormalizedItem:
    title: str
    summary: str
    category: ItemCategory
    course_id: uuid.UUID
    due_date: datetime | None
    is_date_inferred: bool
    is_verified: bool
    links: list[LinkRef] = field(default_factory=list)
    date_evidence: str | None = None


@dataclass
class ParseResult:
    relevant: bool
    ignore_reason: str | None
    items: list[NormalizedItem]


def _course_options(courses: Sequence[EnrolledCourse]) -> list[tuple[CourseOption, uuid.UUID]]:
    return [
        (CourseOption(ref=f"c{i}", name=c.name, code=c.code, term=c.term), c.course_id)
        for i, c in enumerate(courses, start=1)
    ]


def validate_capture(raw_json: str) -> ParsedCapture:
    try:
        return ParsedCapture.model_validate_json(raw_json)
    except ValidationError as exc:
        raise AITransientError(f"Resposta da IA fora do schema: {exc.errors()[:3]}") from exc


async def parse_capture(
    gateway: GeminiGateway,
    *,
    content: CaptureContent,
    courses: Sequence[EnrolledCourse],
    now: datetime,
    source_type: str,
    general_course_id: uuid.UUID,
    course_hint_id: uuid.UUID | None = None,
    fixed_course_id: uuid.UUID | None = None,
) -> ParseResult:
    options = _course_options(courses)
    ref_to_id = {opt.ref: cid for opt, cid in options}
    fixed_opt = next((opt for opt, cid in options if cid == fixed_course_id), None)

    prompt = build_capture_prompt(
        content=content.text,
        courses=[opt for opt, _ in options],
        now=now,
        source_label=SOURCE_LABELS.get(source_type, source_type),
        fixed_course=fixed_opt,
        has_attachments=bool(content.binaries),
    )
    raw = await gateway.generate_structured(
        system=CAPTURE_SYSTEM, parts=[prompt, *content.binaries], schema=ParsedCaptureLLM
    )
    parsed = validate_capture(raw)

    if not parsed.is_relevant or not parsed.items:
        return ParseResult(
            relevant=False,
            ignore_reason=parsed.ignore_reason or "Sem conteúdo acadêmico acionável.",
            items=[],
        )

    text_urls = extract_urls(content.text)
    assigned: set[str] = set()
    items: list[NormalizedItem] = []
    for p in parsed.items:
        # Disciplina: sugestão do usuário > origem (Classroom) > IA > "Geral"
        course_id = (
            course_hint_id
            or fixed_course_id
            or (ref_to_id.get(p.course_ref) if p.course_ref else None)
            or general_course_id
        )
        due = parse_local_iso(p.due_local) if p.due_local else None
        # Só aceitamos links que aparecem de fato no conteúdo (evita URLs inventadas).
        item_urls = [u for u in (url.strip() for url in p.links) if u in text_urls]
        assigned.update(item_urls)
        items.append(
            NormalizedItem(
                title=p.title,
                summary=p.summary,
                category=ItemCategory(p.category),
                course_id=course_id,
                due_date=due,
                is_date_inferred=due is not None,
                is_verified=False,
                links=[classify_url(u) for u in item_urls],
                date_evidence=p.date_evidence,
            )
        )

    # URLs do texto não atribuídas pela IA vão para o primeiro item (ou o único).
    leftovers = [u for u in text_urls if u not in assigned]
    if leftovers:
        items[0].links.extend(classify_url(u) for u in leftovers)
    return ParseResult(relevant=True, ignore_reason=None, items=items)


async def classify_work(
    gateway: GeminiGateway, *, title: str, description: str, course_name: str
) -> ClassifiedWork:
    raw = await gateway.generate_structured(
        system=CLASSIFY_SYSTEM,
        parts=[
            build_classify_prompt(title=title, description=description, course_name=course_name)
        ],
        schema=ClassifiedWorkLLM,
    )
    try:
        return ClassifiedWork.model_validate_json(raw)
    except ValidationError as exc:
        raise AITransientError(f"Resposta da IA fora do schema: {exc.errors()[:3]}") from exc


def embedding_text(category: ItemCategory | str, course_name: str, title: str, summary: str) -> str:
    return f"{category} | {course_name} | {title} | {summary}"
