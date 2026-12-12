# RUN LOG

One line per attempt, including failures. Kept so that retries and harness problems are visible.
Task `AbsaOSS__generate-release-notes-207` is a smoke/tuning task, not a held-out id.

| When (2026-12-12) | What | Outcome | Cause / fix |
|---|---|---|---|
| earlier (twice) | Pi pinned to Gemini, smoke task | Install failed | `git clone` of nvm inside the container: "Connection reset by peer". Network flakiness on this connection (MTU checked: 1500). Retried. |
| earlier | Pi pinned to Gemini | `Unknown provider "gemini"` | Pi's provider id is `google`. Used `-m google/gemini-3.5-flash-lite`. |
| earlier | Pi pinned to Gemini | `AgentSetupTimeoutError` after 360 s | Node and Pi install is slow here. Added `--agent-setup-timeout-multiplier 3`. |
| 11:12 | Pi pinned to Gemini, smoke task | Completed, reward 0.0, 17 calls, $0.0225 reference cost | Job `2026-12-12__11-12-59`. Files in `evidence/smoke/`. |
| later | First run with the router plugin | Harbor rejected `--ak router_config` | Harbor validates `--ak` keys against a strict schema. Fixed by declaring `router_config` and `router_engine` in the adapter's options class. |
