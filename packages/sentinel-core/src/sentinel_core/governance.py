"""GovernanceLayer: human-in-the-loop approval for agent actions.

SENTINEL-OS is human-governed. Certain high-risk actions (file writes,
network requests, command execution) require explicit human approval
before an agent can perform them. This layer:

- Evaluates proposed actions against governance rules
- Records approval/denial decisions durably
- Supports auto-approval of low-risk actions
- Provides a callback interface so the host can prompt the human

Package boundary (sentinel-core):
- Decision, ActionRequest, DecisionRecord dataclasses
- GovernanceLayer: evaluate/record_decision/list_decisions

Depends on sentinel-core config and store modules.
Depends on sentinel-shared-types (DecisionRecord schema via shared types).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from .config import GovernanceConfig
from .store import LocalStore


class Decision(Enum):
    APPROVED = "approved"
    DENIED = "denied"
    PENDING = "pending"


@dataclass
class ActionRequest:
    """A proposed action by an agent awaiting governance decision."""

    action_type: str          # e.g. "file_write", "network_request", "command_exec"
    target: str               # e.g. file path, URL, command string
    agent_name: str
    reason: str = ""
    metadata: Dict = field(default_factory=dict)


@dataclass
class DecisionRecord:
    """A durable record of a governance decision."""

    request: ActionRequest
    decision: Decision
    approved_by: Optional[str] = None  # human or "auto"
    reason: Optional[str] = None
    timestamp: str = ""

    def to_dict(self) -> Dict:
        import datetime

        return {
            "action_type": self.request.action_type,
            "target": self.request.target,
            "agent_name": self.request.agent_name,
            "reason": self.request.reason,
            "decision": self.decision.value,
            "approved_by": self.approved_by,
            "decision_reason": self.reason,
            "timestamp": self.timestamp or datetime.datetime.utcnow().isoformat() + "Z",
        }


class GovernanceLayer:
    """Evaluates agent actions and enforces human governance."""

    def __init__(
        self,
        config: GovernanceConfig,
        store: LocalStore,
        on_pending: Optional[Callable[[ActionRequest], Decision]] = None,
    ):
        self.config = config
        self.store = store
        self.on_pending = on_pending  # callback to prompt a human
        self._decisions_dir = Path(store.store_dir) / "governance"
        self._decisions_dir.mkdir(parents=True, exist_ok=True)

    def evaluate(self, request: ActionRequest) -> Decision:
        """Return APPROVED, DENIED, or PENDING for the given action request."""

        # Action types requiring human approval go to PENDING (awaiting callback)
        if request.action_type in self.config.require_approval_for:
            if self.on_pending is not None:
                return self.on_pending(request)
            return Decision.PENDING

        # Auto-approve low-risk actions if enabled
        if self.config.auto_approve_low_risk:
            return Decision.APPROVED

        # Default: require approval -> PENDING
        if self.on_pending is not None:
            return self.on_pending(request)
        return Decision.PENDING

    def record_decision(self, record: DecisionRecord) -> None:
        """Persist a governance decision to disk."""
        import datetime
        import json

        record.timestamp = record.timestamp or datetime.datetime.utcnow().isoformat() + "Z"
        path = self._decisions_dir / f"{record.request.agent_name}_{record.timestamp.replace(':', '-')}.json"
        path.write_text(json.dumps(record.to_dict(), indent=2, sort_keys=True))

    def list_decisions(self, agent_name: Optional[str] = None) -> List[Dict]:
        import json

        records = []
        for path in sorted(self._decisions_dir.glob("*.json")):
            data = json.loads(path.read_text())
            if agent_name is None or data.get("agent_name") == agent_name:
                records.append(data)
        return records
