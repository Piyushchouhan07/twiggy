from __future__ import annotations

import logging
import os
from pathlib import Path
from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

logger = logging.getLogger(__name__)
DEV_JWT_DEFAULT = "twiggy-dev-secret-change-in-production-9f8e7d6c5b4a"


ROOT_DIR = Path(__file__).resolve().parents[2]
BACKEND_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DEFAULT_DATA_DIR = BACKEND_DATA_DIR if (BACKEND_DATA_DIR / "restaurants.json").exists() else ROOT_DIR / "data"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ROOT_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "postgresql+psycopg://twiggy:twiggy@localhost:5432/twiggy_genie"
    jwt_secret: str = DEV_JWT_DEFAULT
    jwt_expire_hours: int = 72
    gemini_api_key: str = ""
    gemini_model: str = "gemini-3.5-flash-lite"
    confirmation_ttl_seconds: int = 600
    order_sim_step_seconds: float = 12.0
    high_value_threshold_inr: int = 2000
    frontend_origin: str = "http://localhost:3000"
    data_dir: str = str(DEFAULT_DATA_DIR)
    # Loopback URL used by the Genie agent to talk to the exact same /mcp server
    mcp_internal_url: str = ""
    public_base_url: str = "http://localhost:8000"

    @model_validator(mode="after")
    def _apply_twiggy_aliases(self) -> "Settings":
        alt_gemini = (
            os.getenv("LOCAL_GEMINI_API_KEY", "").strip()
            or os.getenv("TWIGGY_GEMINI_API_KEY", "").strip()
        )
        if alt_gemini:
            self.gemini_api_key = alt_gemini
        valid_schemes = ("postgres://", "postgresql://", "postgresql+psycopg://", "sqlite://")
        for env_name in ("LOCAL_DATABASE_URL", "TWIGGY_DATABASE_URL"):
            candidate = os.getenv(env_name, "").strip()
            if candidate and "\n" not in candidate and candidate.startswith(valid_schemes):
                self.database_url = candidate
                break
        alt_jwt = os.getenv("TWIGGY_JWT_SECRET", "").strip()
        if alt_jwt:
            self.jwt_secret = alt_jwt
        if self.jwt_secret == DEV_JWT_DEFAULT and os.getenv("VERCEL"):
            logger.warning("JWT_SECRET is using the development default in a hosted environment; set JWT_SECRET.")
        return self


settings = Settings()
