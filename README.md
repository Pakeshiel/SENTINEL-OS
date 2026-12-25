# SENTINEL-OS

Local-first, human-governed AI operating system for persistent agentic work.

## What is this?

SENTINEL-OS is a platform for building AI agents that:

- **Run locally** — all state, memory, and logs live on your machine (`~/.sentinel-os`). Nothing is uploaded to a remote service without your explicit consent.
- **Persist across sessions** — agents remember what they were doing between runs. State and memory are saved to disk after every action.
- **Are human-governed** — high-risk actions (file writes, network requests, command execution) require your explicit approval before an agent can perform them. Every decision is recorded durably for audit.
- **Are composable** — agents have configurable tools, models, system prompts, and long-term memory.

## Project status

Early development. Core scaffolding is in place:

- `Config` — local configuration (pyproject.toml + `~/.sentinel-os/config.yaml`)
- `LocalStore` — persistent, thread-safe JSON/JSONL filesystem store for agent state, run logs, and memory
- `Agent` — persistent agent with memory (remember/recall), governed tool calls, and run lifecycle
- `GovernanceLayer` — human-in-the-loop approval with durable decision records
- CLI — `sentinel-os agent create/list/run`, `sentinel-os store list/memory`, `sentinel-os governance decisions`

## Installation

```bash
pip install -e .
```

This installs the `sentinel-os` CLI command.

## Quick start

```bash
# Create a persistent agent
sentinel-os agent create researcher --model gpt-4

# List your agents
sentinel-os agent list

# Run an agent (governance prompts you for approval of high-risk actions)
sentinel-os agent run researcher --prompt "Summarize the latest papers on local LLMs"

# Inspect the local store
sentinel-os store list
sentinel-os store memory researcher:last_prompt

# Review governance decisions
sentinel-os governance decisions
```

## Programmatic usage

```python
from sentinel_os import Config, LocalStore, GovernanceLayer, Agent, AgentConfig

config = Config()
store = LocalStore(config.store_dir)
governance = GovernanceLayer(config.governance, store)

# Hook up human approval
def on_approval(request):
    print(f"Approve {request.action_type} on {request.target}? (y/n)")
    return input().strip().lower() == "y"
governance.on_pending = on_approval

# Create an agent
agent_cfg = AgentConfig(name="researcher", model="gpt-4")
agent = Agent(agent_cfg, store, governance)

# Persistent memory
agent.remember("topic", "local-first AI")
print(agent.recall("topic"))  # -> "local-first AI"

# Governed tool call
result = agent.call_tool("file_write", "/tmp/note.txt", reason="save findings")

# Run lifecycle
run = agent.start_run()
# ... do work ...
agent.end_run(run, status="completed")
```

## Roadmap

- [x] Core scaffolding (config, store, agent, governance, CLI)
- [ ] Real LLM model callbacks (OpenAI, Anthropic, local models)
- [ ] Built-in tools (file system, shell, web fetch) with executors
- [ ] Multi-agent orchestration and messaging
- [ ] TUI dashboard for agent monitoring and governance approvals
- [ ] Plugin system for community tools

## License

MIT
