# SENTINEL-OS

Local-first, human-governed AI operating system for persistent agentic work.

## What is this?

SENTINEL-OS is a platform for building AI agents that:

- **Run locally** — all state, memory, and logs live on your machine (`~/.sentinel-os`). Nothing is uploaded to a remote service without your explicit consent.
- **Persist across sessions** — agents remember what they were doing between runs. State and memory are saved to disk after every action.
- **Are human-governed** — high-risk actions (file writes, network requests, command execution) require your explicit approval before an agent can perform them. Every decision is recorded durably for audit.
- **Are composable** — agents have configurable tools, models, system prompts, and long-term memory.

## Features

- **`Config`** — local configuration (pyproject.toml + `~/.sentinel-os/config.yaml`)
- **`LocalStore`** — persistent, thread-safe JSON/JSONL filesystem store for agent state, run logs, and memory
- **`Agent`** — persistent agent with memory (remember/recall), governed tool calls, and an agent loop that calls a model, parses `TOOL:` calls, executes them, and iterates
- **`GovernanceLayer`** — human-in-the-loop approval with durable decision records
- **`models`** — pluggable LLM callbacks: OpenAI, Anthropic, and local (Ollama-compatible)
- **`tools`** — built-in tools with executors: memory_read/write, file_read/write, command_exec, network_request
- **CLI** — `sentinel-os agent create/list/run`, `store list/memory`, `governance decisions`

## Installation

```bash
pip install -e .
```

This installs the `sentinel-os` CLI command.

## Quick start

```bash
# Create a persistent agent
sentinel-os agent create researcher --model gpt-4 --provider openai --api-key sk-...

# List your agents
sentinel-os agent list

# Run an agent (governance prompts you for approval of high-risk actions)
sentinel-os agent run researcher --prompt "Read /tmp/notes.txt and summarize it"

# Run interactively
sentinel-os agent run researcher --interactive

# Inspect the local store
sentinel-os store list
sentinel-os store memory researcher:last_prompt

# Review governance decisions
sentinel-os governance decisions
```

## Programmatic usage

```python
from sentinel_os import Config, LocalStore, GovernanceLayer, Agent, AgentConfig, make_model, default_tools

config = Config()
store = LocalStore(config.store_dir)
governance = GovernanceLayer(config.governance, store)

# Hook up human approval
def on_approval(request):
    print(f"Approve {request.action_type} on {request.target}? (y/n)")
    return input().strip().lower() == "y"
governance.on_pending = on_approval

# Wire up a real model
model = make_model("openai", model="gpt-4", api_key="sk-...")

# Create an agent with tools
agent_cfg = AgentConfig(name="researcher", model="gpt-4")
agent = Agent(agent_cfg, store, governance, model_callback=model.complete, tools=default_tools)

# Run the agent loop (calls model, executes tools, iterates)
run = agent.run("Read /tmp/notes.txt and write a summary to /tmp/summary.txt")
print(f"Run {run.run_id} completed with {len(run.events)} events")
```

## Tool protocol

Agents emit tool calls in their model responses using this format:

```
TOOL: <tool_name>:<target>
```

Example:
```
TOOL: file_write:/tmp/summary.txt:This is the summary content.
```

Available tools: `memory_read`, `memory_write`, `file_read`, `file_write`, `command_exec`, `network_request`.

## Roadmap

- [x] Core scaffolding (config, store, agent, governance, CLI)
- [x] Real LLM model callbacks (OpenAI, Anthropic, local models)
- [x] Built-in tools (file system, shell, web fetch) with executors
- [ ] Multi-agent orchestration and messaging
- [ ] TUI dashboard for agent monitoring and governance approvals
- [ ] Plugin system for community tools

## License

MIT
