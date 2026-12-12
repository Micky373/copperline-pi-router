# A, first attempt on two held-out tasks (old retry settings)

These two Config A runs finished with no harness exception but **ended on a Gemini API error** (`stop_reason: error` on the last model call), so they are not valid measurements of the model:

| Task | Agent steps | Reward | Why it stopped |
|---|---|---|---|
| nesquena__hermes-webui-330_interface | 11 | 0.0 | HTTP 429 "quota exceeded" (input tokens per minute, limit 250,000) after several 503 "high demand" retries |
| pyinfra-dev__pyinfra-1679_interface | 20 | 0.0 | same family of errors |

Cause: Pi's agent-level retry never retries an error whose text contains "quota exceeded" (its NON_RETRYABLE_PROVIDER_LIMIT_ERROR_PATTERN), and Gemini's per-minute rate limits say exactly that. The fix (provider-level retries, `retry.provider.maxRetries: 20`, which retry by HTTP status) is in `harbor_adapter/copperline_pi.py`. Both tasks were run again for `runs/A/` with the fix.
These attempts are kept, not deleted, and are listed in `runs/RUNLOG.md`.
