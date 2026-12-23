"""Erros de domínio e envelope padronizado `{"error": {"code", "message"}}`."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class AppError(Exception):
    status_code = 400
    code = "BAD_REQUEST"
    message = "Requisição inválida."

    def __init__(self, message: str | None = None, *, details: Any = None) -> None:
        super().__init__(message or self.message)
        self.message = message or self.message
        self.details = details


class Unauthenticated(AppError):
    status_code = 401
    code = "UNAUTHENTICATED"
    message = "Sessão ausente ou expirada. Entre novamente."


class Forbidden(AppError):
    status_code = 403
    code = "FORBIDDEN"
    message = "Você não tem acesso a este recurso."


class NotFound(AppError):
    status_code = 404
    code = "NOT_FOUND"
    message = "Recurso não encontrado."


class InviteNotFound(AppError):
    status_code = 404
    code = "INVITE_NOT_FOUND"
    message = "Código de convite não encontrado."


class InvalidState(AppError):
    status_code = 409
    code = "INVALID_STATE"
    message = "Operação não permitida no estado atual."


class ClassroomNotConnected(AppError):
    status_code = 409
    code = "CLASSROOM_NOT_CONNECTED"
    message = (
        "Sua conta não está conectada ao Google Classroom. "
        "Entre com o Google para autorizar a leitura das suas turmas."
    )


class ClassroomReconnectRequired(AppError):
    status_code = 409
    code = "CLASSROOM_RECONNECT_REQUIRED"
    message = (
        "O acesso ao Google Classroom expirou ou foi revogado. Conecte-se novamente com o Google."
    )


class FileTooLarge(AppError):
    status_code = 413
    code = "FILE_TOO_LARGE"
    message = "Arquivo grande demais."


class UnsupportedMedia(AppError):
    status_code = 415
    code = "UNSUPPORTED_MEDIA"
    message = "Tipo de arquivo não suportado. Envie PDF, PNG, JPEG ou WEBP."


class AINotConfigured(AppError):
    status_code = 503
    code = "AI_NOT_CONFIGURED"
    message = (
        "A IA não está configurada no servidor: defina a variável GEMINI_API_KEY no arquivo .env "
        "e reinicie a API e o worker."
    )


class OAuthNotConfigured(AppError):
    status_code = 503
    code = "OAUTH_NOT_CONFIGURED"

    def __init__(self, missing: list[str] | None = None) -> None:
        names = (
            ", ".join(missing)
            if missing
            else (
                "GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REDIRECT_URI, TOKEN_ENCRYPTION_KEY"
            )
        )
        super().__init__(
            f"O login com Google não está configurado no servidor: defina {names} no arquivo .env."
        )


def error_body(code: str, message: str, details: Any = None) -> dict[str, Any]:
    err: dict[str, Any] = {"code": code, "message": message}
    if details is not None:
        err["details"] = details
    return {"error": err}


_VALIDATION_MESSAGES = {
    "missing": "campo obrigatório",
    "string_too_short": "valor muito curto",
    "string_too_long": "valor muito longo",
    "string_pattern_mismatch": "formato inválido",
    "enum": "valor inválido",
    "literal_error": "valor inválido",
    "uuid_parsing": "identificador inválido",
    "uuid_type": "identificador inválido",
    "datetime_parsing": "data/hora inválida",
    "datetime_from_date_parsing": "data/hora inválida",
    "value_error": "valor inválido",
    "json_invalid": "JSON inválido",
    "int_parsing": "número inválido",
    "bool_parsing": "valor booleano inválido",
}


def _translate(err: dict[str, Any]) -> dict[str, Any]:
    loc = [str(p) for p in err.get("loc", ()) if p not in ("body", "query", "path", "form")]
    field = ".".join(loc) or "requisição"
    base = _VALIDATION_MESSAGES.get(err.get("type", ""), "valor inválido")
    ctx = err.get("ctx") or {}
    if err.get("type") in ("enum", "literal_error") and ctx.get("expected"):
        base += f" (aceitos: {ctx['expected']})"
    if err.get("type") == "value_error" and ctx.get("error"):
        base = str(ctx["error"])
    return {"field": field, "message": base}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            error_body(exc.code, exc.message, exc.details), status_code=exc.status_code
        )

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [_translate(e) for e in exc.errors()]
        summary = "; ".join(f"{d['field']}: {d['message']}" for d in details)
        return JSONResponse(
            error_body("VALIDATION_ERROR", f"Dados inválidos — {summary}.", details),
            status_code=422,
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        mapping = {
            401: ("UNAUTHENTICATED", Unauthenticated.message),
            403: ("FORBIDDEN", Forbidden.message),
            404: ("NOT_FOUND", NotFound.message),
            405: ("METHOD_NOT_ALLOWED", "Método não permitido."),
        }
        code, message = mapping.get(exc.status_code, ("HTTP_ERROR", str(exc.detail)))
        return JSONResponse(error_body(code, message), status_code=exc.status_code)
