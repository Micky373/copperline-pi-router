# MEMO

**To:** VP of Engineering, Copperline
**From:** Micky
**Re:** Routing models per call in Pi: what it did on five held-out tasks

## Recommendation

**Do not roll out routing for cost savings yet.** On five held-out tasks it kept the strong model's pass rate (3 of 5, same as always using the strong model) and was 8.9% cheaper on the three tasks both solved, but that gap is smaller than the noise in five single runs, its own receipts estimate it cost slightly more, and its worst failure (provider quota) is not handled. Keep it as an opt-in extension, off by default, and decide again after the two fixes below and a run on more tasks.

## What routing saved and cost on these tasks

| Configuration | Tasks resolved (of 5) | Reference cost per resolved task | Seconds between model calls (median, includes tool time) |
|---|---|---|---|
| A: always the strong model (Gemini 3.5 Flash-Lite) | 3 | $0.31 | 4.1 |
| B: always the cheap model (Nemotron 3.5 Lightning) | 1 | $0.30 | 3.3 |
| Best: Pi with the router | 3 | $0.17 (see below) | 3.4 |

All costs are reference costs at published prices; the actual spend was **$0** (free tiers). Source: `RESULTS.md`, computed from `runs/`.

- **The $0.17 is not a like-for-like saving.** It counts one run (sigma67) that was cut off by Gemini's daily quota and cost $0, and a task nobody solved where routing happened to spend $0.25 less. The fair figure is the three tasks both solved: A $0.377, Best $0.343 (8.9% less; per task -2.8%, +2.5%, -20.5%).
- **Where Best did worse than A:** it cost 2.5% more on copier; its fusesoc run ended on a quota error at its last call (it had passed); its sigma67 run made one call and got no answer, so that task says nothing about routing.
- **The cheap model alone is not the answer:** B cost about a third as much in total but solved 1 task of 5, so its cost per resolved task is no better than A's.
- **The receipts disagree with the table.** Their estimate of "pinned to the strong model" says routing cost about $0.05 more over four runs; it re-prices the routed run's tokens and is not a replay of A.

Trust limits: one run per task and configuration; five tasks, so a loss of one task in five could not be told from chance; the strong model is a low-cost free-tier model, so the price gap is small; no run used sub-tasks, touched a protected path or compacted.

## What an engineer will see

- **During a session:** `/route` explains the last decisions in plain words: which model ran, which rule fired, what staying cost against switching.
- **At the end of a task:** a receipt with the calls, the model mix, the cost, the cache hit rate, the median time per call, and an estimate (labelled as one) of what the same work would have cost pinned to the strong model.
- **After the fact:** one JSON line per decision in `traces/`; `tools/explain_decision.py` explains any of them.
- **The policy** is a readable file (`POLICY.md`): work under `payments/` or `auth/` always runs on the strong model.

## How to turn it off

- **In a session:** `/route off` pins the strong model and stops all routing.
- **For everyone:** start Pi without the plugin's `--extension` flag, or pin one model with `-m`. The router is an extension, not a patch to Pi.
- If the router itself fails, it falls back to the strong model on its own.

## What would have to be true before adopting it

1. **A fallback when the strong provider is out of quota** (today it keeps calling the exhausted model; `FAILURES.md` P5, E3).
2. **A better cost estimate** (30% low; treats every switch as cold; `FAILURES.md` P2, P4).
3. **More tasks**, with a strong model priced well above the cheap one.

Everything else I know is weak is in `KNOWN_GAPS.md`.
