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
| 11:32 | First run with the router plugin (`router_config=best`), smoke task | Completed, reward 0.0, no exception, 17 routing decisions, 1 switch down (call 6) and 1 up (call 17, empty call) | Job `2026-12-12__11-32-07`. Python 3 and PyYAML were present in the task image. Files in `evidence/first_plugin_run/`. Reward 0.0 is the same hidden-test failure as the pinned smoke run. |
| 12:00 (A via adapter, smoke task) | Config A through the adapter, to test the longer Pi retries | Install failed, agent never ran | Job `A__AbsaOSS__generate-release-notes-207__120016`. The nvm `git clone` inside the container was reset by the network (same flakiness as the first attempts). Harbor did not retry: its default retry policy skips `NonZeroAgentExitCodeError`, the type an install failure raises, so `-r 1` had no effect. `run_config.sh` also collected this errored trial and printed ok. Fixes: the adapter now retries only the install (4 attempts, removing a partial `~/.nvm` between), and `make_results.py collect` refuses an errored trial unless `--allow-error`. The folder it wrongly created in `runs/A/` was removed. |
| 12:12 (A via adapter, smoke task, retries 8) | Config A through the adapter, second try | Completed with no exception, reward 0.0, 24 agent steps (20 with token usage), but the last model call ended on an API error | Job `A__AbsaOSS__generate-release-notes-207__121240`. The install passed first time. Gemini free tier returned 15 x HTTP 503 ("high demand") and 4 x HTTP 429 (input tokens per minute, limit 250,000), which used up the 8 retries on step 24 of the 25-turn cap. Files in `evidence/a_adapter_smoke/`. Fixes: Pi retries raised to 15, and `make_results.py` now flags any run whose last call ended on an API error. |
