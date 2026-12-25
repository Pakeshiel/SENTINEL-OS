"""Event spine / envelope schema package.

Provides the persisted event envelope with `SCHEMA_VERSION = 1` (Bootstrap 018 contract),
the `PersistedEventIntegrityError` (Bootstrap 015), and envelope validation on read.

Shared with `sentinel-core` consumers via `sentinel-shared-types`.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from pydantic import BaseModel, Field

from sentinel_shared_types import Event, SCHEMA_VERSION  # type: ignore[attr-defined]


class PersistedEventIntegrityError(ValueError):
    """Raised when a reconstructed persisted event fails envelope validation.

    Bootstrap 015 contract: the spine rejects events whose schema_version
    does not match SCHEMA_VERSION.
    """

    def __init__(self, stored_version: int, expected_version: int):
        self.stored_version = stored_version
        self.expected_version = expected_version
        super().__init__(
            f"Persisted event integrity error: schema_version={stored_version}, "
            f"expected={expected_version}"
        )


class EventEnvelope(BaseModel):
    """A single persisted event with schema version metadata.

    Extra fields (e.g. agent, prompt, iteration) carried in stored JSONL
    rows are retained via extra='allow' so persisted events survive
    round-trip reconstruction without data loss.

    `payload` and `timestamp` are optional because persisted event rows
    from the agent run loop carry fields like `agent`, `prompt`, and
    `iteration` directly at the top level rather than nested under
    `payload`/`timestamp`.
    """

    type: str
    payload: Optional[Dict[str, Any]] = None
    timestamp: Optional[str] = None
    schema_version: int = Field(default=SCHEMA_VERSION)

    class Config:
        extra = "allow"
        allow_mutation = False

    def to_event(self) -> Event:
        # Event.timestamp is str (not Optional), so only pass it when set;
        # otherwise let Event's default factory generate a timestamp.
        kwargs = {
            "type": self.type,
            "payload": self.payload,
            "schema_version": self.schema_version,
        }
        if self.timestamp is not None:
            kwargs["timestamp"] = self.timestamp
        return Event(**kwargs)

    @classmethod
    def from_event(cls, event: Event) -> "EventEnvelope":
        return cls(
            type=event.type,
            payload=event.payload,
            timestamp=event.timestamp,
            schema_version=event.schema_version,
        )


def validate_envelope(envelope: EventEnvelope) -> None:
    """Validate a reconstructed persisted event envelope (Bootstrap 015/018).

    Raises PersistedEventIntegrityError if schema_version != SCHEMA_VERSION.
    """
    if envelope.schema_version != SCHEMA_VERSION:
        raise PersistedEventIntegrityError(
            stored_version=envelope.schema_version,
            expected_version=SCHEMA_VERSION,
        )


__all__ = [
    "EventEnvelope",
    "PersistedEventIntegrityError",
    "SCHEMA_VERSION",
    "validate_envelope",
]
