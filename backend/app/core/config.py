"""Configuração da aplicação (variáveis de ambiente).

Obrigatórias: DATABASE_URL, REDIS_URL, SESSION_SECRET — sem elas a API não inicia.
Opcionais por integração: IA (GEMINI_API_KEY) e OAuth Google (4 variáveis). Sem elas a API
sobe normalmente, registra um aviso e as rotas dependentes respondem 503.
"""

from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path

from pydantic import Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger("radar.config")

BACKEND_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = BACKEND_DIR.parent

REQUIRED_VARS = ("DATABASE_URL", "REDIS_URL", "SESSION_SECRET")
OAUTH_VARS = (
    "GOOGLE_CLIENT_ID",
    "GOOGLE_CLIENT_SECRET",
    "GOOGLE_REDIRECT_URI",
    "TOKEN_ENCRYPTION_KEY",
)


class ConfigError(RuntimeError):
    """Configuração obrigatória ausente ou inválida (impede a inicialização)."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(REPO_ROOT / ".env", BACKEND_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Obrigatórias
    database_url: str = Field(min_length=1)
    redis_url: str = Field(min_length=1)
    session_secret: str = Field(min_length=1)

    # Testes
    test_database_url: str | None = None

    # Login dev
    auth_dev_mode: bool = False

    # IA
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_embedding_model: str = "gemini-embedding-001"

    # OAuth Google
    google_client_id: str | None = None
    google_client_secret: str | None = None
    google_redirect_uri: str | None = None
    token_encryption_key: str | None = None

    # Comportamento
    app_timezone: str = "America/Manaus"
    upload_dir: str = "./data/uploads"
    dedup_threshold: float = 0.90
    dedup_window_days: int = 7
    frontend_url: str = "http://localhost:3000"
    session_max_age_days: int = 14

    @field_validator(
        "gemini_api_key",
        "google_client_id",
        "google_client_secret",
        "google_redirect_uri",
        "token_encryption_key",
        "test_database_url",
        mode="before",
    )
    @classmethod
    def _blank_is_none(cls, v: object) -> object:
        if isinstance(v, str) and not v.strip():
            return None
        return v

    @property
    def ai_configured(self) -> bool:
        return bool(self.gemini_api_key)

    @property
    def oauth_configured(self) -> bool:
        return all(
            (
                self.google_client_id,
                self.google_client_secret,
                self.google_redirect_uri,
                self.token_encryption_key,
            )
        )

    @property
    def missing_oauth_vars(self) -> list[str]:
        values = {
            "GOOGLE_CLIENT_ID": self.google_client_id,
            "GOOGLE_CLIENT_SECRET": self.google_client_secret,
            "GOOGLE_REDIRECT_URI": self.google_redirect_uri,
            "TOKEN_ENCRYPTION_KEY": self.token_encryption_key,
        }
        return [k for k, v in values.items() if not v]

    @property
    def upload_path(self) -> Path:
        p = Path(self.upload_dir)
        return p if p.is_absolute() else (REPO_ROOT / p).resolve()

    @property
    def cookie_secure(self) -> bool:
        return not self.frontend_url.startswith("http://localhost")


def load_settings(**overrides: object) -> Settings:
    """Carrega as configurações, traduzindo variáveis obrigatórias ausentes para PT-BR."""
    try:
        return Settings(**overrides)  # type: ignore[arg-type]
    except ValidationError as exc:
        missing = []
        for err in exc.errors():
            field = str(err["loc"][0]).upper() if err.get("loc") else "?"
            missing.append(field)
        names = ", ".join(sorted(set(missing)))
        raise ConfigError(
            f"Configuração obrigatória ausente ou inválida: {names}. "
            f"Defina essas variáveis no arquivo .env (veja .env.example)."
        ) from exc


@lru_cache
def get_settings() -> Settings:
    return load_settings()


def integration_warnings(settings: Settings) -> list[str]:
    """Avisos em PT-BR para cada integração opcional ausente."""
    warnings: list[str] = []
    if not settings.ai_configured:
        warnings.append(
            "IA desabilitada: GEMINI_API_KEY não configurada. As capturas (Inbox Mágica) "
            "responderão 503 AI_NOT_CONFIGURED até que a variável seja definida no .env."
        )
    if not settings.oauth_configured:
        warnings.append(
            "Login com Google desabilitado: faltam "
            + ", ".join(settings.missing_oauth_vars)
            + ". O login Google e a sincronização do Classroom responderão 503 "
            "OAUTH_NOT_CONFIGURED."
        )
    if settings.auth_dev_mode:
        warnings.append("Modo de login dev ATIVO (AUTH_DEV_MODE=true). Não use em produção.")
    return warnings


def log_integration_warnings(settings: Settings) -> None:
    for msg in integration_warnings(settings):
        logger.warning(msg)
