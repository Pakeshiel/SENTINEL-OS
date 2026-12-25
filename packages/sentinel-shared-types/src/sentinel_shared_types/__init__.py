"""Shared types for SENTINEL-OS.

Contains the canonical Pydantic models used across packages:
Device, Agent, Mission, Task, Session, Event, Memory, Artifact.

Per Bootstrap 016: shared package initially contained constructor
implementations only.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field

SCHEMA_VERSION = 1
"""Canonical event schema version (Bootstrap 018 contract).

The event spine rejects any envelope whose schema_version != SCHEMA_VERSION.
"""


class EventStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


class ToolPermission(BaseModel):
    name: str
    allowed: bool = True
    requires_approval: bool = False


class AgentConfig(BaseModel):
    name: str
    model: str = "gpt-4"
    system_prompt: str = ""
    memory_enabled: bool = True
    tools: List[ToolPermission] = Field(default_factory=list)
    max_iterations: int = 10


class GovernanceConfig(BaseModel):
    require_approval_for: List[str] = Field(
        default_factory=lambda: ["file_write", "network_request", "command_exec"]
    )
    auto_approve_low_risk: bool = True


class DecisionRecord(BaseModel):
    action_type: str
    target: str
    agent_name: str
    reason: str
    decision: str
    approved_by: Optional[str] = None
    decision_reason: Optional[str] = None
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat() + "Z"
    )


class MemoryEntry(BaseModel):
    key: str
    value: Any
    updated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat() + "Z"
    )


class Artifact(BaseModel):
    name: str
    path: str
    content_type: str = "text/plain"
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat() + "Z"
    )


class Device(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    hostname: str
    platform: str
    architecture: str
    python_version: str
    online: bool = True
    seen_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat() + "Z"
    )


class Mission(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    name: str
    description: str = ""
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat() + "Z"
    )


class Task(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    mission_id: str
    name: str
    description: str = ""
    status: EventStatus = EventStatus.PENDING
    created_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat() + "Z"
    )


class Session(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    agent_name: str
    started_at: str
    ended_at: Optional[str] = None
    status: EventStatus = EventStatus.RUNNING


class Event(BaseModel):
    """Event envelope admitted to and reconstructed from the event spine.

    Per Bootstrap 018: schema_version defaults to 1 and is immutable.
    The spine rejects other versions.
    """

    type: str
    payload: Dict[str, Any]
    timestamp: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat() + "Z"
    )
    schema_version: int = Field(default=1)

    class Config:
        # Prevent mutation of schema_version after construction
        allow_mutation = True

    def validate_schema_version(self) -> None:
        if self.schema_version != 1:
            raise ValueError(
                f"Rejected event schema_version {self.schema_version}; expected 1"
            )


__all__ = [
    "SCHEMA_VERSION",
    "EventStatus",
    "ToolPermission",
    "AgentConfig",
    "GovernanceConfig",
    "DecisionRecord",
    "MemoryEntry",
    "Artifact",
    "Device",
    "Mission",
    "Task",
    "Session",
    "Event",
]
