# DESIGN

How the router is built and why. Policy rules are in `POLICY.md`; figures are in `RESULTS.md`; every claim here that rests on a run names its file. Items marked **pending** have no run behind them yet.

## 1. Shape

```
Pi  --route(request)-->  shim (TypeScript, thin)  --JSON lines-->  router server (Python)
                                                                     |- engine  (advises)
                                                                     |- policy  (decides: rules, floors, pricing)
                                                                     '- trace   (one JSONL record per decision)
```

- **The shim only translates.** Pi extensions must be TypeScript, so a small file registers the virtual model `copperline/router`, turns the messages since the last call into plain facts (failed commands, files edited, paths touched), and applies the answer. All logic, the policy and the tests are Python (`plugin/router/`).
- **Engines advise, the policy decides.** An engine returns a tier, an effort level, a confidence and a reason. The policy then applies its rules, the cost pricing, and the path floors last, so no engine answer can go below a floor. Policy is data (`policy/policy.yaml`), validated on load; a missing floor is an error, not a default.
- **Two engines behind one interface** (`Engine.advise`): `rules` (a hand-set logistic score over session features; no model, no network, never reads the request text) and `llm` (Groq `gpt-oss-20b`, sent the same features as about 150 tokens of JSON, never the request text; any failure falls back to the rules engine and the trace says so). Swapping is one setting (`engine`); the policy file is unchanged (`plugin/tests/test_llm_engine.py`). The held-out Best runs use `rules`.
- **Fail closed.** If the router errors, the shim pins the strong model for that call. `/route off` pins it for the rest of the session.

## 2. Two routing levels, and what context each sees

| Level | When | What the decision sees | What the chosen model sees |
|---|---|---|---|
| Per call | before every model request | session features: call number, prefix size, idle time, failed commands, same-file edits, calls since last switch, touched paths | the whole session so far |
| Per sub-task | when the agent calls `delegate_subtask(spec)` | only the written spec (size limit 2,000 tokens; floor paths named in it) | **only the spec**, in a fresh Pi process with no history |

A sub-task starts with nothing in any provider's cache, so it is priced cold. It starts on the cheap model by policy (S1), goes to the strong model if the spec names a floor path (F1), and is refused if the spec is too long (S2). Its cost counts toward the session total, but it does not change the main session's tier or call features. Unit-tested (`plugin/tests/test_subtask.py`). **Pending:** the live path (child process, token usage) has not run in a container yet; see `KNOWN_GAPS.md`.

## 3. The switch-cost model

A new model cannot read the old model's prompt cache, so a switch re-reads the whole prefix at the full input price.

- Warm call: `prefix x cached_price + new x input_price + output x output_price`.
- Cold call (after a switch, a compaction, or an idle gap longer than the assumed 300 s cache life): `(prefix + new) x input_price x write_premium + output x output_price`.
- Prefix tokens are converted between tokenizers with a measured ratio (the same text counted 52,316 tokens on Gemini and 47,337 on NVIDIA: 0.9048; `evidence/pool_probe_results.json`).
- Each decision logs the priced estimate of the move it considered (`stay_usd`, `switch_usd`, `payback_calls`) even when the move is held. Moves **down** are held if they cost more on the very next call (N1). Forced moves up (failures, repeated edits) are not held, because the point of moving up is to finish the task.

**When a switch pays (numbers from `Estimator.estimate` at the policy prices; neither provider charges a cache-write premium, so the premium is 1.0).** Stepping down from strong to cheap at a 50,000-token prefix costs $0.00280 on the first call against $0.00240 for staying warm: $0.00040 more. A warm cheap call then costs $0.00159 against $0.00240, so $0.00081 is saved per call and the extra cost is earned back within one more call. At a 20,000-token prefix the switch is already cheaper on its first call ($0.00117 against $0.00150). Stepping up from cheap to strong at 50,000 tokens costs $0.01749 against $0.00159 and never pays back per call: it is justified only by trouble in the run (U1, U2) or a floor (F1).

What the estimator gets right and wrong (`trace.jsonl`, field `estimate_check`): on a call after the cache had warmed, estimated $0.00036 against $0.00032 reported; on the second call of a session, $0.00020 against $0.00079, because it assumed a warm cache while Gemini cached nothing on a prompt that small (`CLAIMS.md` C13).

## 4. What each switch loses

1. **The cache.** Priced above. On the first plugin run, the call after the step down to Nemotron reported 0 cached tokens (cold), as modelled.
2. **Provider-specific history** (the only place the plugin edits an outgoing request outside a sub-task: it adds a `thoughtSignature` field to tool calls in Gemini requests that have none, and never touches message text, the system prompt or the tool list; the only addition to the tool list is `delegate_subtask`, the entry to the second level). Gemini 3 rejects a request when the history holds tool calls that carry no thought signature, which is true of every tool call another provider's model made. Stepping up from Nemotron back to Gemini failed with HTTP 400 on the first plugin run (`evidence/first_plugin_run/gemini_400_thought_signature.txt`). The shim now adds Google's documented placeholder signature to unsigned tool calls in Gemini requests (unit-tested; **pending** a live run that switches back to Gemini).
3. **Rate limits.** Gemini's free tier allows 15 requests and 250,000 input tokens a minute and sometimes answers 503 "high demand". Pi's agent-level retry never retries an error whose text says "quota exceeded", which is how Gemini words its per-minute limits, so two pinned-Gemini sessions ended on a 429 at steps 11 and 20 (`evidence/a_first_attempt_old_retries/`, `evidence/smoke/gemini_429_rate_limit.txt`). All three configurations now run with Pi's provider-level retries (20 attempts, by HTTP status) plus 15 agent-level attempts for 503s, so rate limiting does not decide the comparison. Waiting adds wall-clock time, reported as such.
4. **Tokenizers and reasoning.** Token counts differ by provider (converted as above). Effort levels and their effect on caching are not modelled (`KNOWN_GAPS.md`).

## 5. Compaction

A compaction rewrites the conversation, so the provider's cache is lost. The shim reports `session_compact` to the router, which marks the next decision as cold (`Session.mark_cache_reset`). The sessions measured so far are small (at most about 16,000 prompt tokens), so no compaction has occurred in any run yet.

## 6. Does a model change take effect at the next call?

**Yes, tested.** On the first plugin run (`evidence/first_plugin_run/`), the router chose the cheap model at decision 6 (rule D1); that call's usage record names Nemotron as the answering model, and the receipt counts 7 calls answered by Gemini (decisions 0 to 5, and the failed last call) and 10 by Nemotron (decisions 6 to 15); Pi's own log names both providers. The switch is made inside `route()`, which Pi calls before every request, so the new model answers that very request. The trace's per-call `usage.model` is the record to check for any run.

## 7. What is not yet tuned

The engine weights and the policy numbers (confidence 0.6, six calm calls, cost ceiling, 300 s cache life) are starting values, not fitted. Tuning is allowed on non-held-out tasks only, and is described in `FAILURES.md` once done.
