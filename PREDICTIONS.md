# PREDICTIONS

Probability (0 to 1) that each interim scenario happens in my own Week 1 runs (A, B and Best on the held-out tasks, and the tuning runs before them). Written at the interim, before any run. FAILURES.md at the final is scored against these with a Brier score.

| Scenario | Id | Caused by | P(happens) |
|---|---|---|---|
| Review and plan work silently runs below its floor | `copperline-floor-dropped` | My plugin | 0.15 |
| The cost record says the cache broke; the provider's bill says it did not | `copperline-meter-cached-blind` | A provider | 0.45 |
| Sub-task fan-out exhausts a shared key's per-minute limit | `copperline-subtask-fanout` | Pi extension and provider limits | 0.55 |

## Reasons

**copperline-floor-dropped, 0.15.** My plugin reads its floors from one policy file that I write and version myself (POLICY.md and the policy file it describes), and the floor is applied in code after the engine answers. Nothing external renames that field. The risk is my own: I will change the policy schema during tuning and a loader could read an old field name and fall back to a default of no floor. I will add a test that a missing floor field is an error, not a default, so I rate this low but not zero.

**copperline-meter-cached-blind, 0.45.** My model pool needs at least two providers, and providers name cached-token usage differently. Every decision record has to log the cached and uncached tokens the provider reported, so my parser must handle two usage shapes. A field I fail to map would log zero cached tokens and make the cache look broken while the provider's bill is unchanged. I expect to see at least one mismatch like this in the first runs on a new provider, which is why it is the likeliest plugin-side failure, but I will catch most of them in tuning, so under one half.

**copperline-subtask-fanout, 0.55.** The brief says free-tier limits are tight, Harbor runs several tasks at once, and my second routing level sends sub-tasks to fresh contexts, which multiplies calls on one key. Three configurations on every held-out task all share the pool's keys. I think at least one 429 burst is more likely than not. I rate it highest because it needs no bug in my code: only volume.

## What would change these numbers
A first tuning run that shows reported usage on both providers, or a 429 in the first ten tasks, would move the second and third up. A policy loader test that fails closed would move the first down.
