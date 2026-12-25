"""Tests for SENTINEL-OS core components."""

import json
import os
import tempfile
from pathlib import Path

import pytest

from sentinel_os.agent import Agent, AgentConfig
from sentinel_os.config import Config, GovernanceConfig, ToolPermission
from sentinel_os.governance import ActionRequest, Decision, DecisionRecord, GovernanceLayer
from sentinel_os.store import LocalStore
from sentinel_os.tools import default_tools


@pytest.fixture
def tmp_store():
    with tempfile.TemporaryDirectory() as td:
        yield LocalStore(Path(td) / "store")


@pytest.fixture
def governance(tmp_store):
    cfg = GovernanceConfig(
        require_approval_for=["file_write", "network_request", "command_exec"],
        auto_approve_low_risk=True,
    )
    return GovernanceLayer(cfg, tmp_store)


def test_store_agent_state_roundtrip(tmp_store):
    tmp_store.save_agent_state("alice", {"state": {"x": 1}, "memory": {"k": "v"}})
    loaded = tmp_store.load_agent_state("alice")
    assert loaded == {"state": {"x": 1}, "memory": {"k": "v"}}


def test_store_list_agents(tmp_store):
    tmp_store.save_agent_state("alice", {"state": {}, "memory": {}})
    tmp_store.save_agent_state("bob", {"state": {}, "memory": {}})
    assert tmp_store.list_agents() == ["alice", "bob"]


def test_store_run_events(tmp_store):
    run_id = LocalStore.new_id()
    tmp_store.append_run_event(run_id, {"type": "test", "payload": {"a": 1}})
    tmp_store.append_run_event(run_id, {"type": "test", "payload": {"a": 2}})
    events = tmp_store.read_run_events(run_id)
    assert len(events) == 2
    assert events[0]["payload"]["a"] == 1
    assert events[1]["payload"]["a"] == 2


def test_store_memory(tmp_store):
    tmp_store.save_memory("foo", {"bar": [1, 2, 3]})
    assert tmp_store.load_memory("foo") == {"bar": [1, 2, 3]}
    assert "foo" in tmp_store.list_memory()


def test_governance_auto_approve_low_risk(governance):
    req = ActionRequest(action_type="memory_read", target="key1", agent_name="alice")
    assert governance.evaluate(req) == Decision.APPROVED


def test_governance_requires_approval(governance):
    req = ActionRequest(action_type="file_write", target="/tmp/x", agent_name="alice")
    assert governance.evaluate(req) == Decision.PENDING


def test_governance_record_and_list(tmp_store):
    cfg = GovernanceConfig(require_approval_for=[], auto_approve_low_risk=False)
    gov = GovernanceLayer(cfg, tmp_store)

    def approve(req):
        return Decision.APPROVED

    gov.on_pending = approve

    req = ActionRequest(action_type="file_write", target="/tmp/x", agent_name="alice")
    decision = gov.evaluate(req)
    assert decision == Decision.APPROVED

    record = DecisionRecord(
        request=req,
        decision=decision,
        approved_by="auto",
        reason="test",
    )
    gov.record_decision(record)

    decisions = gov.list_decisions(agent_name="alice")
    assert len(decisions) == 1
    assert decisions[0]["decision"] == "approved"


def test_agent_remember_recall(tmp_store):
    cfg = AgentConfig(name="alice", model="gpt-4")
    gov = GovernanceLayer(GovernanceConfig(), tmp_store)
    agent = Agent(cfg, tmp_store, gov)

    agent.remember("favorite_color", "blue")
    assert agent.recall("favorite_color") == "blue"

    # Persistence across agent instances
    agent2 = Agent(cfg, tmp_store, gov)
    assert agent2.recall("favorite_color") == "blue"


def test_agent_call_tool_denied_without_callback(tmp_store):
    cfg = AgentConfig(name="alice", model="gpt-4")
    gov = GovernanceLayer(
        GovernanceConfig(require_approval_for=["file_write"], auto_approve_low_risk=True),
        tmp_store,
    )
    agent = Agent(cfg, tmp_store, gov, tools=default_tools)

    with pytest.raises(PermissionError):
        agent.call_tool("file_write", "/tmp/secret", reason="test")


def test_agent_run_lifecycle(tmp_store):
    cfg = AgentConfig(name="alice", model="gpt-4")
    gov = GovernanceLayer(GovernanceConfig(), tmp_store)
    agent = Agent(cfg, tmp_store, gov, tools=default_tools)

    def fake_model(messages):
        return "Done."

    agent.model_callback = fake_model

    run = agent.run(prompt="say hello")
    assert run.status == "completed"
    assert run.agent_name == "alice"

    events = tmp_store.read_run_events(run.run_id)
    assert any(e["type"] == "run_started" for e in events)
    assert any(e["type"] == "run_ended" for e in events)


def test_config_add_remove_agent():
    with tempfile.TemporaryDirectory() as td:
        config = Config()
        config._config.data_dir = Path(td)
        config._config.agents_dir = Path(td) / "agents"
        config._config.store_dir = Path(td) / "store"
        config._config.logs_dir = Path(td) / "logs"
        for d in (
            config._config.data_dir,
            config._config.agents_dir,
            config._config.store_dir,
            config._config.logs_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

        cfg = AgentConfig(name="alice", model="gpt-4")
        config.add_agent(cfg)
        assert config.get_agent("alice") is not None
        assert config.remove_agent("alice") is True
        assert config.get_agent("alice") is None
        assert config.remove_agent("alice") is False


def test_tool_registry_default_tools():
    registry = default_tools
    assert registry.get("memory_read") is not None
    assert registry.get("memory_write") is not None
    assert registry.get("file_read") is not None
    assert registry.get("file_write") is not None
    assert registry.get("command_exec") is not None
    assert registry.get("network_request") is not None
    # memory_read does not require approval
    assert registry.get("memory_read").requires_approval is False
    # file_write requires approval
    assert registry.get("file_write").requires_approval is True


def test_agent_loop_with_tool_use(tmp_store):
    """End-to-end agent loop: model requests a tool, governance approves, executor runs."""
    cfg = AgentConfig(name="alice", model="gpt-4")
    gov = GovernanceLayer(GovernanceConfig(auto_approve_low_risk=True), tmp_store)

    # Auto-approve all governance requests for this test
    def auto_approve(request):
        return Decision.APPROVED

    gov.on_pending = auto_approve

    agent = Agent(cfg, tmp_store, gov, tools=default_tools)

    # Model asks to write a file, then stops
    call_count = {"n": 0}

    def model_with_tool(messages):
        call_count["n"] += 1
        if call_count["n"] == 1:
            return "I'll save that for you.\nTOOL: file_write:/tmp/sentinel_note.txt:hello from sentinel"
        return "All done."

    agent.model_callback = model_with_tool

    run = agent.run(prompt="remember this note")
    assert run.status == "completed"

    # File was written
    assert Path("/tmp/sentinel_note.txt").read_text() == "hello from sentinel"

    # Events include tool_call and tool_result
    events = tmp_store.read_run_events(run.run_id)
    types = [e["type"] for e in events]
    assert "tool_call" in types
    assert "tool_result" in types


def test_make_model_factory():
    from sentinel_os.models import make_model, OpenAIModel, AnthropicModel, LocalModel

    m = make_model("openai", model="gpt-4", api_key="sk-test")
    assert isinstance(m, OpenAIModel)

    m = make_model("anthropic", model="claude-3", api_key="sk-test")
    assert isinstance(m, AnthropicModel)

    m = make_model("local", model="llama3")
    assert isinstance(m, LocalModel)

    try:
        make_model("unknown")
        assert False, "Should have raised ValueError"
    except ValueError:
        pass
