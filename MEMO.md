# MEMO

> **DRAFT.** The fixed parts are written. Every `TBD` is filled from `RESULTS.md` once the A, B and Best runs on all five held-out tasks have finished, and the recommendation is written last. No number below is filled in before a run file exists.

**To:** VP of Engineering, Copperline
**From:** Micky
**Re:** Routing models per call in Pi: what it did on five held-out tasks

## Recommendation

**TBD** (one sentence: adopt, adopt only for some work, or do not adopt, from the held-out results). If routing did not pay on these tasks, this memo says so here, first.

## What routing saved and cost on these tasks

| Configuration | Tasks resolved (of 5) | Reference cost per resolved task | Median seconds per model call |
|---|---|---|---|
| A: pinned to the strong model (Gemini 3.5 Flash-Lite) | TBD | TBD | TBD |
| B: pinned to the cheap model (Nemotron 3.5 Lightning) | TBD | TBD | TBD |
| Best: Pi with the router | TBD | TBD | TBD |

All costs are reference costs at published prices; the actual spend was **$0** (free tiers). Source: `RESULTS.md`, computed from `runs/`. **TBD:** where Best did worse than A (`RESULTS.md` lists these plainly).

Three limits on how far to trust this: one run per task and configuration; sessions are short (under about 25 model calls, so prompt caching saves cents, and output tokens dominate cost); and the strong model here is a low-cost model chosen because only free tiers were available, so the gap between A and B is smaller than it would be with a frontier model. See `KNOWN_GAPS.md`.

## What an engineer will see

- **During a session:** type `/route` to see, in plain words, the last decisions: which model ran, which rule fired, and what staying would have cost against switching.
- **At the end of a task:** a receipt with the calls, the model mix, the reference cost, the cache hit rate, the median time per call, and an estimate (labelled as an estimate) of what the same work would have cost pinned to the strong model.
- **After the fact:** one JSON line per decision in `traces/` (the engine's inputs and advice, the policy rule, the stay and switch estimates, the usage the provider reported, and the outcome). `python3 tools/explain_decision.py <trace>` prints any of them as a short explanation.
- **The policy** is a readable file (`POLICY.md`, `policy/policy.yaml`): work under `payments/` or `auth/` always runs on the strong model, whatever the engine suggests.

## How to turn it off

- **In a session:** `/route off` pins the strong model for the rest of the session and stops all routing.
- **For everyone:** start Pi without the `--extension` flag for the plugin (or pin one model with `-m`). Nothing else changes: the router is an extension, not a patch to Pi.
- If the router itself fails, it falls back to the strong model on its own.

## What I would not rely on yet

The router's rules are starting values, not tuned. A hosted-model engine exists behind the same interface but is not used in these results. Switching between providers mid-session needed a workaround for Gemini (`FAILURES.md`, P1). Details and everything else I know is weak are in `KNOWN_GAPS.md` and `FAILURES.md`.
