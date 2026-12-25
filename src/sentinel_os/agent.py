"""Agent: the core persistent agent abstraction for SENTINEL-OS.

An Agent has:
- A name and system prompt
- A configured model
- Persistent state (saved to LocalStore between runs)
- Long-term memory (key/value blobs)
- A list of permitted tools
- A governance layer for human-in-the-loop approval

Runs produce an append-only event log (AgentRun) so every agent session is
fully auditable and resumable.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .config import AgentConfig, Config
from .governance import ActionRequest, Decision, DecisionRecord, GovernanceLayer
from .store import LocalStore


@dataclass
class AgentEvent:
    """A single event in an agent run's append-only log."""

    type: str
    payload: Dict[str, Any]
    timestamp: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> Dict:
        return {"type": self.type, "payload": self.payload, "timestamp": self.timestamp}


@dataclass
class AgentRun:
    """Represents a single execution session of an agent."""

    run_id: str
    agent_name: str
    started_at: str
    ended_at: Optional[str] = None
    events: List[AgentEvent] = field(default_factory=list)
    status: str = "running"  # running, completed, failed, interrupted

    def add_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        self.events.append(AgentEvent(type=event_type, payload=payload))

    def to_dict(self) -> Dict:
        return {
            "run_id": self.run_id,
            "agent_name": self.agent_name,
            "started_at": self.started_at,
            "ended_at": self.ended_at,
            "events": [e.to_dict() for e in self.events],
            "status": self.status,
        }


class Agent:
    """A persistent, governable AI agent with local memory and tools."""

    def __init__(
        self,
        config: AgentConfig,
        store: LocalStore,
        governance: GovernanceLayer,
        model_callback: Optional[Callable[[List[Dict]], str]] = None,
    ):
        self.config = config
        self.store = store
        self.governance = governance
        self.model_callback = model_callback  # calls the LLM; returns text
        self.state: Dict[str, Any] = {}
        self.memory: Dict[str, Any] = {}
        self._load_state()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def _load_state(self) -> None:
        saved = self.store.load_agent_state(self.config.name)
        if saved:
            self.state = saved.get("state", {})
            self.memory = saved.get("memory", {})
        else:
            self.state = {}
            self.memory = {}

    def save_state(self) -> None:
        self.store.save_agent_state(
            self.config.name, {"state": self.state, "memory": self.memory}
        )

    # ------------------------------------------------------------------
    # Memory
    # ------------------------------------------------------------------
    def remember(self, key: str, value: Any) -> None:
        """Store a value in long-term memory (persisted to disk)."""
        self.memory[key] = value
        self.store.save_memory(f"{self.config.name}:{key}", value)
        self.save_state()

    def recall(self, key: str) -> Any:
        """Retrieve a value from long-term memory."""
        if key in self.memory:
            return self.memory[key]
        return self.store.load_memory(f"{self.config.name}:{key}")

    # ------------------------------------------------------------------
    # Tool execution (governed)
    # ------------------------------------------------------------------
    def call_tool(
        self,
        tool_name: str,
        target: str,
        reason: str = "",
        executor: Optional[Callable[[str, str], Any]] = None,
    ) -> Any:
        """Request to execute a tool, subject to governance approval.

        Args:
            tool_name: e.g. "file_write", "network_request", "command_exec"
            target: the file path, URL, or command to act on
            reason: why the agent wants to perform this action
            executor: optional callable that actually performs the action
        """

        request = ActionRequest(
            action_type=tool_name,
            target=target,
            agent_name=self.config.name,
            reason=reason,
        )

        decision = self.governance.evaluate(request)

        if decision == Decision.PENDING:
            raise PermissionError(
                f"Action '{tool_name}' on '{target}' requires human approval "
                f"but no approval callback was provided."
            )
        if decision == Decision.DENIED:
            record = DecisionRecord(
                request=request,
                decision=Decision.DENIED,
                approved_by="human",
                reason="Denied by governance layer",
            )
            self.governance.record_decision(record)
            raise PermissionError(
                f"Action '{tool_name}' on '{target}' was denied by governance."
            )

        # Approved: record and optionally execute
        record = DecisionRecord(
            request=request,
            decision=Decision.APPROVED,
            approved_by="auto" if executor else "human",
            reason="Approved by governance layer",
        )
        self.governance.record_decision(record)

        if executor is not None:
            return executor(target, reason)
        return None

    # ------------------------------------------------------------------
    # Run lifecycle
    # ------------------------------------------------------------------
    def start_run(self) -> AgentRun:
        run = AgentRun(
            run_id=uuid.uuid4().hex,
            agent_name=self.config.name,
            started_at=datetime.now(timezone.utc).isoformat(),
        )
        self.store.append_run_event(run.run_id, {"type": "run_started", "agent": self.config.name})
        return run

    def end_run(self, run: AgentRun, status: str = "completed") -> None:
        run.ended_at = datetime.now(timezone.utc).isoformat()
        run.status = status
        self.store.append_run_event(
            run.run_id, {"type": "run_ended", "status": status}
        )
        self.save_state()

    # ------------------------------------------------------------------
    # LLM interaction
    # ------------------------------------------------------------------
    def complete(self, messages: List[Dict]) -> str:
        """Call the configured model. model_callback must be set externally."""
        if self.model_callback is None:
            raise RuntimeError(
                f"Agent '{self.config.name}' has no model_callback configured. "
                "Set agent.model_callback to a function that calls your LLM."
            )
        return self.model_callback(messages)
