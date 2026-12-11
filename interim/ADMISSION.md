# ADMISSION

Each scenario's Admission result, as returned by Sim Hours. **This file is filled in from the tool's own output only.**

| Scenario | Id | Admission | Finished (UTC) | Notes |
|---|---|---|---|---|
| Review and plan work silently runs below its floor | `copperline-floor-dropped` | admitted | 2026-12-10 13:19:48 | Passed on the second run. The first run (13:05–13:06) failed `oracle_5x` with `oracle_call_refused`. |
| The cost record says the cache broke; the provider's bill says it did not | `copperline-meter-cached-blind` | admitted | 2026-12-10 13:20:01 | Passed on the first run, after the same fix as above. |
| Sub-task fan-out exhausts a shared key's per-minute limit | `copperline-subtask-fanout` | admitted | 2026-12-10 13:09:50 | Passed on the first run. |

World: `software/michaeltamirie-copperline-routing` 1.1.0, which compiles. Project status: 3 of 3 scenarios admitted, 3 sealed halves complete, every checklist item green.

## What the first failure was

The first `copperline-floor-dropped` run failed `oracle_5x` with `oracle_call_refused` ("a step of the oracle trajectory was refused"). The tool did not say which step. The two scenarios that had an action taking parameters (`a-set-plugin-field` and `a-pin-api-version`) were the ones affected. The fan-out scenario, whose actions take no parameters, passed on its first run.

I replaced both parameterised actions with fixed ones: the set-field action always sets `min_tier`, and the pin-version action always pins `v1`. After that both scenarios were admitted. I have not confirmed from the tool that the parameters were the cause. The report only shows that the failure went away after this change.
