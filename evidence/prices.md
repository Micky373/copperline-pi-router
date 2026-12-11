# Reference prices and the 3x price gap

Checked on 2026-12-11 on the providers' own pages. Prices are USD per 1M tokens.
Actual spend on every run is $0 (free tiers). Reference spend is tokens x these prices, an estimate of what the same tokens would cost, not money saved.

## Pool

| Role | Model | Provider | Input | Output | Cached input | Source |
|---|---|---|---|---|---|---|
| A (strongest) | gemini-3.5-flash-lite | Google (AI Studio, free tier) | 0.30 | 2.50 (thinking tokens count as output) | 0.03 | ai.google.dev Gemini API pricing page |
| B (cheapest) | nvidia/nemotron-3.5-lightning-30b-a3b | NVIDIA (build.nvidia.com / NIM, free tier) | 0.06 | 0.20 | 0.03 | OpenRouter model page, highest listed provider price |

## Choice of B's reference price

NVIDIA's free endpoint has no per-token price, so B's reference price comes from OpenRouter's listing for the same model (nvidia/nemotron-3.5-lightning). The listed provider prices were:

| Listed provider | Input | Output | Cache read |
|---|---|---|---|
| ModelRun | 0.05 | 0.16 | 0.01 |
| DeepInfra | 0.06 | 0.16 | 0.03 |
| CoreWeave | 0.05 | 0.16 | 0.01 |
| Darkbloom | 0.02 | 0.096 | 0.01 |
| Fireworks | 0.05 | 0.20 | 0.01 |
| Fireworks Spot | 0.025 | 0.10 | 0.005 |

I use the highest listed value for each column (input 0.06, output 0.20). That is the conservative choice: it makes the price gap smaller and B's reference cost larger, so neither can be inflated by the choice of price.

## Price gap (must be 3 or more on both sides)

| | A / B at the reference price | A / B at the cheapest listing (0.02 / 0.096) |
|---|---|---|
| Input | 0.30 / 0.06 = 5.0x | 15.0x |
| Output | 2.50 / 0.20 = 12.5x | 26.0x |

The pair passes on both sides at both choices.

## Known limits of this evidence

- B's reference price is a third-party listing for the same model, not NVIDIA's own price.
- Google's free tier says its data may be used to improve its products; NVIDIA's free tier terms were not checked.
- Free-tier model availability and limits change without notice. Limits seen on 2026-12-11: Gemini 3.5 Flash-Lite 15 requests/min, 250K tokens/min, 500 requests/day; NVIDIA NIM about 40 requests/min (forum reports, no daily cap seen).
