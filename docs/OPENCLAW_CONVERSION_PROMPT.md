Use the attached blueprint to seed OpenClaw:
1. Map agents → skills:
   - ResearchAgent ➜ DailyPetTrendResearch (daily cron 0 8 * * * UTC).
   - DesignAgent ➜ AIPetDesignGenerator.
   - ProductAgent ➜ PrintifyShopifyAutoLister (guarded by idempotency keys and dry-run).
   - SocialAgent ➜ MultiPlatformSocialManager.
   - OptimizationAgent ➜ WeeklyOptimizer (cron Sunday 08:00 UTC).
   - ApprovalGate ➜ OneTimeApprovalNotifier.
2. Document provider adapters as placeholders/dry-run until credentials shift automation on; link Printify/Shopify to commerce, Instagram/TikTok/Pinterest to social, Slack/email to notification channels.
3. Capture the approval workflow: first-run manual gate writes `ApprovalRequest` + `ApprovalDecision`, pauses the scheduler, then switches to conditional mode governed by `RiskPolicy` thresholds (`max_daily_listing_count`, `max_daily_post_count`, `auto_approve_if_confidence_gte`, `disallowed_content_keywords`).
4. Enumerate failure categories (validation, authentication, authorization, provider_rate_limit, provider_transient, provider_permanent, policy_denied, duplicate_operation, dependency_unavailable, manual_review_required), log them through `FailureEvent`, and surface them via `/failures` + `/dead-letter`.
5. Include idempotent operations such as `listing_publish` so Printify/Shopify calls reuse existing records when the same asset triggers twice.
6. Declare the environment contract (GLOBAL_DRY_RUN, OUTBOUND_KILL_SWITCH, PAWFORGE_DATABASE_URL) plus placeholders for provider secrets (Printify key, Shopify token, Slack webhook, approver email, image-model key). Highlight dry-run defaults before automation is enabled.
