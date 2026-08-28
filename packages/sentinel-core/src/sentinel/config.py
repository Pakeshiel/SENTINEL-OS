"""SENTINEL configuration management."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class SentinelSettings(BaseSettings):
    """Runtime configuration for a SENTINEL node."""

    model_config = SettingsConfigDict(
        env_prefix="SENTINEL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    environment: str = Field(default="development")
    data_dir: Path = Field(
        default=Path.home() / ".sentinel"
    )
    database_url: str = Field(
        default="sqlite:///~/.sentinel/sentinel.db"
    )
    node_name: str = Field(default="sentinel-node")
    log_level: str = Field(default="INFO")


@lru_cache
def get_settings() -> SentinelSettings:
    """Return the cached SENTINEL configuration."""

    settings = SentinelSettings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return settings
