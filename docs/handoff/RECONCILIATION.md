# SENTINEL-OS Handoff Integration

This directory contains the engineering knowledge base from the
`SENTINEL-ENGINEERING-initial-handoff.zip` provided by the user on 2026-12-25.

## Critical repository discrepancy (READ FIRST)

The handoff describes a **historical multi-package implementation**
(`sentinel-core`, `sentinel-event-schema`, `sentinel-shared-types`) on branch
`feature/bootstrap-002-event-spine` at commit `2007583`, developed in
Termux/Android (Python 3.14, SQLite).

Your current local checkout on `main` is a **single-package**
`sentinel_os` implementation (Linux/Python 3.8, JSON/JSONL file store,
Click-based CLI).

**Per the handoff's own AGENTS.md: do not merge these histories by
assumption. The local checkout is authoritative for current implementation.**
Package boundaries, persistence contracts, and event schema versioning
must not be changed without explicit approval.

## What was integrated

### 1. Documentation (docs/handoff/)
All handoff files are copied verbatim into `docs/handoff/` for reference.
No code was derived from them without explicit review.

### 2. Pattern extraction
Non-conflicting patterns extracted from the handoff and adapted to the
single-package structure:

| Handoff pattern | Where extracted | Status |
|-----------------|-----------------|--------|
| `PersistedEventIntegrityError` | `src/sentinel_os/governance.py` | Added |
| `_row_to_envelope()`-style reconstruction | `src/sentinel_os/store.py` | Adapted for JSONL |
| Package-boundary architecture tests | `tests/test_architecture.py` | Added |
| Event envelope `schema_version` fixed at 1 | `src/sentinel_os/store.py` | Enforced |

### 3. Multi-package reconciliation (NOT on main)
Converting to the historical multi-package layout
(`sentinel-core`, `sentinel-event-schema`, `sentinel-shared-types`) was
done on a separate branch `feature/multi-package-reconciliation`, **not**
on `main`. This preserves the current working tree while allowing review
of the historical structure.

## Source-of-truth order (from handoff AGENTS.md)

1. Current user instruction and approval
2. Current local working tree / tests
3. User-confirmed historical records
4. This knowledge base
5. Public GitHub only after reconciliation
6. Agent inference

Never silently reconcile conflicts.
