# Provider Setup

## Commerce integrations

- **Printify adapter**: configure `PRINTIFY_API_KEY`, `PRINTIFY_SHOP_ID`, and (for live mode) `PRINTIFY_BLUEPRINT_ID`. The adapter validates credentials, checks the Printify shop endpoint, and classifies authentication, authorization, rate-limit, transient, and permanent failures before publishing.
- **Shopify Admin GraphQL**: supply `SHOPIFY_STORE_URL`, `SHOPIFY_ADMIN_TOKEN`, and optionally `SHOPIFY_API_VERSION`. GraphQL calls only execute after `/live-mode/enable` passes the readiness preflight, and user errors surface as `ProviderPermanentFailure` while server hiccups raise `ProviderTransientFailure`.

## Social integrations

- **Instagram Graph API**: populate `INSTAGRAM_USER_ID` and `INSTAGRAM_ACCESS_TOKEN`. Dry-run mode queues `SocialPost` rows and logs scheduled captions; live mode creates media containers and publishes posts via the Graph API while respecting kill-switch and pause restrictions.

## Operational plumbing

- Use `/status/readiness` to fetch provider health, scheduler status, kill-switch state, and the last preflight result.
- `/readiness/preflight` returns blocker lists; `/live-mode/enable` refuses to flip the live flag until the preflight says `healthy`.
- `/control/pause`/`resume`, `/control/kill-switch`, and scheduled jobs respect the same control state so outages or manual reviews can halt outbound work immediately.
- Run `python scripts/backup_state.py` to snapshot the local SQLite database and OpenClaw exports before rotating credentials or publishing live.
- Notification hooks (Slack/email) remain **PLACEHOLDER** until they are wired to real webhooks; senders simply log the intent today.
