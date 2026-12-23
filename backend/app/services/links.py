"""Extração e tipagem de URLs (anexos)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

from app.models.enums import FileType, StorageProvider

URL_RE = re.compile(r"https?://[^\s<>\"'()\[\]{}]+", re.IGNORECASE)
_TRAILING = ".,;:!?…»”’"

SLIDE_EXT = (".ppt", ".pptx", ".odp", ".key")
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif")


@dataclass(frozen=True)
class LinkRef:
    url: str
    title: str
    file_type: FileType
    storage_provider: StorageProvider


def extract_urls(text: str) -> list[str]:
    seen: list[str] = []
    for match in URL_RE.findall(text or ""):
        url = match.rstrip(_TRAILING)
        if url not in seen:
            seen.append(url)
    return seen


def _title_from_url(url: str) -> str:
    parsed = urlparse(url)
    segment = unquote(parsed.path.rstrip("/").rsplit("/", 1)[-1]) if parsed.path else ""
    if segment and "." in segment:
        return segment[:300]
    return (parsed.netloc + parsed.path)[:300] or url[:300]


def classify_url(url: str, title: str | None = None, mime_type: str | None = None) -> LinkRef:
    parsed = urlparse(url)
    host = parsed.netloc.lower()
    path = parsed.path.lower()
    name = (title or "").lower()
    mime = (mime_type or "").lower()

    is_drive = host.endswith("drive.google.com") or host.endswith("docs.google.com")
    provider = StorageProvider.GOOGLE_DRIVE if is_drive else StorageProvider.EXTERNAL_URL

    if (
        "/presentation/" in path
        or path.endswith(SLIDE_EXT)
        or name.endswith(SLIDE_EXT)
        or "presentation" in mime
        or "powerpoint" in mime
    ):
        ftype = FileType.SLIDE
    elif path.endswith(".pdf") or name.endswith(".pdf") or mime == "application/pdf":
        ftype = FileType.PDF
    elif path.endswith(IMAGE_EXT) or name.endswith(IMAGE_EXT) or mime.startswith("image/"):
        ftype = FileType.IMAGE
    else:
        ftype = FileType.LINK
    return LinkRef(
        url=url,
        title=(title or _title_from_url(url))[:300],
        file_type=ftype,
        storage_provider=provider,
    )
