"""Application configuration powered by Pydantic Settings."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

# Resolve repo root: apps/api/app/core/config.py -> repo root
REPO_ROOT = Path(__file__).resolve().parents[4]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    app_name: str = "Twiggy Genie API"
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Database
    database_url: str = "postgresql+asyncpg://twiggy:twiggy@localhost:5432/twiggy_genie"
    database_url_sync: str = "postgresql://twiggy:twiggy@localhost:5432/twiggy_genie"

    # Auth
    jwt_secret: str = "change-me-to-a-strong-random-secret-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    # Demo user seeded by scripts/seed.py
    demo_user_email: str = "demo@twiggy.local"
    demo_user_password: str = "twiggy-demo-pass"

    # Commerce & guardrails
    confirmation_ttl_seconds: int = 300
    high_value_threshold_inr: int = 2000
    delivery_speed_kmh: float = 20.0
    order_sim_step_seconds: float = 10.0

    # LLM provider
    llm_provider: str = "gemini"  # gemini | groq | openrouter
    llm_model: str = "gemini-2.5-flash"

    gemini_api_key: str = ""
    groq_api_key: str = ""
    groq_base_url: str = "https://api.groq.com/openai/v1"
    openrouter_api_key: str = ""
    openrouter_base_url: str = "https://openrouter.ai/api/v1"

    # Checkpointer backend: postgres | memory
    checkpointer_backend: str = "postgres"

    # Dataset
    dataset_dir: str = "data/twiggy_genie_v1"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_dataset_dir(self) -> Path:
        candidate = Path(self.dataset_dir)
        if candidate.is_absolute():
            return candidate
        return REPO_ROOT / candidate


@lru_cache
def get_settings() -> Settings:
    return Settings()
