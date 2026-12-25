"""LocalStore: persistent, local-first key/value and event store for agents.

All data is written to disk under the SENTINEL-OS data directory. Nothing
leaves the machine. The store supports:

- Agent state (JSON) keyed by agent name
- Run logs (append-only event streams) keyed by run id
- A generic object store for arbitrary agent memory blobs

Storage format is plain JSON files so data remains human-readable and
portable --- no proprietary database lock-in.
"""

from __future__ import annotations

import json
import threading
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional


class LocalStore:
    """Thread-safe local filesystem store for agent state and memory."""

    def __init__(self, store_dir):
        self.store_dir = Path(store_dir)
        self.agents_dir = self.store_dir / "agents"
        self.runs_dir = self.store_dir / "runs"
        self.memory_dir = self.store_dir / "memory"
        self._lock = threading.RLock()

        for d in (self.store_dir, self.agents_dir, self.runs_dir, self.memory_dir):
            d.mkdir(parents=True, exist_ok=True)

    # ------------------------------------------------------------------
    # Agent state
    # ------------------------------------------------------------------
    def save_agent_state(self, agent_name: str, state: Dict[str, Any]) -> None:
        path = self.agents_dir / f"{agent_name}.json"
        with self._lock:
            path.write_text(json.dumps(state, indent=2, sort_keys=True))

    def load_agent_state(self, agent_name: str) -> Optional[Dict[str, Any]]:
        path = self.agents_dir / f"{agent_name}.json"
        if not path.exists():
            return None
        with self._lock:
            return json.loads(path.read_text())

    def list_agents(self) -> List[str]:
        with self._lock:
            return sorted(p.stem for p in self.agents_dir.glob("*.json"))

    # ------------------------------------------------------------------
    # Run logs (append-only event stream)
    # ------------------------------------------------------------------
    def append_run_event(self, run_id: str, event: Dict[str, Any]) -> None:
        path = self.runs_dir / f"{run_id}.jsonl"
        line = json.dumps(event, sort_keys=True)
        with self._lock:
            with path.open("a") as f:
                f.write(line + "\n")

    def read_run_events(self, run_id: str) -> List[Dict[str, Any]]:
        path = self.runs_dir / f"{run_id}.jsonl"
        if not path.exists():
            return []
        with self._lock:
            events = []
            for line in path.read_text().splitlines():
                line = line.strip()
                if line:
                    events.append(json.loads(line))
            return events

    def list_runs(self) -> List[str]:
        with self._lock:
            return sorted(p.stem for p in self.runs_dir.glob("*.jsonl"))

    # ------------------------------------------------------------------
    # Generic memory blobs (for agent long-term memory)
    # ------------------------------------------------------------------
    def save_memory(self, key: str, data: Any) -> None:
        path = self.memory_dir / f"{key}.json"
        with self._lock:
            path.write_text(json.dumps(data, indent=2, sort_keys=True))

    def load_memory(self, key: str) -> Any:
        path = self.memory_dir / f"{key}.json"
        if not path.exists():
            return None
        with self._lock:
            return json.loads(path.read_text())

    def list_memory(self) -> List[str]:
        with self._lock:
            return sorted(p.stem for p in self.memory_dir.glob("*.json"))

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @staticmethod
    def new_id() -> str:
        return uuid.uuid4().hex
