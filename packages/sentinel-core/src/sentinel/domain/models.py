"""Canonical SENTINEL domain models."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from .identity import new_id, utc_now


class Device(BaseModel):
    """A physical or virtual node running SENTINEL."""

    id: str = Field(default_factory=lambda: new_id("device"))
    name: str
    platform: str
    architecture: str
    runtime: str
    capabilities: dict[str, bool] = Field(default_factory=dict)
    status: Literal["online", "offline", "degraded"] = "online"
    created_at: datetime = Field(default_factory=utc_now)
    last_seen_at: datetime = Field(default_factory=utc_now)


class Agent(BaseModel):
    """A registered intelligence provider or agent runtime."""

    id: str = Field(default_factory=lambda: new_id("agent"))
    name: str
    provider: str
    model: str | None = None
    capabilities: list[str] = Field(default_factory=list)
    status: Literal["online", "offline", "degraded"] = "offline"
    created_at: datetime = Field(default_factory=utc_now)


class Mission(BaseModel):
    """A user-defined objective consisting of one or more tasks."""

    id: str = Field(default_factory=lambda: new_id("mission"))
    name: str
    objective: str
    status: Literal[
        "draft",
        "queued",
        "running",
        "blocked",
        "completed",
        "failed",
        "cancelled",
    ] = "draft"
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Task(BaseModel):
    """An executable unit of work within a mission."""

    id: str = Field(default_factory=lambda: new_id("task"))
    mission_id: str
    name: str
    instruction: str
    status: Literal[
        "pending",
        "assigned",
        "running",
        "blocked",
        "completed",
        "failed",
        "cancelled",
    ] = "pending"
    assigned_agent_id: str | None = None
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)


class Session(BaseModel):
    """An execution context connecting an agent to a task."""

    id: str = Field(default_factory=lambda: new_id("session"))
    task_id: str
    agent_id: str
    status: Literal[
        "active",
        "completed",
        "failed",
        "terminated",
    ] = "active"
    started_at: datetime = Field(default_factory=utc_now)
    ended_at: datetime | None = None


class Event(BaseModel):
    """An immutable fact emitted by the SENTINEL event system."""

    id: str = Field(default_factory=lambda: new_id("event"))
    event_type: str
    source: str
    subject_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=utc_now)


class Memory(BaseModel):
    """A persisted unit of contextual knowledge."""

    id: str = Field(default_factory=lambda: new_id("memory"))
    content: str
    memory_type: str
    source: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)


class Artifact(BaseModel):
    """A durable output produced by a SENTINEL operation."""

    id: str = Field(default_factory=lambda: new_id("artifact"))
    name: str
    artifact_type: str
    location: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=utc_now)
