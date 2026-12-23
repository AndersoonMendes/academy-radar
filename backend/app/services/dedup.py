"""Deduplicação semântica com pgvector (spec item-deduplication, design D7)."""

from __future__ import annotations

import re
import unicodedata
import uuid
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import AcademicItem, Attachment
from app.models.enums import StorageProvider
from app.services.links import LinkRef


async def lock_course(db: AsyncSession, course_id: uuid.UUID) -> None:
    """Lock consultivo por disciplina até o fim da transação: impede que dois workers criem
    o mesmo item em paralelo."""
    await db.execute(select(func.pg_advisory_xact_lock(func.hashtext(str(course_id)))))


# ---- Travas contra mesclas erradas ------------------------------------------------------------
# Embeddings de itens irmãos da mesma disciplina ("P1" × "P2", "Lista 3" × "Lista 4") ficam tão
# próximos quanto duplicados verdadeiros (medido com o Gemini real: 0,949 e 0,940 contra 0,940).
# Por isso a similaridade só propõe candidatos; estas regras determinísticas vetam os errados.

DATE_TOLERANCE = timedelta(days=1)
MAX_CANDIDATES = 5

# Sinônimos de prefixo: "Prova 2" e "P2" são o mesmo identificador.
_ID_ALIASES = {
    "prova": "p",
    "avaliacao": "p",
    "laboratorio": "lab",
    "pratica": "lab",
    "experimento": "lab",
    "exercicios": "lista",
    "capitulo": "cap",
    "questionario": "quiz",
    "tp": "trabalho",
}
# Palavra seguida de número de até 3 dígitos: "lista 3", "p2", "aula 18". Anos ficam de fora.
_ID_RE = re.compile(r"\b([a-z]+)\s*(\d{1,3})\b")


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in decomposed if not unicodedata.combining(c))


def title_identifiers(title: str) -> dict[str, set[int]]:
    """Identificadores numerados do título: {"lista": {3}, "p": {2}}."""
    found: dict[str, set[int]] = {}
    for word, number in _ID_RE.findall(_fold(title)):
        found.setdefault(_ID_ALIASES.get(word, word), set()).add(int(number))
    return found


def identifiers_conflict(a: str, b: str) -> bool:
    """True quando os dois títulos numeram o mesmo tipo de coisa com números diferentes."""
    ia, ib = title_identifiers(a), title_identifiers(b)
    return any(ia[key] != ib[key] for key in ia.keys() & ib.keys())


def dates_conflict(a: datetime | None, b: datetime | None) -> bool:
    """True quando os dois têm prazo e eles diferem em mais de 1 dia."""
    return a is not None and b is not None and abs(a - b) > DATE_TOLERANCE


async def find_duplicate(
    db: AsyncSession,
    *,
    course_id: uuid.UUID,
    embedding: Sequence[float],
    now: datetime,
    window_days: int,
    threshold: float,
    title: str | None = None,
    due_date: datetime | None = None,
    exclude_ids: Collection[uuid.UUID] = (),
) -> tuple[AcademicItem, float] | None:
    """Item equivalente da disciplina criado na janela, ou None.

    Percorre, do mais parecido para o menos, os candidatos com similaridade > limiar e devolve
    o primeiro que as travas (identificador no título e prazo) não vetarem.
    """
    distance = AcademicItem.embedding.cosine_distance(list(embedding))
    stmt = (
        select(AcademicItem, distance.label("distance"))
        .where(
            AcademicItem.course_id == course_id,
            AcademicItem.embedding.is_not(None),
            AcademicItem.created_at >= now - timedelta(days=window_days),
        )
        .order_by(distance)
        .limit(MAX_CANDIDATES)
    )
    if exclude_ids:
        stmt = stmt.where(AcademicItem.id.not_in(list(exclude_ids)))
    for item, dist in (await db.execute(stmt)).all():
        similarity = 1 - float(dist)
        if similarity <= threshold:
            break  # ordenado por distância: os próximos são ainda menos parecidos
        if title is not None and identifiers_conflict(title, item.title):
            continue
        if dates_conflict(due_date, item.due_date):
            continue
        return item, similarity
    return None


def add_attachments(
    item: AcademicItem,
    links: Sequence[LinkRef],
    *,
    extra: Sequence[Attachment] = (),
) -> list[Attachment]:
    """Anexa links novos ao item, sem repetir URL já anexada. Retorna os anexos criados."""
    existing = {a.url for a in item.attachments}
    created: list[Attachment] = []
    for link in links:
        if link.url in existing:
            continue
        att = Attachment(
            title=link.title,
            file_type=link.file_type,
            storage_provider=link.storage_provider,
            url=link.url,
        )
        item.attachments.append(att)
        existing.add(link.url)
        created.append(att)
    for att in extra:
        if att.url in existing:
            continue
        item.attachments.append(att)
        existing.add(att.url)
        created.append(att)
    return created


def merge_due_date(
    item: AcademicItem,
    *,
    due_date: datetime | None,
    is_date_inferred: bool,
) -> bool:
    """Aplica a precedência de prazos. Retorna True se o prazo do item mudou.

    - prazo oficial (não inferido, ex.: atividade do Classroom) substitui prazo inferido
      (mesmo já confirmado) ou ausente, e o item fica verificado;
    - prazo inferido só preenche item sem prazo; nunca substitui prazo existente;
    - título, categoria e resumo nunca são sobrescritos (responsabilidade do chamador)."""
    if due_date is None:
        return False
    if not is_date_inferred:
        if item.due_date is None or item.is_date_inferred:
            item.due_date = due_date
            item.is_date_inferred = False
            item.is_verified = True
            return True
        return False
    if item.due_date is None:
        item.due_date = due_date
        item.is_date_inferred = True
        item.is_verified = False
        return True
    return False


def local_upload_attachment(
    *,
    attachment_id: uuid.UUID,
    url: str,
    title: str,
    file_type,  # noqa: ANN001
    mime_type: str | None,
    storage_path: str,
    extracted_text: str | None,
) -> Attachment:
    return Attachment(
        id=attachment_id,
        title=title,
        file_type=file_type,
        storage_provider=StorageProvider.LOCAL_UPLOAD,
        url=url,
        mime_type=mime_type,
        storage_path=storage_path,
        extracted_text=extracted_text,
    )
