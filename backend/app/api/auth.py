"""Autenticação: sessão em cookie, login Google OAuth2 e login dev (spec user-auth)."""

from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy import select

from app.api.deps import CurrentUser, DbDep, HttpDep, SettingsDep
from app.core.config import Settings
from app.core.security import (
    OAUTH_STATE_COOKIE,
    SESSION_COOKIE,
    create_session_token,
    new_oauth_state,
    read_oauth_state,
)
from app.models import User
from app.schemas import AuthConfigOut, DevLoginIn, UserOut
from app.services.google_auth import (
    OAuthExchangeError,
    authorization_url,
    exchange_code,
    fetch_userinfo,
    is_classroom_connected,
    require_oauth,
    store_token,
)

logger = logging.getLogger("radar.auth")

router = APIRouter(prefix="/api/auth", tags=["autenticação"])
dev_router = APIRouter(prefix="/api/auth", tags=["autenticação"])


def user_out(user: User, settings: Settings) -> UserOut:
    return UserOut(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        plan_tier=user.plan_tier,
        classroom_connected=is_classroom_connected(user, settings),
    )


def set_session_cookie(response: Response, user: User, settings: Settings) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        create_session_token(user.id, settings),
        max_age=settings.session_max_age_days * 86400,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )


def _safe_next(path: str | None) -> str:
    # Só caminhos relativos do próprio app (evita open redirect).
    if not path or not path.startswith("/") or path.startswith("//"):
        return "/"
    return path


@router.get("/config", response_model=AuthConfigOut, summary="Métodos de login disponíveis")
async def auth_config(settings: SettingsDep) -> AuthConfigOut:
    return AuthConfigOut(
        google_enabled=settings.oauth_configured, dev_login_enabled=settings.auth_dev_mode
    )


@router.get("/me", response_model=UserOut, summary="Usuário autenticado")
async def me(user: CurrentUser, settings: SettingsDep) -> UserOut:
    return user_out(user, settings)


@router.post("/logout", status_code=204, summary="Encerrar sessão")
async def logout(response: Response) -> Response:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.status_code = 204
    return response


@router.get("/google/login", summary="Iniciar login com Google (redireciona)")
async def google_login(settings: SettingsDep, next: str | None = None) -> RedirectResponse:
    require_oauth(settings)
    state, cookie = new_oauth_state(settings, _safe_next(next))
    resp = RedirectResponse(authorization_url(settings, state), status_code=302)
    resp.set_cookie(
        OAUTH_STATE_COOKIE,
        cookie,
        max_age=600,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    return resp


@router.get("/google/callback", summary="Retorno do consentimento do Google")
async def google_callback(
    request: Request,
    db: DbDep,
    http: HttpDep,
    settings: SettingsDep,
    code: str | None = None,
    state: str | None = None,
    error: str | None = None,
) -> RedirectResponse:
    def fail(reason: str) -> RedirectResponse:
        resp = RedirectResponse(f"/login?error={quote(reason)}", status_code=302)
        resp.delete_cookie(OAUTH_STATE_COOKIE, path="/")
        return resp

    require_oauth(settings)
    saved = read_oauth_state(request.cookies.get(OAUTH_STATE_COOKIE), settings)
    if error:
        return fail("consent_denied")
    if not code or not state or saved is None or saved.get("state") != state:
        return fail("invalid_state")

    try:
        tokens = await exchange_code(http, settings, code)
        info = await fetch_userinfo(http, tokens["access_token"])
    except (OAuthExchangeError, KeyError) as exc:
        logger.warning("Falha no callback OAuth: %s", exc)
        return fail("oauth_failed")

    email = info["email"].lower()
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, full_name=info.get("name") or email.split("@")[0])
        db.add(user)
    elif info.get("name") and not user.full_name:
        user.full_name = info["name"]
    store_token(user, tokens, settings)
    await db.commit()

    resp = RedirectResponse(_safe_next(saved.get("next")), status_code=302)
    resp.delete_cookie(OAUTH_STATE_COOKIE, path="/")
    set_session_cookie(resp, user, settings)
    return resp


@dev_router.post("/dev-login", response_model=UserOut, summary="Login de desenvolvimento")
async def dev_login(
    body: DevLoginIn, response: Response, db: DbDep, settings: SettingsDep
) -> UserOut:
    email = body.email.lower()
    user = await db.scalar(select(User).where(User.email == email))
    if user is None:
        user = User(email=email, full_name=body.full_name or email.split("@")[0])
        db.add(user)
        await db.commit()
    set_session_cookie(response, user, settings)
    return user_out(user, settings)
