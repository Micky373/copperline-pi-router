# CLAIMS

Every claim below names the file that backs it. A claim with no file is not made.
Held-out results are added once their run files exist.

## Established from the smoke run (not a held-out task)

Run: Pi 1.9.1, `google/gemini-3.5-flash-lite`, task `AbsaOSS__generate-release-notes-207`, `max_turns=25`.
Files: `evidence/smoke/trajectory.json`, `evidence/smoke/trial_result.json`, `evidence/smoke/job_result.json`.

| # | Claim | Evidence |
|---|-------|----------|
| C1 | The run finished with no exception and a reward of 0.0. It is a failed attempt, not a harness error. | `evidence/smoke/job_result.json`, `evidence/smoke/reward.txt` |
| C2 | The session has 17 agent steps; 16 of them report token usage (the last is an empty closing step). Per-call figures in this repo use the 16. | `evidence/smoke/trajectory.json` |
| C3 | Pi's first request was about 1,410 tokens, not the roughly 33K the tutor guide suggests. The prompt grew to 16,602 tokens by call 17. | `evidence/smoke/trajectory.json`, per-step metrics |
| C4 | Total prompt tokens were 154,186, of which 106,488 were served from cache (about 69%). Output was 1,999 tokens (1,492 of them reasoning). | `evidence/smoke/trial_result.json` |
| C5 | Harbor reported a cost of $0.02250154. The estimator's formula `(prompt - cached) x 0.30 + cached x 0.03 + output x 2.50` (per million) gives the same figure, so the formula and the reading of Pi's usage fields are right. | `evidence/smoke/trial_result.json`, `evidence/prices.md` |
| C6 | Gemini's implicit cache started around call 6, once the prompt passed about 2K tokens, and the cached count varied slightly between calls. | `evidence/smoke/trajectory.json` |

## Pool probe

| # | Claim | Evidence |
|---|-------|----------|
| C7 | A request of about 47K to 52K tokens with a tool returned a tool call from Gemini 3.5 Flash-Lite and Nemotron 3.5 Lightning. | `evidence/pool_probe_results.json`, `tools/pool_probe.py` |
| C8 | The same text counted 52,316 tokens on Gemini and 47,337 on NVIDIA (ratio 0.9048). The estimator uses this ratio when converting between the two. | `evidence/pool_probe_results.json` |

## Not yet claimed

- That the plugin loads in a Harbor run, and that a model change takes effect at the next call (needs `runs/` and `traces/`).
- Any cost, pass-rate or latency figure for A, B or Best on the held-out tasks (needs `RESULTS.md`).
