"""Cliente REST mínimo da Google Classroom API (design D4)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, time
from typing import Any

import httpx

from app.core.errors import ClassroomReconnectRequired
from app.core.timezone import local_to_utc
from app.services.links import LinkRef, classify_url

BASE_URL = "https://classroom.googleapis.com/v1"

TokenProvider = Callable[[bool], Awaitable[str]]


class ClassroomApiError(Exception):
    pass


class ClassroomClient:
    def __init__(self, http: httpx.AsyncClient, token_provider: TokenProvider) -> None:
        self._http = http
        self._token = token_provider

    async def _get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        token = await self._token(False)
        for attempt in range(2):
            resp = await self._http.get(
                f"{BASE_URL}{path}", params=params, headers={"Authorization": f"Bearer {token}"}
            )
            if resp.status_code == 401 and attempt == 0:
                token = await self._token(True)  # renova uma vez e tenta de novo
                continue
            if resp.status_code == 401:
                raise ClassroomReconnectRequired()
            if resp.status_code == 403 and "insufficient" in resp.text.lower():
                raise ClassroomReconnectRequired(
                    "Faltam permissões do Classroom. Conecte-se novamente com o Google."
                )
            if resp.status_code >= 400:
                raise ClassroomApiError(f"Classroom respondeu {resp.status_code} em {path}.")
            return resp.json()
        raise ClassroomReconnectRequired()

    async def _paginate(self, path: str, key: str, params: dict[str, Any]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        token: str | None = None
        while True:
            page_params = {**params, "pageSize": 100}
            if token:
                page_params["pageToken"] = token
            data = await self._get(path, page_params)
            out.extend(data.get(key, []))
            token = data.get("nextPageToken")
            if not token:
                return out

    async def courses(self) -> list[dict[str, Any]]:
        return await self._paginate(
            "/courses", "courses", {"studentId": "me", "courseStates": "ACTIVE"}
        )

    async def course_work(self, course_id: str) -> list[dict[str, Any]]:
        return await self._paginate(
            f"/courses/{course_id}/courseWork", "courseWork", {"courseWorkStates": "PUBLISHED"}
        )

    async def announcements(self, course_id: str) -> list[dict[str, Any]]:
        return await self._paginate(
            f"/courses/{course_id}/announcements",
            "announcements",
            {"announcementStates": "PUBLISHED"},
        )

    async def materials(self, course_id: str) -> list[dict[str, Any]]:
        return await self._paginate(
            f"/courses/{course_id}/courseWorkMaterials",
            "courseWorkMaterial",
            {"courseWorkMaterialStates": "PUBLISHED"},
        )


def due_datetime(work: dict[str, Any]) -> datetime | None:
    """dueDate/dueTime do Classroom estão em UTC. Sem dueTime: 23:59 de Manaus do dia."""
    d = work.get("dueDate")
    if not d or not all(k in d for k in ("year", "month", "day")):
        return None
    day = date(d["year"], d["month"], d["day"])
    t = work.get("dueTime")
    if not t:
        return local_to_utc(day)
    return datetime.combine(day, time(t.get("hours", 0), t.get("minutes", 0)), tzinfo=UTC)


def material_links(materials: list[dict[str, Any]] | None) -> list[LinkRef]:
    links: list[LinkRef] = []
    for m in materials or []:
        if "driveFile" in m:
            f = m["driveFile"].get("driveFile", m["driveFile"])
            url = f.get("alternateLink") or f"https://drive.google.com/file/d/{f.get('id')}/view"
            links.append(classify_url(url, title=f.get("title")))
        elif "youtubeVideo" in m or "youTubeVideo" in m:
            v = m.get("youtubeVideo") or m.get("youTubeVideo")
            url = v.get("alternateLink") or f"https://www.youtube.com/watch?v={v.get('id')}"
            links.append(classify_url(url, title=v.get("title") or "Vídeo"))
        elif "link" in m:
            link = m["link"]
            links.append(classify_url(link["url"], title=link.get("title")))
        elif "form" in m:
            form = m["form"]
            links.append(classify_url(form["formUrl"], title=form.get("title") or "Formulário"))
    # sem URLs repetidas
    seen: set[str] = set()
    unique = []
    for link in links:
        if link.url not in seen:
            seen.add(link.url)
            unique.append(link)
    return unique
