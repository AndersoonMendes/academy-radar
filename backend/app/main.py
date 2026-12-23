"""Aplicação FastAPI do Radar Acadêmico."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import Settings, get_settings, log_integration_warnings
from app.core.errors import install_error_handlers

logging.basicConfig(level=logging.INFO, format="%(levelname)s [%(name)s] %(message)s")


def create_app(settings: Settings | None = None) -> FastAPI:
    # Falha cedo (ConfigError em PT-BR) se faltar DATABASE_URL, REDIS_URL ou SESSION_SECRET.
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        log_integration_warnings(settings)
        settings.upload_path.mkdir(parents=True, exist_ok=True)
        yield

    app = FastAPI(
        title="Radar Acadêmico API",
        version="0.1.0",
        description="Centraliza prazos, provas, listas e materiais do Classroom, WhatsApp e PDFs.",
        lifespan=lifespan,
    )
    install_error_handlers(app)

    from app.api import (
        auth,
        courses,
        dashboard,
        files,
        health,
        ingest,
        items,
        materials,
        sync,
    )

    app.include_router(health.router)
    app.include_router(auth.router)
    if settings.auth_dev_mode:
        app.include_router(auth.dev_router)
    app.include_router(courses.router)
    app.include_router(sync.router)
    app.include_router(ingest.router)
    app.include_router(items.router)
    app.include_router(dashboard.router)
    app.include_router(materials.router)
    app.include_router(files.router)
    return app


# Execução: `uv run uvicorn app.main:create_app --factory --reload`
