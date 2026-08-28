"""Canonical SENTINEL identity primitives."""

from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4


def new_id(prefix: str) -> str:
    """Generate a canonical SENTINEL identifier."""

    return f"{prefix}_{uuid4().hex}"


def utc_now() -> datetime:
    """Return the current UTC timestamp."""

    return datetime.now(timezone.utc)
