# FAILURES

Every failure of the plugin that I saw (section 1), and every failure from providers and tools that touches a prediction (section 2), each with the run it was seen in. Section 3 scores `PREDICTIONS.md` (unchanged since the interim) against what happened. Harness and network problems that never reached a model call (install resets, the sigma67 task-cache failure, VPN) are in `runs/RUNLOG.md`.

## 1. Failures of the plugin

| # | What happened | Where seen | Cause | Predicted scenario? |
|---|---|---|---|---|
| P1 | After the router stepped **up** from Nemotron to Gemini, Gemini rejected the request with HTTP 400 "missing a thought_signature" and the session ended. **Fixed before the held-out runs** (placeholder signature in the shim); the fix held on every later switch back to Gemini (6 step-ups in the held-out Best runs, 0 signature errors). | `evidence/first_plugin_run/gemini_400_thought_signature.txt`; fix seen working in `evidence/best_demo/` and `traces/Best__*.jsonl` | Gemini 3 wants a signature on every tool call in the history; calls made by Nemotron have none. | No |
| P2 | The cost estimator was **30% low overall** on the held-out Best runs: estimated $0.3807 against $0.4960 reported over 171 calls. Single calls missed by up to 8.8x, and only 76 of 171 were within 0.8 to 1.25 of the reported cost. | `evidence/estimate_vs_reported.md`, from `traces/Best__*.jsonl` (`estimate_check`) | The estimator cannot see the next tool output, so a call that follows a large file read or test dump carries many uncached tokens it did not count; and Gemini cached little on small early prompts while the estimator assumed a warm cache. | Nearest: `copperline-meter-cached-blind` (a cost record disagreeing with the bill), but the cause differs: usage was read correctly (section 3), the **estimate** was wrong |
| P3 | **Step-ups priced far above staying.** One step-up was priced 11x staying and returned no tokens (first run); in the held-out Best runs all 6 step-ups were priced about 11x staying (switch $0.0057 to $0.0185 against $0.0005 to $0.0017), and 4 of them were engine-advised (E1), not forced by a failure signal. All 6 step-downs were priced cheaper than staying (0.5x to 0.9x). | `evidence/first_plugin_run/trace.jsonl` decision 16; `evidence/estimate_vs_reported.md` | Rule E1 lets a confident step-up through and N1 holds only moves **down**. The rules engine's weights are hand-set and untuned. | No |
| P4 | **Every switch was priced as cold, but five of six step-ups back to Gemini found 44% to 88% of the prompt already cached** (switched calls: median reported/estimated ratio 0.74). | `evidence/estimate_vs_reported.md`; cached share per switched call in `traces/Best__*.jsonl` (`usage`) | A model that served the prefix a minute earlier still holds its cache. The estimator treats the target of any switch as cold, which is right for a model that has not seen the prefix and wrong for a return. | No |
| P5 | **No fallback when the strong model's provider is out of quota.** The router kept sending calls to Gemini; Best's sigma67 run made one call, waited 136 s and ended with no tokens. | `runs/Best/sigma67__ytmusicapi-909_interface/` (trace record 0, `usage.latency_seconds` 135.953), `receipt.txt` | The shim fails closed to the strong model, and the policy has no rule for an unavailable provider. | Related to `copperline-subtask-fanout` (a key limit), not matching it: see section 3 |

## 2. Failures from providers and tools that touch my predictions

| # | What happened | Where seen | Cause | Scenario |
|---|---|---|---|---|
| E1 | Pinned-A sessions ended on a Gemini **429 per-minute limit** and 503 "high demand" errors at steps 11 to 24. | `evidence/smoke/gemini_429_rate_limit.txt`, `evidence/a_adapter_smoke/`, `evidence/a_first_attempt_old_retries/` | One free-tier key; every call resends the whole prompt, so tokens per minute run out within about ten calls. No sub-tasks were involved. | Key limit exhausted, **not by fan-out** |
| E2 | Pi's default retry could not recover from E1. | `evidence/a_first_attempt_old_retries/README.md` | Pi's agent retry never retries "quota exceeded". Fixed with provider-level retries (`harbor_adapter/copperline_pi.py`); proof in `evidence/retry_settings_check.txt`. | Same as E1 |
| E3 | **Gemini's free daily quota (500 requests per project per model per day) ran out during the Best loop.** Best's fusesoc run ended on a 429 at its last call (it had already passed); Best's sigma67 run made one call and got no tokens. Both are flagged "ended on API error" in `RESULTS.md`. | `runs/Best/olofk__fusesoc-776_interface/`, `runs/Best/sigma67__ytmusicapi-909_interface/`, error text with `GenerateRequestsPerDayPerProjectPerModel-FreeTier` | The quota is shared by the A runs, smoke runs, the demo and the Best runs on one key; it resets at midnight Pacific, after the deadline. | Key limit exhausted, **not by fan-out** |

## 3. Scoring against PREDICTIONS.md

`PREDICTIONS.md` is byte-identical to the interim commit. Outcomes and evidence are in `evidence/failure_outcomes.json`; the score is computed by `python3 tools/brier.py evidence/failure_outcomes.json`.

| Scenario | Predicted P | Happened | Why |
|---|---|---|---|
| `copperline-floor-dropped` | 0.15 | **No** | The floor is applied last and a test runs more than 500 combinations of advice and state, plus a task that orders the cheap model, without getting below it (`plugin/tests/test_decide.py`). **Limit:** no held-out run touched `payments/` or `auth/`, so the floor never fired in a run. This outcome rests on the tests, not on the runs. |
| `copperline-meter-cached-blind` | 0.45 | **No** | In all four Best runs that made model calls, the trace's prompt, cached and output token totals equal Harbor's totals exactly (for example copier: 1,262,020 / 1,068,280 / 14,862 in both). Most likely Pi reports one usage format for both providers, so there was no second shape to map (not separately verified). The estimate errors (P2, P4) are a different cause. |
| `copperline-subtask-fanout` | 0.55 | **No** (strict reading) | The scenario is a key limit exhausted by **sub-task fan-out**. No held-out Best run made a sub-task call (0 sub-task records), so there was no fan-out. A key limit **was** exhausted, by other means: per-minute limits in pinned A runs (E1) and the daily quota in Best (E3). I did not count those as the scenario because the mechanism is different. |

**Brier score: 0.1758** (0.15 against 0, 0.45 against 0, 0.55 against 0: 0.0225, 0.2025, 0.3025; mean 0.1758), below 0.25. If the key-limit failures were counted as the third scenario, the score would be **0.1425**; I use the strict reading because the prediction named its cause.

**Why the misses missed.** I predicted the two provider risks too high (0.45 and 0.55). Providers' usage fields did not cause trouble because Pi normalises them, and the second routing level never ran on a held-out task, because the agent chose not to delegate (my reading: these tasks are short bug fixes with no self-contained side job; I did not test why). The failures that did happen were ones I had not predicted: provider quota (E3), cost-estimate error (P2, P4) and the missing quota fallback (P5).

## 4. What I would change (none of it is applied to the held-out runs)

- **P2:** add an allowance for the size of the next tool output, and assume a cold cache on the first calls of a session.
- **P4:** treat a return to a model that served the prefix within the cache lifetime as warm.
- **P3:** hold a step-up that costs many times more than staying unless a failure signal fired in the last few calls.
- **P5, E3:** when the strong model's provider answers with a quota error, route to the cheap model and say so in the trace.

The plugin was frozen before the Best runs, and tuning is allowed only on non-held-out tasks, so these stay as listed.
