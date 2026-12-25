# SENTINEL Agent Instructions

## Startup
1. Read this file, `PROJECT_MANIFEST.json`, all `intelligence/` and `architecture/` files.
2. Inspect local checkout: `pwd`; `git status --short --branch`; `git log -n 20 --oneline --decorate`; `git branch -avv`; `git remote -v`; inspect repository tree.
3. Reconcile local HEAD and tree against this historical hand-off before editing.
4. Run tests to establish a fresh baseline.

## Source-of-truth order
Current user instruction and approval > current local working tree/tests > user-confirmed historical records > this knowledge base > public GitHub only after reconciliation > agent inference. Never silently reconcile conflicts.

## Safety / Git
- Preserve malformed, untracked, ignored, and unexplained artifacts.
- Never run `git clean`, broad `rm`, destructive reset/checkout, stash-drop, or equivalents without explicit authorization.
- Never stage broadly (`git add .` / `git add -A`) unless explicitly authorized. Stage only reviewed paths.
- Before edits capture status, HEAD, and relevant source.
- Inspect `git diff`, `git diff --cached`, and run `git diff --check`.
- Do not rewrite history or overwrite local work from remote without approval.

## Engineering
- Make the smallest coherent change.
- Preserve package boundaries and dependency direction.
- Treat tests as executable architecture contracts.
- Add regression tests for fixed defects.
- Do not invent models, fields, migrations, SQL, APIs, or invariants.
- Do not change event schema version, DB schema version, public APIs, or persistence contracts without explicit approval.
- Separate implemented behavior from proposals and roadmap items.

## Report every task
Baseline branch/HEAD/status; root cause and evidence; exact files changed; tests and exact results; remaining risks; staging/commit state. Do not commit unless asked.

## Historical critical invariant
At Bootstrap 018 baseline (2026-11-01), event envelope `schema_version` defaulted to and immutably enforced `1`; the event spine rejected other versions; persistence reconstructed it; database schema version was separate. No implementation changes were authorized at that historical checkpoint. Recheck current user instructions.
