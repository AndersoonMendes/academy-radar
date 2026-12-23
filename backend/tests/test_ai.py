"""Módulo de IA: schemas (3.2), gateway (3.3), prompt (3.4) e parser (3.5)."""

from __future__ import annotations

import math
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest
import time_machine
from google.genai import errors as genai_errors
from pydantic import ValidationError

from app.ai.ai_parser import CaptureContent, EnrolledCourse, parse_capture
from app.ai.gateway import (
    AIKeyInvalid,
    AITransientError,
    FakeGeminiGateway,
    GoogleGeminiGateway,
    build_gateway,
)
from app.ai.prompts import CourseOption, build_capture_prompt
from app.ai.schemas import ParsedCapture, ParsedCaptureLLM
from app.core.config import load_settings
from app.core.errors import AINotConfigured
from app.core.timezone import parse_local_iso
from app.models.enums import FileType, ItemCategory, StorageProvider
from tests.helpers import load_corpus, load_courses

NOW = datetime(2026, 12, 7, 14, 30, tzinfo=UTC)  # segunda 07/12/2026 10:30 em Manaus


# ---- 3.2 Schemas --------------------------------------------------------------------------
def test_schema_valido():
    p = ParsedCapture.model_validate(
        {
            "is_relevant": True,
            "items": [
                {
                    "title": "Lista 3",
                    "summary": "x" * 400,
                    "category": "ASSIGNMENT",
                    "due_local": "2026-12-11",
                    "course_ref": "c1",
                }
            ],
        }
    )
    assert len(p.items[0].summary) <= 280  # resumo longo é truncado, não rejeitado


def test_entidades_html_viram_texto():
    # Visto com gemini-3.5-flash-lite: "P3 de C&#225;lculo".
    p = ParsedCapture.model_validate(
        {
            "is_relevant": True,
            "items": [
                {
                    "title": "P3 de C&#225;lculo",
                    "summary": "Prova &amp; revis&atilde;o",
                    "category": "EXAM",
                }
            ],
        }
    )
    assert (p.items[0].title, p.items[0].summary) == ("P3 de Cálculo", "Prova & revisão")


@pytest.mark.parametrize(
    "item",
    [
        {"title": "X", "category": "HOMEWORK"},
        {"title": "X", "category": "EXAM", "due_local": "11/12/2026"},
        {"title": "X", "category": "EXAM", "due_local": "2026-02-30"},
        {"title": "", "category": "EXAM"},
    ],
)
def test_schema_invalido(item):
    with pytest.raises(ValidationError):
        ParsedCapture.model_validate({"is_relevant": True, "items": [item]})


# ---- 3.3 Gateway --------------------------------------------------------------------------
class _FakeModels:
    def __init__(self, behaviours):
        self.behaviours = list(behaviours)
        self.calls = 0

    async def _next(self):
        self.calls += 1
        b = self.behaviours.pop(0)
        if isinstance(b, Exception):
            raise b
        return b

    async def generate_content(self, **kw):
        return await self._next()

    async def embed_content(self, **kw):
        return await self._next()


def _client(*behaviours):
    models = _FakeModels(behaviours)
    return SimpleNamespace(aio=SimpleNamespace(models=models)), models


def _client_error(code: int, status: str, message: str) -> genai_errors.ClientError:
    return genai_errors.ClientError(
        code, {"error": {"code": code, "message": message, "status": status}}
    )


def test_sem_chave_levanta_ai_not_configured():
    with pytest.raises(AINotConfigured):
        build_gateway(load_settings(_env_file=None, gemini_api_key=""))


async def test_chave_invalida_nao_retenta():
    client, models = _client(
        _client_error(403, "PERMISSION_DENIED", "API key not valid."),
        SimpleNamespace(text="{}"),
    )
    gw = GoogleGeminiGateway("k", "m", "e", client=client, wait_max=0)
    with pytest.raises(AIKeyInvalid):
        await gw.generate_structured(system="s", parts=["p"], schema=ParsedCaptureLLM)
    assert models.calls == 1


async def test_429_retenta_e_depois_sucesso():
    client, models = _client(
        _client_error(429, "RESOURCE_EXHAUSTED", "quota"),
        SimpleNamespace(text='{"is_relevant": false}'),
    )
    gw = GoogleGeminiGateway("k", "m", "e", client=client, wait_max=0)
    out = await gw.generate_structured(system="s", parts=["p"], schema=ParsedCaptureLLM)
    assert out == '{"is_relevant": false}'
    assert models.calls == 2


async def test_erro_transitorio_persistente_esgota_tentativas():
    client, models = _client(*[genai_errors.ServerError(503, {"error": {}})] * 3)
    gw = GoogleGeminiGateway("k", "m", "e", client=client, wait_max=0)
    with pytest.raises(AITransientError):
        await gw.generate_structured(system="s", parts=["p"], schema=ParsedCaptureLLM)
    assert models.calls == 3


async def test_embedding_normalizado():
    values = [3.0, 4.0] + [0.0] * 766
    client, _ = _client(SimpleNamespace(embeddings=[SimpleNamespace(values=values)]))
    gw = GoogleGeminiGateway("k", "m", "e", client=client, wait_max=0)
    [vec] = await gw.embed(["texto"])
    assert len(vec) == 768
    assert math.isclose(math.sqrt(sum(x * x for x in vec)), 1.0)


# ---- 3.4 Prompt (snapshot) ----------------------------------------------------------------
def test_prompt_snapshot():
    prompt = build_capture_prompt(
        content="lista de calc pra sexta",
        courses=[CourseOption("c1", "Cálculo I", "MAT101", "2026.2")],
        now=NOW,
        source_label="mensagem encaminhada de grupo de WhatsApp",
    )
    assert prompt == (
        "Agora: segunda-feira, 07/12/2026 10:30 (America/Manaus).\n\n"
        "Origem do conteúdo: mensagem encaminhada de grupo de WhatsApp.\n\n"
        "Disciplinas do estudante (use a ref em course_ref):\n"
        '[{"ref": "c1", "nome": "Cálculo I", "codigo": "MAT101", "periodo": "2026.2"}]\n\n'
        "Conteúdo:\n<<<\nlista de calc pra sexta\n>>>"
    )


def test_prompt_com_disciplina_fixa():
    prompt = build_capture_prompt(
        content="aviso",
        courses=[CourseOption("c1", "Cálculo I"), CourseOption("c2", "Física I")],
        now=NOW,
        source_label="aviso",
        fixed_course=CourseOption("c2", "Física I"),
    )
    assert 'ref "c2" (Física I)' in prompt
    assert "Cálculo I" not in prompt


# ---- 3.5 Parser ---------------------------------------------------------------------------
GENERAL = uuid.uuid4()
COURSES = [EnrolledCourse(uuid.uuid4(), c["name"], c["code"], c["term"]) for c in load_courses()]
BY_NAME = {c.name: c for c in COURSES}
REF = {c.name: f"c{i}" for i, c in enumerate(COURSES, start=1)}


def _resp(*items, relevant=True, reason=None):
    return {"is_relevant": relevant, "ignore_reason": reason, "items": list(items)}


async def _parse(ai, text, **kw):
    return await parse_capture(
        ai,
        content=CaptureContent(text=text),
        courses=COURSES,
        now=NOW,
        source_type=kw.pop("source_type", "WHATSAPP"),
        general_course_id=GENERAL,
        **kw,
    )


@time_machine.travel(NOW, tick=False)
async def test_sexta_vira_23h59_de_manaus():
    ai = FakeGeminiGateway().queue(
        _resp(
            {
                "title": "Lista 3 de Cálculo",
                "summary": "",
                "category": "ASSIGNMENT",
                "course_ref": "c1",
                "due_local": "2026-12-11",
                "date_evidence": "pra sexta",
            }
        )
    )
    r = await _parse(ai, "galera, a lista 3 de calc é pra sexta!")
    [item] = r.items
    assert item.due_date == datetime(2026, 12, 12, 3, 59, tzinfo=UTC)  # 11/12 23:59 Manaus
    assert item.is_date_inferred and not item.is_verified
    assert item.course_id == BY_NAME["Cálculo Diferencial e Integral I"].course_id
    # O prompt informa "agora" em Manaus com dia da semana
    assert "segunda-feira, 07/12/2026 10:30" in ai.calls[0]["parts"][0]


async def test_prova_dia_12_resolvida_para_mes_seguinte():
    ai = FakeGeminiGateway().queue(
        _resp({"title": "Prova", "category": "EXAM", "course_ref": "c2", "due_local": "2027-04-12"})
    )
    r = await parse_capture(
        ai,
        content=CaptureContent(text="prova dia 12"),
        courses=COURSES,
        now=datetime(2027, 3, 20, 15, 0, tzinfo=UTC),
        source_type="WHATSAPP",
        general_course_id=GENERAL,
    )
    assert r.items[0].due_date == parse_local_iso("2027-04-12")


async def test_course_ref_fora_da_lista_vai_para_geral():
    ai = FakeGeminiGateway().queue(
        _resp({"title": "Aviso", "category": "ANNOUNCEMENT", "course_ref": "c99"})
    )
    r = await _parse(ai, "semana de provas começa segunda")
    assert r.items[0].course_id == GENERAL


async def test_sugestao_do_usuario_prevalece():
    fis = BY_NAME["Física I"].course_id
    ai = FakeGeminiGateway().queue(
        _resp({"title": "Lista", "category": "ASSIGNMENT", "course_ref": "c1"})
    )
    r = await _parse(ai, "lista de calc", course_hint_id=fis)
    assert r.items[0].course_id == fis


async def test_origem_classroom_fixa_a_disciplina():
    alg = BY_NAME["Algoritmos e Estruturas de Dados"].course_id
    ai = FakeGeminiGateway().queue(
        _resp({"title": "Aviso", "category": "ANNOUNCEMENT", "course_ref": "c1"})
    )
    r = await _parse(ai, "aviso", source_type="CLASSROOM_ANNOUNCEMENT", fixed_course_id=alg)
    assert r.items[0].course_id == alg
    assert "Algoritmos" in ai.calls[0]["parts"][0]


async def test_mensagem_social_irrelevante():
    ai = FakeGeminiGateway().queue(_resp(relevant=False, reason="Conversa social"))
    r = await _parse(ai, "bom dia pessoal kkk")
    assert not r.relevant and r.items == [] and r.ignore_reason == "Conversa social"


async def test_resposta_fora_do_schema_e_falha_transitoria():
    ai = FakeGeminiGateway().queue(_resp({"title": "X", "category": "HOMEWORK"}))
    with pytest.raises(AITransientError):
        await _parse(ai, "x")


async def test_links_inventados_descartados_e_links_do_texto_anexados():
    text = "slides: https://drive.google.com/file/d/abc/view e o pdf https://x.com/a.pdf"
    ai = FakeGeminiGateway().queue(
        _resp(
            {
                "title": "Slides",
                "category": "MATERIAL",
                "course_ref": "c1",
                "links": ["https://drive.google.com/file/d/abc/view", "https://inventado.com/z"],
            }
        )
    )
    r = await _parse(ai, text)
    urls = {link.url: link for link in r.items[0].links}
    assert set(urls) == {"https://drive.google.com/file/d/abc/view", "https://x.com/a.pdf"}
    assert urls["https://drive.google.com/file/d/abc/view"].storage_provider == (
        StorageProvider.GOOGLE_DRIVE
    )
    assert urls["https://x.com/a.pdf"].file_type == FileType.PDF


# ---- Corpus: o pós-processamento produz exatamente o resultado esperado ----------------------
CORPUS = load_corpus()


def _fake_from_expected(case):
    exp = case.expected
    if not exp["relevant"]:
        return _resp(relevant=False, reason="Sem conteúdo acionável")
    items = []
    for it in exp["items"]:
        due = it["due_local"]
        items.append(
            {
                "title": f"Item {it.get('title_contains', '')}".strip(),
                "summary": case.text[:100],
                "category": it["category"],
                "course_ref": REF.get(it["course"]) if it["course"] else None,
                "due_local": None if due in (None, "any") else due,
                "links": it.get("links", []),
            }
        )
    return _resp(*items)


@pytest.mark.parametrize("case", CORPUS, ids=[c.name for c in CORPUS])
async def test_corpus_pos_processamento(case):
    ai = FakeGeminiGateway().queue(_fake_from_expected(case))
    exp = case.expected
    fixed = None
    if exp["source"] == "CLASSROOM_ANNOUNCEMENT":
        fixed = BY_NAME[exp["items"][0]["course"]].course_id
    r = await _parse(ai, case.text, source_type=exp["source"], fixed_course_id=fixed)
    assert r.relevant == exp["relevant"]
    assert len(r.items) == len(exp["items"])
    for got, want in zip(r.items, exp["items"], strict=True):
        assert got.category == ItemCategory(want["category"])
        want_course = BY_NAME[want["course"]].course_id if want["course"] else GENERAL
        assert got.course_id == want_course
        if want["due_local"] not in (None, "any"):
            assert got.due_date == parse_local_iso(want["due_local"])
            assert got.is_date_inferred
        for url in want.get("links", []):
            assert url in [link.url for link in got.links]
