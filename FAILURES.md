# FAILURES

> **DRAFT, written while the held-out runs were still going.** The list below is every failure seen so far, with evidence. Section 3 (scoring against PREDICTIONS.md) is provisional until the Best runs finish; the final outcomes and the Brier score are computed with `tools/brier.py` from `evidence/failure_outcomes.json` and replace section 3.

Scope: this file lists failures of **my plugin** (section 1), then failures that came from **providers and tools** and that touch my predictions (section 2). Harness and network problems that never reached a model call are in `runs/RUNLOG.md`, not here.

## 1. Failures of the plugin

| # | What happened | Where seen | Cause | Matches a PREDICTIONS.md scenario? |
|---|---|---|---|---|
| P1 | After the router stepped **up** from the cheap model to Gemini, Gemini rejected the request with HTTP 400 "Function call is missing a thought_signature", and the session ended on that call. | `evidence/first_plugin_run/gemini_400_thought_signature.txt`, `trace.jsonl` decision 16 | Gemini 3 needs a signature on every tool call in the history; tool calls made earlier by Nemotron have none. My router did not account for a provider-specific history requirement when switching. | **No.** None of the three scenarios is about history compatibility between providers. |
| P2 | The cost estimator was **4x too low** on an early call: estimated $0.00020, provider reported $0.00079 (decision 1). Later it was close (decision 6: $0.00036 against $0.00032). | `evidence/first_plugin_run/trace.jsonl`, field `estimate_check`; `CLAIMS.md` C13 | The estimator assumed a warm cache from the second call, but Gemini cached nothing on a prompt that small. | **Nearest: `copperline-meter-cached-blind`, but not a match.** That scenario is a usage parser that reads cached tokens as zero. My parser read both providers' usage correctly (trace totals equal Harbor's, `CLAIMS.md` C11). P2 is a modelling error, not a parsing error. |
| P3 | The router stepped **up** to the strong model on a call the estimator itself priced at $0.00509 against $0.00046 for staying (11x), and that call returned no tokens. | `trace.jsonl` decision 16 | Rule E1 lets a confident step-up through, and N1 only holds moves **down**. The rules engine's score grows with the call number, so it crossed 0.5 late in the session. The weights are hand-set and not tuned. | **No.** It is a policy weakness, not one of the three predicted failures. |

## 2. Failures from providers and tools that touch my predictions

| # | What happened | Where seen | Cause | Scenario |
|---|---|---|---|---|
| E1 | Config A sessions ended on a Gemini **429 per-minute limit** (15 requests and 250,000 input tokens a minute) and 503 "high demand" errors, at steps 11, 17, 20 and 24 of the 25 allowed. | `evidence/smoke/gemini_429_rate_limit.txt`, `evidence/a_adapter_smoke/`, `evidence/a_first_attempt_old_retries/` | One shared free-tier key; every call resends the whole prompt, so tokens per minute run out within about ten calls. Pi's agent-level retry never retries an error containing "quota exceeded". | **Partly: `copperline-subtask-fanout`.** The predicted effect (a shared key's per-minute limit is exhausted) happened, and for the reason I gave ("needs no bug in my code: only volume"). The predicted *cause* did not: no sub-task ran in any of these sessions; the volume came from the main agent's own calls. |
| E2 | Pi's default retry setting could not recover from E1. | `evidence/a_first_attempt_old_retries/README.md` | Pi's agent-level retry has a never-retry list containing "quota exceeded". Fixed by provider-level retries (`harbor_adapter/copperline_pi.py`). | Same as E1. |

## 3. Scoring against PREDICTIONS.md (provisional)

`PREDICTIONS.md` is read as committed at the interim (it has not changed).

| Scenario | Predicted P | Provisional outcome | Reason |
|---|---|---|---|
| `copperline-floor-dropped` | 0.15 | did not happen so far | A test shows a missing floor field is an error, not a default (`plugin/tests/test_policy.py`). No run so far touched a floor path, so this is not tested by a run. |
| `copperline-meter-cached-blind` | 0.45 | did not happen so far | Both providers' usage was read correctly in every collected trace (`CLAIMS.md` C11). The one mismatch seen is P2, a different cause. |
| `copperline-subtask-fanout` | 0.55 | happened in effect (E1), not by fan-out | A per-minute limit on the shared key was exhausted. To be settled at the end: if no held-out run uses sub-tasks, the strict reading is "did not happen by fan-out". The final file states which reading was used. |

Provisional Brier score if outcomes are 0, 0, 1: (0.15² + 0.45² + 0.45²) / 3 = **0.1425**. Not final: the two readings of the third scenario give different scores, and the Best runs are not done.

## 4. What I would change

- **P1:** the placeholder signature is in the shim (`signUnsignedToolCalls`), unit-tested, and still to be seen working in a live run.
- **P2:** assume a cold cache for the first call of a session and for a prompt below the provider's cache minimum.
- **P3:** hold a step-up that costs many times more than staying unless a failure signal fired in the last few calls.

None of these is applied to the held-out runs: the plugin is fixed before the Best runs and tuning is allowed only on non-held-out tasks.
