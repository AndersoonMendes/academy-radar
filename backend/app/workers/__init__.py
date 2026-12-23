"""Worker ARQ: `uv run arq app.workers.WorkerSettings` (design D2)."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from arq import Retry

from app.ai.gateway import AIError, build_gateway
from app.core.config import get_settings, log_integration_warnings
from app.core.errors import AINotConfigured
from app.core.queue import get_redis, redis_settings
from app.db.session import get_sessionmaker
from app.models import RawIngest
from app.models.enums import ProcessingStatus
from app.services.ingest_pipeline import process_ingest

logger = logging.getLogger("radar.worker")

MAX_TRIES = 3


async def startup(ctx: dict[str, Any]) -> None:
    settings = get_settings()
    log_integration_warnings(settings)
    ctx["settings"] = settings
    ctx["sessionmaker"] = get_sessionmaker()
    ctx["app_redis"] = get_redis()


async def process_ingest_job(ctx: dict[str, Any], ingest_id: str) -> str:
    settings = ctx["settings"]
    async with ctx["sessionmaker"]() as db:
        try:
            gateway = build_gateway(settings)
        except AINotConfigured as exc:
            ingest = await db.get(RawIngest, uuid.UUID(ingest_id))
            if ingest is not None and ingest.processing_status == ProcessingStatus.PENDING:
                ingest.processing_status = ProcessingStatus.FAILED
                ingest.error_message = exc.message
                await db.commit()
            return "FAILED"
        try:
            ingest = await process_ingest(
                db,
                uuid.UUID(ingest_id),
                gateway=gateway,
                settings=settings,
                redis=ctx["app_redis"],
                final_attempt=ctx.get("job_try", 1) >= MAX_TRIES,
            )
        except AIError as exc:
            logger.warning("Falha transitória da IA (tentativa %s): %s", ctx.get("job_try"), exc)
            raise Retry(defer=5 * ctx.get("job_try", 1)) from exc
        return str(ingest.processing_status) if ingest else "MISSING"


async def sync_classroom_job(ctx: dict[str, Any], user_id: str, sync_id: str) -> str:
    from app.services.classroom_sync import run_sync

    async with ctx["sessionmaker"]() as db:
        return await run_sync(
            db,
            user_id=uuid.UUID(user_id),
            sync_id=sync_id,
            settings=ctx["settings"],
            redis=ctx["app_redis"],
        )


class WorkerSettings:
    functions = [process_ingest_job, sync_classroom_job]
    on_startup = startup
    redis_settings = redis_settings()
    max_jobs = 4
    max_tries = MAX_TRIES
    job_timeout = 600
