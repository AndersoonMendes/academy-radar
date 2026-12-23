"""Itens (4.9), painel (4.10) e biblioteca (4.11)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from app.core.timezone import now_utc
from app.models.enums import FileType, ItemCategory, KanbanStatus, StorageProvider
from app.services import board
from tests.conftest import login
from tests.factories import make_course, make_item, make_user


# ---- 4.9 Itens ----------------------------------------------------------------------------
async def test_item_de_disciplina_alheia_404(auth_client, db):
    course = await make_course(db)
    item = await make_item(db, course)
    r = await auth_client.patch(f"/api/items/{item.id}/state", json={"kanban_status": "DONE"})
    assert r.status_code == 404


async def test_item_novo_de_colega_aparece_em_inbox(auth_client, db, user):
    course = await make_course(db, members=[user])
    await make_item(db, course, "Lista do colega")
    [item] = (await auth_client.get("/api/items")).json()
    assert item["kanban_status"] == "INBOX" and item["personal_notes"] is None
    assert item["course"]["color_hex"].startswith("#")


async def test_estados_independentes(auth_client, client, db, user, settings):
    colega = await make_user(db, email="colega@example.com")
    course = await make_course(db, members=[user, colega])
    item = await make_item(db, course)
    r = await auth_client.patch(f"/api/items/{item.id}/state", json={"kanban_status": "DONE"})
    assert r.status_code == 200 and r.json()["kanban_status"] == "DONE"
    rows = await board.list_items(db, colega.id)
    assert rows[0].kanban_status == KanbanStatus.INBOX


async def test_mover_para_doing_e_nota(auth_client, db, user):
    course = await make_course(db, members=[user])
    item = await make_item(db, course)
    r = await auth_client.patch(f"/api/items/{item.id}/state", json={"kanban_status": "DOING"})
    assert r.json()["kanban_status"] == "DOING"
    r = await auth_client.patch(
        f"/api/items/{item.id}/state", json={"personal_notes": "estudar cap. 3 antes"}
    )
    body = r.json()
    assert body["kanban_status"] == "DOING"  # só a nota mudou
    assert body["personal_notes"] == "estudar cap. 3 antes"


async def test_status_invalido_422(auth_client, db, user):
    course = await make_course(db, members=[user])
    item = await make_item(db, course)
    r = await auth_client.patch(f"/api/items/{item.id}/state", json={"kanban_status": "LATER"})
    assert r.status_code == 422


async def test_filtros_e_ordenacao(auth_client, db, user):
    calc = await make_course(db, "Cálculo", members=[user])
    fis = await make_course(db, "Física", members=[user])
    now = now_utc()
    p1 = await make_item(
        db, calc, "P1", category=ItemCategory.EXAM, due_date=now + timedelta(days=5)
    )
    await make_item(db, calc, "Lista", due_date=now + timedelta(days=1))
    await make_item(db, fis, "P1 Física", category=ItemCategory.EXAM)
    sem_prazo = await make_item(db, calc, "Material", category=ItemCategory.MATERIAL)

    r = await auth_client.get("/api/items", params={"course_id": str(calc.id), "category": "EXAM"})
    assert [i["id"] for i in r.json()] == [str(p1.id)]

    titles = [
        i["title"]
        for i in (await auth_client.get("/api/items", params={"course_id": str(calc.id)})).json()
    ]
    assert titles == ["Lista", "P1", "Material"]  # por prazo, sem prazo por último

    await auth_client.patch(f"/api/items/{p1.id}/state", json={"kanban_status": "TODO"})
    await auth_client.patch(f"/api/items/{sem_prazo.id}/state", json={"kanban_status": "ARCHIVED"})
    inbox = {
        i["title"] for i in (await auth_client.get("/api/items", params={"status": "INBOX"})).json()
    }
    assert inbox == {"Lista", "P1 Física"}  # inclui os nunca tocados
    todos = {i["title"] for i in (await auth_client.get("/api/items")).json()}
    assert "Material" not in todos  # arquivado oculto por padrão
    archived = (await auth_client.get("/api/items", params={"status": "ARCHIVED"})).json()
    assert [i["title"] for i in archived] == ["Material"]


async def test_datas_saem_com_offset_de_manaus(auth_client, db, user):
    course = await make_course(db, members=[user])
    await make_item(db, course, due_date=datetime(2026, 12, 12, 3, 59, tzinfo=UTC))
    [item] = (await auth_client.get("/api/items")).json()
    assert item["due_date"] == "2026-12-11T23:59:00-04:00"


@pytest.fixture
async def inferred(db, user):
    course = await make_course(db, members=[user])
    return await make_item(
        db, course, due_date=datetime(2026, 12, 12, 3, 59, tzinfo=UTC), is_date_inferred=True
    )


async def test_confirmar_data(auth_client, inferred):
    r = await auth_client.patch(f"/api/items/{inferred.id}/verify-date", json={})
    body = r.json()
    assert body["is_verified"] is True and body["due_date"] == "2026-12-11T23:59:00-04:00"


async def test_corrigir_data(auth_client, inferred):
    r = await auth_client.patch(
        f"/api/items/{inferred.id}/verify-date", json={"due_date": "2026-12-14T18:00:00-04:00"}
    )
    assert r.json()["due_date"] == "2026-12-14T18:00:00-04:00" and r.json()["is_verified"]


async def test_corrigir_data_sem_fuso_usa_manaus(auth_client, inferred):
    r = await auth_client.patch(
        f"/api/items/{inferred.id}/verify-date", json={"due_date": "2026-12-14T18:00:00"}
    )
    assert r.json()["due_date"] == "2026-12-14T18:00:00-04:00"


async def test_remover_prazo(auth_client, inferred):
    r = await auth_client.patch(f"/api/items/{inferred.id}/verify-date", json={"due_date": None})
    assert r.json()["due_date"] is None and r.json()["is_verified"] is True


async def test_confirmacao_vale_para_colegas(auth_client, db, user, inferred):
    colega = await make_user(db, email="colega@example.com")
    from app.services.courses import enroll

    await enroll(db, colega, inferred.course)
    await auth_client.patch(f"/api/items/{inferred.id}/verify-date", json={})
    [row] = await board.list_items(db, colega.id)
    assert row.is_verified


# ---- 4.10 Painel --------------------------------------------------------------------------
# 02:00 UTC de 08/12 = 22:00 de 07/12 em Manaus
NOW = datetime(2026, 12, 8, 2, 0, tzinfo=UTC)


async def test_dashboard_janelas_em_manaus(db, user):
    course = await make_course(db, members=[user])
    hoje = await make_item(
        db, course, "Hoje 23:30", due_date=datetime(2026, 12, 8, 3, 30, tzinfo=UTC)
    )
    await make_item(db, course, "Amanhã 01:00", due_date=datetime(2026, 12, 8, 5, 0, tzinfo=UTC))
    atrasado = await make_item(db, course, "Atrasado 48h", due_date=NOW - timedelta(hours=48))
    await make_item(db, course, "Atrasado 100h", due_date=NOW - timedelta(hours=100))
    await make_item(db, course, "Daqui 10 dias", due_date=NOW + timedelta(days=10))
    feito = await make_item(db, course, "Feito", due_date=NOW + timedelta(days=1))
    await make_item(db, course, "Inferido", due_date=NOW + timedelta(days=3), is_date_inferred=True)
    await board.set_state(db, user.id, feito.id, fields={"kanban_status": KanbanStatus.DONE})

    out = await board.dashboard(db, user.id, now=NOW)
    urgent = [i.title for i in out.urgent]
    assert urgent == ["Atrasado 48h", "Hoje 23:30", "Amanhã 01:00", "Inferido"]
    assert next(i for i in out.urgent if i.id == atrasado.id).is_overdue
    assert not next(i for i in out.urgent if i.id == hoje.id).is_overdue
    assert [i.title for i in out.pending_verification] == ["Inferido"]
    pend = out.pending_verification[0]
    assert pend.is_date_inferred and not pend.is_verified
    m = out.metrics
    assert m.due_today == 1  # só "Hoje 23:30" (dia 07/12 em Manaus)
    assert m.due_next_7_days == 3  # hoje, amanhã, inferido (feito excluído)
    assert m.pending_verification == 1
    assert m.inbox == 6  # todos menos o "Feito"


async def test_dashboard_api_conta_capturas_em_processamento(auth_client, db, user):
    from app.models import RawIngest

    db.add(RawIngest(user_id=user.id, source_type="MANUAL_TEXT", raw_content="x"))
    await db.flush()
    r = await auth_client.get("/api/dashboard")
    assert r.status_code == 200
    assert r.json()["metrics"]["processing"] == 1
    assert set(r.json()) == {"metrics", "urgent", "pending_verification"}


# ---- 4.11 Biblioteca ----------------------------------------------------------------------
def _att(url, title="arquivo.pdf", ftype=FileType.PDF):
    return {
        "url": url,
        "title": title,
        "file_type": ftype,
        "storage_provider": StorageProvider.GOOGLE_DRIVE,
    }


async def test_biblioteca_agrupada(auth_client, db, user):
    calc = await make_course(db, "Cálculo I", members=[user])
    fis = await make_course(db, "Física I", members=[user])
    await make_course(db, "Vazia", members=[user])
    outra = await make_course(db, "Alheia")
    await make_item(db, calc, "Lista de Derivadas", attachments=[_att("https://d/1", "Lista.pdf")])
    await make_item(
        db, fis, "Aula 1", attachments=[_att("https://d/2", "Aula1.pptx", FileType.SLIDE)]
    )
    await make_item(db, outra, "X", attachments=[_att("https://d/3")])

    groups = (await auth_client.get("/api/materials")).json()
    assert [g["course"]["name"] for g in groups] == ["Cálculo I", "Física I"]
    m = groups[0]["materials"][0]
    assert m["item_title"] == "Lista de Derivadas" and m["storage_provider"] == "GOOGLE_DRIVE"
    assert groups[0]["course"]["color_hex"].startswith("#")


async def test_biblioteca_filtros_e_busca_sem_acento(auth_client, db, user):
    calc = await make_course(db, "Cálculo I", members=[user])
    await make_item(db, calc, "Lista de DERIVADAS", attachments=[_att("https://d/1", "l.pdf")])
    await make_item(
        db, calc, "Aula", attachments=[_att("https://d/2", "Funções.pptx", FileType.SLIDE)]
    )
    only_pdf = (await auth_client.get("/api/materials", params={"file_type": "PDF"})).json()
    assert [m["url"] for m in only_pdf[0]["materials"]] == ["https://d/1"]
    q1 = (await auth_client.get("/api/materials", params={"q": "derivadas"})).json()
    assert [m["url"] for m in q1[0]["materials"]] == ["https://d/1"]
    q2 = (await auth_client.get("/api/materials", params={"q": "funcoes"})).json()
    assert [m["url"] for m in q2[0]["materials"]] == ["https://d/2"]
    none = (await auth_client.get("/api/materials", params={"q": "inexistente"})).json()
    assert none == []


async def test_mesma_url_uma_vez_por_disciplina(auth_client, db, user):
    calc = await make_course(db, "Cálculo I", members=[user])
    await make_item(db, calc, "Antigo", attachments=[_att("https://drive/x")])
    await make_item(db, calc, "Novo", attachments=[_att("https://drive/x")])
    [group] = (await auth_client.get("/api/materials")).json()
    assert len(group["materials"]) == 1


async def test_login_reutilizavel(client, user, settings):
    login(client, user, settings)
    assert (await client.get("/api/materials")).json() == []
