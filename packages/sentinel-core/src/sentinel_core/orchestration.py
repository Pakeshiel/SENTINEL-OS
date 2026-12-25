"""Multi-agent orchestration for SENTINEL-OS.

Provides the orchestration layer that coordinates multiple persistent agents
working on a shared mission. Built on top of the existing ``sentinel_core``
agent, store, and governance primitives.

Concepts:

- ``Mission`` — a named unit of work with a description and a set of tasks.
- ``Task`` — a single piece of work assigned to one agent, with a prompt and
  a status (pending/running/completed/failed/interrupted).
- ``Orchestrator`` — assigns tasks to agents, executes them, collects results,
  and records inter-agent messages on a shared message bus.

All state (missions, tasks, messages) is persisted through the local store
so orchestration is resumable and auditable.

The orchestrator does not start agents itself — it reuses ``Agent`` instances
configured by the caller (via ``Config`` + CLI). It injects a shared
``message_bus`` into each agent run so agents can read messages from other
agents and post their own.

Example::

    from sentinel_core import Config, Agent, LocalStore, GovernanceLayer, default_tools
    from sentinel_core.orchestration import Mission, Task, Orchestrator

    config = Config()
    store = LocalStore(config.store_dir)
    gov = GovernanceLayer(config.governance, store)

    agents = {
        "researcher": Agent(config=..., store=store, governance=gov, model_callback=..., tools=default_tools),
        "writer": Agent(config=..., store=store, governance=gov, model_callback=..., tools=default_tools),
    }

    mission = Mission(name="Write a report", description="Research and write a 3-page report")
    mission.add_task(Task(mission_id=mission.id, agent_name="researcher", prompt="Research the topic"))
    mission.add_task(Task(mission_id=mission.id, agent_name="writer", prompt="Write the report"))

    orch = Orchestrator(store=store, governance=gov, agents=agents, message_bus={})
    report = orch.run_mission(mission)
"""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

from .agent import Agent, AgentConfig, AgentRun
from .config import Config
from .governance import GovernanceLayer
from .store import LocalStore
from .tools import ToolRegistry


# ---------------------------------------------------------------------------
# Task status (aligned with sentinel_shared_types.EventStatus values)
# ---------------------------------------------------------------------------


class TaskStatus(str):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


# ---------------------------------------------------------------------------
# Task
# ---------------------------------------------------------------------------


@dataclass
class Task:
    """A single unit of work assigned to one agent within a mission."""

    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    mission_id: str = ""
    agent_name: str = ""
    prompt: str = ""
    status: str = TaskStatus.PENDING
    result: Optional[str] = None
    error: Optional[str] = None
    run_id: Optional[str] = None
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat() + "Z")
    completed_at: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "mission_id": self.mission_id,
            "agent_name": self.agent_name,
            "prompt": self.prompt,
            "status": self.status,
            "result": self.result,
            "error": self.error,
            "run_id": self.run_id,
            "created_at": self.created_at,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Task":
        return cls(
            id=data.get("id", uuid.uuid4().hex),
            mission_id=data.get("mission_id", ""),
            agent_name=data.get("agent_name", ""),
            prompt=data.get("prompt", ""),
            status=data.get("status", TaskStatus.PENDING),
            result=data.get("result"),
            error=data.get("error"),
            run_id=data.get("run_id"),
            created_at=data.get("created_at", ""),
            completed_at=data.get("completed_at"),
        )


# ---------------------------------------------------------------------------
# Mission
# ---------------------------------------------------------------------------


@dataclass
class Mission:
    """A named unit of work containing multiple tasks assigned to agents."""

    id: str = field(default_factory=lambda: uuid.uuid4().hex)
    name: str = ""
    description: str = ""
    status: str = TaskStatus.PENDING
    tasks: List[Task] = field(default_factory=list)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat() + "Z")
    completed_at: Optional[str] = None

    def add_task(self, task: Task) -> None:
        task.mission_id = self.id
        self.tasks.append(task)

    def get_task(self, task_id: str) -> Optional[Task]:
        for t in self.tasks:
            if t.id == task_id:
                return t
        return None

    def pending_tasks(self) -> List[Task]:
        return [t for t in self.tasks if t.status == TaskStatus.PENDING]

    def is_complete(self) -> bool:
        if not self.tasks:
            return False
        return all(t.status in (TaskStatus.COMPLETED, TaskStatus.FAILED) for t in self.tasks)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "description": self.description,
            "status": self.status,
            "tasks": [t.to_dict() for t in self.tasks],
            "created_at": self.created_at,
            "completed_at": self.completed_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Mission":
        mission = cls(
            id=data.get("id", uuid.uuid4().hex),
            name=data.get("name", ""),
            description=data.get("description", ""),
            status=data.get("status", TaskStatus.PENDING),
            created_at=data.get("created_at", ""),
            completed_at=data.get("completed_at"),
        )
        for td in data.get("tasks", []):
            mission.tasks.append(Task.from_dict(td))
        return mission


# ---------------------------------------------------------------------------
# Message bus
# ---------------------------------------------------------------------------


class MessageBus:
    """Shared inter-agent message bus backed by the local store.

    Agents post messages (``{from, to, type, payload, timestamp}``) and can
    read messages addressed to them or broadcast messages.
    """

    def __init__(self, store: LocalStore):
        self.store = store
        self._messages: List[Dict[str, Any]] = []
        self._load()

    def _key(self) -> str:
        return "orchestration:message_bus"

    def _load(self) -> None:
        data = self.store.load_memory(self._key())
        if isinstance(data, list):
            self._messages = data
        else:
            self._messages = []

    def _save(self) -> None:
        self.store.save_memory(self._key(), self._messages)

    def post(self, from_agent: str, to_agent: Optional[str], msg_type: str, payload: Any) -> None:
        msg = {
            "id": uuid.uuid4().hex,
            "from": from_agent,
            "to": to_agent,  # None means broadcast
            "type": msg_type,
            "payload": payload,
            "timestamp": datetime.now(timezone.utc).isoformat() + "Z",
        }
        self._messages.append(msg)
        self._save()

    def inbox(self, agent_name: str) -> List[Dict[str, Any]]:
        """Messages addressed to this agent plus broadcasts."""
        return [
            m for m in self._messages
            if m.get("to") is None or m.get("to") == agent_name
        ]

    def all_messages(self) -> List[Dict[str, Any]]:
        return list(self._messages)

    def clear(self) -> None:
        self._messages = []
        self._save()


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------


class Orchestrator:
    """Coordinates multiple agents on a shared mission.

    The orchestrator:
    1. Persists the mission and its tasks to the local store.
    2. For each pending task, runs the assigned agent with the task prompt,
       injecting the message bus so the agent can read/send inter-agent messages.
    3. Records task results (or errors) and updates task status.
    4. Posts task completion messages to the bus so other agents can react.
    """

    def __init__(
        self,
        store: LocalStore,
        governance: GovernanceLayer,
        agents: Dict[str, Agent],
        message_bus: Optional[MessageBus] = None,
        config: Optional[Config] = None,
    ):
        self.store = store
        self.governance = governance
        self.agents = agents
        self.message_bus = message_bus or MessageBus(store)
        self.config = config

    # ------------------------------------------------------------------
    # Mission persistence
    # ------------------------------------------------------------------
    def _mission_key(self, mission_id: str) -> str:
        return f"orchestration:mission:{mission_id}"

    def save_mission(self, mission: Mission) -> None:
        self.store.save_memory(self._mission_key(mission.id), mission.to_dict())

    def load_mission(self, mission_id: str) -> Optional[Mission]:
        data = self.store.load_memory(self._mission_key(mission_id))
        if data is None:
            return None
        return Mission.from_dict(data)

    def list_missions(self) -> List[Mission]:
        missions: List[Mission] = []
        for key in self.store.list_memory():
            if key.startswith("orchestration:mission:"):
                m = self.load_mission(key.split(":", 2)[2])
                if m is not None:
                    missions.append(m)
        missions.sort(key=lambda m: m.created_at, reverse=True)
        return missions

    # ------------------------------------------------------------------
    # Mission execution
    # ------------------------------------------------------------------
    def run_mission(self, mission: Mission, max_iterations: int = 10) -> Mission:
        """Execute all pending tasks in the mission, in order.

        Returns the updated mission with task statuses/results populated.
        """
        mission.status = TaskStatus.RUNNING
        self.save_mission(mission)

        for task in mission.tasks:
            if task.status != TaskStatus.PENDING:
                continue

            agent = self.agents.get(task.agent_name)
            if agent is None:
                task.status = TaskStatus.FAILED
                task.error = f"Agent '{task.agent_name}' not registered"
                task.completed_at = datetime.now(timezone.utc).isoformat() + "Z"
                self.save_mission(mission)
                continue

            task.status = TaskStatus.RUNNING
            self.save_mission(mission)

            # Build a run prompt that includes inbox context
            inbox = self.message_bus.inbox(task.agent_name)
            context_lines = []
            for msg in inbox[-10:]:
                context_lines.append(f"[{msg['from']} -> {msg['to'] or 'all'}] {msg['type']}: {msg['payload']}")
            context = "\n".join(context_lines)
            full_prompt = task.prompt
            if context:
                full_prompt = (
                    f"{task.prompt}\n\n---\nRecent inter-agent messages:\n{context}\n---\n"
                    "You may reply to other agents by posting a message."
                )

            try:
                run: AgentRun = agent.run(full_prompt, max_iterations=max_iterations)
                task.run_id = run.run_id
                # Extract the last assistant response as the task result
                last_response = ""
                for ev in reversed(run.events):
                    if ev.type == "assistant_response":
                        last_response = ev.payload.get("content", "")
                        break
                task.result = last_response or f"Run {run.run_id} completed (no text response)"
                task.status = TaskStatus.COMPLETED
                task.completed_at = datetime.now(timezone.utc).isoformat() + "Z"

                # Post completion message to the bus
                self.message_bus.post(
                    from_agent=task.agent_name,
                    to_agent=None,
                    msg_type="task_completed",
                    payload={
                        "task_id": task.id,
                        "mission_id": mission.id,
                        "result": task.result,
                    },
                )

            except Exception as e:  # noqa: BLE001
                task.status = TaskStatus.FAILED
                task.error = str(e)
                task.completed_at = datetime.now(timezone.utc).isoformat() + "Z"

            self.save_mission(mission)

        mission.status = TaskStatus.COMPLETED if mission.is_complete() else TaskStatus.INTERRUPTED
        mission.completed_at = datetime.now(timezone.utc).isoformat() + "Z"
        self.save_mission(mission)
        return mission

    # ------------------------------------------------------------------
    # Convenience: build a mission from a list of (agent_name, prompt)
    # ------------------------------------------------------------------
    @classmethod
    def create_mission(cls, name: str, description: str, tasks: List[Dict[str, str]]) -> Mission:
        """Create a mission from a list of {'agent_name': ..., 'prompt': ...} dicts."""
        mission = Mission(name=name, description=description)
        for td in tasks:
            mission.add_task(Task(
                mission_id=mission.id,
                agent_name=td.get("agent_name", ""),
                prompt=td.get("prompt", ""),
            ))
        return mission


__all__ = [
    "TaskStatus",
    "Task",
    "Mission",
    "MessageBus",
    "Orchestrator",
]
