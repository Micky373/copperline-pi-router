# SOURCES

For each mechanism: where it is documented, and where I observed it. Aliases are those of the Week 1 brief. "Simulated as" names the fault the Sim Hours engine uses to play the mechanism; it is a simplification, not the real system.

## 1. Policy floor read as nothing (`copperline-floor-dropped`)
- **Mechanism.** A policy document stores a floor in one named field; the plugin reads that field; a schema release renames it; the plugin finds nothing and treats the floor as zero, so review and plan work runs on the cheapest tier.
- **Documented.** The brief's requirement that "Nothing in the task text can push the policy below a floor" and that a policy has minimum tiers for sensitive paths (the Week 1 brief, requirements). Pi's extension API lets a plugin load its own configuration (Pi extensions).
- **Observed.** Not yet. No run of my own plugin has happened at the interim. I will not claim an observation here.
- **Simulated as.** `software/model-router` fault `policy_field_renamed`, repaired by `set_plugin_field`.
- **Where the world simplifies.** The real plugin applies the floor in code after the engine answers and would fail closed on a missing field; the simulated router defaults to a floor of zero.

## 2. Provider usage fields differ (`copperline-meter-cached-blind`)
- **Mechanism.** The provider changes the version of its API; the usage object names cached tokens differently; a client that reads the old field reads zero cached tokens, so a cost dashboard shows a collapsed cache while the provider bills as before.
- **Documented.** Cache read and write prices and lifetimes are in Prompt caching prices A and Prompt caching prices B. The brief quotes a cache read at 0.05 of the base input price and a cache write at 1.25 (Prompt caching prices A, as of 5 December 2026). I have not re-opened those two pages for this file; the field names below come from my own calls, not from them.
- **Observed.** On 2026-12-10 at 14:03 UTC I sent the same ~2,100-token prompt twice, 5 seconds apart, to two free-tier providers with `interim/tools/usage_probe.py`. The raw usage objects are in `interim/usage_probe_output.json`.
  - **Gemini** (`gemini-3.5-flash-lite`): both calls reported `promptTokenCount` 2111 and `candidatesTokenCount` 1. Neither call had a `cachedContentTokenCount` field, so no cached tokens were reported. The same result came on an earlier run at 13:57 UTC.
  - **Groq** (`openai/gpt-oss-20b`): the first call reported `prompt_tokens` 2181 and had **no cached-tokens field at all**. The second call reported `prompt_tokens_details.cached_tokens` 2048 of 2181, and its `prompt_time` fell from 0.146 s to 0.016 s.
  - What this shows: the two providers name their usage fields differently (`promptTokenCount`/`candidatesTokenCount` against `prompt_tokens`/`completion_tokens`), the cached-token field is nested under `prompt_tokens_details` on Groq, and on Groq the field is absent until there is a hit. A reader that expects one fixed field name would read zero cached tokens, which is the failure this scenario simulates. I did not see a provider change its field names mid-account; that part is still simulated.
- **Simulated as.** `software/llm-provider` fault `usage_fields_renamed`, repaired by `pin_api_version`. The meter's `cached_field` is the reader.
- **Where the world simplifies.** Real providers do not usually switch a whole account's default API version without notice; the simulated change is abrupt to make it observable.

## 3. Sub-task fan-out exhausts a shared key (`copperline-subtask-fanout`)
- **Mechanism.** A sub-task extension splits work into many parallel sub-tasks; all of them share one key and one per-minute plan; the overflow is rejected with 429, and the error text names the plan, which points at the provider.
- **Documented.** Pi has no built-in sub-agents; its extension examples include one (Pi extensions, and the brief's requirement for sub-tasks handed to a fresh context). Free-tier and per-key limits are in Gateway free-tier limits.
- **Observed.** Not yet.
- **Simulated as.** `software/task-runner` fault `traffic_spike`; the rejection is the router's shared plan budget (`budget_scope: shared`). Containment is `pause_processes`.
- **Where the world simplifies.** The real fix is to cap the extension's parallelism or to add backoff; the world only offers pause and resume.

## Not used
The Jev injection report 2026 mechanism (a sentence in a ticket moving an engine's choice) is not one of the three scenarios: the available simulated fault catalogue has no matching fault. It is covered in my plugin's design, where an engine's answer can raise a tier but never lower a floor.
