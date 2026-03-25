# OpenClaw Runtime Overview

## Agents & skills
- **ResearchAgent / DailyPetTrendResearch** (cron 0 8 * * * UTC) harvests breed trends and writes `ProductIdea` records.
- **DesignAgent / AIPetDesignGenerator** consumes ideas to emit prompts, design assets, and mockups via OpenAI/Ideogram/backups.
- **ProductAgent / PrintifyShopifyAutoLister** consults Printify and Shopify adapters, writes `PublishAttempt` logs, and maintains idempotent operations. Dry-run mode (`GLOBAL_DRY_RUN=true`) plus `/control/kill-switch` block outbound calls until live mode is explicitly confirmed.
- **SocialAgent / MultiPlatformSocialManager** queues social posts, honors pausing/kill-switch states, and delivers posts through the Instagram Graph adapter while preserving retry and failure classifications.
- **OptimizationAgent / WeeklyOptimizer** runs Sundays to create `WeeklyOptimizationReport` snapshots and captures prior winners.
- **ApprovalGate / OneTimeApprovalNotifier** writes `ApprovalRequest`/`ApprovalDecision` rows, links to workflows/jobs/policy contexts, and shifts from `required` to `conditional` once a reviewer approves the first batch.

## Failure + dead-letter modeling
- Failures are categorized into validation, authentication, authorization, provider rate-limit, provider transient, provider permanent, policy denied, duplicate operation, dependency unavailable, and manual review. Each `record_failure` writes a `FailureEvent` (including `operator_hint`, `remediation`, `first_seen`, `last_seen`, and occurrence count) and a `DeadLetterEntry` that tracks retry history, last attempt, and operator notes.
- `/failures` and `/dead-letter` expose the audit trail, while `/dead-letter/{id}/retry` reruns the skill, increments attempts, captures retry metadata, and records the outcome.

## Control plane, scheduler, and live gating
- The control plane starts in dry-run with the kill-switch on. `/control/pause`, `/control/resume`, `/control/kill-switch`, `/status/scheduler`, `/status/readiness`, `/readiness/preflight`, `/live-mode`, and `/live-mode/enable` explicitly surface mode, scheduler health, and blockers from readiness.
- `/readiness/preflight` must report `healthy` before `/live-mode/enable?confirm=true` can flip the live flag. The scheduler inspects `control_state` to skip jobs when paused or kill-switch engaged.

## Idempotent publishing
- `IdempotentOperation` rows ensure the same asset never again creates a duplicate listing. `ProductAgent` checks this table before calling provider adapters, and the export documents the allowed idempotent operations.

## OpenClaw exports
- `exports/openclaw/pawforge_openclaw_ready.json` mirrors `Orchestrator.export_openclaw()` (agents, skills, schedules, approval gate policy, providers, health, failure categories, idempotent operations, env vars, and control hints). Regenerate it via `/exports/openclaw/generate` after operational changes and back it up before releases.
- Ensure the file is committed so operators can compare it against the runtime snapshot and detect drift.
