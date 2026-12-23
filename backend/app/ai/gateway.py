"""Acesso ao Gemini atrás de um protocolo substituível (design D6).

- `GoogleGeminiGateway`: implementação real com o SDK `google-genai`.
- `FakeGeminiGateway`: respostas programadas para testes (sem rede).
"""

from __future__ import annotations

import hashlib
import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Annotated, Any, Protocol

from fastapi import Depends
from pydantic import BaseModel
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.core.config import Settings, get_settings
from app.core.errors import AINotConfigured

EMBEDDING_DIM = 768


class AIError(Exception):
    """Falha da IA. `retryable` indica se vale tentar de novo."""

    retryable = True


class AITransientError(AIError):
    """429, 5xx, timeout, resposta fora do schema."""


class AIKeyInvalid(AIError):
    retryable = False

    def __init__(self, message: str = "") -> None:
        super().__init__(
            message
            or "A chave GEMINI_API_KEY foi recusada pela API do Gemini "
            "(inválida ou sem permissão). "
            "Verifique a chave no .env."
        )


@dataclass(frozen=True)
class BinaryPart:
    data: bytes
    mime_type: str


ContentPart = str | BinaryPart


class GeminiGateway(Protocol):
    async def generate_structured(
        self, *, system: str, parts: Sequence[ContentPart], schema: type[BaseModel]
    ) -> str:
        """Retorna o JSON (texto) produzido pelo modelo conforme `schema`."""
        ...

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """Vetores de 768 dimensões, normalizados (norma L2 = 1)."""
        ...


def l2_normalize(vector: Sequence[float]) -> list[float]:
    norm = math.sqrt(sum(x * x for x in vector))
    if norm == 0:
        return list(vector)
    return [x / norm for x in vector]


# ---- Implementação real -------------------------------------------------------------------
class GoogleGeminiGateway:
    def __init__(
        self,
        api_key: str,
        model: str,
        embedding_model: str,
        *,
        client: Any | None = None,
        attempts: int = 3,
        wait_max: float = 8.0,
    ) -> None:
        if client is None:
            from google import genai

            client = genai.Client(api_key=api_key)
        self._client = client
        self._model = model
        self._embedding_model = embedding_model
        self._attempts = attempts
        self._wait_max = wait_max

    def _translate(self, exc: Exception) -> AIError:
        from google.genai import errors

        if isinstance(exc, errors.ClientError):
            text = f"{exc.status} {exc.message}".upper()
            if exc.code in (401, 403) or "API_KEY_INVALID" in text or "API KEY NOT VALID" in text:
                return AIKeyInvalid()
            if exc.code == 429:
                return AITransientError("Limite de uso da API do Gemini atingido (429).")
            return AIError(f"Requisição rejeitada pelo Gemini ({exc.code}): {exc.message}")
        if isinstance(exc, errors.ServerError):
            return AITransientError(f"Erro temporário no Gemini ({exc.code}).")
        if isinstance(exc, TimeoutError):
            return AITransientError("Tempo esgotado ao chamar o Gemini.")
        return AITransientError(f"Falha ao chamar o Gemini: {exc}")

    async def _retry(self, fn: Callable[[], Any]) -> Any:
        retrying = AsyncRetrying(
            stop=stop_after_attempt(self._attempts),
            wait=wait_exponential(multiplier=0.5, max=self._wait_max),
            retry=retry_if_exception_type(AITransientError),
            reraise=True,
        )
        async for attempt in retrying:
            with attempt:
                try:
                    return await fn()
                except AIError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    raise self._translate(exc) from exc
        raise AssertionError("unreachable")

    async def generate_structured(
        self, *, system: str, parts: Sequence[ContentPart], schema: type[BaseModel]
    ) -> str:
        from google.genai import types

        contents: list[Any] = [
            types.Part.from_bytes(data=p.data, mime_type=p.mime_type)
            if isinstance(p, BinaryPart)
            else types.Part.from_text(text=p)
            for p in parts
        ]
        config = types.GenerateContentConfig(
            system_instruction=system,
            temperature=0,
            response_mime_type="application/json",
            response_schema=schema,
        )

        async def call() -> str:
            resp = await self._client.aio.models.generate_content(
                model=self._model, contents=contents, config=config
            )
            if not resp.text:
                raise AITransientError("O Gemini devolveu uma resposta vazia.")
            return resp.text

        return await self._retry(call)

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not texts:
            return []
        from google.genai import types

        config = types.EmbedContentConfig(
            task_type="SEMANTIC_SIMILARITY", output_dimensionality=EMBEDDING_DIM
        )

        async def call() -> list[list[float]]:
            resp = await self._client.aio.models.embed_content(
                model=self._embedding_model, contents=list(texts), config=config
            )
            return [l2_normalize(e.values) for e in resp.embeddings]

        return await self._retry(call)


@lru_cache(maxsize=4)
def _cached_gateway(api_key: str, model: str, embedding_model: str) -> GoogleGeminiGateway:
    return GoogleGeminiGateway(api_key, model, embedding_model)


def build_gateway(settings: Settings) -> GeminiGateway:
    """Gateway real; levanta AINotConfigured se GEMINI_API_KEY não estiver definida."""
    if not settings.gemini_api_key:
        raise AINotConfigured()
    return _cached_gateway(
        settings.gemini_api_key, settings.gemini_model, settings.gemini_embedding_model
    )


def get_ai_gateway(settings: Annotated[Settings, Depends(get_settings)]) -> GeminiGateway:
    """Dependência FastAPI (substituída nos testes)."""
    return build_gateway(settings)


# ---- Implementação falsa (testes) ----------------------------------------------------------
def hash_vector(text: str) -> list[float]:
    """Vetor determinístico por texto (textos diferentes → vetores quase ortogonais)."""
    out: list[float] = []
    counter = 0
    while len(out) < EMBEDDING_DIM:
        digest = hashlib.sha256(f"{counter}:{text}".encode()).digest()
        out.extend((b - 127.5) / 127.5 for b in digest)
        counter += 1
    return l2_normalize(out[:EMBEDDING_DIM])


Responder = Callable[[str, Sequence[ContentPart], type[BaseModel]], Any]


class FakeGeminiGateway:
    """Respostas programáveis. `responses` é consumida em ordem; cada elemento pode ser
    um dict/BaseModel (serializado em JSON), uma string JSON ou uma exceção a levantar.
    Alternativamente, `responder` calcula a resposta a partir do prompt."""

    def __init__(self) -> None:
        self.responses: list[Any] = []
        self.responder: Responder | None = None
        self.embeddings: dict[str, list[float]] = {}
        self.calls: list[dict[str, Any]] = []
        self.embed_calls: list[list[str]] = []

    def queue(self, *responses: Any) -> FakeGeminiGateway:
        self.responses.extend(responses)
        return self

    async def generate_structured(
        self, *, system: str, parts: Sequence[ContentPart], schema: type[BaseModel]
    ) -> str:
        self.calls.append({"system": system, "parts": list(parts), "schema": schema})
        if self.responder is not None:
            value = self.responder(system, parts, schema)
        elif self.responses:
            value = self.responses.pop(0)
        else:
            raise AITransientError("FakeGeminiGateway sem respostas programadas.")
        if isinstance(value, Exception):
            raise value
        if isinstance(value, BaseModel):
            return value.model_dump_json()
        if isinstance(value, dict):
            import json

            return json.dumps(value)
        return str(value)

    async def embed(self, texts: Sequence[str]) -> list[list[float]]:
        self.embed_calls.append(list(texts))
        result = []
        for t in texts:
            vec = next((v for key, v in self.embeddings.items() if key in t), None)
            result.append(vec or hash_vector(t))
        return result
