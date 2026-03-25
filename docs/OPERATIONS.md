# Operations

## Control & readiness surface

- `/status/scheduler` returns job IDs, running flag, last event status, and the paused/kill-switch truth. Scheduled runs consult this to prove the APScheduler manager is the truth source.
- `/status/readiness` summarizes environment, live-mode flag, dry-run, kill-switch, scheduler health, provider readiness, and failure/dead-letter counts.
- `/readiness/preflight` performs the live enablement check: it validates provider credentials, scheduler activation, control-state blockers, and exports (`exports/openclaw/pawforge_openclaw_ready.json`). Live mode cannot turn on (`/live-mode/enable?confirm=true`) until this report is clean.
- `/live-mode/enable?confirm=true` is **MANUAL STEP REQUIRED**; it re-runs readiness, prevents the kill-switch from being lifted accidentally, and logs the transition before flipping live mode.
- `/live-mode` exposes the current mode, `/live-mode/enable` requires `confirm=true`, and the scheduler/backplane honor paused or kill-switch states.

## Alerts & events

- `/alerts` persists `AlertEvent` rows for provider auth failures, readiness blockers, dead-letter growth, scheduler issues, and repeated workflow failures until operators resolve them.
- `/alerts/summary` returns totals, breakdowns by severity, and pending alerts so you can identify whether a blocker needs attention before triggering live mode.
- `/alerts/{id}/resolve` clears the event once a human has investigated and verified the remediation steps.

## Guardrails

- All workflows begin in dry-run (`GLOBAL_DRY_RUN=true`), and outbound execution remains blocked until `/live-mode/enable?confirm=true` passes readiness.
- Provider adapters return `configured`, `mode`, `healthy`, `details`, and `missing_requirements` for each platform so operators can see exactly which key or token needs rotation before enabling live mode. These adapters remain **PROVIDER-CONSTRAINED** until valid credentials arrive.
- First approvals are explicit: the ApprovalGate writes `ApprovalRequest`/`ApprovalDecision` rows linked to `WorkflowRun`/`JobExecution`, and the state stays `required` until a reviewer approves.
- Failures are typed, aggregated via occurrence counts, and rerouted into dead-letters that capture reasons, retry history, and operator notes. `/dead-letter/{id}/retry` increments attempts and logs outcomes.
- Dead-letter entries now persist `failure_category`, retryability, operator hints, remediation, and UTC timestamps so `/dead-letter` surfaces typed context for faster triage.
- Idempotent operations protect listing creation (`IdempotentOperation` table) so repeated runs reuse existing listings and skip extra provider calls.

## Recovery & backups

- Use `python scripts/backup_state.py` to snapshot the SQLite database and `exports/openclaw` bundle before rotating credentials or deploying changes.
- Regenerate `exports/openclaw/pawforge_openclaw_ready.json` after provider/key updates so the file matches `Orchestrator.export_openclaw()` and the runtime snapshot in tests.
- If credentials are rotated, rerun `/readiness/preflight` before enabling live mode.
- Inspect `/dead-letter`, resolve the root cause, and rerun `/dead-letter/{id}/retry` once safe. Retry history and operator notes remain part of the audit trail.

## Diagnostics

- Structured logs (via `structlog`) include environment, dry-run/live context, control-state, and correlation IDs per workflow run.
- `/providers/health` surfaces each adapter's real health report, including configuration, mode, and any degraded status.
- `/exports/openclaw` and the static `exports/openclaw/pawforge_openclaw_ready.json` must match; we validate that with `tests/test_export_file_matches_runtime`.
