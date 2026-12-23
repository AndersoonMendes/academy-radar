"""OAuth2 do Google com httpx: URL de autorização, troca de código, userinfo e renovação
do access token guardado cifrado (design D3)."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from urllib.parse import urlencode

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings
from app.core.errors import ClassroomNotConnected, ClassroomReconnectRequired, OAuthNotConfigured
from app.core.security import decrypt_token, encrypt_token
from app.core.timezone import now_utc
from app.models import User

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"

CLASSROOM_SCOPES = (
    "https://www.googleapis.com/auth/classroom.courses.readonly",
    "https://www.googleapis.com/auth/classroom.coursework.me.readonly",
    "https://www.googleapis.com/auth/classroom.announcements.readonly",
    "https://www.googleapis.com/auth/classroom.courseworkmaterials.readonly",
)
SCOPES = ("openid", "email", "profile", *CLASSROOM_SCOPES)


class OAuthExchangeError(Exception):
    pass


def require_oauth(settings: Settings) -> None:
    if not settings.oauth_configured:
        raise OAuthNotConfigured(settings.missing_oauth_vars)


def authorization_url(settings: Settings, state: str) -> str:
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": settings.google_redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def _token_record(
    payload: dict[str, Any], previous: dict[str, Any] | None = None
) -> dict[str, Any]:
    expires_in = int(payload.get("expires_in", 3600))
    return {
        "access_token": payload["access_token"],
        # O Google só devolve refresh_token no consentimento; preserve o anterior.
        "refresh_token": payload.get("refresh_token") or (previous or {}).get("refresh_token"),
        "expiry": (now_utc() + timedelta(seconds=expires_in)).isoformat(),
        "scopes": payload.get("scope", "").split() or (previous or {}).get("scopes", []),
    }


async def exchange_code(http: httpx.AsyncClient, settings: Settings, code: str) -> dict[str, Any]:
    resp = await http.post(
        TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": settings.google_redirect_uri,
            "grant_type": "authorization_code",
        },
    )
    if resp.status_code != 200:
        raise OAuthExchangeError(f"Falha ao trocar o código OAuth ({resp.status_code}).")
    return resp.json()


async def fetch_userinfo(http: httpx.AsyncClient, access_token: str) -> dict[str, Any]:
    resp = await http.get(USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"})
    if resp.status_code != 200:
        raise OAuthExchangeError("Falha ao obter o perfil do Google.")
    data = resp.json()
    if not data.get("email"):
        raise OAuthExchangeError("O Google não informou o e-mail da conta.")
    return data


def store_token(user: User, payload: dict[str, Any], settings: Settings) -> None:
    previous = decrypt_token(user.google_oauth_token, settings) if user.google_oauth_token else None
    user.google_oauth_token = encrypt_token(_token_record(payload, previous), settings)


def is_classroom_connected(user: User, settings: Settings) -> bool:
    if not user.google_oauth_token or not settings.token_encryption_key:
        return False
    data = decrypt_token(user.google_oauth_token, settings)
    return bool(data and data.get("refresh_token"))


async def get_access_token(
    db: AsyncSession,
    user: User,
    settings: Settings,
    http: httpx.AsyncClient,
    *,
    force_refresh: bool = False,
) -> str:
    """Access token válido; renova com o refresh token quando expirado (ou forçado)."""
    require_oauth(settings)
    data = decrypt_token(user.google_oauth_token, settings) if user.google_oauth_token else None
    if not data or not data.get("refresh_token"):
        raise ClassroomNotConnected()

    from datetime import datetime

    expiry = datetime.fromisoformat(data["expiry"]) if data.get("expiry") else now_utc()
    if not force_refresh and expiry - now_utc() > timedelta(seconds=60):
        return data["access_token"]

    resp = await http.post(
        TOKEN_URL,
        data={
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "refresh_token": data["refresh_token"],
            "grant_type": "refresh_token",
        },
    )
    if resp.status_code in (400, 401):
        # invalid_grant: refresh token revogado/expirado → desconecta o Classroom.
        user.google_oauth_token = None
        await db.commit()
        raise ClassroomReconnectRequired()
    if resp.status_code != 200:
        raise ClassroomReconnectRequired(
            "Não foi possível renovar o acesso ao Google agora. Tente novamente em instantes."
        )
    record = _token_record(resp.json(), data)
    user.google_oauth_token = encrypt_token(record, settings)
    await db.commit()
    return record["access_token"]
