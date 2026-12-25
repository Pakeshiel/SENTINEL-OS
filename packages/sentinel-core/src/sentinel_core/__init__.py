"""SENTINEL-OS core package.

Contains the agent runtime, governance layer, config, store, CLI,
and built-in tools extracted from the monolithic src/sentinel_os package
into the multi-package layout described in docs/handoff/RECONCILIATION.md.

Package boundary:
- Agent lifecycle, memory (remember/recall), run loop
- Thread-safe JSON/JSONL file store for agent state, run logs, memory
- Human-in-the-loop governance with durable decision records

Depends on sentinel-shared-types (canonical models) and
sentinel-event-schema (event spine / SCHEMA_VERSION contract).
"""

from __future__ import annotations

from sentinel_shared_types import SCHEMA_VERSION  # type: ignore[attr-defined]

from .agent import Agent, AgentEvent, AgentRun
from .cli import cli, main
from .config import AgentConfig, Config, GovernanceConfig, SentinelOSConfig, ToolPermission
from .governance import ActionRequest, Decision, DecisionRecord, GovernanceLayer
from .models import AnthropicModel, LocalModel, ModelCallback, OpenAIModel, make_model
from .orchestration import Mission, MessageBus, Orchestrator, Task, TaskStatus
from .plugins import PluginContext, PluginManifest, PluginRegistry, SentinelPlugin
from .store import LocalStore
from .tui import Dashboard, run_dashboard
from .tools import Tool, ToolRegistry, default_registry, default_tools


__version__ = "0.1.0a0"

__all__ = [
    "Agent",
    "AgentEvent",
    "AgentRun",
    "ActionRequest",
    "AgentConfig",
    "Config",
    "Decision",
    "DecisionRecord",
    "GovernanceConfig",
    "GovernanceLayer",
    "LocalStore",
    "ModelCallback",
    "OpenAIModel",
    "AnthropicModel",
    "LocalModel",
    "make_model",
    "SCHEMA_VERSION",
    "SentinelOSConfig",
    "Tool",
    "ToolPermission",
    "ToolRegistry",
    "default_registry",
    "default_tools",
    "cli",
    "main",
    "Dashboard",
    "run_dashboard",
    "Mission",
    "MessageBus",
    "Orchestrator",
    "Task",
    "TaskStatus",
    "PluginContext",
    "PluginManifest",
    "PluginRegistry",
    "SentinelPlugin",
]
