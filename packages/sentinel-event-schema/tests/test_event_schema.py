"""Tests for sentinel-event-schema package (EventEnvelope, PersistedEventIntegrityError, validate_envelope)."""

import pytest

from sentinel_event_schema import (
    EventEnvelope,
    PersistedEventIntegrityError,
    SCHEMA_VERSION,
    validate_envelope,
)
from sentinel_shared_types import Event


class TestSchemaVersion:
    def test_schema_version_matches_shared_types(self):
        assert SCHEMA_VERSION == 1


class TestPersistedEventIntegrityError:
    def test_is_subclass_of_value_error(self):
        assert issubclass(PersistedEventIntegrityError, ValueError)

    def test_has_stored_and_expected_version(self):
        err = PersistedEventIntegrityError(stored_version=99, expected_version=1)
        assert err.stored_version == 99
        assert err.expected_version == 1
        assert "schema_version=99" in str(err)
        assert "expected=1" in str(err)


class TestEventEnvelope:
    def test_default_schema_version(self):
        env = EventEnvelope(type="run_started")
        assert env.schema_version == SCHEMA_VERSION == 1

    def test_extra_fields_allowed(self):
        env = EventEnvelope(
            type="iteration",
            agent="alice",
            iteration=3,
            messages=[{"role": "user", "content": "hi"}],
        )
        assert env.agent == "alice"
        assert env.iteration == 3
        assert env.schema_version == 1

    def test_payload_and_timestamp_optional(self):
        env = EventEnvelope(type="tool_result")
        assert env.payload is None
        assert env.timestamp is None

    def test_from_event(self):
        event = Event(type="run_started", payload={"a": 1})
        env = EventEnvelope.from_event(event)
        assert env.type == "run_started"
        assert env.payload == {"a": 1}
        assert env.schema_version == event.schema_version

    def test_to_event(self):
        env = EventEnvelope(type="run_started", payload={"a": 1})
        event = env.to_event()
        assert isinstance(event, Event)
        assert event.type == "run_started"
        assert event.payload == {"a": 1}
        assert event.schema_version == env.schema_version

    def test_immutable(self):
        env = EventEnvelope(type="x")
        with pytest.raises(Exception):
            env.schema_version = 99


class TestValidateEnvelope:
    def test_valid_passes(self):
        env = EventEnvelope(type="x")
        validate_envelope(env)  # should not raise

    def test_bad_schema_version_raises(self):
        env = EventEnvelope(type="x", schema_version=99)
        with pytest.raises(PersistedEventIntegrityError):
            validate_envelope(env)

    def test_error_message_contains_versions(self):
        env = EventEnvelope(type="x", schema_version=42)
        with pytest.raises(PersistedEventIntegrityError, match="42"):
            validate_envelope(env)


class TestAllSymbols:
    def test_all_symbols_present(self):
        import sentinel_event_schema

        for sym in sentinel_event_schema.__all__:
            assert hasattr(sentinel_event_schema, sym), f"Missing symbol: {sym}"
