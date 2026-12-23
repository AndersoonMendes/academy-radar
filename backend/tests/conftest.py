"""Infraestrutura de testes: banco `radar_test` migrado por sessão, rollback por teste,
Redis no db 15, fila falsa e cliente ASGI (autenticado ou não)."""

from __future__ import annotations

import asyncio
import os
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from cryptography.fernet import Fernet

# --- Ambiente de teste (antes de importar a aplicação) -------------------------------------
from app.core.config import Settings  # noqa: E402

_base = Settings()  # lê o .env do desenvolvedor
# Guarda a chave real (se houver) só para os testes `-m live`.
if _base.gemini_api_key:
    os.environ.setdefault("LIVE_GEMINI_API_KEY", _base.gemini_api_key)

TEST_DB_URL = _base.test_database_url or _base.database_url.rsplit("/", 1)[0] + "/radar_test"
TEST_REDIS_URL = _base.redis_url.rsplit("/", 1)[0] + "/15"
TEST_UPLOAD_DIR = Path(__file__).parent / ".uploads"

os.environ.update(
    {
        "DATABASE_URL": TEST_DB_URL,
        "REDIS_URL": TEST_REDIS_URL,
        "SESSION_SECRET": "segredo-de-teste-com-tamanho-suficiente-1234567890",
        "AUTH_DEV_MODE": "true",
        "GEMINI_API_KEY": "chave-de-teste",
        "GOOGLE_CLIENT_ID": "client-id-teste",
        "GOOGLE_CLIENT_SECRET": "client-secret-teste",
        "GOOGLE_REDIRECT_URI": "http://localhost:3000/api/auth/google/callback",
        "TOKEN_ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "UPLOAD_DIR": str(TEST_UPLOAD_DIR),
        "FRONTEND_URL": "http://localhost:3000",
    }
)

import httpx  # noqa: E402
from alembic.config import Config  # noqa: E402
from redis.asyncio import Redis  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402
from sqlalchemy.pool import NullPool  # noqa: E402

from alembic import command  # noqa: E402
from app.ai.gateway import FakeGeminiGateway, get_ai_gateway  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.queue import get_queue, get_redis  # noqa: E402
from app.core.security import SESSION_COOKIE, create_session_token  # noqa: E402
from app.db.session import get_db  # noqa: E402
from app.main import create_app  # noqa: E402
from app.models import User  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]


class FakeQueue:
    """Registra os jobs enfileirados em vez de enviá-los ao Redis."""

    def __init__(self) -> None:
        self.jobs: list[tuple[str, tuple[Any, ...]]] = []

    async def enqueue(self, function: str, *args: Any) -> None:
        self.jobs.append((function, args))


# --- Banco ----------------------------------------------------------------------------------
def _alembic_cfg() -> Config:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", TEST_DB_URL)
    return cfg


@pytest.fixture(scope="session")
async def engine():
    cfg = _alembic_cfg()
    await asyncio.to_thread(command.downgrade, cfg, "base")
    await asyncio.to_thread(command.upgrade, cfg, "head")
    eng = create_async_engine(TEST_DB_URL, poolclass=NullPool)
    yield eng
    await eng.dispose()


@pytest.fixture
async def db(engine) -> AsyncIterator[AsyncSession]:
    """Sessão dentro de uma transação externa revertida no fim do teste.
    `commit()` nos serviços vira commit de savepoint."""
    async with engine.connect() as conn:
        trans = await conn.begin()
        session = AsyncSession(
            bind=conn, join_transaction_mode="create_savepoint", expire_on_commit=False
        )
        try:
            yield session
        finally:
            await session.close()
            await trans.rollback()


@pytest.fixture
async def redis() -> AsyncIterator[Redis]:
    client = Redis.from_url(TEST_REDIS_URL, decode_responses=True)
    await client.flushdb()
    yield client
    await client.flushdb()
    await client.aclose()


# --- Aplicação ------------------------------------------------------------------------------
@pytest.fixture
def settings() -> Settings:
    get_settings.cache_clear()
    return get_settings()


@pytest.fixture
def queue() -> FakeQueue:
    return FakeQueue()


@pytest.fixture
def ai() -> FakeGeminiGateway:
    return FakeGeminiGateway()


@pytest.fixture
def make_app(db, redis, queue, ai, settings):
    def _make(**overrides: Any):
        s = settings.model_copy(update=overrides) if overrides else settings
        app = create_app(s)

        async def _db():
            yield db

        app.dependency_overrides[get_db] = _db
        app.dependency_overrides[get_settings] = lambda: s
        app.dependency_overrides[get_queue] = lambda: queue
        app.dependency_overrides[get_redis] = lambda: redis
        app.dependency_overrides[get_ai_gateway] = lambda: ai
        return app

    return _make


@pytest.fixture
async def client(make_app) -> AsyncIterator[httpx.AsyncClient]:
    app = make_app()
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as c:
        yield c


@pytest.fixture
async def user(db) -> User:
    from tests.factories import make_user

    return await make_user(db, email="aluna@example.com", full_name="Aluna Teste")


def login(client: httpx.AsyncClient, user: User, settings: Settings) -> httpx.AsyncClient:
    client.cookies.set(SESSION_COOKIE, create_session_token(user.id, settings))
    return client


@pytest.fixture
async def auth_client(client, user, settings) -> httpx.AsyncClient:
    return login(client, user, settings)
