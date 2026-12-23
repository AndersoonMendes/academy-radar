"""Conexão, pgvector e restrições (2.4, 2.7) e health (2.9)."""

from __future__ import annotations

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import AcademicItem, RawIngest
from app.models.enums import SourceType
from tests.factories import make_course, make_item, make_user, unit_vector, vector_with_similarity


async def test_select_1(db):
    assert (await db.execute(text("select 1"))).scalar_one() == 1


async def test_extensoes_disponiveis(db):
    exts = set((await db.execute(text("select extname from pg_extension"))).scalars())
    assert {"vector", "unaccent"} <= exts


async def test_vizinho_mais_proximo_com_distancia_esperada(db):
    course = await make_course(db)
    base = unit_vector(1)
    near = await make_item(db, course, "Perto", embedding=vector_with_similarity(base, 0.95))
    await make_item(db, course, "Longe", embedding=vector_with_similarity(base, 0.30, seed=7))

    distance = AcademicItem.embedding.cosine_distance(base)
    row = (
        await db.execute(select(AcademicItem.id, distance.label("d")).order_by(distance).limit(1))
    ).one()
    assert row.id == near.id
    assert 1 - row.d == pytest.approx(0.95, abs=1e-4)


async def test_unique_source_external(db):
    user = await make_user(db)
    db.add(RawIngest(user_id=user.id, source_type=SourceType.CLASSROOM_WORK, external_id="x1"))
    await db.flush()
    with pytest.raises(IntegrityError):
        async with db.begin_nested():
            db.add(
                RawIngest(user_id=user.id, source_type=SourceType.CLASSROOM_WORK, external_id="x1")
            )
            await db.flush()


async def test_dois_external_id_nulos_sao_aceitos(db):
    user = await make_user(db)
    db.add_all(
        [
            RawIngest(user_id=user.id, source_type=SourceType.WHATSAPP, raw_content="a"),
            RawIngest(user_id=user.id, source_type=SourceType.WHATSAPP, raw_content="b"),
        ]
    )
    await db.flush()
    count = await db.scalar(select(text("count(*)")).select_from(RawIngest))
    assert count == 2


# ---- 2.9 Health ---------------------------------------------------------------------------
async def test_health_ok(make_app):
    import httpx

    app = make_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {
        "status": "ok",
        "database": "ok",
        "redis": "ok",
        "ai": "ok",
        "oauth": "ok",
    }


async def test_health_sem_ia_degraded_sem_segredos(make_app, settings):
    import httpx

    app = make_app(gemini_api_key=None)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/api/health")
    body = r.json()
    assert body["ai"] == "missing_config"
    assert body["status"] == "degraded"
    assert settings.session_secret not in r.text


async def test_health_ai_error_apos_chave_rejeitada(make_app, redis):
    import httpx

    from app.core.queue import AI_ERROR_FLAG

    await redis.set(AI_ERROR_FLAG, "1", ex=60)
    app = make_app()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as c:
        r = await c.get("/api/health")
    assert r.json()["ai"] == "error"
