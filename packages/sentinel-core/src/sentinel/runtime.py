"""Runtime and platform detection."""

from __future__ import annotations

import platform
import sys
from dataclasses import dataclass


@dataclass(frozen=True)
class RuntimeInfo:
    operating_system: str
    architecture: str
    python_version: str
    runtime: str

    @property
    def platform_name(self) -> str:
        if self.operating_system == "Android":
            return "Android"
        return self.operating_system


def detect_runtime() -> RuntimeInfo:
    system = platform.system()
    machine = platform.machine()

    if "android" in sys.platform.lower() or "ANDROID_ROOT" in __import__("os").environ:
        runtime = "Termux"
        operating_system = "Android"
    elif system == "Linux":
        runtime = "native"
        operating_system = "Linux"
    elif system == "Darwin":
        runtime = "native"
        operating_system = "macOS"
    elif system == "Windows":
        runtime = "native"
        operating_system = "Windows"
    else:
        runtime = "unknown"
        operating_system = system

    return RuntimeInfo(
        operating_system=operating_system,
        architecture=machine,
        python_version=platform.python_version(),
        runtime=runtime,
    )
