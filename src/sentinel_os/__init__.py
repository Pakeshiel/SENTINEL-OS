"""SENTINEL-OS: Local-first, human-governed AI operating system for persistent agentic work."""

__version__ = "0.1.0"

from .config import Config
from .store import LocalStore
from .agent import Agent, AgentRun
from .governance import GovernanceLayer

__all__ = ["Config", "LocalStore", "Agent", "AgentRun", "GovernanceLayer"]
