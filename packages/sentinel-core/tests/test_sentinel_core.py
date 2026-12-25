"""Tests for sentinel-core package (agent, store, config, governance, models, CLI, tools)."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
import yaml

from sentinel_core import (
    Agent,
    AgentConfig,
    AgentEvent,
    AgentRun,
    Config,
    Decision,
    GovernanceConfig,
    LocalStore,
    ModelCallback,
    OpenAIModel,
    AnthropicModel,
    LocalModel,
    make_model,
    SCHEMA_VERSION,
    SentinelOSConfig,
    Tool,
    ToolPermission,
    ToolRegistry,
    default_registry,
    default_tools,
)
from sentinel_core.agent import Agent as AgentClass
from sentinel_core.config import Config as ConfigClass
from sentinel_core.governance import (
    ActionRequest,
    DecisionRecord,
    GovernanceLayer,
)
from sentinel_core.models import make_model as make_model_fn
from sentinel_core.store import LocalStore as LocalStoreClass
from sentinel_core.tools import Tool as ToolClass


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


# ---------- Store tests ----------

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


# ---------- Schema version enforcement ----------

def test_store_injects_schema_version(tmp_store):
    run_id = LocalStore.new_id()
    tmp_store.append_run_event(run_id, {"type": "test", "payload": {"a": 1}})
    events = tmp_store.read_run_events(run_id)
    assert len(events) == 1
    assert events[0]["schema_version"] == 1


def test_store_rejects_bad_schema_version(tmp_store):
    run_id = LocalStore.new_id()
    path = tmp_store.runs_dir / f"{run_id}.jsonl"
    with path.open("w") as f:
        f.write(
            json.dumps({"type": "test", "schema_version": 99}) + "\n"
        )
    with pytest.raises(Exception):
        tmp_store.read_run_events(run_id)


def test_store_rejects_missing_schema_version(tmp_store):
    run_id = LocalStore.new_id()
    path = tmp_store.runs_dir / f"{run_id}.jsonl"
    with path.open("w") as f:
        f.write(json.dumps({"type": "test"}) + "\n")
    with pytest.raises(Exception):
        tmp_store.read_run_events(run_id)


# ---------- Governance tests ----------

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


# ---------- Agent tests ----------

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

    # No approval callback provided -> PermissionError
    with pytest.raises(PermissionError):
        agent.call_tool("file_write", "/tmp/secret", reason="test")


def test_agent_run_lifecycle(tmp_store):
    cfg = AgentConfig(name="alice", model="gpt-4")
    gov = GovernanceLayer(GovernanceConfig(), tmp_store)
    agent = Agent(cfg, tmp_store, gov)

    def simple_model(messages):
        return "Done."

    agent.model_callback = simple_model
    run = agent.run("hello", max_iterations=1)
    assert run.status == "completed"
    assert run.agent_name == "alice"

    events = tmp_store.read_run_events(run.run_id)
    assert any(e["type"] == "run_started" for e in events)
    assert any(e["type"] == "run_ended" for e in events)


def test_agent_tool_call_flow(tmp_store):
    """Agent calls a tool, executor runs, result fed back."""
    cfg = AgentConfig(name="alice", model="gpt-4")
    gov = GovernanceLayer(
        GovernanceConfig(require_approval_for=[], auto_approve_low_risk=True),
        tmp_store,
    )
    agent = Agent(cfg, tmp_store, gov, tools=default_tools)

    # memory_write is auto-approved; executor returns parsed key/value
    result = agent.call_tool("memory_write", 'topic:"local-first AI"', reason="test")
    assert result == {"key": "topic", "value": "local-first AI"}
    assert agent.recall("topic") == "local-first AI"


def test_agent_loop_no_tool_calls(tmp_store):
    """Agent with a model that returns plain text ends immediately."""
    cfg = AgentConfig(name="alice", model="gpt-4")
    gov = GovernanceLayer(GovernanceConfig(), tmp_store)
    agent = Agent(cfg, tmp_store, gov)

    def simple_model(messages):
        return "The answer is 42."

    agent.model_callback = simple_model
    run = agent.run("What is the answer?", max_iterations=5)

    assert run.status == "completed"
    assistant_events = [e for e in run.events if e.type == "assistant_response"]
    assert len(assistant_events) == 1
    assert assistant_events[0].payload["content"] == "The answer is 42."


def test_agent_loop_with_tool_calls(tmp_store):
    """Agent calls a tool, gets result, then responds."""
    cfg = AgentConfig(name="alice", model="gpt-4")
    gov = GovernanceLayer(
        GovernanceConfig(require_approval_for=[], auto_approve_low_risk=True),
        tmp_store,
    )
    agent = Agent(cfg, tmp_store, gov, tools=default_tools)

    call_count = {"n": 0}

    def tool_model(messages):
        call_count["n"] += 1
        if call_count["n"] == 1:
            return "I'll write a note.\nTOOL: file_write:/tmp/note.txt:hello world"
        return "Done."

    agent.model_callback = tool_model
    run = agent.run("Write a note.", max_iterations=5)

    assert run.status == "completed"
    # File was written
    content = Path("/tmp/note.txt").read_text()
    assert content == "hello world"

    # Two assistant responses: one with tool call, one final
    assistant_events = [e for e in run.events if e.type == "assistant_response"]
    assert len(assistant_events) == 2

    # Tool result event recorded
    tool_results = [e for e in run.events if e.type == "tool_result"]
    assert len(tool_results) == 1


def test_agent_unknown_tool_raises(tmp_store):
    cfg = AgentConfig(name="alice", model="gpt-4")
    gov = GovernanceLayer(GovernanceConfig(), tmp_store)
    agent = Agent(cfg, tmp_store, gov)

    with pytest.raises(KeyError):
        agent.call_tool("nonexistent_tool", "/tmp/x")


# ---------- Model tests ----------

def test_make_model_unknown_provider():
    with pytest.raises(ValueError):
        make_model("nonexistent")


def test_openai_model_missing_package():
    # openai is not installed; should raise RuntimeError with helpful message
    model = OpenAIModel(api_key="sk-test")
    with pytest.raises(RuntimeError, match="openai package is required"):
        model.complete([{"role": "user", "content": "hi"}])


def test_anthropic_model_missing_package():
    model = AnthropicModel(api_key="sk-ant-test")
    with pytest.raises(RuntimeError, match="anthropic package is required"):
        model.complete([{"role": "user", "content": "hi"}])


def test_local_model_missing_package():
    model = LocalModel()
    with pytest.raises(RuntimeError, match="httpx package is required"):
        model.complete([{"role": "user", "content": "hi"}])


try:
    import openai  # noqa: F401
    HAS_OPENAI = True
except ImportError:
    HAS_OPENAI = False

try:
    import anthropic  # noqa: F401
    HAS_ANTHROPIC = True
except ImportError:
    HAS_ANTHROPIC = False


@patch("openai.OpenAI")
@pytest.mark.skipif(not HAS_OPENAI, reason="openai package not installed")
def test_openai_model_complete(mock_openai_class):
    mock_client = MagicMock()
    mock_openai_class.return_value = mock_client
    mock_response = MagicMock()
    mock_response.choices[0].message.content = "Hello from OpenAI"
    mock_client.chat.completions.create.return_value = mock_response

    model = OpenAIModel(api_key="sk-test", model="gpt-4")
    result = model.complete([{"role": "user", "content": "hi"}])
    assert result == "Hello from OpenAI"
    mock_client.chat.completions.create.assert_called_once()


@patch("anthropic.Anthropic")
@pytest.mark.skipif(not HAS_ANTHROPIC, reason="anthropic package not installed")
def test_anthropic_model_complete(mock_anthropic_class):
    mock_client = MagicMock()
    mock_anthropic_class.return_value = mock_client
    mock_block = MagicMock()
    mock_block.text = "Hello from Anthropic"
    mock_response = MagicMock()
    mock_response.content = [mock_block]
    mock_client.messages.create.return_value = mock_response

    model = AnthropicModel(api_key="sk-ant-test")
    result = model.complete([{"role": "user", "content": "hi"}])
    assert result == "Hello from Anthropic"
    mock_client.messages.create.assert_called_once()


# ---------- Tool registry tests ----------

def test_tool_registry_register_and_get():
    registry = ToolRegistry()
    tool = Tool(name="test_tool", description="A test tool", executor=lambda t, r: "ok")
    registry.register(tool)
    assert registry.get("test_tool") is tool
    assert registry.get("nonexistent") is None


def test_tool_registry_descriptions():
    registry = ToolRegistry()
    registry.register(Tool(name="foo", description="Foo tool", executor=lambda t, r: None))
    registry.register(Tool(name="bar", description="Bar tool", executor=lambda t, r: None))
    desc = registry.descriptions()
    assert "foo" in desc
    assert "bar" in desc


def test_default_tools_has_expected_tools():
    assert default_tools.get("memory_read") is not None
    assert default_tools.get("memory_write") is not None
    assert default_tools.get("file_read") is not None
    assert default_tools.get("file_write") is not None
    assert default_tools.get("command_exec") is not None
    assert default_tools.get("network_request") is not None


# ---------- Config tests ----------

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


# ---------- Architecture / symbol export tests ----------

def test_agent_module_exports_expected_symbols():
    from sentinel_core.agent import Agent, AgentConfig, AgentEvent, AgentRun

    assert Agent is not None
    assert AgentConfig is not None
    assert AgentEvent is not None
    assert AgentRun is not None


def test_store_module_exports_expected_symbols():
    from sentinel_core.store import LocalStore, SCHEMA_VERSION

    assert LocalStore is not None
    assert SCHEMA_VERSION == 1


def test_governance_module_exports_decision():
    from sentinel_core.governance import Decision

    assert Decision.APPROVED.value == "approved"
    assert Decision.DENIED.value == "denied"
    assert Decision.PENDING.value == "pending"


def test_models_module_exports_model_callbacks():
    from sentinel_core.models import OpenAIModel, AnthropicModel, LocalModel

    assert OpenAIModel is not None
    assert AnthropicModel is not None
    assert LocalModel is not None


def test_tools_module_exports_default_registry():
    from sentinel_core.tools import default_tools

    assert default_tools is not None
    assert default_tools.get("file_write") is not None


def test_core_schema_version_matches_shared_types():
    from sentinel_shared_types import SCHEMA_VERSION as SV

    assert SCHEMA_VERSION == SV == 1


def test_core_reexports_schema_version():
    """sentinel_core.__init__ must re-export SCHEMA_VERSION from sentinel_shared_types."""
    import sentinel_core

    assert hasattr(sentinel_core, "SCHEMA_VERSION")
    assert sentinel_core.SCHEMA_VERSION == 1
    assert "SCHEMA_VERSION" in sentinel_core.__all__


def test_model_callback_is_abstract():
    """ModelCallback.complete raises NotImplementedError by default."""
    cb = ModelCallback()
    with pytest.raises(NotImplementedError):
        cb.complete([{"role": "user", "content": "hi"}])


def test_default_registry_creates_all_tools():
    reg = default_registry()
    names = set(reg.list().keys())
    assert names == {
        "memory_read",
        "memory_write",
        "file_read",
        "file_write",
        "command_exec",
        "network_request",
    }


def test_config_defaults():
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

        assert config.default_model == "gpt-4"
        assert config.data_dir == Path(td)
        assert config.store_dir == Path(td) / "store"


def test_all_core_symbols_present():
    import sentinel_core

    for sym in sentinel_core.__all__:
        assert hasattr(sentinel_core, sym), f"Missing symbol: {sym}"


# ---------- Orchestration tests ----------

import json as _json  # noqa: E402


def _make_placeholder_agent(name, store, gov, response_text):
    from sentinel_core import Agent, AgentConfig, default_tools
    from sentinel_core.governance import Decision

    cfg = AgentConfig(name=name, system_prompt=f"You are {name}.", max_iterations=2)
    gov.on_pending = lambda req: Decision.APPROVED

    def model(messages):
        return response_text

    return Agent(cfg, store, gov, model_callback=model, tools=default_tools)


def test_orchestration_run_mission(tmp_store):
    from sentinel_core import GovernanceConfig, GovernanceLayer
    from sentinel_core.orchestration import Mission, Orchestrator, TaskStatus

    gov = GovernanceLayer(GovernanceConfig(), tmp_store)
    agents = {
        "researcher": _make_placeholder_agent(
            "researcher", tmp_store, gov, "Research findings complete."
        ),
        "writer": _make_placeholder_agent("writer", tmp_store, gov, "Report written."),
    }

    mission = Mission(
        name="Test mission",
        description="A test mission",
    )
    # Build tasks properly
    mission.tasks = []
    from sentinel_core.orchestration import Task

    mission.tasks.append(
        Task(mission_id=mission.id, agent_name="researcher", prompt="Research")
    )
    mission.tasks.append(
        Task(mission_id=mission.id, agent_name="writer", prompt="Write report")
    )

    orch = Orchestrator(store=tmp_store, governance=gov, agents=agents)
    result = orch.run_mission(mission)

    assert result.status == TaskStatus.COMPLETED
    assert all(t.status == TaskStatus.COMPLETED for t in result.tasks)
    assert result.tasks[0].result == "Research findings complete."
    assert result.tasks[1].result == "Report written."


def test_orchestration_mission_persistence(tmp_store):
    from sentinel_core import GovernanceConfig, GovernanceLayer
    from sentinel_core.orchestration import Mission, Orchestrator, Task, TaskStatus

    gov = GovernanceLayer(GovernanceConfig(), tmp_store)
    agents = {
        "researcher": _make_placeholder_agent("researcher", tmp_store, gov, "done"),
    }

    mission = Mission(name="Persist test", tasks=[
        Task(mission_id="x", agent_name="researcher", prompt="p")
    ])
    mission.tasks[0].mission_id = mission.id

    orch = Orchestrator(store=tmp_store, governance=gov, agents=agents)
    orch.save_mission(mission)

    loaded = orch.load_mission(mission.id)
    assert loaded is not None
    assert loaded.name == "Persist test"
    assert len(loaded.tasks) == 1

    missions = orch.list_missions()
    assert len(missions) == 1


def test_orchestration_message_bus(tmp_store):
    from sentinel_core.orchestration import MessageBus

    bus = MessageBus(tmp_store)
    bus.post("alice", None, "broadcast", {"msg": "hello all"})
    bus.post("alice", "bob", "direct", {"msg": "hi bob"})

    assert len(bus.inbox("bob")) == 2  # broadcast + direct
    assert len(bus.inbox("carol")) == 1  # broadcast only
    assert len(bus.all_messages()) == 2


# ---------- Plugin system tests ----------

def test_plugin_registry_discover_and_load(tmp_store):
    import tempfile
    from pathlib import Path

    from sentinel_core import Config, PluginManifest, PluginRegistry, SentinelPlugin
    from sentinel_core.tools import Tool

    with tempfile.TemporaryDirectory() as td:
        plugin_dir = Path(td) / "plugins"
        plugin_dir.mkdir()
        plugin_pkg = plugin_dir / "test-plugin"
        plugin_pkg.mkdir()

        manifest = {
            "name": "test-plugin",
            "version": "0.1.0",
            "entry": "test_plugin",
            "description": "Test plugin",
            "enabled": True,
        }
        (plugin_pkg / "manifest.json").write_text(_json.dumps(manifest))

        plugin_code = '''
from sentinel_core.plugins import SentinelPlugin
from sentinel_core.tools import Tool

class TestPlugin(SentinelPlugin):
    def on_load(self):
        self.context.log("test-plugin loaded")

    def register_tools(self):
        def exec_(target, reason):
            return f"plugin result for {target}"
        return [Tool("plugin_tool", "A plugin tool", exec_, requires_approval=False)]

    def handle_event(self, event_type, payload):
        self.context.log(f"event: {event_type}")
'''
        (plugin_pkg / "test_plugin.py").write_text(plugin_code)

        config = Config()
        config._config.data_dir = Path(td)
        config._config.store_dir = Path(td) / "store"
        config._config.agents_dir = Path(td) / "agents"
        config._config.logs_dir = Path(td) / "logs"
        for d in (
            config._config.data_dir,
            config._config.store_dir,
            config._config.agents_dir,
            config._config.logs_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

        registry = PluginRegistry(
            store=tmp_store, config=config, plugin_dir=plugin_dir
        )

        manifests = registry.list_manifests()
        assert len(manifests) == 1
        assert manifests[0].name == "test-plugin"

        assert registry.load_plugin("test-plugin") is True
        assert "test-plugin" in registry.list_loaded()

        tools = registry.get_tools()
        tool_names = [t.name for t in tools]
        assert "plugin_tool" in tool_names

        registry.dispatch_event("tool_call", {"tool": "plugin_tool"})
        registry.unload_plugin("test-plugin")
        assert "test-plugin" not in registry.list_loaded()


# ---------- Model error handling / streaming tests ----------

def test_model_error_and_retry():
    from sentinel_core.models import ModelError, retry_on_error

    calls = {"n": 0}

    @retry_on_error(max_retries=3, delay=0.01)
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ModelError("retry me")
        return "ok"

    assert flaky() == "ok"
    assert calls["n"] == 3


def test_model_callback_stream_fallback():
    from sentinel_core.models import ModelCallback

    cb = ModelCallback()
    cb.complete = lambda messages: "complete response"
    chunks = list(cb.stream_complete([{"role": "user", "content": "hi"}]))
    assert chunks == ["complete response"]
