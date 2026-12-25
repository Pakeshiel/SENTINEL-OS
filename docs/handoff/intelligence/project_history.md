# Project History — Confirmed Milestones

All entries are dated historical snapshots, not assertions about today's working tree.

## Environment
- Termux path: `/data/data/com.termux/files/home/SENTINEL-OS`
- Android / Termux, `aarch64`, Python 3.14
- `sentinel-core` version `0.1.0a0`; CLI `0.1.0-alpha`
- Doctor reported SQLite storage and Node `ONLINE`
- Pydantic, pydantic-settings, Typer in tooling context
- Environment prefix `SENTINEL_`; user data directory reported as `~/.sentinel`

## Bootstrap 015 — persisted event integrity
- Focused tests: 18 passed, 45 deselected; full suite: 81 passed.
- Intended files: `packages/sentinel-core/src/sentinel/storage/__init__.py`, `spine.py`, `packages/sentinel-core/tests/test_core_models.py`.
- Added/exported `PersistedEventIntegrityError`.
- `_row_to_envelope()` validates canonical UTC persistence and admission invariants.
- A staging/corruption incident made three files zero-byte; recovered baseline from HEAD (5, 221, 1789 lines) and restored a clean index.
- Malformed untracked artifacts were explicitly to remain untouched.

## Bootstrap 016 — shared types
- Installed `sentinel-shared-types`.
- Full suite: 84 passed.
- Shared package initially contained constructor implementations only.
- Earlier `packages/shared-types` contained only `.gitkeep`; verify actual package path.

## Bootstrap 017 — package boundary enforcement
- Branch: `feature/bootstrap-002-event-spine`.
- Commit: `2007583`.
- Message: `test(architecture): enforce package boundaries`.
- Committed `packages/sentinel-core/tests/test_architecture.py` (380 lines / 12,634 bytes).
- Architecture tests: 17 passed; full suite: 101 passed; `git diff --check` clean.
- Untracked artifacts remained and were not to be cleaned.

## Bootstrap 018 — event schema baseline; no implementation authorization
- Event envelope `schema_version` defaults to and immutably enforces `1`.
- Event spine rejects other event schema versions.
- Persistence reconstructs this value.
- Database schema version is separate from event schema version.
- User stated no implementation changes were authorized at that checkpoint.

## Latest known work boundary
Available project context ends while inspecting remaining tests in `packages/sentinel-core/tests/test_core_models.py` around line 509. Exact current HEAD, dirty/staged state, latest test result, and subsequent changes are unknown. Inspect locally first.
