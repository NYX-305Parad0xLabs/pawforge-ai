# Runbook

1. Install dependencies, copy `.env.example` to `.env`, and ensure `GLOBAL_DRY_RUN`, `OUTBOUND_KILL_SWITCH`, and provider credentials match the stage (`local`/`dev` vs `preprod`/`prod`).
2. Initialize the schema (`python scripts/init_db.py` or `from pawforge_ai.domain import database; database.init_db()`); the runbook logs the table versions and ready state.
3. Start `uvicorn pawforge_ai.api.main:app --reload`, confirm `/health`, `/providers/health`, `/status/scheduler`, `/status/readiness`, and the control endpoints respond. The scheduler logs cron jobs and respects paused/kill-switch states.
4. Run dry-run workflows via `/workflows/*/run`. Observe `/ideas`, `/assets`, `/listings`, `/social/posts`, `/approvals`, `/failures`, `/dead-letter`, `/runs`, `/jobs`, and `/reports/optimization`. Approval decisions should persist, and the ApprovalGate remains `required` until a reviewer approves the first batch.
5. Use `/alerts` and `/alerts/summary` to detect provider auth failures, readiness blockers, scheduler hiccups, and dead-letter surges. Resolve blocking events via `/alerts/{id}/resolve` before planning a live enable attempt so the operator inbox is clean.
5. `/readiness/preflight` must report `healthy` before `/live-mode/enable?confirm=true` can flip the live flag. This is a **MANUAL STEP REQUIRED** after you verify provider readiness, scheduler health, and that failure/dead-letter counts are stable.
6. After preflight passes, call `/live-mode/enable?confirm=true`. Monitor `/status/readiness` and `/status/scheduler` to ensure `live_enabled` is true, dry-run is false, and all blockers cleared.
7. Regenerate `exports/openclaw/pawforge_openclaw_ready.json` (via `/exports/openclaw/generate`) whenever adapters, env vars, or workflows change. Back it up before releases with `scripts/backup_state.py`. Treat the file as an audit artifact that must match `Orchestrator.export_openclaw()`.
8. If failures spike, toggle `/control/kill-switch`, pause workflows, inspect `/dead-letter`, and use `/dead-letter/{id}/retry` only after fixes. Keep kill-switch engaged until you understand the cause and the failure is resolved.
