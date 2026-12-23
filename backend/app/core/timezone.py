"""Fuso único da aplicação (America/Manaus) e conversões de data.

Regra: o banco guarda instantes em UTC (timestamptz); toda interpretação de "hoje", "sexta",
"próximos 7 dias" e toda exibição usa APP_TZ. A API devolve ISO 8601 com o offset de Manaus.
"""

from __future__ import annotations

import os
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated
from zoneinfo import ZoneInfo

from pydantic import PlainSerializer

APP_TZ = ZoneInfo(os.getenv("APP_TIMEZONE", "America/Manaus"))
DEFAULT_DUE_TIME = time(23, 59)

WEEKDAYS_PT = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)


def now_utc() -> datetime:
    return datetime.now(UTC)


def now_local() -> datetime:
    return now_utc().astimezone(APP_TZ)


def local_to_utc(d: date, t: time | None = None) -> datetime:
    """Combina data/hora locais de Manaus (23:59 quando sem hora) e converte para UTC."""
    local = datetime.combine(d, t or DEFAULT_DUE_TIME, tzinfo=APP_TZ)
    return local.astimezone(UTC)


def parse_local_iso(value: str) -> datetime:
    """Converte 'YYYY-MM-DD' ou 'YYYY-MM-DDTHH:MM' (horário local, sem fuso) em instante UTC."""
    value = value.strip()
    if "T" in value or " " in value:
        naive = datetime.fromisoformat(value.replace(" ", "T"))
        if naive.tzinfo is not None:
            return naive.astimezone(UTC)
        return local_to_utc(naive.date(), naive.time().replace(second=0, microsecond=0))
    return local_to_utc(date.fromisoformat(value))


def to_local(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(APP_TZ)


def to_api_iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return to_local(dt).isoformat(timespec="seconds")


def describe_now(now: datetime | None = None) -> str:
    """Ex.: 'segunda-feira, 07/12/2026 10:30 (America/Manaus)' — usado no prompt da IA."""
    local = to_local(now or now_utc())
    return f"{WEEKDAYS_PT[local.weekday()]}, {local:%d/%m/%Y %H:%M} ({APP_TZ.key})"


def today_bounds_utc(now: datetime | None = None) -> tuple[datetime, datetime]:
    """Início e fim (exclusivo) do dia corrente em Manaus, como instantes UTC."""
    local = to_local(now or now_utc())
    start = datetime.combine(local.date(), time(0, 0), tzinfo=APP_TZ)
    return start.astimezone(UTC), (start + timedelta(days=1)).astimezone(UTC)


def window_utc(days: int, now: datetime | None = None) -> tuple[datetime, datetime]:
    """[agora, agora + N dias] em UTC."""
    current = (now or now_utc()).astimezone(UTC)
    return current, current + timedelta(days=days)


# Tipo para respostas da API: serializa datetime no fuso de Manaus.
LocalDatetime = Annotated[datetime, PlainSerializer(to_api_iso, return_type=str | None)]
