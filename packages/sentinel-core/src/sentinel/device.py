"""SENTINEL device identity."""

from __future__ import annotations

import hashlib
import os
import socket
from dataclasses import dataclass

from .runtime import RuntimeInfo, detect_runtime


@dataclass(frozen=True)
class DeviceIdentity:
    device_id: str
    hostname: str
    runtime: RuntimeInfo


def create_device_identity() -> DeviceIdentity:
    runtime = detect_runtime()
    hostname = socket.gethostname()

    identity_material = "|".join(
        [
            hostname,
            runtime.operating_system,
            runtime.architecture,
            os.environ.get("PREFIX", ""),
        ]
    )

    device_id = "device_" + hashlib.sha256(
        identity_material.encode("utf-8")
    ).hexdigest()[:16]

    return DeviceIdentity(
        device_id=device_id,
        hostname=hostname,
        runtime=runtime,
    )
