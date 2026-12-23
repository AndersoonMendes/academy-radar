"""Pipeline de ingestão + job (3.8)."""

from __future__ import annotations

import uuid

import pytest

from app.ai.gateway import AIKeyInvalid, AITransientError
from app.core.queue import AI_ERROR_FLAG
from app.models import AcademicItem, RawIngest
from app.models.enums import ProcessingStatus, SourceType, StorageProvider
from app.services.ingest_pipeline import process_ingest
from tests.factories import make_course, unit_vector
from tests.helpers import make_scanned_pdf, make_text_pdf

LISTA3 = {
    "is_relevant": True,
    "items": [
        {
            "title": "Lista 3 de Cálculo",
            "summary": "Cap. 3",
            "category": "ASSIGNMENT",
            "course_ref": "c1",
            "due_local": "2026-12-11",
            "links": ["https://drive.google.com/file/d/abc/view"],
        }
    ],
}


async def _ingest(db, user, text="", **kw) -> RawIngest:
    ingest = RawIngest(
        user_id=user.id,
        source_type=kw.pop("source_type", SourceType.WHATSAPP),
        raw_content=text,
        **kw,
    )
    db.add(ingest)
    # A API faz commit antes de enfileirar; aqui o commit vira savepoint (revertido no fim).
    await db.commit()
    return ingest


async def _run(db, ingest, ai, settings, **kw):
    return await process_ingest(db, ingest.id, gateway=ai, settings=settings, **kw)


async def test_processado_com_item_criado(db, user, ai, settings):
    calc = await make_course(db, "Cálculo I", members=[user])
    ai.queue(LISTA3)
    ingest = await _ingest(
        db, user, "lista 3 de calc pra sexta https://drive.google.com/file/d/abc/view"
    )
    done = await _run(db, ingest, ai, settings)

    assert done.processing_status == ProcessingStatus.PROCESSED
    [entry] = done.result["items"]
    assert entry["outcome"] == "created"
    item = await db.get(AcademicItem, uuid.UUID(entry["id"]))
    assert item.course_id == calc.id and item.is_date_inferred and item.embedding is not None
    assert [a.storage_provider for a in item.attachments] == [StorageProvider.GOOGLE_DRIVE]
    assert entry["due_date"] == "2026-12-11T23:59:00-04:00"


async def test_segunda_captura_equivalente_mescla(db, user, ai, settings):
    await make_course(db, "Cálculo I", members=[user])
    ai.embeddings["Lista 3 de Cálculo"] = unit_vector(5)
    ai.queue(LISTA3, LISTA3)
    first = await _run(db, await _ingest(db, user, "lista 3"), ai, settings)
    second = await _run(
        db, await _ingest(db, user, "a lista 3 de calc tá no classroom"), ai, settings
    )
    assert second.result["items"][0]["outcome"] == "merged"
    assert second.result["items"][0]["id"] == first.result["items"][0]["id"]


async def test_irrelevante_vira_ignored(db, user, ai, settings):
    ai.queue({"is_relevant": False, "ignore_reason": "Conversa social", "items": []})
    done = await _run(db, await _ingest(db, user, "bom dia kkk"), ai, settings)
    assert done.processing_status == ProcessingStatus.IGNORED
    assert done.result == {"items": [], "reason": "Conversa social"}


async def test_falha_persistente_vira_failed_com_mensagem(db, user, ai, settings):
    ai.queue(AITransientError("Erro temporário no Gemini (503)."))
    done = await _run(db, await _ingest(db, user, "x"), ai, settings, final_attempt=True)
    assert done.processing_status == ProcessingStatus.FAILED
    assert "503" in done.error_message


async def test_falha_transitoria_antes_da_ultima_tentativa_relanca(db, user, ai, settings):
    ai.queue(AITransientError("429"))
    ingest = await _ingest(db, user, "x")
    ingest_id = ingest.id
    with pytest.raises(AITransientError):
        await _run(db, ingest, ai, settings, final_attempt=False)
    refreshed = await db.get(RawIngest, ingest_id, populate_existing=True)
    assert refreshed.processing_status == ProcessingStatus.PENDING


async def test_chave_invalida_falha_sem_retry_e_sinaliza_health(db, user, ai, settings, redis):
    ai.queue(AIKeyInvalid())
    done = await _run(
        db, await _ingest(db, user, "x"), ai, settings, redis=redis, final_attempt=False
    )
    assert done.processing_status == ProcessingStatus.FAILED
    assert "GEMINI_API_KEY" in done.error_message
    assert await redis.exists(AI_ERROR_FLAG)


async def _write_upload(settings, data: bytes, ext: str) -> str:
    settings.upload_path.mkdir(parents=True, exist_ok=True)
    key = f"{uuid.uuid4()}.{ext}"
    (settings.upload_path / key).write_bytes(data)
    return key


async def test_pdf_vira_anexo_local_com_texto_extraido(db, user, ai, settings):
    await make_course(db, "Cálculo I", members=[user])
    key = await _write_upload(
        settings,
        make_text_pdf("Cronograma de Cálculo I\nP1 14/12 - limites e derivadas\nP2 25/01/2027"),
        "pdf",
    )
    ai.queue(
        {
            "is_relevant": True,
            "items": [
                {"title": "P1", "category": "EXAM", "course_ref": "c1", "due_local": "2026-12-14"},
                {"title": "P2", "category": "EXAM", "course_ref": "c1", "due_local": "2027-01-25"},
            ],
        }
    )
    ingest = await _ingest(
        db,
        user,
        source_type=SourceType.PDF_UPLOAD,
        file_path=key,
        file_mime="application/pdf",
        file_name="cronograma.pdf",
    )
    done = await _run(db, ingest, ai, settings)
    assert [i["outcome"] for i in done.result["items"]] == ["created", "created"]
    # O texto do PDF foi enviado ao modelo
    assert "P1 14/12" in ai.calls[0]["parts"][0]
    items = [await db.get(AcademicItem, uuid.UUID(i["id"])) for i in done.result["items"]]
    atts = [a for it in items for a in it.attachments]
    assert {a.storage_provider for a in atts} == {StorageProvider.LOCAL_UPLOAD}
    assert len({a.url for a in atts}) == 1  # mesma URL para o mesmo arquivo
    assert all("P1 14/12" in a.extracted_text for a in atts)
    assert atts[0].title == "cronograma.pdf"


async def test_pdf_digitalizado_vai_como_documento(db, user, ai, settings):
    key = await _write_upload(settings, make_scanned_pdf("Lista 3"), "pdf")
    ai.queue({"is_relevant": True, "items": [{"title": "Lista 3", "category": "ASSIGNMENT"}]})
    ingest = await _ingest(
        db,
        user,
        source_type=SourceType.PDF_UPLOAD,
        file_path=key,
        file_mime="application/pdf",
        file_name="lista.pdf",
    )
    done = await _run(db, ingest, ai, settings)
    parts = ai.calls[0]["parts"]
    assert parts[1].mime_type == "application/pdf"
    item = await db.get(AcademicItem, uuid.UUID(done.result["items"][0]["id"]))
    assert item.attachments[0].extracted_text is None


async def test_arquivo_sumido_vira_failed(db, user, ai, settings):
    ingest = await _ingest(
        db,
        user,
        source_type=SourceType.PDF_UPLOAD,
        file_path="nao.pdf",
        file_mime="application/pdf",
    )
    done = await _run(db, ingest, ai, settings)
    assert done.processing_status == ProcessingStatus.FAILED
    assert "não foi encontrado" in done.error_message


async def test_entrada_ja_processada_nao_e_reprocessada(db, user, ai, settings):
    ingest = await _ingest(db, user, "x", processing_status=ProcessingStatus.PROCESSED)
    await _run(db, ingest, ai, settings)
    assert ai.calls == []
