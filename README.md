# copperline-pi-router

A model router plugin for the [Pi coding agent](https://www.npmjs.com/package/@earendil-works/pi-coding-agent), built for the TRP2 Week 1 final ("Routed Harness").
Status: work in progress. Sections marked **pending** are not yet proven by a run.

## What is in this repo

| Path | What it is | Written by |
|---|---|---|
| `plugin/router/` | The router: policy loader, decision engines, cost estimator, decision function, trace writer, receipt. Python. | me |
| `plugin/shim/index.ts` | A thin TypeScript shim: Pi extensions must be TypeScript, so this registers the virtual model `copperline/router` and passes facts to the Python router. | me, structure adapted from the `jev-router.ts` example that ships with Pi |
| `plugin/tests/` | Unit tests (`cd plugin && python3 -m unittest discover -s tests`). | me |
| `policy/policy.yaml`, `POLICY.md` | The policy (data) and its plain-words description. Kept separate from the engines. | me |
| `harbor_adapter/` | `CopperlinePi`: a subclass of Harbor's built-in `Pi` agent that uploads the plugin into the task container and adds one `--extension` flag. | me, on top of Harbor's `harbor.agents.installed.pi.Pi` (all install and run logic is Harbor's) |
| `tools/make_results.py` | Collects Harbor runs into `runs/` and computes `RESULTS.md` from them. | me |
| `tools/pool_probe.py`, `evidence/` | The probe that checked the model pool, its output, price sources and the smoke run. | me |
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

1. **Docker.** Install Docker Engine and make sure your user can run `docker ps` without sudo.
2. **Harbor 0.28.0.**
   ```bash
   uv tool install harbor==0.28.0
   harbor --version
   ```
3. **Python tools** (policy loader and tests need PyYAML):
   ```bash
   python3 -m pip install pyyaml      # or: sudo apt install python3-yaml
   ```
4. **Optional, type-check the shim** (never needed to run it):
   ```bash
   cd plugin && npm install --ignore-scripts && npm run typecheck
   ```
5. **Keys.** Copy `.env.example` to `.env` and fill in `GEMINI_API_KEY` and `NVIDIA_API_KEY`. `.env` is git-ignored. Never commit it.

Check the tests pass before any run:
```bash
cd plugin && python3 -m unittest discover -s tests
```

## Run

All commands run from the repo root. Load the keys first:
```bash
set -a; source .env; set +a
```
Run one task at a time (`-n 1`). The first run in a container spends about 5 minutes installing Node and Pi, hence the longer setup timeout. Replace `<task id>` with an id from `HELDOUT.md`.

**Config A: Pi pinned to the strong model** (Harbor's built-in agent, no plugin):
```bash
harbor run -a pi -m google/gemini-3.5-flash-lite --skip-credential-checks \
  --ak version=1.9.1 --ak max_turns=25 \
  --ae GEMINI_API_KEY="$GEMINI_API_KEY" \
  --agent-setup-timeout-multiplier 3 \
  -t swe-rebench/<task id> -n 1
```

**Config B: Pi pinned to the cheap model:**
```bash
harbor run -a pi -m nvidia/nemotron-3.5-lightning-30b-a3b --skip-credential-checks \
  --ak version=1.9.1 --ak max_turns=25 \
  --ae NVIDIA_API_KEY="$NVIDIA_API_KEY" \
  --agent-setup-timeout-multiplier 3 \
  -t swe-rebench/<task id> -n 1
```

**Config Best: Pi with the plugin** (**pending**: this command is being proven; see `runs/RUNLOG.md`):
```bash
PYTHONPATH=. harbor run -a harbor_adapter.copperline_pi:CopperlinePi \
  -m copperline/router --skip-credential-checks \
  --ak version=1.9.1 --ak max_turns=25 --ak router_config=best \
  --ae GEMINI_API_KEY="$GEMINI_API_KEY" --ae NVIDIA_API_KEY="$NVIDIA_API_KEY" \
  --agent-setup-timeout-multiplier 3 \
  -t swe-rebench/<task id> -n 1
```
The router writes its decision trace inside the container to `/logs/agent/trace.jsonl`; Harbor copies it to `jobs/<job>/<trial>/agent/trace.jsonl`.

`max_turns=25` caps the number of model turns per run. All three configs use the same cap.

## Collect results and build RESULTS.md

After each run, copy it into `runs/` under its config name, then rebuild the table:
```bash
python3 tools/make_results.py collect jobs/<job folder> --config A      # or B, or Best
python3 tools/make_results.py build
```
`RESULTS.md` is computed only from `runs/`. A task or config with no run prints `MISSING`.

## Secrets

API keys live in `.env`, which is ignored by git. See `.env.example` for the names. Run files and traces are scanned for key patterns before being committed.

## Credits

- **Pi** by its authors; this repo only installs it and adds an extension.
- **Harbor** `Pi` agent class: `CopperlinePi` subclasses it and reuses its install and run logic unchanged.
- **`jev-router.ts`**, an example extension shipped with Pi, was the starting point for the shim's structure.
- Parts that are mine: everything under `plugin/router/`, `policy/`, `harbor_adapter/` (the three overrides), `tools/`, and the documents.
