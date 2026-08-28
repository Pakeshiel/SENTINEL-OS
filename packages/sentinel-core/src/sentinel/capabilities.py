"""Runtime capability detection."""

from __future__ import annotations

import shutil
from dataclasses import dataclass

from .runtime import detect_runtime


@dataclass(frozen=True)
class Capabilities:
    filesystem: bool
    network: bool
    shell: bool
    python: bool
    containers: bool


def detect_capabilities() -> Capabilities:
    runtime = detect_runtime()

    return Capabilities(
        filesystem=True,
        network=True,
        shell=True,
        python=True,
        containers=(
            runtime.operating_system != "Android"
            and shutil.which("docker") is not None
        ),
    )
