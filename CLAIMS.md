# CLAIMS

Every claim below names the file that backs it and states how far it can be trusted. **High**: read directly from a run file and reproducible from it. **Medium**: from one run or one sample, so it could differ on another task. **Low**: suggestive only. A claim with no file is not made.
Held-out results are added once their run files exist.

## Established from the smoke run (not a held-out task)

Run: Pi 1.9.1, `google/gemini-3.5-flash-lite`, task `AbsaOSS__generate-release-notes-207`, `max_turns=25`.
Files: `evidence/smoke/trajectory.json`, `evidence/smoke/trial_result.json`, `evidence/smoke/job_result.json`.

| # | Claim | Confidence | Evidence |
|---|-------|------------|----------|
| C1 | The run finished with no exception and a reward of 0.0. It is a failed attempt, not a harness error. | High | `evidence/smoke/job_result.json`, `evidence/smoke/reward.txt` |
| C2 | The session has 17 agent steps; 16 of them report token usage (the last is an empty closing step). Per-call figures in this repo use the 16. | High | `evidence/smoke/trajectory.json` |
| C3 | Pi's first request was about 1,410 tokens, not the roughly 33K the tutor guide suggests. The prompt grew to 16,602 tokens by call 17. | Medium (one task, one run) | `evidence/smoke/trajectory.json`, per-step metrics |
| C4 | Total prompt tokens were 154,186, of which 106,488 were served from cache (about 69%). Output was 1,999 tokens (1,492 of them reasoning). | High | `evidence/smoke/trial_result.json` |
| C5 | Harbor reported a cost of $0.02250154. The estimator's formula `(prompt - cached) x 0.30 + cached x 0.03 + output x 2.50` (per million) gives the same figure, so the formula and the reading of Pi's usage fields are right. | High | `evidence/smoke/trial_result.json`, `evidence/prices.md` |
| C6 | Gemini's implicit cache started around call 6, once the prompt passed about 2K tokens, and the cached count varied slightly between calls. | Medium (one run) | `evidence/smoke/trajectory.json` |

## First run with the plugin (smoke task, not a held-out id)

Job `2026-12-12__11-32-07`, config `best`. Files: `evidence/first_plugin_run/` (`trace.jsonl`, `trajectory.json`, `result.json`, `models_seen_in_pi_log.txt`, `receipt.txt`).

| # | Claim | Confidence | Evidence |
|---|-------|------------|----------|
| C9 | The plugin loaded inside a Harbor run: Pi accepted `copperline/router`, `route()` ran before each of 17 requests, and `trace.jsonl` has 17 decision records. | High | `evidence/first_plugin_run/trace.jsonl` |
| C10 | A model change takes effect at the next LLM call. The router chose the cheap model at decision 6 (rule D1), and that call's usage record shows the cheap model answered; the trace counts 10 calls answered by Nemotron (decisions 6 to 15) and 7 by Gemini, and Pi's own log names both providers. | High | `trace.jsonl` (decisions 5 and 6), `models_seen_in_pi_log.txt` |
| C11 | Token totals in the trace equal Harbor's totals exactly (132,481 prompt, 88,621 cached, 2,172 output). | High | `trace.jsonl`, `result.json` |
| C12 | Harbor labels every step of a routed run with the virtual model name (`copperline/router`), so it cannot say which model answered. The trace is the only record of that. Harbor's own cost ($0.0068) does not use our reference prices; the trace-priced reference cost is $0.0113. | High | `trajectory.json`, `result.json`, `trace.jsonl` |
| C13 | The estimator's cost for a call was close on a call after the cache was warm (decision 6: estimated $0.00036, reported $0.00032) but far off early in the session (decision 1: estimated $0.00020, reported $0.00079, 4x), because it assumed a warm cache while Gemini cached nothing on prompts that small. | Low (two decisions of one run) | `trace.jsonl` (`estimate_check`) |

## Held-out pinned runs and the Best demo

Held-out claims are limited to these five tasks, one run per task per configuration, `max_turns=50`. Five tasks cannot show a small difference in pass rate.

| # | Claim | Confidence | Evidence |
|---|-------|------------|----------|
| C14 | Pinned A (Gemini) passed 3 of the 5 held-out tasks and pinned B (Nemotron) passed 1 of 5. | High that these are the recorded results; Low as a guide to any other task (one run each, five tasks) | `runs/A/*/reward.txt`, `runs/B/*/reward.txt`, `RESULTS.md` |
| C15 | On every held-out task B's reference cost was lower than A's. | High for these runs | `RESULTS.md` (per-task table) |
| C16 | Pi's retry settings written by the adapter reached Pi: A's retry events show `maxAttempts` 15, and the 503 errors that ended earlier A runs were retried through (8 retries, none failed). | High for that run | `evidence/retry_settings_check.txt` |
| C17 | The sub-task level works live: a sub-task ran on the cheap model under S1 with its usage and cost recorded, and the main session continued. | Medium (one sub-task, one run, a non-held-out task with an instruction that forced the call) | `evidence/best_demo/trace.jsonl` (record 1), `evidence/best_demo/receipt.txt` |
| C18 | Switching back from Nemotron to Gemini no longer fails: the router switched back at call 23 in the demo with no HTTP 400 and no thought-signature error. | Medium (one switch back, one run) | `evidence/best_demo/trace.jsonl` (decision 23), compare `evidence/first_plugin_run/gemini_400_thought_signature.txt` |
| C19 | Best passed every held-out task that A passed (pyinfra, copier, fusesoc) and failed the two that A failed: 3 of 5 for both. | Low as evidence that routing keeps quality: one run per task, five tasks, and with five tasks the smallest visible change is one task in five (20 points), so a smaller loss in pass rate could not be seen. Best's sigma67 run is invalid (C23). | `RESULTS.md`, `runs/Best/*/reward.txt`, `runs/A/*/reward.txt` |
| C20 | On the three tasks both A and Best passed, Best cost 8.9% less in total ($0.3434 against $0.3769): pyinfra 2.8% less, copier 2.5% more, fusesoc 20.5% less. | Low: three tasks, one run each, and the differences go both ways; it is not a demonstrated saving. | `RESULTS.md` ("Where Best did worse than A"), `runs/*/*/result.json`, `traces/Best__*.jsonl` |
| C21 | Best answered 51 of its 171 calls (30%) on the cheap model, with 12 switches (6 down under D1, 6 up: 4 under E1, 1 under U1, 1 under U2). | High (read from the traces) | `traces/Best__*.jsonl` (`decision`, `policy.rule`), `RESULTS.md` |
| C22 | The cost estimator was 30% low in total on the held-out Best calls ($0.3807 estimated, $0.4960 reported, 171 calls), accurate within 0.8 to 1.25 on 76 of 171 calls, and priced step-ups at about 11x staying. | High (computed from the traces by `tools/estimate_vs_reported.py`) | `evidence/estimate_vs_reported.md`, `traces/Best__*.jsonl` |
| C23 | Gemini's daily free quota (500 requests per model per day) ended Best's fusesoc run on its last call (the run had passed) and Best's sigma67 run on its first, so Best's sigma67 result is not a valid test and Best's cost total is understated. | High that it happened; the effect on Best's pass rate cannot be known | `runs/Best/olofk__fusesoc-776_interface/`, `runs/Best/sigma67__ytmusicapi-909_interface/`, `RESULTS.md` (flags), `FAILURES.md` E3 |
| C24 | In every Best run with model calls the trace's token totals equal Harbor's totals exactly, and no held-out run used a sub-task, touched a floor path or compacted. | High | `runs/Best/*/trace.jsonl`, `runs/Best/*/trajectory.json`, `evidence/failure_outcomes.json` |
| C25 | I have not shown that routing saves money. The receipts' own estimate against staying pinned says routing saved $0.0011 on nesquena and cost extra $0.0027 (pyinfra), $0.0256 (copier) and $0.0216 (fusesoc), net about $0.049 more over the four runs; measured A against Best on the three tasks both passed says Best was 8.9% cheaper (C20). The two disagree, and five tasks cannot settle it. | Low | `runs/Best/*/receipt.txt`, `RESULTS.md` |

## Pool probe

| # | Claim | Confidence | Evidence |
|---|-------|------------|----------|
| C7 | A request of about 47K to 52K tokens with a tool returned a tool call from Gemini 3.5 Flash-Lite and Nemotron 3.5 Lightning. | High | `evidence/pool_probe_results.json`, `tools/pool_probe.py` |
| C8 | The same text counted 52,316 tokens on Gemini and 47,337 on NVIDIA (ratio 0.9048). The estimator uses this ratio when converting between the two. | Medium (one text sample) | `evidence/pool_probe_results.json` |

## Not claimed

- Any saving or loss of quality beyond these five tasks, or any statistical claim (one run per task, five tasks).
- That the second routing level saves money (no held-out run used it).
- That the path floors work in a run (no held-out run touched one; only unit tests show it).
- That routing works under compaction (none occurred).
