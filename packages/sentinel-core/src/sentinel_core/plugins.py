"""Plugin system for SENTINEL-OS.

Provides a discoverable, loadable plugin architecture so the core system
can be extended without modifying the core source. Plugins are Python
modules/packages that expose a ``SentinelPlugin`` subclass and register
themselves via an entry-point-like manifest.

Concepts:

- ``SentinelPlugin`` — base class all plugins subclass. Defines hooks:
  ``on_load``, ``on_unload``, ``register_tools``, ``register_models``,
  ``handle_event``.
- ``PluginRegistry`` — discovers, loads, enables, and dispatches to plugins.
- ``PluginManifest`` — metadata describing a plugin (name, version, entry point).

Plugins live in a configurable ``plugins_dir`` (default
``~/.sentinel-os/plugins``). Each plugin is a directory containing a
``manifest.json`` and a Python module referenced by the manifest's
``entry`` field (e.g. ``my_plugin`` for ``my_plugin.py``).

Example manifest::

    {
        "name": "my-plugin",
        "version": "0.1.0",
        "entry": "my_plugin",
        "description": "Example plugin"
    }

Example plugin module::

    from sentinel_core.plugins import SentinelPlugin

    class MyPlugin(SentinelPlugin):
        def on_load(self):
            self.context.log("my-plugin loaded")

        def register_tools(self):
            from sentinel_core.tools import Tool
            def exec_(target, reason):
                return f"hello from {target}"
            return [Tool("my_tool", "My custom tool", exec_, requires_approval=False)]

All plugin state and discovery is local-first — nothing is downloaded or
executed without the operator explicitly placing a plugin in the plugins dir.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Dict, List, Optional

from .config import Config
from .store import LocalStore
from .tools import Tool, ToolRegistry


# ---------------------------------------------------------------------------
# Plugin manifest
# ---------------------------------------------------------------------------


@dataclass
class PluginManifest:
    """Metadata describing a plugin."""

    name: str
    version: str
    entry: str  # module name (without .py) inside the plugin dir
    description: str = ""
    enabled: bool = True
    path: Path = field(default_factory=Path)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "entry": self.entry,
            "description": self.description,
            "enabled": self.enabled,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any], path: Path) -> "PluginManifest":
        return cls(
            name=data.get("name", path.name),
            version=data.get("version", "0.1.0"),
            entry=data.get("entry", path.name),
            description=data.get("description", ""),
            enabled=data.get("enabled", True),
            path=path,
        )


# ---------------------------------------------------------------------------
# Plugin context
# ---------------------------------------------------------------------------


class PluginContext:
    """Runtime context passed to a plugin during its lifecycle.

    Gives the plugin access to the store, config, tool registry, and a
    simple logger so plugins can integrate with the host system.
    """

    def __init__(
        self,
        store: LocalStore,
        config: Config,
        tool_registry: ToolRegistry,
        plugin_dir: Path,
    ):
        self.store = store
        self.config = config
        self.tool_registry = tool_registry
        self.plugin_dir = plugin_dir
        self._logs: List[str] = []

    def log(self, message: str) -> None:
        entry = f"[plugin] {message}"
        self._logs.append(entry)
        print(entry)

    def logs(self) -> List[str]:
        return list(self._logs)


# ---------------------------------------------------------------------------
# Base plugin class
# ---------------------------------------------------------------------------


class SentinelPlugin:
    """Base class for SENTINEL-OS plugins.

    Subclass and override the hooks you need. The registry calls these at
    the appropriate lifecycle points.
    """

    name: str = "unnamed-plugin"
    version: str = "0.1.0"

    def __init__(self, context: PluginContext):
        self.context = context

    def on_load(self) -> None:
        """Called once when the plugin is loaded and enabled."""

    def on_unload(self) -> None:
        """Called once when the plugin is disabled/unloaded."""

    def register_tools(self) -> List[Tool]:
        """Return a list of :class:`sentinel_core.tools.Tool` to register."""
        return []

    def register_models(self) -> Dict[str, Any]:
        """Return a dict of model name -> model callback factory."""
        return {}

    def handle_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        """Called for each agent run event (e.g. tool_call, run_ended)."""


# ---------------------------------------------------------------------------
# Plugin registry
# ---------------------------------------------------------------------------


class PluginRegistry:
    """Discovers, loads, enables, and dispatches to plugins."""

    def __init__(self, store: LocalStore, config: Config, plugin_dir: Optional[Path] = None):
        self.store = store
        self.config = config
        self.plugin_dir = plugin_dir or config.data_dir / "plugins"
        self.plugin_dir.mkdir(parents=True, exist_ok=True)

        self.tool_registry = ToolRegistry()
        self._plugins: Dict[str, SentinelPlugin] = {}
        self._modules: Dict[str, ModuleType] = {}
        self._manifests: Dict[str, PluginManifest] = {}

        self._discover()

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------
    def _discover(self) -> None:
        """Scan plugin_dir for manifest.json files and load manifests."""
        if not self.plugin_dir.exists():
            return
        for entry in sorted(self.plugin_dir.iterdir()):
            manifest_path = entry / "manifest.json"
            if not manifest_path.is_file():
                continue
            try:
                data = json.loads(manifest_path.read_text())
                manifest = PluginManifest.from_dict(data, entry)
                self._manifests[manifest.name] = manifest
            except Exception as e:  # noqa: BLE001
                print(f"[plugin] Failed to load manifest {manifest_path}: {e}")

    def list_manifests(self) -> List[PluginManifest]:
        return list(self._manifests.values())

    # ------------------------------------------------------------------
    # Load / unload
    # ------------------------------------------------------------------
    def load_plugin(self, name: str) -> bool:
        """Load and enable a plugin by name."""
        manifest = self._manifests.get(name)
        if manifest is None:
            print(f"[plugin] Plugin '{name}' not found")
            return False
        if not manifest.enabled:
            print(f"[plugin] Plugin '{name}' is disabled")
            return False
        if name in self._plugins:
            print(f"[plugin] Plugin '{name}' already loaded")
            return True

        plugin_module_path = manifest.path / f"{manifest.entry}.py"
        if not plugin_module_path.is_file():
            print(f"[plugin] Entry module not found: {plugin_module_path}")
            return False

        try:
            spec = importlib.util.spec_from_file_location(
                f"sentinel_plugin_{name}",
                plugin_module_path,
            )
            if spec is None or spec.loader is None:
                print(f"[plugin] Could not create spec for {plugin_module_path}")
                return False
            module = importlib.util.module_from_spec(spec)
            sys.modules[f"sentinel_plugin_{name}"] = module
            spec.loader.exec_module(module)
            self._modules[name] = module

            # Find a SentinelPlugin subclass in the module
            plugin_cls = None
            for attr_name in dir(module):
                attr = getattr(module, attr_name)
                if (
                    isinstance(attr, type)
                    and issubclass(attr, SentinelPlugin)
                    and attr is not SentinelPlugin
                ):
                    plugin_cls = attr
                    break

            if plugin_cls is None:
                print(f"[plugin] No SentinelPlugin subclass found in {plugin_module_path}")
                return False

            context = PluginContext(self.store, self.config, self.tool_registry, manifest.path)
            plugin = plugin_cls(context)
            plugin.name = manifest.name
            plugin.version = manifest.version

            plugin.on_load()

            # Register tools
            for tool in plugin.register_tools():
                self.tool_registry.register(tool)

            # Register models
            for model_name, factory in plugin.register_models().items():
                self.config.add_agent  # no-op placeholder; models stored on registry
                setattr(self, f"_model_{model_name}", factory)

            self._plugins[name] = plugin
            print(f"[plugin] Loaded '{name}' v{manifest.version}")
            return True

        except Exception as e:  # noqa: BLE001
            print(f"[plugin] Failed to load '{name}': {e}")
            return False

    def unload_plugin(self, name: str) -> bool:
        """Disable and unload a plugin by name."""
        plugin = self._plugins.get(name)
        if plugin is None:
            print(f"[plugin] Plugin '{name}' not loaded")
            return False
        try:
            plugin.on_unload()
        except Exception as e:  # noqa: BLE001
            print(f"[plugin] Error during unload of '{name}': {e}")
        del self._plugins[name]
        if name in self._modules:
            del self._modules[name]
            sys.modules.pop(f"sentinel_plugin_{name}", None)
        print(f"[plugin] Unloaded '{name}'")
        return True

    def load_all(self) -> int:
        """Load all enabled, discovered plugins. Returns count loaded."""
        count = 0
        for manifest in self.list_manifests():
            if manifest.enabled and manifest.name not in self._plugins:
                if self.load_plugin(manifest.name):
                    count += 1
        return count

    # ------------------------------------------------------------------
    # Dispatch
    # ------------------------------------------------------------------
    def get_plugin(self, name: str) -> Optional[SentinelPlugin]:
        return self._plugins.get(name)

    def list_loaded(self) -> List[str]:
        return list(self._plugins.keys())

    def dispatch_event(self, event_type: str, payload: Dict[str, Any]) -> None:
        """Call ``handle_event`` on every loaded plugin."""
        for plugin in self._plugins.values():
            try:
                plugin.handle_event(event_type, payload)
            except Exception as e:  # noqa: BLE001
                print(f"[plugin] Event handler error in {plugin.name}: {e}")

    def get_tools(self) -> List[Tool]:
        """Return all tools registered by plugins (plus the base registry)."""
        return list(self.tool_registry.list().values())


__all__ = [
    "PluginManifest",
    "PluginContext",
    "SentinelPlugin",
    "PluginRegistry",
]
