"""Testes de configuração (2.1), erros (2.2) e fuso horário (2.3)."""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, time

import httpx
import pytest
from fastapi import FastAPI
from pydantic import BaseModel, Field

from app.core import errors
from app.core.config import ConfigError, Settings, integration_warnings, load_settings
from app.core.timezone import (
    describe_now,
    local_to_utc,
    parse_local_iso,
    to_api_iso,
    today_bounds_utc,
)


# ---- 2.1 Configuração ---------------------------------------------------------------------
def test_sem_session_secret_falha_nomeando_variavel(monkeypatch):
    monkeypatch.delenv("SESSION_SECRET", raising=False)
    with pytest.raises(ConfigError) as exc:
        load_settings(_env_file=None)
    assert "SESSION_SECRET" in str(exc.value)
    assert ".env" in str(exc.value)


def test_sem_gemini_api_key_sobe_e_avisa():
    from app.main import create_app

    s = load_settings(_env_file=None, gemini_api_key="")
    assert not s.ai_configured
    assert any("GEMINI_API_KEY" in w for w in integration_warnings(s))
    assert create_app(s) is not None  # a API é criada normalmente


async def test_lifespan_registra_aviso_de_ia_ausente(caplog):
    from app.main import create_app

    s = load_settings(_env_file=None, gemini_api_key="")
    app = create_app(s)
    with caplog.at_level(logging.WARNING, logger="radar.config"):
        async with app.router.lifespan_context(app):
            pass
    assert any("GEMINI_API_KEY" in r.getMessage() for r in caplog.records)


def test_oauth_configurado_exige_as_quatro_variaveis():
    s = load_settings(_env_file=None, token_encryption_key="")
    assert not s.oauth_configured
    assert s.missing_oauth_vars == ["TOKEN_ENCRYPTION_KEY"]
    msgs = integration_warnings(s)
    assert any("TOKEN_ENCRYPTION_KEY" in m for m in msgs)


def test_valores_em_branco_viram_none():
    s = Settings(_env_file=None, gemini_api_key="   ")
    assert s.gemini_api_key is None


# ---- 2.2 Erros ----------------------------------------------------------------------------
class _Body(BaseModel):
    name: str = Field(min_length=1)
    status: str = Field(pattern="^(A|B)$")


def _app_with(exc: Exception) -> FastAPI:
    app = FastAPI()
    errors.install_error_handlers(app)

    @app.get("/boom")
    async def boom() -> None:
        raise exc

    @app.post("/body")
    async def body(b: _Body) -> dict:
        return {}

    return app


@pytest.mark.parametrize(
    ("exc", "status", "code"),
    [
        (errors.Unauthenticated(), 401, "UNAUTHENTICATED"),
        (errors.NotFound(), 404, "NOT_FOUND"),
        (errors.InviteNotFound(), 404, "INVITE_NOT_FOUND"),
        (errors.AINotConfigured(), 503, "AI_NOT_CONFIGURED"),
        (errors.OAuthNotConfigured(), 503, "OAUTH_NOT_CONFIGURED"),
        (errors.ClassroomNotConnected(), 409, "CLASSROOM_NOT_CONNECTED"),
        (errors.ClassroomReconnectRequired(), 409, "CLASSROOM_RECONNECT_REQUIRED"),
        (errors.FileTooLarge(), 413, "FILE_TOO_LARGE"),
        (errors.UnsupportedMedia(), 415, "UNSUPPORTED_MEDIA"),
        (errors.InvalidState(), 409, "INVALID_STATE"),
    ],
)
async def test_envelope_de_erro(exc, status, code):
    app = _app_with(exc)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/boom")
    assert r.status_code == status
    body = r.json()
    assert body["error"]["code"] == code
    assert body["error"]["message"]


async def test_mensagem_ai_not_configured_nomeia_variavel():
    assert "GEMINI_API_KEY" in errors.AINotConfigured().message
    assert "GOOGLE_CLIENT_ID" in errors.OAuthNotConfigured(["GOOGLE_CLIENT_ID"]).message


async def test_422_em_portugues():
    app = _app_with(errors.NotFound())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.post("/body", json={"status": "C"})
        r404 = await c.get("/nao-existe")
    assert r.status_code == 422
    err = r.json()["error"]
    assert err["code"] == "VALIDATION_ERROR"
    assert "campo obrigatório" in err["message"]
    assert "formato inválido" in err["message"]
    assert r404.json()["error"]["code"] == "NOT_FOUND"


# ---- 2.3 Fuso horário ---------------------------------------------------------------------
def test_local_to_utc_vira_o_dia():
    # 23:59 em Manaus (UTC-4) = 03:59 UTC do dia seguinte
    assert local_to_utc(date(2026, 12, 11)) == datetime(2026, 12, 12, 3, 59, tzinfo=UTC)
    assert local_to_utc(date(2026, 12, 8), time(14, 0)) == datetime(2026, 12, 8, 18, 0, tzinfo=UTC)


def test_parse_local_iso():
    assert parse_local_iso("2026-12-11") == datetime(2026, 12, 12, 3, 59, tzinfo=UTC)
    assert parse_local_iso("2026-12-08T14:00") == datetime(2026, 12, 8, 18, 0, tzinfo=UTC)


def test_to_api_iso_tem_offset_de_manaus():
    assert to_api_iso(datetime(2026, 12, 12, 3, 59, tzinfo=UTC)) == "2026-12-11T23:59:00-04:00"
    assert to_api_iso(None) is None


def test_today_bounds_em_manaus():
    # 02:00 UTC de 08/12 ainda é 07/12 em Manaus (22:00)
    start, end = today_bounds_utc(datetime(2026, 12, 8, 2, 0, tzinfo=UTC))
    assert start == datetime(2026, 12, 7, 4, 0, tzinfo=UTC)
    assert end == datetime(2026, 12, 8, 4, 0, tzinfo=UTC)


def test_describe_now():
    text = describe_now(datetime(2026, 12, 7, 14, 30, tzinfo=UTC))
    assert text == "segunda-feira, 07/12/2026 10:30 (America/Manaus)"
