from functools import lru_cache
from typing import Literal

try:
    from pydantic_settings import BaseSettings, SettingsConfigDict
except Exception:  # pragma: no cover

    from pydantic import BaseModel as BaseSettings

    def SettingsConfigDict(**kwargs):  # type: ignore[misc]
        return kwargs


ModelMode = Literal["auto", "live", "replay", "fake"]
DataMode = Literal["live", "offline", "auto"]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Optional; runtime uses an in-memory store by default (no external DB required).
    database_url: str = "sqlite+aiosqlite:///./data/redline.db"
    openrouter_api_key: str | None = None
    hf_token: str | None = None
    openrouter_model_plan_a: str = ""
    openrouter_model_plan_b: str = ""
    openrouter_model_plan_c: str = ""
    openrouter_model_plan_d: str = ""
    openrouter_model_plan_e: str = ""
    model_mode: ModelMode = "auto"
    data_mode: DataMode = "auto"
    sec_user_agent: str = "Redline Final Project contact@example.com"
    sec_catalog_cache_ttl_hours: int = 24
    live_lookback_months: int = 18
    smtp_host: str = "localhost"
    smtp_port: int = 1025
    embeddings_enabled: bool = True
    # Comma-separated string to avoid pydantic-settings JSON decoding of list env vars
    cors_origins: str = "http://localhost:5173"
    demo_auto_approve: bool = False
    google_service_account_json: str | None = None
    data_dir: str = "data"

    @property
    def cors_origin_list(self) -> list[str]:
        return [x.strip() for x in self.cors_origins.split(",") if x.strip()]

    @property
    def live_data_enabled(self) -> bool:
        """Customer live analysis requires a declared SEC user-agent."""
        ua = (self.sec_user_agent or "").strip()
        if not ua or "example.com" in ua.lower() and "contact@" in ua.lower():
            # Template UA is allowed for demos; still counts as configured.
            return bool(ua)
        return bool(ua)

    @property
    def live_models_configured(self) -> bool:
        return bool(self.openrouter_api_key) or bool(self.hf_token)


@lru_cache
def get_settings() -> Settings:
    return Settings()
