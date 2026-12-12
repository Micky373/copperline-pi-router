# copperline-pi-router

A model router plugin for the [Pi coding agent](https://www.npmjs.com/package/@earendil-works/pi-coding-agent), built for the TRP2 Week 1 final ("Routed Harness").
Status: final. A, B and Best were each run once on all five held-out tasks; every figure is in `RESULTS.md` and computed from `runs/` and `traces/`. Best's sigma67 run was cut short by Gemini's daily free quota (`FAILURES.md` E3); the limits are in `KNOWN_GAPS.md`.

## What is in this repo

| Path | What it is | Written by |
|---|---|---|
| `plugin/router/` | The router: policy loader, decision engines, cost estimator, decision function, trace writer, receipt. Python. | me |
| `plugin/shim/index.ts` | A thin TypeScript shim: Pi extensions must be TypeScript, so this registers the virtual model `copperline/router` and passes facts to the Python router. | me, structure adapted from the `jev-router.ts` example that ships with Pi |
| `plugin/tests/` | Unit tests (`cd plugin && python3 -m unittest discover -s tests`). | me |
| `policy/policy.yaml`, `POLICY.md` | The policy (data) and its plain-words description. Kept separate from the engines. | me |
| `harbor_adapter/` | `CopperlinePi`: a subclass of Harbor's built-in `Pi` agent that uploads the plugin into the task container and adds one `--extension` flag. | me, on top of Harbor's `harbor.agents.installed.pi.Pi` (all install and run logic is Harbor's) |
| `tools/make_results.py`, `tools/run_config.sh`, `tools/status.sh`, `tools/brier.py` | Run a config over the held-out ids, collect the runs, compute `RESULTS.md` and the Brier score. | me |
| `tools/install_plugin.sh`, `tools/estimate_vs_reported.py`, `tools/explain_decision.py` | The one-command install; the estimate-vs-reported cost comparison over the Best traces; a plain-words explanation of any trace decision. | me |
| `runs/`, `traces/` | Harbor output of A, B and Best on every held-out id (result, token usage, reward; the receipt for Best) and one JSONL trace per Best run. `runs/RUNLOG.md` lists every attempt, including failures. | produced by the tools above |
| `tools/pool_probe.py`, `evidence/` | The probe that checked the model pool, its output, price sources, the smoke runs, the Best demo on a non-held-out task (`evidence/best_demo/`) and the first runs made with a 25-turn cap (`evidence/cap25_attempt/`, set aside). | me |
| `interim/`, `PREDICTIONS.md` | The interim submission (world, scenarios, predictions). `PREDICTIONS.md` is unchanged since the interim. | me |
| `HELDOUT.md` | The five held-out ids, copied unchanged from the program team's list. | program team |

Pi's source code is not copied into this repo. Pi is installed from npm inside each task container by Harbor.

## Pinned platform

| Part | Version |
|---|---|
| Pi (`@earendil-works/pi-coding-agent`) | 1.9.1 |
| Harbor | 0.28.0 |
| Docker | 29.10.2 (host used for the runs: Ubuntu 24.04) |
| Host Python (for tests and tools) | 3.12 with PyYAML |
| Node (host, type-check only) | 24.x |

The task containers get Node and Pi from Harbor's own installer, and Python and PyYAML from the task image (the adapter installs PyYAML with pip if missing).

## Model pool

| Role | Model | Provider (Pi id) | Reference price in / out per 1M tokens |
|---|---|---|---|
| Strong (config A) | `gemini-3.5-flash-lite` | Google (`google`) | $0.30 / $2.50 |
| Cheap (config B) | `nemotron-3.5-lightning-30b-a3b` | NVIDIA NIM (`nvidia`) | $0.06 / $0.20 |

Both run on free tiers, so actual spend is $0; costs in this repo are reference costs at these published prices. Sources and the price gap (5.0x input, 12.5x output) are in `evidence/prices.md`. Limits of this pool are in `KNOWN_GAPS.md`.

## Install

**Prerequisites** (once): Docker Engine usable without sudo (`docker ps`), Harbor 0.28.0 (`uv tool install harbor==0.28.0`), Node 22 or newer, and PyYAML (`python3 -m pip install pyyaml`). Copy `.env.example` to `.env` and fill in `GEMINI_API_KEY` and `NVIDIA_API_KEY`; `.env` is git-ignored, never commit it.

**One command to install the plugin into the pinned Pi:**
```bash
tools/install_plugin.sh            # installs Pi 1.9.1 and the plugin into ~/.copperline
```
It installs Pi 1.9.1 from npm (scripts disabled), checks that `pi --version` says 1.9.1, copies the router, shim and policy next to it, and writes `~/.copperline/bin/pi-routed`, which is `pi` with the plugin loaded. Checked here: `pi-routed --version` prints `1.9.1` and `pi-routed --list-models` lists the virtual model `copperline/router`.

> **Safety:** Pi has no permission prompts and can change anything your user can. Use `pi-routed` only in a sandbox. The benchmark never runs Pi on the host: Harbor runs it in a container, where `harbor_adapter/copperline_pi.py` does the same three steps (install Pi 1.9.1, copy the plugin, load it with `--extension`).

Check the code before any run:
```bash
cd plugin && python3 -m unittest discover -s tests       # Python tests
cd plugin && npm install --ignore-scripts && npm run typecheck && node --test tests/sign_unsigned.test.ts    # shim (optional)
```

## Run

All commands run from the repo root. The runner loads your keys from an env file, runs one task at a time, and collects each finished trial into `runs/<config>/<task id>/`:

```bash
ENV_FILE=.env tools/run_config.sh A      # Pi pinned to the strong model, all five held-out ids
ENV_FILE=.env tools/run_config.sh B      # Pi pinned to the cheap model
ENV_FILE=.env tools/run_config.sh Best   # Pi with the plugin
ENV_FILE=.env tools/run_config.sh B copier-org__copier-2646     # one task only
```

A and B can run in two terminals at once (different providers, so they do not share a rate limit; watch memory). Follow progress and elapsed time from a third terminal with `watch -n 15 tools/status.sh`. A task already collected is skipped, so the script is safe to re-run.

**What each config runs.** All three go through one Harbor agent class, `harbor_adapter.copperline_pi:CopperlinePi` (a subclass of Harbor's built-in `Pi`), so they share the same Pi retry settings:

| Config | Harbor model | Plugin |
|---|---|---|
| A | `google/gemini-3.5-flash-lite` | off (`--ak router_enabled=false`) |
| B | `nvidia/nemotron-3.5-lightning-30b-a3b` | off |
| Best | `copperline/router` | on (the shim is passed to Pi with `--extension`) |

The runner's exact command is in `tools/run_config.sh`. Common settings: `--ak version=1.9.1 --ak max_turns=50 --agent-setup-timeout-multiplier 3 -n 1 -r 0 --skip-credential-checks`.

- `max_turns=50` caps the model calls per run, the same for all three configs.
- Harbor installs Node and Pi inside each container, which takes 5 to 9 minutes and sometimes fails on the network; the adapter retries only that install (up to 4 times). Pi's own API retries are set to 15 attempts up to 60 s, because Gemini's free tier rate-limits and sometimes answers 503.
- The router writes its decision trace inside the container to `/logs/agent/trace.jsonl`; Harbor copies it to `jobs/<job>/<trial>/agent/trace.jsonl`, and `collect` copies it into `runs/Best/<task id>/trace.jsonl`.
- **Gemini's free tier allows 500 requests per model per day.** Config A and Best both use Gemini; running all fifteen runs, plus any smoke runs, on one key can exhaust it (it did, near the end of the Best loop: `FAILURES.md` E3). Check the quota before a full run.
- A trial that ends with an exception is refused by `collect` and printed as `[FAIL]`, so it never fills a table cell.

To run a single task by hand, copy the command from `tools/run_config.sh` and add `-t swe-rebench/<task id> --job-name <name>`.

## Collect results and build RESULTS.md

```bash
python3 tools/make_results.py collect jobs/<job folder> --config A      # or B, or Best (the runner does this for you)
python3 tools/make_results.py backfill-latency                          # per-call latency (call_latency.json) for runs collected earlier
python3 tools/make_results.py build                                    # writes RESULTS.md
python3 tools/brier.py evidence/failure_outcomes.json                  # Brier score for FAILURES.md
python3 tools/estimate_vs_reported.py traces/Best__*.jsonl -o evidence/estimate_vs_reported.md
```
`RESULTS.md` is computed only from `runs/`. A task or config with no run prints `MISSING`; a run whose last model call ended on an API error is marked.

## Secrets

API keys live in `.env`, which is ignored by git. See `.env.example` for the names. Run files and traces are scanned for key patterns before being committed.

## Credits

- **Pi** by its authors; this repo only installs it and adds an extension.
- **Harbor** `Pi` agent class: `CopperlinePi` subclasses it and reuses its install and run logic unchanged.
- **`jev-router.ts`**, an example extension shipped with Pi, was the starting point for the shim's structure.
- Parts that are mine: everything under `plugin/router/`, `policy/`, `harbor_adapter/` (the three overrides), `tools/`, and the documents.
