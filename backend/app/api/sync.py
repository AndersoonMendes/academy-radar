"""Sincronização do Classroom (spec classroom-sync)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter

from app.api.deps import CurrentUser, DbDep, HttpDep, QueueDep, RedisDep, SettingsDep
from app.core.errors import ClassroomNotConnected, NotFound
from app.schemas import SyncAcceptedOut, SyncStatusOut
from app.services.classroom_sync import import_courses, make_client, start_sync_state, sync_key
from app.services.google_auth import is_classroom_connected, require_oauth

router = APIRouter(prefix="/api/sync", tags=["sincronização"])


@router.post(
    "/classroom",
    response_model=SyncAcceptedOut,
    status_code=202,
    summary="Sincronizar disciplinas e conteúdo do Classroom",
)
async def sync_classroom(
    user: CurrentUser,
    db: DbDep,
    http: HttpDep,
    redis: RedisDep,
    queue: QueueDep,
    settings: SettingsDep,
) -> SyncAcceptedOut:
    require_oauth(settings)
    if not is_classroom_connected(user, settings):
        raise ClassroomNotConnected()
    courses = await import_courses(db, user, make_client(db, user, settings, http))
    sync_id = uuid.uuid4().hex
    await start_sync_state(redis, sync_id, user.id, len(courses))
    await queue.enqueue("sync_classroom_job", str(user.id), sync_id)
    return SyncAcceptedOut(sync_id=sync_id, courses_found=len(courses))


@router.get(
    "/classroom/{sync_id}", response_model=SyncStatusOut, summary="Andamento da sincronização"
)
async def sync_status(sync_id: str, user: CurrentUser, redis: RedisDep) -> SyncStatusOut:
    data = await redis.hgetall(sync_key(sync_id))
    if not data or data.get("user_id") != str(user.id):
        raise NotFound("Sincronização não encontrada.")
    return SyncStatusOut(
        sync_id=sync_id,
        state=data.get("state", "RUNNING"),
        courses=int(data.get("courses", 0)),
        new=int(data.get("new", 0)),
        existing=int(data.get("existing", 0)),
        failed=int(data.get("failed", 0)),
        error=data.get("error") or None,
    )
