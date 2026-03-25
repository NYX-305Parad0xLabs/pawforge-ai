# Architecture Overview

## Control & observability
- `pawforge_ai.api` exposes the control plane described in the README: health check, provider health, `/control/*` state mutations (pause/resume/kill-switch), all workflow triggers, policy surfacing, approvals, failure/dead-letter auditing, exports, and reports.
- `/control/kill-switch` + `GLOBAL_DRY_RUN` guard outbound pushes by default; `/control/pause` is a fast circuit breaker.

## Domain models
- `WorkflowRun` / `JobExecution` persist each skill execution and link to `ApprovalRequest`/`ApprovalDecision`.
- `FailureEvent` captures typed categories (validation/authn/authz/provider rate/transient/permanent/policy denied/duplicate/dependency/manual) and feeds `DeadLetterEntry` for retry workflows.
- `IdempotentOperation` locks listing/publish operations so publishing the same asset twice never creates duplicates; printify/shopify identifiers reuse existing listings.
- `ProductIdea`, `DesignPrompt`, `DesignAsset`, `ProductListing`, `SocialPost`, and optimization artifacts continue to document the pipeline.

## Agents & orchestrator
- `ResearchAgent`, `DesignAgent`, `ProductAgent`, `SocialAgent`, `OptimizationAgent`, and `ApprovalGate` are wired in `pawforge_ai.orchestrator`. The orchestrator also scores failures, populates exports, and feeds OpenClaw artifacts that mirror the live workflows before writing them into `exports/openclaw`.
- `ProductAgent` now consults `IdempotentOperation` records when creating listings so repeated runs remain idempotent even when the provider adapters are stubbed/dry-run.

## Scheduler
- `pawforge_ai.scheduler` registers the cron jobs for daily research and weekly optimization using APScheduler. The helper `refresh_jobs()` keeps the job definitions in sync even after shutdown.

## OpenClaw exports
- `exports/openclaw/*.json` describe agents, skills, env contracts, approval/dry-run/failure workflows, and the `pawforge_openclaw_ready.json` snapshot emitted by `Orchestrator.export_openclaw()`.

## Storage
- Defaults to SQLite (`PAWFORGE_DATABASE_URL`), with `database.reset_db()` and idempotent resets provided for tests; the same models are compatible with Postgres for production upgrades.
