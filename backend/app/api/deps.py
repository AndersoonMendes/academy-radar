"""Dependências FastAPI comuns."""

from __future__ import annotations

import uuid
from typing import Annotated

import httpx
from fastapi import Depends, Request
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.core.errors import Unauthenticated
from app.core.queue import JobQueue, get_queue, get_redis
from app.core.security import SESSION_COOKIE, decode_session_token
from app.db.session import get_db
from app.models import User

SettingsDep = Annotated[Settings, Depends(get_settings)]
DbDep = Annotated[AsyncSession, Depends(get_db)]
QueueDep = Annotated[JobQueue, Depends(get_queue)]
RedisDep = Annotated[Redis, Depends(get_redis)]


async def current_user(request: Request, db: DbDep, settings: SettingsDep) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    user_id: uuid.UUID | None = decode_session_token(token, settings) if token else None
    if user_id is None:
        raise Unauthenticated()
    user = await db.get(User, user_id)
    if user is None:
        raise Unauthenticated()
    return user


CurrentUser = Annotated[User, Depends(current_user)]


_http_client: httpx.AsyncClient | None = None


def get_http() -> httpx.AsyncClient:
    """Cliente HTTP compartilhado (Google OAuth e Classroom)."""
    global _http_client
    if _http_client is None:
        _http_client = httpx.AsyncClient(timeout=httpx.Timeout(20.0))
    return _http_client


HttpDep = Annotated[httpx.AsyncClient, Depends(get_http)]
