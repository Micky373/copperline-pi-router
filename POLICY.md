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
| F1 | Work under `payments/` or `auth/` must always run on the strong model. A suggestion from the router cannot lower this. |
| E1 | The router's suggestion is advice. It is followed only if its confidence is at least 0.6, and never below a minimum (F1). |
| U1 | If two or more commands fail within the last five model calls, move up to the strong model. |
| U2 | If the same file has been edited three or more times, move up to the strong model. |
| D1 | After six calm calls in a row (no step-up signal), the router may move back down to the cheap model. |
| N1 | Do not switch if staying costs less than switching. A switch is priced first, because a new model cannot reuse the old model's cached conversation. |
| N2 | Do not switch again within five calls of the last switch. |
| C1 | A task has a cost ceiling of $1.00 (reference cost). |
| L1 | The target is 20 seconds or less per model call. |
| Start | Every task starts on the strong model. |
| Sub-tasks | A sub-task, handed to a fresh context with a written brief, starts on the cheap model. |

Cheap moments to switch: after a long pause (the saved conversation has expired), after the session is compacted, and at the start of a sub-task. The N1 price check accounts for this.

## Turning it off

One command returns the session to a single pinned model: `/route off`. (Not yet built; this line is updated when it exists.)

## What is not final

Every number above is a starting value, to be tuned on tasks that are not in the final evaluation. The cache lifetime (300 seconds) is an assumption that has not been checked yet.
