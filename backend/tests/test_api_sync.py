"""Sincronização do Classroom (4.5, 4.6) com respostas HTTP simuladas (respx)."""

from __future__ import annotations

from datetime import UTC, datetime

import httpx
import pytest
import respx
from sqlalchemy import func, select

from app.ai.gateway import AITransientError, FakeGeminiGateway
from app.ai.schemas import ClassifiedWorkLLM
from app.models import AcademicItem, Course, RawIngest
from app.models.enums import FileType, ItemCategory, ProcessingStatus, StorageProvider
from app.services import board
from app.services.classroom_client import BASE_URL, due_datetime
from app.services.classroom_sync import (
    import_courses,
    make_client,
    run_sync,
    start_sync_state,
    sync_key,
)
from app.services.google_auth import store_token
from tests.conftest import login
from tests.factories import make_user

COURSES = {"courses": [{"id": "c1", "name": "Cálculo I", "section": "2026.2"}]}
WORK = {
    "courseWork": [
        {
            "id": "w1",
            "title": "Lista 3",
            "description": "Exercícios do capítulo 3",
            "dueDate": {"year": 2026, "month": 12, "day": 16},
            "dueTime": {"hours": 3, "minutes": 59},
            "materials": [
                {
                    "driveFile": {
                        "driveFile": {
                            "id": "d1",
                            "title": "Lista3.pdf",
                            "alternateLink": "https://drive.google.com/file/d/d1/view",
                        }
                    }
                }
            ],
        },
        {"id": "w2", "title": "Trabalho sem prazo"},
    ]
}
ANNOUNCEMENTS = {"announcements": [{"id": "a1", "text": "A P1 será dia 18/12 às 8h."}]}
MATERIALS = {
    "courseWorkMaterial": [
        {
            "id": "m1",
            "title": "Slides aula 1",
            "materials": [
                {
                    "driveFile": {
                        "driveFile": {
                            "id": "s1",
                            "title": "Aula1.pptx",
                            "alternateLink": "https://drive.google.com/file/d/s1/view",
                        }
                    }
                },
                {
                    "youtubeVideo": {
                        "id": "y1",
                        "title": "Vídeo",
                        "alternateLink": "https://www.youtube.com/watch?v=y1",
                    }
                },
            ],
        }
    ]
}


def mock_classroom(router: respx.MockRouter, announcements=ANNOUNCEMENTS) -> None:
    router.get(f"{BASE_URL}/courses").mock(return_value=httpx.Response(200, json=COURSES))
    router.get(f"{BASE_URL}/courses/c1/courseWork").mock(
        return_value=httpx.Response(200, json=WORK)
    )
    router.get(f"{BASE_URL}/courses/c1/announcements").mock(
        return_value=httpx.Response(200, json=announcements)
    )
    router.get(f"{BASE_URL}/courses/c1/courseWorkMaterials").mock(
        return_value=httpx.Response(200, json=MATERIALS)
    )


def responder(fail_capture: bool = False):
    def _r(system, parts, schema):
        if schema is ClassifiedWorkLLM:
            return {"category": "ASSIGNMENT", "summary": "Resumo da atividade"}
        if fail_capture:
            raise AITransientError("Erro temporário no Gemini (503).")
        return {
            "is_relevant": True,
            "items": [
                {
                    "title": "P1 de Cálculo",
                    "category": "EXAM",
                    "course_ref": "c1",
                    "due_local": "2026-12-18T08:00",
                }
            ],
        }

    return _r


@pytest.fixture
async def connected_user(db, settings):
    user = await make_user(db, email="sync@example.com")
    store_token(user, {"access_token": "AT", "refresh_token": "RT", "expires_in": 3600}, settings)
    await db.commit()
    return user


async def _sync(db, user, settings, redis, ai, sync_id="s1"):
    async with httpx.AsyncClient() as http:
        await import_courses(db, user, make_client(db, user, settings, http))
        await start_sync_state(redis, sync_id, user.id, 1)
        state = await run_sync(
            db,
            user_id=user.id,
            sync_id=sync_id,
            settings=settings,
            redis=redis,
            http=http,
            gateway=ai,
        )
    return state, await redis.hgetall(sync_key(sync_id))


def test_due_datetime_utc_e_sem_hora():
    assert due_datetime(WORK["courseWork"][0]) == datetime(2026, 12, 16, 3, 59, tzinfo=UTC)
    assert due_datetime({"dueDate": {"year": 2026, "month": 12, "day": 16}}) == datetime(
        2026,
        12,
        17,
        3,
        59,
        tzinfo=UTC,  # 23:59 em Manaus
    )
    assert due_datetime({}) is None


async def test_sync_le_as_tres_fontes(db, connected_user, settings, redis):
    ai = FakeGeminiGateway()
    ai.responder = responder()
    with respx.mock() as router:
        mock_classroom(router)
        state, status = await _sync(db, connected_user, settings, redis, ai)
    assert state == "DONE"
    assert (status["new"], status["existing"], status["failed"]) == ("4", "0", "0")

    items = {i.title: i for i in (await db.scalars(select(AcademicItem))).all()}
    lista = items["Lista 3"]
    assert lista.due_date == datetime(2026, 12, 16, 3, 59, tzinfo=UTC)
    assert (lista.is_date_inferred, lista.is_verified) == (False, True)
    assert lista.summary == "Resumo da atividade"
    [pdf] = lista.attachments
    assert (pdf.file_type, pdf.storage_provider) == (FileType.PDF, StorageProvider.GOOGLE_DRIVE)
    assert pdf.extracted_text is None
    assert items["Trabalho sem prazo"].due_date is None
    material = items["Slides aula 1"]
    assert material.category == ItemCategory.MATERIAL
    assert sorted(a.file_type for a in material.attachments) == [FileType.LINK, FileType.SLIDE]
    p1 = items["P1 de Cálculo"]
    assert p1.category == ItemCategory.EXAM and p1.is_date_inferred
    course = await db.scalar(select(Course).where(Course.classroom_course_id == "c1"))
    assert p1.course_id == course.id


async def test_ressincronizacao_nao_duplica(db, connected_user, settings, redis):
    ai = FakeGeminiGateway()
    ai.responder = responder()
    with respx.mock() as router:
        mock_classroom(router)
        await _sync(db, connected_user, settings, redis, ai, "s1")
        _, status = await _sync(db, connected_user, settings, redis, ai, "s2")
    assert (status["new"], status["existing"]) == ("0", "4")
    assert await db.scalar(select(func.count(AcademicItem.id))) == 4
    assert await db.scalar(select(func.count(Course.id))) == 2  # c1 + "Geral"


async def test_colega_sincroniza_mesma_turma(db, connected_user, settings, redis):
    ai = FakeGeminiGateway()
    ai.responder = responder()
    colega = await make_user(db, email="colega@example.com")
    store_token(colega, {"access_token": "AT", "refresh_token": "RT", "expires_in": 3600}, settings)
    await db.commit()
    with respx.mock() as router:
        mock_classroom(router)
        await _sync(db, connected_user, settings, redis, ai, "s1")
        _, status = await _sync(db, colega, settings, redis, ai, "s2")
    assert status["existing"] == "4"
    assert (
        await db.scalar(select(func.count(Course.id)).where(Course.classroom_course_id == "c1"))
        == 1
    )
    titles = {i.title for i in await board.list_items(db, colega.id)}
    assert {"Lista 3", "Slides aula 1", "P1 de Cálculo"} <= titles


async def test_falha_de_um_aviso_isolada(db, connected_user, settings, redis):
    ai = FakeGeminiGateway()
    ai.responder = responder(fail_capture=True)
    with respx.mock() as router:
        mock_classroom(router)
        state, status = await _sync(db, connected_user, settings, redis, ai)
    assert state == "DONE"
    assert (status["new"], status["failed"]) == ("3", "1")
    failed = await db.scalar(
        select(RawIngest).where(RawIngest.processing_status == ProcessingStatus.FAILED)
    )
    assert failed.external_id == "a1" and "503" in failed.error_message


async def test_sync_sem_ia_mantem_atividades_e_materiais(db, connected_user, settings, redis):
    with respx.mock() as router:
        mock_classroom(router)
        async with httpx.AsyncClient() as http:
            await import_courses(
                db, connected_user, make_client(db, connected_user, settings, http)
            )
            await start_sync_state(redis, "s", connected_user.id, 1)
            await run_sync(
                db,
                user_id=connected_user.id,
                sync_id="s",
                settings=settings,
                redis=redis,
                http=http,
                gateway=None,
                use_default_gateway=False,
            )
    status = await redis.hgetall(sync_key("s"))
    assert (status["new"], status["failed"]) == ("3", "1")


# ---- API ----------------------------------------------------------------------------------
async def test_post_sync_202_e_enfileira(client, db, connected_user, settings, queue):
    login(client, connected_user, settings)
    with respx.mock(assert_all_called=False) as router:
        mock_classroom(router)
        r = await client.post("/api/sync/classroom")
    assert r.status_code == 202
    body = r.json()
    assert body["courses_found"] == 1
    assert queue.jobs == [("sync_classroom_job", (str(connected_user.id), body["sync_id"]))]
    st = await client.get(f"/api/sync/classroom/{body['sync_id']}")
    assert st.status_code == 200 and st.json()["state"] == "RUNNING"


async def test_post_sync_sem_classroom_409(auth_client):
    r = await auth_client.post("/api/sync/classroom")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CLASSROOM_NOT_CONNECTED"


async def test_post_sync_oauth_nao_configurado_503(make_app, user, settings):
    app = make_app(token_encryption_key=None)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as c:
        login(c, user, settings)
        r = await c.post("/api/sync/classroom")
    assert r.status_code == 503 and r.json()["error"]["code"] == "OAUTH_NOT_CONFIGURED"


async def test_status_de_sync_de_outro_usuario_404(auth_client, redis):
    await redis.hset(sync_key("x"), mapping={"user_id": "outro", "state": "DONE"})
    assert (await auth_client.get("/api/sync/classroom/x")).status_code == 404
    assert (await auth_client.get("/api/sync/classroom/nao-existe")).status_code == 404
