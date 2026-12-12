# DESIGN

How the router is built and why. Policy rules are in `POLICY.md`; figures are in `RESULTS.md`; every claim that rests on a run names its file.

## 1. Shape

```
Pi  --route(request)-->  shim (TypeScript, thin)  --JSON lines-->  router server (Python)
                                                                     |- engine  (advises)
                                                                     |- policy  (decides: rules, floors, pricing)
                                                                     '- trace   (one JSONL record per decision)
```

- **The shim only translates.** Pi extensions must be TypeScript, so a small file registers the virtual model `copperline/router`, turns the messages since the last call into plain facts (failed commands, files edited, paths touched), and applies the answer. Logic, policy and tests are Python (`plugin/router/`).
- **Engines advise, the policy decides.** An engine returns a tier, an effort, a confidence and a reason. The policy then applies its rules and pricing, and the path floors last, so no engine answer can go below a floor. Policy is data (`policy/policy.yaml`), validated on load; a missing floor is an error.
- **Two engines behind one interface** (`Engine.advise`): `rules` (hand-set logistic score over session features; no model, no network, never reads the request text) and `llm` (Groq `gpt-oss-20b`, sent the same features as JSON, never the request text; any failure falls back to `rules` and the trace says so). Swapping is one setting (`plugin/tests/test_llm_engine.py`). The held-out Best runs use `rules`.
- **Fail closed.** If the router errors, the shim pins the strong model for that call. `/route off` pins it for the session.

## 2. Two routing levels, and what context each sees

| Level | When | What the decision sees | What the chosen model sees |
|---|---|---|---|
| Per call | before every model request | session features: call number, prefix size, idle time, failed commands, same-file edits, calls since last switch, touched paths | the whole session so far |
| Per sub-task | when the agent calls `delegate_subtask(spec)` | only the written spec (limit 2,000 tokens; floor paths named in it) | **only the spec**, in a fresh Pi process with no history |

A sub-task starts with nothing in any provider's cache, so it is priced cold. It starts on the cheap model (S1), goes to the strong model if the spec names a floor path (F1), and is refused if the spec is too long (S2). The spec is all the child sees, so it must hold the task, the files and the expected answer. Its cost counts toward the session total but does not change the main tier. It ran live in `evidence/best_demo/` (trace record 1: Nemotron under S1, usage and cost recorded).

## 3. The switch-cost model

A new model cannot read the old model's prompt cache, so a switch re-reads the whole prefix at the full input price.

- Warm call: `prefix x cached_price + new x input_price + output x output_price`.
- Cold call (after a switch, a compaction, a sub-task start, or an idle gap over the assumed 300 s cache life): `(prefix + new) x input_price x write_premium + output x output_price`.
- Prefix tokens convert between tokenizers by a measured ratio (52,316 tokens on Gemini, 47,337 on NVIDIA: 0.9048; `evidence/pool_probe_results.json`).
- Each decision logs the priced estimate of the move it considered (`stay_usd`, `switch_usd`, `payback_calls`) even when held. Moves **down** are held if they cost more on the next call (N1). Forced moves up are not held. **When the cache is already cold** (an idle gap over 300 s, a compaction, or a sub-task start) `Estimator.cache_is_warm` returns false, so staying is priced cold as well and N1 no longer holds a step down: the router prefers to switch then (`plugin/tests/test_decide.py`, `test_d1_step_down_happens_after_enough_calm_calls_when_the_cache_is_cold`).

**When a switch pays** (`Estimator.estimate` at the policy prices; neither provider charges a cache-write premium, so it is 1.0). Stepping down from strong to cheap at a 50,000-token prefix costs $0.00280 on the first call against $0.00240 for staying warm: $0.00040 more. A warm cheap call then costs $0.00159 against $0.00240, saving $0.00081 a call, so the extra is earned back within one more call. At 20,000 tokens the switch is already cheaper on its first call ($0.00117 against $0.00150). Stepping up at 50,000 tokens costs $0.01749 against $0.00159 and never pays back per call; it is justified only by trouble (U1, U2) or a floor (F1).

**Estimate against reported usage** (`evidence/estimate_vs_reported.md`, from `tools/estimate_vs_reported.py` over the four held-out Best traces that made model calls, 171 calls). Summed, the estimator was **30% low**: $0.3807 estimated, $0.4960 reported. The median call was 15% low (ratio 1.15), but only 76 of 171 calls fell within 0.8 to 1.25, and misses ran up to 8.8x. The drift has two causes, both visible in the traces. (1) The estimator cannot see the next tool output, so a call that follows a large file read or test dump carries many uncached tokens it did not count (18 calls were more than 3x low); early in a session Gemini also cached little on small prompts. (2) It prices every switch as cold, but a model that served the prefix a minute earlier still holds its cache: in 5 of 6 step-ups back to Gemini, 44% to 88% of the prompt was already cached, so switched calls came in at a median 0.74 of the estimate. Step-downs to Nemotron were cold as modelled (0% cached in 5 of 6). The estimator is not tuned for either effect (`FAILURES.md` P2, P4).

## 4. What each switch loses

1. **The cache.** Priced above. A step down to Nemotron was cold in 5 of 6 held-out cases; a return to a model that served the prefix within the cache life was mostly warm (above).
2. **Provider-specific history.** Gemini 3 rejects a request whose history holds tool calls with no thought signature, which is true of every call another provider's model made; stepping up from Nemotron failed with HTTP 400 on the first plugin run (`evidence/first_plugin_run/gemini_400_thought_signature.txt`). The shim adds Google's documented placeholder signature to unsigned tool calls in Gemini requests. This is the only place the plugin edits an outgoing request outside a sub-task: one metadata field, never message text, the system prompt or the tool list (the only tool added is `delegate_subtask`). In `evidence/best_demo/` and in all 6 step-ups of the held-out Best runs the router switched back to Gemini with no error.
3. **Rate limits.** Gemini's free tier allows 15 requests and 250,000 input tokens a minute, and 500 requests a day. Pi's agent retry never retries "quota exceeded", so early pinned-Gemini sessions ended on a 429 (`evidence/a_first_attempt_old_retries/`). All configurations now use provider-level retries (20 attempts) plus 15 agent-level attempts. The daily limit cannot be retried through: it ended Best's last two runs (`FAILURES.md` E3).
4. **Tokenizers and reasoning.** Token counts differ by provider (converted above). Effort levels and their effect on caching are not modelled (`KNOWN_GAPS.md`).

## 5. Compaction

A compaction rewrites the conversation, so the cache is lost. The shim reports `session_compact` to the router, which marks the next decision cold (`Session.mark_cache_reset`). No held-out run compacted (largest prompt about 80,000 tokens), so the compaction path is unit-tested only (`KNOWN_GAPS.md`).

## 6. Does a model change take effect at the next call?

**Yes, tested.** On the first plugin run (`evidence/first_plugin_run/`) the router chose the cheap model at decision 6 (rule D1); that call's usage record names Nemotron as the answering model, and Pi's own log names both providers. The switch is made inside `route()`, which Pi calls before every request. `usage.model` in any trace is the record to check.

## 7. What is not tuned

Engine weights and policy numbers are starting values, not fitted; none was tuned (`KNOWN_GAPS.md`).
