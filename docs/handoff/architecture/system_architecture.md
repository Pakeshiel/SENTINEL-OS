# System Architecture — Partial

Product-level goals: local-first; persistent across sessions; human-governed; auditable; composable.

Historical implementation signals: Python 3.14 in Termux/aarch64; Pydantic + pydantic-settings; Typer CLI; SQLite; multi-package layout; event spine; model names Device, Agent, Mission, Task, Session, Event, Memory, Artifact.

The public GitHub `main` README separately describes `Config`, `LocalStore`, `Agent`, `GovernanceLayer`, model callbacks for OpenAI/Anthropic/Ollama-compatible models, tools `memory_read`, `memory_write`, `file_read`, `file_write`, `command_exec`, `network_request`, and CLI `sentinel-os agent create/list/run`, `store list/memory`, `governance decisions`. This public README may be a different or older code lineage. Verify before assuming these symbols exist locally.
