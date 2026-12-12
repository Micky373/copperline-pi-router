# KNOWN GAPS

Gaps known so far. Each one is stated here so that no number in this repo reads as stronger than it is.
This file is extended as runs finish.

| # | Gap | Effect on the results |
|---|-----|-----------------------|
| 1 | **A is not a frontier model.** The pool's strong model is `google/gemini-3.5-flash-lite`, chosen because only free tiers were affordable and stronger Gemini models allow 20 requests a day or fewer. | "A" means "pinned to the strongest model I could run for $0", not "the best model available". A weak A makes the gap between A and B small, which limits how much routing can save. |
| 2 | **The 300 s prompt-cache lifetime is an assumption.** It is not read from the providers' documentation. | The warm/cold cache decision in the estimator may be wrong for gaps near 300 s. Sessions in the smoke run lasted about 34 s, so the assumption was never tested. |
| 3 | **B's reference price comes from a third-party listing** (OpenRouter's highest listed provider price for Nemotron 3.5 Lightning, $0.06 in / $0.20 out). NVIDIA NIM itself charged nothing. | The 3x price gap holds on that listing (5.0x input, 12.5x output), but it is not an official NVIDIA price. See `evidence/prices.md`. |
| 4 | **Actual spend is $0; every dollar figure is a reference cost** computed from published prices. | Cost figures say what the runs would cost at list price. They are not invoices. |
| 5 | **Free-tier providers may use inputs for training.** Only public SWE-rebench repositories were sent. | No sensitive data was sent. A real deployment would need paid terms. |
| 6 | **The rules engine's weights are hand-set, not fitted.** | The engine is a transparent heuristic, not a trained model. |
| 7 | **The shim (TypeScript) is thin and was untested until the first container run.** Type-checking passes, but that only proves the types. | See `runs/RUNLOG.md` for what happened on each integration attempt. |
| 8 | **Expected output tokens are assumed equal for both models** when estimating a switch. | A model that writes more thinking tokens than assumed makes the estimate wrong in its favour or against it. |
| 9 | **Reasoning effort and its effect on caching are not modelled.** | The estimator prices the tier, not the effort level. |
| 10 | **Task sessions are small** (the smoke run: 17 model calls, at most 16.6K prompt tokens). | Cache economics amount to fractions of a cent. Output tokens dominate cost, so cache-aware switching has little to save on these tasks. |
| 11 | **Setup time is not agent time.** Installing Node and Pi in each container takes about 5 minutes on this connection; the agent itself ran about 34 s. | Wall-clock figures in RESULTS.md must say which one they report. |
| 12 | **One run per task and configuration.** | Model output is random; a single pass or fail is weak evidence. No statistical claim is made. |
