"""Configuration management for SENTINEL-OS.

Handles loading/saving project settings from pyproject.toml and the local
data directory (~/.sentinel-os by default). All state is stored locally
--- nothing is ever uploaded to a remote service without explicit consent.

Package boundary (sentinel-core):
- SentinelOSConfig + ToolPermission + GovernanceConfig Pydantic models
- Config loader (pyproject.toml [tool.sentinel-os] + local YAML overlay)
- Agent CRUD (add/remove/get agents)

Depends on sentinel-shared-types (canonical models).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from pydantic import BaseModel, Field

from sentinel_shared_types import (  # type: ignore[attr-defined]
    AgentConfig as SharedAgentConfig,
    GovernanceConfig as SharedGovernanceConfig,
    ToolPermission as SharedToolPermission,
)


class ToolPermission(SharedToolPermission):
    """Describes a single tool permission granted to an agent."""

    pass


class AgentConfig(SharedAgentConfig):
    """Configuration for a single persistent agent."""

    pass


class GovernanceConfig(SharedGovernanceConfig):
    """Human-governance settings: which actions require human approval."""

    pass


class SentinelOSConfig(BaseModel):
    """Top-level SENTINEL-OS configuration."""

    data_dir: Path = Path("~/.sentinel-os").expanduser()
    agents_dir: Path = Path("~/.sentinel-os/agents").expanduser()
    store_dir: Path = Path("~/.sentinel-os/store").expanduser()
    logs_dir: Path = Path("~/.sentinel-os/logs").expanduser()
    default_model: str = "gpt-4"
    agents: Dict[str, AgentConfig] = Field(default_factory=dict)
    governance: GovernanceConfig = Field(default_factory=GovernanceConfig)

    class Config:
        arbitrary_types_allowed = True


class Config:
    """Loads and persists SENTINEL-OS configuration.

    Configuration is read from pyproject.toml ([tool.sentinel-os]) and merged
    with a local YAML file in the data directory. Changes are written back to
    the local YAML file only --- never to pyproject.toml automatically.
    """

    def __init__(self, config_path: Optional[Path] = None):
        self.config_path = config_path if config_path is not None else Path("pyproject.toml")
        self._config = SentinelOSConfig()
        self._local_path: Optional[Path] = None
        self._load()

    def _load(self) -> None:
        # 1. Load from pyproject.toml [tool.sentinel-os] if present
        if self.config_path.exists():
            try:
                data = yaml.safe_load(self.config_path.read_text())
                tool_data = data.get("tool", {}).get("sentinel-os", {})
                if tool_data:
                    self._config = SentinelOSConfig(**tool_data)
            except Exception:
                # pyproject.toml may not exist or may be malformed; use defaults
                pass

        # 2. Overlay local YAML config from the data directory
        self._local_path = self._config.data_dir / "config.yaml"
        if self._local_path.exists():
            try:
                local_data = yaml.safe_load(self._local_path.read_text()) or {}
                merged = dict(self._config.dict())
                merged.update(local_data)
                self._config = SentinelOSConfig(**merged)
            except Exception:
                pass

        # Ensure directories exist
        for d in (
            self._config.data_dir,
            self._config.agents_dir,
            self._config.store_dir,
            self._config.logs_dir,
        ):
            d.mkdir(parents=True, exist_ok=True)

    def save(self) -> None:
        """Persist current config to the local YAML config file."""
        if self._local_path is None:
            self._local_path = self._config.data_dir / "config.yaml"
        self._local_path.parent.mkdir(parents=True, exist_ok=True)

        # Convert Path objects to strings for YAML serialization
        data = self._config.dict()
        data["data_dir"] = str(data["data_dir"])
        data["agents_dir"] = str(data["agents_dir"])
        data["store_dir"] = str(data["store_dir"])
        data["logs_dir"] = str(data["logs_dir"])
        self._local_path.write_text(yaml.safe_dump(data, sort_keys=False))

    @property
    def data_dir(self) -> Path:
        return self._config.data_dir

    @property
    def agents_dir(self) -> Path:
        return self._config.agents_dir

    @property
    def store_dir(self) -> Path:
        return self._config.store_dir

    @property
    def logs_dir(self) -> Path:
        return self._config.logs_dir

    @property
    def default_model(self) -> str:
        return self._config.default_model

    @property
    def agents(self) -> Dict[str, AgentConfig]:
        return self._config.agents

    @property
    def governance(self) -> GovernanceConfig:
        return self._config.governance

    def get_agent(self, name: str) -> Optional[AgentConfig]:
        return self._config.agents.get(name)

    def add_agent(self, agent: AgentConfig) -> None:
        self._config.agents[agent.name] = agent
        self.save()

    def remove_agent(self, name: str) -> bool:
        if name in self._config.agents:
            del self._config.agents[name]
            self.save()
            return True
        return False

    def dict(self) -> Dict[str, Any]:
        return self._config.dict()
