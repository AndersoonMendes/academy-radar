"""Ingestão manual (4.7) e download de arquivos (4.8)."""

from __future__ import annotations

import uuid

import httpx
import pymupdf
import pytest
from sqlalchemy import select

from app.models import AcademicItem, RawIngest
from app.models.enums import ProcessingStatus
from app.services.ingest_pipeline import process_ingest
from tests.conftest import login
from tests.factories import make_course, make_user
from tests.helpers import make_png, make_text_pdf

PDF = make_text_pdf("Cronograma de Cálculo I\nP1 14/12 - limites e derivadas\nP2 25/01/2027")


async def _post(c, data=None, files=None):
    return await c.post("/api/ingest/manual", data=data or {}, files=files)


async def test_texto_whatsapp(auth_client, db, queue):
    r = await _post(auth_client, {"text": "[07/12/2026, 09:12] Colega: lista pra sexta"})
    assert r.status_code == 202
    body = r.json()
    assert body["status"] == "PENDING" and body["source_type"] == "WHATSAPP"
    assert queue.jobs == [("process_ingest_job", (body["id"],))]


async def test_texto_simples_e_manual_text(auth_client):
    r = await _post(auth_client, {"text": "Prova de física dia 15"})
    assert r.json()["source_type"] == "MANUAL_TEXT"


async def test_texto_compartilhado_e_whatsapp(auth_client):
    r = await _post(auth_client, {"text": "lista pra sexta", "origin": "share"})
    assert r.json()["source_type"] == "WHATSAPP"


async def test_pdf_guardado(auth_client, db, settings):
    r = await _post(auth_client, files={"file": ("cronograma.pdf", PDF, "application/pdf")})
    assert r.status_code == 202 and r.json()["source_type"] == "PDF_UPLOAD"
    ingest = await db.get(RawIngest, uuid.UUID(r.json()["id"]))
    assert ingest.file_mime == "application/pdf" and ingest.file_name == "cronograma.pdf"
    assert (settings.upload_path / ingest.file_path).read_bytes() == PDF


async def test_imagem(auth_client, db):
    r = await _post(auth_client, files={"file": ("quadro.png", make_png("Lista 5"), "image/png")})
    assert r.status_code == 202 and r.json()["source_type"] == "MANUAL_TEXT"
    ingest = await db.get(RawIngest, uuid.UUID(r.json()["id"]))
    assert ingest.file_mime == "image/png"


async def test_requisicao_vazia_422(auth_client):
    r = await _post(auth_client, {"text": "   "})
    assert r.status_code == 422
    assert "Envie um texto" in r.json()["error"]["message"]


async def test_sugestao_sem_matricula_403(auth_client, db, queue):
    course = await make_course(db)
    r = await _post(auth_client, {"text": "x", "course_id": str(course.id)})
    assert r.status_code == 403
    assert queue.jobs == []
    assert await db.scalar(select(RawIngest.id)) is None


async def test_arquivo_grande_413(auth_client, db):
    big = b"%PDF-1.4\n" + b"0" * (15 * 1024 * 1024 + 10)
    r = await _post(auth_client, files={"file": ("grande.pdf", big, "application/pdf")})
    assert r.status_code == 413
    assert "15 MB" in r.json()["error"]["message"]
    assert await db.scalar(select(RawIngest.id)) is None


async def test_pdf_com_mais_de_50_paginas_413(auth_client):
    doc = pymupdf.open()
    for _ in range(51):
        doc.new_page()
    r = await _post(auth_client, files={"file": ("longo.pdf", doc.tobytes(), "application/pdf")})
    assert r.status_code == 413
    assert "50" in r.json()["error"]["message"]


async def test_tipo_nao_suportado_415(auth_client):
    docx = b"PK\x03\x04" + b"\x00" * 100
    r = await _post(auth_client, files={"file": ("lista.docx", docx, "application/msword")})
    assert r.status_code == 415
    assert "PDF, PNG, JPEG ou WEBP" in r.json()["error"]["message"]


async def test_sem_chave_de_ia_503(make_app, user, settings):
    app = make_app(gemini_api_key=None)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://localhost"
    ) as c:
        login(c, user, settings)
        r = await _post(c, {"text": "lista pra sexta"})
    assert r.status_code == 503
    err = r.json()["error"]
    assert err["code"] == "AI_NOT_CONFIGURED" and "GEMINI_API_KEY" in err["message"]


async def test_status_da_captura(auth_client, db, user, ai, settings):
    await make_course(db, "Cálculo I", members=[user])
    r = await _post(auth_client, {"text": "lista 3 de calc pra sexta"})
    ingest_id = r.json()["id"]
    pending = await auth_client.get(f"/api/ingest/{ingest_id}")
    assert pending.json()["status"] == "PENDING" and pending.json()["items"] == []

    ai.queue(
        {
            "is_relevant": True,
            "items": [
                {
                    "title": "Lista 3",
                    "category": "ASSIGNMENT",
                    "course_ref": "c1",
                    "due_local": "2026-12-11",
                }
            ],
        }
    )
    await process_ingest(db, uuid.UUID(ingest_id), gateway=ai, settings=settings)
    done = (await auth_client.get(f"/api/ingest/{ingest_id}")).json()
    assert done["status"] == "PROCESSED"
    assert done["items"][0]["outcome"] == "created"
    assert done["items"][0]["course_name"] == "Cálculo I"


async def test_status_de_captura_alheia_404(client, db, settings, user):
    other = await make_user(db, email="outra@example.com")
    ingest = RawIngest(user_id=other.id, source_type="MANUAL_TEXT", raw_content="x")
    db.add(ingest)
    await db.flush()
    login(client, user, settings)
    assert (await client.get(f"/api/ingest/{ingest.id}")).status_code == 404


async def test_retry(auth_client, db, user, queue):
    failed = RawIngest(
        user_id=user.id,
        source_type="MANUAL_TEXT",
        raw_content="x",
        processing_status=ProcessingStatus.FAILED,
        error_message="erro",
    )
    ok = RawIngest(
        user_id=user.id,
        source_type="MANUAL_TEXT",
        raw_content="y",
        processing_status=ProcessingStatus.PROCESSED,
    )
    db.add_all([failed, ok])
    await db.flush()
    r = await auth_client.post(f"/api/ingest/{failed.id}/retry")
    assert r.status_code == 202 and r.json()["status"] == "PENDING"
    assert queue.jobs == [("process_ingest_job", (str(failed.id),))]
    refreshed = await db.get(RawIngest, failed.id, populate_existing=True)
    assert refreshed.error_message is None
    r2 = await auth_client.post(f"/api/ingest/{ok.id}/retry")
    assert r2.status_code == 409


# ---- 4.8 Arquivos -------------------------------------------------------------------------
@pytest.fixture
async def uploaded_item(auth_client, db, user, ai, settings):
    course = await make_course(db, "Cálculo I", members=[user])
    r = await _post(auth_client, files={"file": ("cronograma.pdf", PDF, "application/pdf")})
    ai.queue(
        {"is_relevant": True, "items": [{"title": "P1", "category": "EXAM", "course_ref": "c1"}]}
    )
    await process_ingest(db, uuid.UUID(r.json()["id"]), gateway=ai, settings=settings)
    item = await db.scalar(select(AcademicItem).where(AcademicItem.title == "P1"))
    return course, item


async def test_colega_matriculado_baixa_arquivo(uploaded_item, client, db, settings):
    course, item = uploaded_item
    colega = await make_user(db, email="colega@example.com")
    from app.services.courses import enroll

    await enroll(db, colega, course)
    login(client, colega, settings)
    url = item.attachments[0].url
    assert url.startswith("/api/files/")
    r = await client.get(url)
    assert r.status_code == 200 and r.content == PDF
    assert r.headers["content-type"] == "application/pdf"


async def test_nao_matriculado_nao_baixa(uploaded_item, client, db, settings):
    _, item = uploaded_item
    estranho = await make_user(db, email="estranho@example.com")
    login(client, estranho, settings)
    assert (await client.get(item.attachments[0].url)).status_code == 404
