"""GET /api/health — estado das dependências e integrações (sem autenticação, sem segredos)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Response
from pydantic import BaseModel
from sqlalchemy import text

from app.api.deps import DbDep, RedisDep, SettingsDep
from app.core.queue import AI_ERROR_FLAG

router = APIRouter(tags=["saúde"])

State = Literal["ok", "missing_config", "error"]


class HealthOut(BaseModel):
    status: Literal["ok", "degraded", "error"]
    database: State
    redis: State
    ai: State
    oauth: State


@router.get("/api/health", response_model=HealthOut, summary="Estado da API e integrações")
async def health(
    response: Response, db: DbDep, redis: RedisDep, settings: SettingsDep
) -> HealthOut:
    try:
        await db.execute(text("select 1"))
        database: State = "ok"
    except Exception:
        database = "error"

    ai_error = False
    try:
        await redis.ping()
        redis_state: State = "ok"
        ai_error = bool(await redis.exists(AI_ERROR_FLAG))
    except Exception:
        redis_state = "error"

    if not settings.ai_configured:
        ai: State = "missing_config"
    elif ai_error:
        ai = "error"
    else:
        ai = "ok"
    oauth: State = "ok" if settings.oauth_configured else "missing_config"

    if "error" in (database, redis_state):
        overall = "error"
        response.status_code = 503
    elif ai != "ok" or oauth != "ok":
        overall = "degraded"
    else:
        overall = "ok"
    return HealthOut(status=overall, database=database, redis=redis_state, ai=ai, oauth=oauth)
