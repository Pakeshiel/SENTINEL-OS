"""Command-line interface for SENTINEL-OS.

Usage:
    sentinel-os agent create <name> [--model <model>] [--provider <provider>] [--system-prompt <prompt>]
    sentinel-os agent list
    sentinel-os agent run <name> [--prompt <prompt>] [--interactive]
    sentinel-os store list
    sentinel-os store memory <key>
    sentinel-os governance decisions [--agent <name>]
    sentinel-os dashboard tui
"""

from __future__ import annotations

import sys
from typing import Optional

import click

from .agent import Agent, AgentConfig
from .config import Config, GovernanceConfig, ToolPermission
from .governance import Decision, GovernanceLayer
from .models import make_model
from .store import LocalStore
from .tui import run_dashboard
from .tools import default_tools


def _build_runtime(config: Config):
    store = LocalStore(config.store_dir)
    governance = GovernanceLayer(config.governance, store)
    return store, governance


@click.group()
@click.version_option(version="0.1.0a0")
def cli() -> None:
    """SENTINEL-OS: Local-first, human-governed AI operating system."""


@cli.group()
def agent() -> None:
    """Manage persistent agents."""


@agent.command("create")
@click.argument("name")
@click.option("--model", default="gpt-4", help="LLM model to use")
@click.option(
    "--provider",
    default="openai",
    help="Model provider: openai, anthropic, or local",
)
@click.option("--system-prompt", default="", help="System prompt for the agent")
@click.option("--api-key", default=None, help="API key for the model provider")
def agent_create(
    name: str,
    model: str,
    provider: str,
    system_prompt: str,
    api_key: Optional[str],
) -> None:
    """Create a new persistent agent with a model backend."""
    config = Config()
    agent_cfg = AgentConfig(
        name=name,
        model=model,
        system_prompt=system_prompt,
        tools=[
            ToolPermission(name="file_write", allowed=True, requires_approval=True),
            ToolPermission(name="network_request", allowed=True, requires_approval=True),
            ToolPermission(name="command_exec", allowed=True, requires_approval=True),
            ToolPermission(name="memory_read", allowed=True, requires_approval=False),
            ToolPermission(name="memory_write", allowed=True, requires_approval=False),
        ],
    )
    config.add_agent(agent_cfg)
    click.echo(f"Created agent '{name}' (provider={provider}, model={model})")


@agent.command("list")
def agent_list() -> None:
    """List all configured agents."""
    config = Config()
    if not config.agents:
        click.echo("No agents configured. Create one with: sentinel-os agent create <name>")
        return
    click.echo("Configured agents:")
    for name, cfg in config.agents.items():
        click.echo(f"  - {name} (model={cfg.model}, memory={'on' if cfg.memory_enabled else 'off'})")


@agent.command("run")
@click.argument("name")
@click.option("--prompt", default="", help="Initial prompt to send to the agent")
@click.option("--interactive", is_flag=True, help="Run in interactive mode")
@click.option(
    "--provider",
    default="openai",
    help="Model provider: openai, anthropic, or local",
)
@click.option("--api-key", default=None, help="API key for the model provider")
def agent_run(
    name: str,
    prompt: str,
    interactive: bool,
    provider: str,
    api_key: Optional[str],
) -> None:
    """Run an agent for one session with tool use and governance."""
    config = Config()
    agent_cfg = config.get_agent(name)
    if agent_cfg is None:
        click.echo(f"Agent '{name}' not found. Create it first: sentinel-os agent run {name}")
        sys.exit(1)

    store, governance = _build_runtime(config)

    def human_approval(request):
        click.echo(f"\n[GOVERNANCE] Agent '{name}' requests: {request.action_type} on '{request.target}'")
        click.echo(f"  Reason: {request.reason}")
        choice = click.prompt("  Approve? (y/n)", type=click.Choice(["y", "n"]))
        if choice == "y":
            return Decision.APPROVED
        return Decision.DENIED

    governance.on_pending = human_approval

    # Build the model callback
    try:
        model = make_model(provider, model=agent_cfg.model, api_key=api_key)
    except RuntimeError as e:
        click.echo(f"[ERROR] {e}")
        click.echo("Falling back to placeholder model responses.")
        model = None

    def model_callback(messages):
        if model is not None:
            return model.complete(messages)
        return f"[placeholder model response] I received: {messages[-1].get('content', '')[:80]}..."

    agent = Agent(
        config=agent_cfg,
        store=store,
        governance=governance,
        model_callback=model_callback,
        tools=default_tools,
    )

    if interactive:
        click.echo(f"Starting interactive session for agent '{name}'. Type 'exit' to quit.")
        while True:
            user_input = click.prompt("\nYou", type=str)
            if user_input.strip().lower() in ("exit", "quit"):
                break
            run = agent.run(user_input)
            click.echo(f"\n[Run {run.run_id}] completed with {len(run.events)} events")
    else:
        if not prompt:
            click.echo("Please provide a prompt: sentinel-os agent run <name> --prompt '<your prompt>'")
            sys.exit(1)

        run = agent.run(prompt)
        click.echo(f"Run {run.run_id} completed with {len(run.events)} events")

        # Print the last assistant response if any
        for event in reversed(run.events):
            if event.type == "assistant_response":
                click.echo(f"\nAgent: {event.payload.get('content', '')}")
                break


@cli.group()
def store() -> None:
    """Inspect the local store."""


@store.command("list")
def store_list() -> None:
    """List agents, runs, and memory keys in the local store."""
    config = Config()
    store = LocalStore(config.store_dir)
    click.echo("Agents:")
    for a in store.list_agents():
        click.echo(f"  - {a}")
    click.echo("Runs:")
    for r in store.list_runs():
        click.echo(f"  - {r}")
    click.echo("Memory keys:")
    for k in store.list_memory():
        click.echo(f"  - {k}")


@store.command("memory")
@click.argument("key")
def store_memory(key: str) -> None:
    """Print a memory blob by key."""
    config = Config()
    store = LocalStore(config.store_dir)
    value = store.load_memory(key)
    if value is None:
        click.echo(f"No memory found for key '{key}'")
        sys.exit(1)
    click.echo(value)


@cli.group()
def governance() -> None:
    """Inspect governance decisions."""


@governance.command("decisions")
@click.option("--agent", default=None, help="Filter by agent name")
def governance_decisions(agent: Optional[str]) -> None:
    """List recorded governance decisions."""
    config = Config()
    store = LocalStore(config.store_dir)
    governance = GovernanceLayer(config.governance, store)
    decisions = governance.list_decisions(agent_name=agent)
    if not decisions:
        click.echo("No governance decisions recorded yet.")
        return
    for d in decisions:
        click.echo(
            f"  {d['timestamp']} | {d['agent_name']} | {d['action_type']} on '{d['target']}' "
            f"-> {d['decision']} (by {d['approved_by']})"
        )


@cli.group()
def dashboard() -> None:
    """Launch dashboards."""


@dashboard.command("tui")
def dashboard_tui() -> None:
    """Launch the curses-based TUI dashboard."""
    run_dashboard()


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
