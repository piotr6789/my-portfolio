"""Application settings, loaded from environment variables and an optional .env file."""

from functools import lru_cache
from pathlib import Path

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Environment variables use the ``MYPORTFOLIO_`` prefix."""

    model_config = SettingsConfigDict(
        env_prefix="MYPORTFOLIO_", env_file=(".env", "../.env"), extra="ignore"
    )

    env: str = Field(default="dev", description="Deployment environment name")
    log_level: str = Field(default="INFO")
    log_json: bool = Field(default=True, description="JSON logs (False: console renderer)")
    data_dir: Path = Field(default=Path("data"), description="DB and raw imports live here")
    static_dir: Path = Field(
        default=Path(__file__).resolve().parents[3] / "frontend" / "static",
        description="Directory with the frontend assets (CSS, JS, fonts)",
    )
    demo_latency_ms: int = Field(
        default=350,
        ge=0,
        description="Prototype only: simulated latency of the dashboard partial, to judge loaders",
    )
    twelve_data_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("TWELVE_DATA_API_KEY", "MYPORTFOLIO_TWELVE_DATA_API_KEY"),
        description="Twelve Data key (US prices); never shown or logged",
    )
    eodhd_api_key: SecretStr | None = Field(
        default=None,
        validation_alias=AliasChoices("EODHD_API_KEY", "MYPORTFOLIO_EODHD_API_KEY"),
        description="EODHD key (Warsaw, Europe prices); never shown or logged",
    )
    auto_refresh: bool = Field(
        default=True, description="Refresh real prices in the background (real mode, needs keys)"
    )
    refresh_minutes: int = Field(
        default=60,
        ge=15,
        le=1440,
        description="How often US quotes are refreshed during the session; Europe uses double",
    )
    yahoo_history: bool = Field(
        default=False,
        description="Opt-in: fill missing price history from Yahoo Finance (unofficial, ADR-0010)",
    )
    backups: bool = Field(
        default=True, description="Write a verified backup of the real data once a day (real mode)"
    )
    backups_keep: int = Field(default=14, ge=1, le=365, description="Daily backups to keep")
    demo_mode: bool = Field(default=False, description="Use the seeded demo dataset")
    version: str = Field(default="0.1.0", description="Build version, e.g. a git SHA")


@lru_cache
def get_settings() -> Settings:
    return Settings()
