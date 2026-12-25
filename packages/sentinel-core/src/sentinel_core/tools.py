"""Built-in tools with executors for SENTINEL-OS agents.

Tools are actions an agent can request via `agent.call_tool()`. Each tool
has a name, a description (used when prompting the model), and an
executor that performs the action after governance approval.

Built-in tools:
- `memory_read` / `memory_write` — read/write agent long-term memory
- `file_read` / `file_write` — read/write local files
- `command_exec` — run a shell command
- `network_request` — fetch a URL

All executors run locally. High-risk tools (file_write, command_exec,
network_request) require human approval through the governance layer.

Package boundary (sentinel-core):
- Tool + ToolRegistry dataclasses/classes
- Built-in executors for memory, file, command, network
- default_registry() singleton factory

Depends on sentinel-core governance module.
"""

from __future__ import annotations

import json
import os
import subprocess
import urllib.request
import urllib.error
from pathlib import Path
from typing import Any, Callable, Dict, Optional

from .governance import ActionRequest, Decision, DecisionRecord, GovernanceLayer


class Tool:
    """A single executable tool with metadata and an executor."""

    def __init__(
        self,
        name: str,
        description: str,
        executor: Callable[[str, str], Any],
        requires_approval: bool = True,
    ):
        self.name = name
        self.description = description
        self.executor = executor
        self.requires_approval = requires_approval

    def to_dict(self) -> Dict:
        return {
            "name": self.name,
            "description": self.description,
            "requires_approval": self.requires_approval,
        }


class ToolRegistry:
    """Registry of available tools for agents.

    Agents look up tools by name and execute them through the governance
    layer. Unregistered tools raise a KeyError.
    """

    def __init__(self):
        self._tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def get(self, name: str) -> Optional[Tool]:
        return self._tools.get(name)

    def list(self) -> Dict[str, Tool]:
        return dict(self._tools)

    def descriptions(self) -> str:
        """Human-readable list of all tools (for system prompts)."""
        lines = []
        for name, tool in self._tools.items():
            approval = " (requires approval)" if tool.requires_approval else ""
            lines.append(f"  - {name}: {tool.description}{approval}")
        return "\n".join(lines)


# ----------------------------------------------------------------------
# Built-in executors
# ----------------------------------------------------------------------


def _memory_write_executor(target: str, reason: str) -> Any:
    """Write a key/value to agent memory. target is 'key:json_value'."""
    if ":" not in target:
        raise ValueError("memory_write target must be 'key:<json value>'")
    key, _, value_str = target.partition(":")
    try:
        value = json.loads(value_str)
    except json.JSONDecodeError:
        value = value_str
    # The executor signature is (target, reason); the actual storage
    # happens in Agent.call_tool via agent.remember. Here we just parse
    # and return the value so the agent can store it.
    return {"key": key.strip(), "value": value}


def _memory_read_executor(target: str, reason: str) -> Any:
    """Read a key from agent memory. target is the key name."""
    return {"key": target, "value": None}  # resolved by Agent.recall


def _file_read_executor(target: str, reason: str) -> str:
    """Read a local file and return its contents."""
    path = Path(target)
    if not path.exists():
        raise FileNotFoundError(f"File not found: {target}")
    return path.read_text()


def _file_write_executor(target: str, reason: str) -> str:
    """Write content to a local file. target is 'path:content'."""
    if ":" not in target:
        raise ValueError("file_write target must be 'path:<content>'")
    path_str, _, content = target.partition(":")
    path = Path(path_str.strip())
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return f"Wrote {len(content)} bytes to {target.split(':', 1)[0].strip()}"


def _command_exec_executor(target: str, reason: str) -> str:
    """Run a shell command and return stdout/stderr."""
    result = subprocess.run(
        target,
        shell=True,
        capture_output=True,
        text=True,
        timeout=60,
    )
    output = result.stdout
    if result.stderr:
        output += f"\n[stderr]\n{result.stderr}"
    if result.returncode != 0:
        output += f"\n[exit code: {result.returncode}]"
    return output


def _network_request_executor(target: str, reason: str) -> str:
    """Fetch a URL and return its text content."""
    req = urllib.request.Request(target, headers={"User-Agent": "SENTINEL-OS/0.1"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.URLError as e:
        raise RuntimeError(f"Network request failed: {e}")


# ----------------------------------------------------------------------
# Default registry
# ----------------------------------------------------------------------


def default_registry() -> ToolRegistry:
    """Create a registry with all built-in tools registered."""
    registry = ToolRegistry()

    registry.register(
        Tool(
            name="memory_read",
            description="Read a value from the agent's long-term memory by key.",
            executor=_memory_read_executor,
            requires_approval=False,
        )
    )
    registry.register(
        Tool(
            name="memory_write",
            description="Write a key/value pair to the agent's long-term memory. Target format: 'key:<json value>'.",
            executor=_memory_write_executor,
            requires_approval=False,
        )
    )
    registry.register(
        Tool(
            name="file_read",
            description="Read the contents of a local file. Target is the file path.",
            executor=_file_read_executor,
            requires_approval=False,
        )
    )
    registry.register(
        Tool(
            name="file_write",
            description="Write content to a local file. Target format: 'path:<content>'. Creates directories as needed.",
            executor=_file_write_executor,
            requires_approval=True,
        )
    )
    registry.register(
        Tool(
            name="command_exec",
            description="Run a shell command and return its output.",
            executor=_command_exec_executor,
            requires_approval=True,
        )
    )
    registry.register(
        Tool(
            name="network_request",
            description="Fetch a URL and return its text content.",
            executor=_network_request_executor,
            requires_approval=True,
        )
    )

    return registry


# Default singleton registry for convenience
default_tools = default_registry()
