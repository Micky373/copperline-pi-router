# Routing policy

Policy version: **1.0.0** (file: `policy/policy.yaml`). Status: starting values, not yet tuned.

This page is for anyone at Copperline, not only engineers. The router suggests which model should do the next piece of work. **This policy decides.** A suggestion can only move work up to a stronger model, never below a minimum set here.

## The two models

| Tier | Model | Reference price per 1M tokens (in / cached in / out) |
|---|---|---|
| strong | gemini-3.5-flash-lite (Google) | $0.30 / $0.03 / $2.50 |
| cheap | nvidia/nemotron-3.5-lightning-30b-a3b (NVIDIA) | $0.06 / $0.03 / $0.20 |

Nothing else can run (rule F2). Prices were checked on 2026-12-11. In practice both models run on free tiers, so real spend is $0; the prices are used to estimate what the same work would cost.

## Rules

| Id | Rule, in plain words |
|---|---|
| F2 | Only the two models above may be used. |
| Start | The first call of every task uses the strong model. |
| U1 | If two or more commands fail within the last five model calls, use the strong model. Cannot be held back by N1 or N2. |
| U2 | If the same file has been edited three or more times, use the strong model. Cannot be held back by N1 or N2. |
| E1 | Otherwise the router's suggestion is advice. It is followed only if its confidence is at least 0.6. |
| D1 | The router may move down to the cheap model only after six calm calls in a row (no step-up signal). Before that, a suggestion to move down is held. |
| C1 | A task has a cost ceiling of $1.00 (reference cost). Once spent, the router steers to the cheap model. It never stops the task. |
| N2 | A move that was not forced is held if the last switch was fewer than five calls ago. |
| N1 | A move down is held if switching would cost more than staying on the very next call. A switch is priced first, because a new model cannot reuse the old model's cached conversation. |
| F1 | Work under `payments/` or `auth/` must always run on the strong model. This is checked last, after every rule above, so nothing, including the router's suggestion and the cost ceiling, can lower it. Text in the task cannot lower it either: the decision function receives only numbers and the touched paths, never task text (test `TaskTextCannotLowerAFloor`). |
| S1 | Second level, sub-tasks: when the agent hands a self-contained job to a sub-task, it starts on the cheap model by default. The sub-task sees only the written spec (a fresh context, so nothing is cached and it is priced cold). |
| S2 | A sub-task spec longer than 2,000 tokens is refused; the agent must write a shorter one. |
| F1 (sub-tasks) | A spec that names a file under `payments/` or `auth/` runs on the strong model, by the same floor as above. |
| L1 | The target is 20 seconds or less per model call. The receipt (`receipt.build_receipt`) compares the median and the count of calls over the target. It is reported, not enforced. |
| Sub-tasks | A sub-task, handed to a fresh context with a written brief, starts on the cheap model. |

Rules apply in this order: Start, U1/U2, E1/D1, C1, N2/N1, then F1 last. Moves forced by Start, U1, U2 and C1 skip N1 and N2. Moving up to the strong model never saves money per call, so N1 only ever holds a move down; moves up are justified by trouble in the run (U1, U2) or by a minimum (F1).

Cheap moments to switch: after a long pause (the saved conversation has expired), after the session is compacted, and at the start of a sub-task. The N1 price check accounts for this: with a cold cache, staying is no cheaper than switching.

## Turning it off

One command returns the session to a single pinned model: `/route off`. The shim implements it (it pins the strong model and stops routing for the rest of the session).

## What is not final

Every number above is a starting value, to be tuned on tasks that are not in the final evaluation. The cache lifetime (300 seconds) is an assumption that has not been checked yet.
