# SENTINEL Engineering Knowledge Base

Initial hand-off baseline, 2026-12-25. This is a partial reconstruction pending reconciliation with the user's current local checkout.

Read `AGENTS.md`, `PROJECT_MANIFEST.json`, `intelligence/development_status.json`, and `intelligence/project_history.md` first.

Evidence labels: confirmed = user-confirmed or inspected source; historical = true at a dated milestone; planned = intended, not proven implemented; unverified = inspect local checkout; unknown = unavailable.

## Critical repository discrepancy
Historical development context reports a multi-package implementation (`sentinel-core`, `sentinel-event-schema`, `sentinel-shared-types`) on `feature/bootstrap-002-event-spine` at commit `2007583`. The connected GitHub repository did not expose that branch during preparation. Public `main` has a README describing a separate-looking `sentinel_os` package layout and `~/.sentinel-os`; public `feature/bootstrap-001` README spells the project `SENTINAL-OS`. Do not merge these histories by assumption. The local checkout is authoritative for current implementation.

No SQL schema is fabricated. Derive it from actual source and migrations.
