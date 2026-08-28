"""SENTINEL command-line interface."""

from __future__ import annotations

import typer

from .capabilities import detect_capabilities
from .config import get_settings
from .device import create_device_identity
from .storage.database import database_path, initialize
from .version import VERSION

app = typer.Typer(
    name="sentinel",
    help="SENTINEL OS command-line interface.",
    no_args_is_help=True,
)


@app.command("doctor")
def doctor() -> None:
    """Inspect the local SENTINEL runtime."""

    device = create_device_identity()
    capabilities = detect_capabilities()
    runtime = device.runtime

    typer.echo("SENTINEL OS")
    typer.echo("────────────────────────────")
    typer.echo(f"Version:       {VERSION}")
    typer.echo(f"Platform:      {runtime.platform_name}")
    typer.echo(f"Architecture:  {runtime.architecture}")
    typer.echo(f"Runtime:       {runtime.runtime}")
    typer.echo("Storage:       SQLite")
    typer.echo("Node:          ONLINE")
    typer.echo("")
    typer.echo("Capabilities")

    capability_rows = {
        "filesystem": capabilities.filesystem,
        "network": capabilities.network,
        "shell": capabilities.shell,
        "python": capabilities.python,
        "containers": capabilities.containers,
    }

    for name, available in capability_rows.items():
        typer.echo(f"  {name:<12} {'✓' if available else '—'}")

    typer.echo("")
    typer.echo(f"Device ID:     {device.device_id}")
    typer.echo("")
    typer.echo("Status: READY")


@app.command("version")
def version() -> None:
    """Display the SENTINEL OS version."""

    typer.echo(VERSION)


@app.command("init")
def init() -> None:
    """Initialize the local SENTINEL node."""

    settings = get_settings()
    initialize()

    typer.echo("SENTINEL node initialized.")
    typer.echo(f"Data directory: {settings.data_dir}")
    typer.echo(f"Database:       {database_path()}")


if __name__ == "__main__":
    app()
