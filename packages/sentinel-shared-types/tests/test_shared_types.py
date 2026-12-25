"""Tests for sentinel-shared-types package (canonical models + SCHEMA_VERSION)."""

import pytest

from sentinel_shared_types import (
    SCHEMA_VERSION,
    AgentConfig,
    Artifact,
    DecisionRecord,
    Device,
    Event,
    EventStatus,
    GovernanceConfig,
    MemoryEntry,
    Mission,
    Session,
    Task,
    ToolPermission,
)


class TestSchemaVersion:
    def test_schema_version_is_one(self):
        assert SCHEMA_VERSION == 1


class TestEventStatus:
    def test_event_status_values(self):
        assert EventStatus.PENDING == "pending"
        assert EventStatus.RUNNING == "running"
        assert EventStatus.COMPLETED == "completed"
        assert EventStatus.FAILED == "failed"
        assert EventStatus.INTERRUPTED == "interrupted"


class TestToolPermission:
    def test_tool_permission_defaults(self):
        tp = ToolPermission(name="file_write")
        assert tp.name == "file_write"
        assert tp.allowed is True
        assert tp.requires_approval is False


class TestAgentConfig:
    def test_agent_config_defaults(self):
        cfg = AgentConfig(name="alice")
        assert cfg.name == "alice"
        assert cfg.model == "gpt-4"
        assert cfg.memory_enabled is True
        assert cfg.tools == []
        assert cfg.max_iterations == 10


class TestGovernanceConfig:
    def test_governance_config_defaults(self):
        cfg = GovernanceConfig()
        assert "file_write" in cfg.require_approval_for
        assert "network_request" in cfg.require_approval_for
        assert "command_exec" in cfg.require_approval_for
        assert cfg.auto_approve_low_risk is True


class TestDecisionRecord:
    def test_decision_record_fields(self):
        rec = DecisionRecord(
            action_type="file_write",
            target="/tmp/x",
            agent_name="alice",
            reason="test",
            decision="approved",
        )
        assert rec.action_type == "file_write"
        assert rec.target == "/tmp/x"
        assert rec.agent_name == "alice"
        assert rec.decision == "approved"
        assert rec.timestamp != ""


class TestMemoryEntry:
    def test_memory_entry(self):
        entry = MemoryEntry(key="foo", value={"bar": [1, 2, 3]})
        assert entry.key == "foo"
        assert entry.value == {"bar": [1, 2, 3]}
        assert entry.updated_at != ""


class TestArtifact:
    def test_artifact_defaults(self):
        art = Artifact(name="note", path="/tmp/note.txt")
        assert art.name == "note"
        assert art.path == "/tmp/note.txt"
        assert art.content_type == "text/plain"
        assert art.created_at != ""


class TestDevice:
    def test_device_fields(self):
        dev = Device(hostname="box1", platform="linux", architecture="x86_64", python_version="3.8.10")
        assert dev.hostname == "box1"
        assert dev.platform == "linux"
        assert dev.id != ""
        assert dev.online is True


class TestMission:
    def test_mission_fields(self):
        m = Mission(name="test-mission", description="desc")
        assert m.name == "test-mission"
        assert m.description == "desc"
        assert m.id != ""


class TestTask:
    def test_task_fields(self):
        m = Mission(name="m")
        t = Task(mission_id=m.id, name="task1")
        assert t.mission_id == m.id
        assert t.status == EventStatus.PENDING


class TestSession:
    def test_session_fields(self):
        s = Session(agent_name="alice", started_at="2024-01-01T00:00:00Z")
        assert s.agent_name == "alice"
        assert s.status == EventStatus.RUNNING


class TestEvent:
    def test_event_defaults_schema_version(self):
        e = Event(type="run_started", payload={"a": 1})
        assert e.schema_version == SCHEMA_VERSION == 1

    def test_event_validate_schema_version_ok(self):
        e = Event(type="x", payload={})
        e.validate_schema_version()  # should not raise

    def test_event_validate_schema_version_bad(self):
        e = Event(type="x", payload={})
        e.schema_version = 99
        with pytest.raises(ValueError, match="Rejected event schema_version 99"):
            e.validate_schema_version()


class TestAllSymbols:
    def test_all_symbols_present(self):
        import sentinel_shared_types

        for sym in sentinel_shared_types.__all__:
            assert hasattr(sentinel_shared_types, sym), f"Missing symbol: {sym}"
