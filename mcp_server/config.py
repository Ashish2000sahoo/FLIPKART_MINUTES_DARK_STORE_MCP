from __future__ import annotations

from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ENV_FILE = PROJECT_ROOT / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE,
        env_file_encoding="utf-8-sig",
        extra="ignore",
    )

    database_url: str
    mcp_transport: str = "http"
    mcp_host: str = "127.0.0.1"
    mcp_port: int = 8000
    log_level: str = "INFO"

    db_pool_min_size: int = 2
    db_pool_max_size: int = 10
    db_statement_timeout_ms: int = 5000
    max_sql_rows: int = 500

    jwt_secret_key: str
    jwt_algorithm: str = "HS256"


settings = Settings()  # type: ignore[call-arg]