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

Package boundary (sentinel-core):
- AgentEvent, AgentRun dataclasses
- Agent class: lifecycle, memory (remember/recall), run loop, tool execution
- Depends on sentinel-core config/governance/store/tools and sentinel-event-schema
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
from .tools import Tool, ToolRegistry, default_tools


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
        tools: Optional[ToolRegistry] = None,
    ):
        self.config = config
        self.store = store
        self.governance = governance
        self.model_callback = model_callback  # calls the LLM; returns text
        self.tools = tools if tools is not None else ToolRegistry()
        # Register built-in tools by default so call_tool works out of the box
        if not self.tools.list():
            for name, tool in default_tools.list().items():
                self.tools.register(tool)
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

        tool = self.tools.get(tool_name)
        if tool is None:
            raise KeyError(f"Tool '{tool_name}' is not registered.")

        # Use the tool's own executor if none provided
        if executor is None:
            executor = tool.executor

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
            result = executor(target, reason)
            # Auto-persist memory_write results to agent memory
            if tool_name == "memory_write" and isinstance(result, dict):
                self.remember(result["key"], result["value"])
            return result
        return None

    # ------------------------------------------------------------------
    # Agent loop: complete -> parse tool calls -> execute -> repeat
    # ------------------------------------------------------------------
    def run(self, prompt: str, max_iterations: Optional[int] = None) -> AgentRun:
        """Execute the agent for one session.

        The agent:
        1. Starts a run (persisted as an event stream)
        2. Builds messages from system prompt + tools + user prompt
        3. Calls the model
        4. Parses any `TOOL:` calls from the response
        5. Executes governed tools, appends results, and loops
        6. Returns the final run record

        Tool call protocol: the model emits lines like
            TOOL: tool_name:target
        e.g.
            TOOL: file_write:/tmp/note.txt:hello world
        The agent executes each, records the result, and continues.
        """

        if self.model_callback is None:
            raise RuntimeError(
                f"Agent '{self.config.name}' has no model_callback configured. "
                "Set agent.model_callback to a function that calls your LLM."
            )

        max_iterations = max_iterations or self.config.max_iterations

        run = AgentRun(
            run_id=uuid.uuid4().hex,
            agent_name=self.config.name,
            started_at=datetime.now(timezone.utc).isoformat(),
        )
        self.store.append_run_event(
            run.run_id, {"type": "run_started", "agent": self.config.name, "prompt": prompt}
        )
        run.add_event("run_started", {"agent": self.config.name, "prompt": prompt})

        # Build system prompt with tool descriptions
        tool_desc = self.tools.descriptions()
        system_prompt = self.config.system_prompt
        if tool_desc:
            system_prompt += (
                "\n\nYou have access to the following tools. To use one, "
                "emit a line exactly in this format:\n"
                "TOOL: <tool_name>:<target>\n\n"
                f"{tool_desc}\n"
            )

        messages: List[Dict] = []
        if system_prompt:
            messages.append({"role": "system", "content": system_prompt})
        messages.append({"role": "user", "content": prompt})

        final_response = ""

        for iteration in range(max_iterations):
            self.store.append_run_event(
                run.run_id,
                {"type": "iteration", "iteration": iteration, "messages": messages},
            )

            response = self.model_callback(messages)
            final_response = response

            # Record the assistant's response (whether it contains tool calls or not)
            self.store.append_run_event(
                run.run_id,
                {"type": "assistant_response", "content": response, "iteration": iteration},
            )
            run.add_event("assistant_response", {"content": response, "iteration": iteration})
            messages.append({"role": "assistant", "content": response})

            # Parse TOOL: calls from the response
            tool_calls = self._parse_tool_calls(response)

            if not tool_calls:
                # No more tool calls; agent is done
                break

            # Execute each tool call
            for tool_name, target in tool_calls:
                self.store.append_run_event(
                    run.run_id,
                    {
                        "type": "tool_call",
                        "tool": tool_name,
                        "target": target,
                        "iteration": iteration,
                    },
                )
                run.add_event("tool_call", {"tool": tool_name, "target": target, "iteration": iteration})

                try:
                    # Build reason from context
                    reason = f"Iteration {iteration}: agent requested {tool_name} on {target}"
                    result = self.call_tool(tool_name, target, reason=reason)

                    # Format result for the model
                    if tool_name == "memory_read":
                        value = self.recall(target)
                        result_str = f"{target}={value}"
                    else:
                        result_str = str(result)

                    self.store.append_run_event(
                        run.run_id,
                        {
                            "type": "tool_result",
                            "tool": tool_name,
                            "target": target,
                            "result": result_str,
                        },
                    )
                    run.add_event("tool_result", {"tool": tool_name, "target": target, "result": result_str})
                    messages.append(
                        {
                            "role": "assistant",
                            "content": f"Tool result for {tool_name} on {target}: {result_str}",
                        }
                    )

                except PermissionError as e:
                    # Governance denied or pending without callback
                    self.store.append_run_event(
                        run.run_id,
                        {
                            "type": "tool_denied",
                            "tool": tool_name,
                            "target": target,
                            "reason": str(e),
                        },
                    )
                    messages.append(
                        {
                            "role": "assistant",
                            "content": f"Tool {tool_name} on {target} was denied: {e}",
                        }
                    )
                    break

                except Exception as e:
                    self.store.append_run_event(
                        run.run_id,
                        {
                            "type": "tool_error",
                            "tool": tool_name,
                            "target": target,
                            "error": str(e),
                        },
                    )
                    messages.append(
                        {
                            "role": "assistant",
                            "content": f"Tool {tool_name} on {target} errored: {e}",
                        }
                    )
                    break

        self.end_run(run, status="completed")
        return run

    def _parse_tool_calls(self, response: str) -> List[tuple]:
        """Parse TOOL: lines from a model response.

        Returns a list of (tool_name, target) tuples.
        """
        tool_calls = []
        for line in response.splitlines():
            line = line.strip()
            if line.startswith("TOOL:"):
                payload = line[len("TOOL:"):].strip()
                # Split on first colon: tool_name:target
                if ":" in payload:
                    tool_name, _, target = payload.partition(":")
                    tool_calls.append((tool_name.strip(), target.strip()))
        return tool_calls

    # ------------------------------------------------------------------
    # Run lifecycle
    # ------------------------------------------------------------------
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
