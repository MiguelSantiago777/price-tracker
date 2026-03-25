"""
config/settings.py
──────────────────
Carrega e valida todas as configurações via variáveis de ambiente.
Usa Pydantic Settings para tipagem e validação automática.
"""

from functools import lru_cache
from pathlib import Path
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=BASE_DIR / "config" / ".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # ── Geral ──────────────────────────────────────────────
    environment: str = "development"
    log_level: str = "INFO"
    log_file: str = "logs/price_tracker.log"

    # ── Banco de Dados ────────────────────────────────────
    database_url: str = f"sqlite:///{BASE_DIR}/price_tracker.db"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    @property
    def is_postgres(self) -> bool:
        return self.database_url.startswith("postgresql")

    # ── Scraping ──────────────────────────────────────────
    scraper_headless: bool = True
    scraper_timeout: int = 30_000
    scraper_max_retries: int = 3
    scraper_delay_min: float = 2.0
    scraper_delay_max: float = 5.0
    scraper_concurrent_limit: int = 3
    scraper_user_agent_rotate: bool = True

    # ── Scheduler ─────────────────────────────────────────
    schedule_interval_hours: int = 6
    schedule_enabled: bool = True
    schedule_timezone: str = "America/Sao_Paulo"

    # ── Alertas ───────────────────────────────────────────
    alert_price_drop_threshold: float = 0.10
    alert_price_spike_threshold: float = 0.15
    alert_fake_promo_confidence: float = 0.75
    alert_lowest_ever_enabled: bool = True

    # ── Telegram ──────────────────────────────────────────
    telegram_enabled: bool = False
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None

    # ── E-mail ────────────────────────────────────────────
    email_enabled: bool = False
    email_smtp_host: str = "smtp.gmail.com"
    email_smtp_port: int = 587
    email_username: Optional[str] = None
    email_password: Optional[str] = None
    email_from: Optional[str] = None
    email_to: Optional[str] = None

    # ── Webhook ───────────────────────────────────────────
    webhook_enabled: bool = False
    webhook_url: Optional[str] = None
    webhook_secret: Optional[str] = None

    # ── API ───────────────────────────────────────────────
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_secret_key: str = "change-me-in-production"
    api_docs_enabled: bool = True

    @field_validator("environment")
    @classmethod
    def validate_env(cls, v: str) -> str:
        allowed = {"development", "production", "testing"}
        if v not in allowed:
            raise ValueError(f"environment deve ser um de: {allowed}")
        return v

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Retorna instância singleton das configurações."""
    return Settings()


settings = get_settings()
