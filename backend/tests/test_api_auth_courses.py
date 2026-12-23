"""Auth (4.1–4.3) e disciplinas (4.4)."""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

import httpx
import pytest
import respx
from sqlalchemy import select

from app.core.security import SESSION_COOKIE, decrypt_token
from app.models import Course, Enrollment, User
from app.services.courses import INVITE_ALPHABET, get_or_create_general_course
from app.services.google_auth import TOKEN_URL, USERINFO_URL, store_token
from tests.conftest import login
from tests.factories import make_course, make_user


def _client(app) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost")


# ---- 4.1 Sessão ---------------------------------------------------------------------------
async def test_sem_sessao_401(client):
    r = await client.get("/api/items")
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "UNAUTHENTICATED"


async def test_cookie_invalido_401(client):
    client.cookies.set(SESSION_COOKIE, "lixo")
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_me_nao_expoe_token(auth_client, db, user, settings):
    store_token(user, {"access_token": "AT-SECRETO", "refresh_token": "RT-SECRETO"}, settings)
    await db.flush()
    r = await auth_client.get("/api/auth/me")
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"id", "email", "full_name", "plan_tier", "classroom_connected"}
    assert body["classroom_connected"] is True
    assert "SECRETO" not in r.text


async def test_logout_invalida_cookie_no_cliente(client):
    await client.post("/api/auth/dev-login", json={"email": "sai@example.com"})
    assert (await client.get("/api/auth/me")).status_code == 200
    r = await client.post("/api/auth/logout")
    assert r.status_code == 204
    assert SESSION_COOKIE not in client.cookies
    assert (await client.get("/api/auth/me")).status_code == 401


# ---- 4.2 Dev login e config ---------------------------------------------------------------
async def test_dev_login_cria_usuario_e_sessao(client, db):
    r = await client.post("/api/auth/dev-login", json={"email": "Nova@Example.com"})
    assert r.status_code == 200
    assert r.json()["email"] == "nova@example.com"
    assert r.json()["classroom_connected"] is False
    assert (await client.get("/api/auth/me")).status_code == 200
    assert await db.scalar(select(User).where(User.email == "nova@example.com"))


async def test_dev_login_desabilitado_404(make_app):
    async with _client(make_app(auth_dev_mode=False)) as c:
        r = await c.post("/api/auth/dev-login", json={"email": "a@b.com"})
    assert r.status_code == 404


async def test_auth_config(make_app):
    async with _client(make_app(auth_dev_mode=False, google_client_id=None)) as c:
        r = await c.get("/api/auth/config")
    assert r.json() == {"google_enabled": False, "dev_login_enabled": False}


# ---- 4.3 OAuth Google ---------------------------------------------------------------------
async def _start_login(c: httpx.AsyncClient) -> str:
    r = await c.get("/api/auth/google/login", params={"next": "/disciplinas"})
    assert r.status_code == 302
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert q["access_type"] == ["offline"] and q["prompt"] == ["consent"]
    assert "https://www.googleapis.com/auth/classroom.coursework.me.readonly" in q["scope"][0]
    return q["state"][0]


def _mock_google(router: respx.MockRouter, email="aluno@gmail.com", refresh="RT-1"):
    router.post(TOKEN_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "access_token": "AT-1",
                "refresh_token": refresh,
                "expires_in": 3600,
                "scope": "openid email",
            },
        )
    )
    router.get(USERINFO_URL).mock(
        return_value=httpx.Response(200, json={"email": email, "name": "Aluno Google"})
    )


async def test_primeiro_login_google_cria_usuario(client, db, settings):
    state = await _start_login(client)
    with respx.mock(assert_all_called=True) as router:
        _mock_google(router)
        r = await client.get("/api/auth/google/callback", params={"code": "c", "state": state})
    assert r.status_code == 302 and r.headers["location"] == "/disciplinas"
    user = await db.scalar(select(User).where(User.email == "aluno@gmail.com"))
    assert user.full_name == "Aluno Google" and user.plan_tier == "FREE"
    # Token cifrado no banco
    assert "AT-1" not in user.google_oauth_token and "RT-1" not in user.google_oauth_token
    assert decrypt_token(user.google_oauth_token, settings)["refresh_token"] == "RT-1"
    me = await client.get("/api/auth/me")
    assert me.json()["classroom_connected"] is True


async def test_segundo_login_atualiza_token_sem_duplicar(client, db, settings):
    await make_user(db, email="aluno@gmail.com")
    state = await _start_login(client)
    with respx.mock() as router:
        _mock_google(router, refresh="RT-2")
        await client.get("/api/auth/google/callback", params={"code": "c", "state": state})
    users = (await db.scalars(select(User).where(User.email == "aluno@gmail.com"))).all()
    assert len(users) == 1
    assert decrypt_token(users[0].google_oauth_token, settings)["refresh_token"] == "RT-2"


@pytest.mark.parametrize(
    ("params", "reason"),
    [
        ({"code": "c", "state": "outro"}, "invalid_state"),
        ({"state": "x"}, "invalid_state"),
        ({"error": "access_denied"}, "consent_denied"),
    ],
)
async def test_callback_invalido_redireciona_com_erro(client, params, reason):
    await _start_login(client)
    r = await client.get("/api/auth/google/callback", params=params)
    assert r.status_code == 302
    assert r.headers["location"] == f"/login?error={reason}"
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_oauth_nao_configurado_503(make_app):
    async with _client(make_app(google_client_secret=None)) as c:
        r = await c.get("/api/auth/google/login")
    assert r.status_code == 503
    body = r.json()["error"]
    assert body["code"] == "OAUTH_NOT_CONFIGURED"
    assert "GOOGLE_CLIENT_SECRET" in body["message"]


async def test_refresh_revogado_pede_reconexao(auth_client, db, user, settings):
    store_token(user, {"access_token": "old", "refresh_token": "RT", "expires_in": 0}, settings)
    await db.commit()
    with respx.mock() as router:
        router.post(TOKEN_URL).mock(
            return_value=httpx.Response(400, json={"error": "invalid_grant"})
        )
        r = await auth_client.post("/api/sync/classroom")
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "CLASSROOM_RECONNECT_REQUIRED"
    assert (await auth_client.get("/api/auth/me")).json()["classroom_connected"] is False


# ---- 4.4 Disciplinas ----------------------------------------------------------------------
async def test_lista_so_minhas_disciplinas(auth_client, db, user):
    calc = await make_course(db, "Cálculo I", members=[user])
    await make_course(db, "Física I", members=[user])
    await make_course(db, "Outra")
    r = await auth_client.get("/api/courses")
    names = sorted(c["name"] for c in r.json())
    assert names == ["Cálculo I", "Física I"]
    c = next(c for c in r.json() if c["id"] == str(calc.id))
    assert c["role"] == "STUDENT" and c["color_hex"].startswith("#")


async def test_criar_disciplina_criador_curator(auth_client):
    r = await auth_client.post("/api/courses", json={"name": "Algoritmos"})
    assert r.status_code == 201
    body = r.json()
    assert body["role"] == "CURATOR" and body["from_classroom"] is False
    assert len(body["invite_code"]) == 6
    assert set(body["invite_code"]) <= set(INVITE_ALPHABET)


@pytest.mark.parametrize("payload", [{}, {"name": ""}, {"name": "   "}])
async def test_criar_disciplina_sem_nome_422(auth_client, payload):
    r = await auth_client.post("/api/courses", json=payload)
    assert r.status_code == 422
    assert "name" in r.json()["error"]["message"]


async def test_codigos_de_convite_unicos(auth_client):
    codes = {
        (await auth_client.post("/api/courses", json={"name": f"D{i}"})).json()["invite_code"]
        for i in range(8)
    }
    assert len(codes) == 8


async def test_entrar_por_convite_indiferente_a_caixa(auth_client, db, user):
    course = await make_course(db, "Física I")
    r = await auth_client.post(
        "/api/courses/join", json={"invite_code": course.invite_code.lower()}
    )
    assert r.status_code == 200
    assert r.json()["role"] == "STUDENT"
    # já matriculado: sucesso sem duplicar
    again = await auth_client.post("/api/courses/join", json={"invite_code": course.invite_code})
    assert again.status_code == 200
    count = len((await db.scalars(select(Enrollment).where(Enrollment.user_id == user.id))).all())
    assert count == 1


async def test_convite_inexistente_404(auth_client):
    r = await auth_client.post("/api/courses/join", json={"invite_code": "ZZZZZZ"})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "INVITE_NOT_FOUND"


async def test_convite_da_disciplina_geral_bloqueado(auth_client, db):
    other = await make_user(db, email="outro@example.com")
    geral = await get_or_create_general_course(db, other)
    r = await auth_client.post("/api/courses/join", json={"invite_code": geral.invite_code})
    assert r.status_code == 404
    assert r.json()["error"]["code"] == "INVITE_NOT_FOUND"


async def test_geral_criada_sob_demanda_uma_vez(db, user):
    a = await get_or_create_general_course(db, user)
    b = await get_or_create_general_course(db, user)
    assert a.id == b.id and a.owner_user_id == user.id and a.name == "Geral"


async def test_cores_automaticas_diferentes(auth_client, db, user):
    for name in ("A", "B", "C"):
        await make_course(db, name, members=[user])
    colors = [c["color_hex"] for c in (await auth_client.get("/api/courses")).json()]
    assert len(set(colors)) == 3


async def test_alterar_cor_so_para_mim(auth_client, db, user, settings):
    colega = await make_user(db, email="colega@example.com")
    course = await make_course(db, members=[user, colega])
    before = (await db.get(Enrollment, (colega.id, course.id))).color_hex
    r = await auth_client.patch(
        f"/api/courses/{course.id}/enrollment", json={"color_hex": "#2563eb"}
    )
    assert r.status_code == 200 and r.json()["color_hex"] == "#2563EB"
    after = await db.get(Enrollment, (colega.id, course.id), populate_existing=True)
    assert after.color_hex == before


@pytest.mark.parametrize("color", ["azul", "#12345", "#GGGGGG", "2563EB"])
async def test_cor_invalida_422(auth_client, db, user, color):
    course = await make_course(db, members=[user])
    r = await auth_client.patch(f"/api/courses/{course.id}/enrollment", json={"color_hex": color})
    assert r.status_code == 422


async def test_alterar_cor_sem_matricula_404(auth_client, db):
    course = await make_course(db)
    r = await auth_client.patch(
        f"/api/courses/{course.id}/enrollment", json={"color_hex": "#000000"}
    )
    assert r.status_code == 404


async def test_disciplina_criada_tem_classroom_nulo(auth_client, db):
    r = await auth_client.post("/api/courses", json={"name": "Manual"})
    course = await db.get(Course, __import__("uuid").UUID(r.json()["id"]))
    assert course.classroom_course_id is None


async def test_login_helper(client, user, settings):
    login(client, user, settings)
    assert (await client.get("/api/auth/me")).status_code == 200


async def test_dev_login_aceita_dominio_local(client):
    r = await client.post("/api/auth/dev-login", json={"email": "dev@radar.local"})
    assert r.status_code == 200


async def test_dev_login_email_invalido_422(client):
    assert (
        await client.post("/api/auth/dev-login", json={"email": "sem-arroba"})
    ).status_code == 422
