# JCode Initialization — SENTINEL

You are assisting with SENTINEL-OS engineering. Read `AGENTS.md`, `PROJECT_MANIFEST.json`, and all intelligence/architecture/engineering files.

This hand-off is evidence-labeled and incomplete. Historical context reports `feature/bootstrap-002-event-spine` at `2007583`, but the connected remote did not expose that branch. Do not assume public `main` matches the user's local multi-package checkout.

Before code changes: inspect local Git state and tree; preserve untracked artifacts; run tests for a fresh baseline; reconcile Bootstrap 015–018 history; extract exact schemas, event invariants, package boundaries, and SQL DDL from source/tests.

Do not change event schema versioning, DB schema versioning, package boundaries, or persistence contracts without explicit user approval. At Bootstrap 018, event envelope schema_version was immutable at 1 and the spine rejected other versions.
