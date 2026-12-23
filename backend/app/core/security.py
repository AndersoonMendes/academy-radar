"""Sessão (JWT em cookie HttpOnly) e cifragem do token Google (Fernet). Ver design D3."""

from __future__ import annotations

import json
import secrets
import uuid
from datetime import timedelta
from typing import Any

import jwt
from cryptography.fernet import Fernet, InvalidToken

from app.core.config import Settings
from app.core.errors import OAuthNotConfigured
from app.core.timezone import now_utc

SESSION_COOKIE = "ra_session"
OAUTH_STATE_COOKIE = "ra_oauth_state"
JWT_ALG = "HS256"


def create_session_token(user_id: uuid.UUID, settings: Settings) -> str:
    now = now_utc()
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(days=settings.session_max_age_days)).timestamp()),
        "typ": "session",
    }
    return jwt.encode(payload, settings.session_secret, algorithm=JWT_ALG)


def decode_session_token(token: str, settings: Settings) -> uuid.UUID | None:
    try:
        payload = jwt.decode(token, settings.session_secret, algorithms=[JWT_ALG])
        if payload.get("typ") != "session":
            return None
        return uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def new_oauth_state(settings: Settings, next_path: str = "/") -> tuple[str, str]:
    """Retorna (state, cookie assinado com o state e o destino pós-login)."""
    state = secrets.token_urlsafe(24)
    payload = {
        "state": state,
        "next": next_path,
        "typ": "oauth_state",
        "exp": int((now_utc() + timedelta(minutes=10)).timestamp()),
    }
    return state, jwt.encode(payload, settings.session_secret, algorithm=JWT_ALG)


def read_oauth_state(cookie: str | None, settings: Settings) -> dict[str, Any] | None:
    if not cookie:
        return None
    try:
        payload = jwt.decode(cookie, settings.session_secret, algorithms=[JWT_ALG])
    except jwt.PyJWTError:
        return None
    return payload if payload.get("typ") == "oauth_state" else None


def _fernet(settings: Settings) -> Fernet:
    if not settings.token_encryption_key:
        raise OAuthNotConfigured(["TOKEN_ENCRYPTION_KEY"])
    return Fernet(settings.token_encryption_key.encode())


def encrypt_token(data: dict[str, Any], settings: Settings) -> str:
    return _fernet(settings).encrypt(json.dumps(data).encode()).decode()


def decrypt_token(blob: str, settings: Settings) -> dict[str, Any] | None:
    try:
        return json.loads(_fernet(settings).decrypt(blob.encode()))
    except (InvalidToken, ValueError):
        return None
