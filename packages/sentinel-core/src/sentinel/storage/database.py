"""SQLite database foundation."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from ..config import get_settings


def database_path() -> Path:
    """Return the local SENTINEL SQLite database path."""

    settings = get_settings()

    if settings.database_url.startswith("sqlite:///"):
        raw_path = settings.database_url.removeprefix("sqlite:///")

        if raw_path.startswith("~/"):
            return Path.home() / raw_path[2:]

        return Path(raw_path)

    raise ValueError(
        "Only SQLite persistence is supported by Bootstrap 001."
    )


def connect() -> sqlite3.Connection:
    """Open a SENTINEL database connection."""

    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row

    return connection


def initialize() -> None:
    """Initialize the SENTINEL database."""

    with connect() as connection:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS system_metadata (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )

        connection.execute(
            """
            INSERT OR IGNORE INTO system_metadata (key, value)
            VALUES ('schema_version', '1')
            """
        )
