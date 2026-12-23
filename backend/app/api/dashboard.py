"""Painel de urgência (spec academic-board)."""

from __future__ import annotations

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbDep
from app.schemas import DashboardOut
from app.services import board

router = APIRouter(prefix="/api/dashboard", tags=["painel"])


@router.get("", response_model=DashboardOut, summary="Métricas, itens urgentes e datas a confirmar")
async def get_dashboard(user: CurrentUser, db: DbDep) -> DashboardOut:
    return await board.dashboard(db, user.id)
