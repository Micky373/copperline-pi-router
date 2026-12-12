# First held-out runs, turn cap 25 (set aside)

Four runs made with `max_turns=25` and with Pi's retry settings **not applied** (they were written to a folder Pi does not read, so Pi used its defaults: 3 agent retries, 0 provider retries). They are kept as evidence and are **not** in `runs/` or `RESULTS.md`, because the cap was then raised to 50 for all configurations (`KNOWN_GAPS.md` row 13, `runs/RUNLOG.md`).

| Config | Task | Reward | Agent steps | How it ended |
|---|---|---|---|---|
| A | nesquena__hermes-webui-330_interface | 0.0 | 23 | Gemini 429 "quota exceeded", after 503 retries; Pi did not retry the 429 |
| B | nesquena__hermes-webui-330_interface | 0.0 | 25 | stopped at the 25-turn cap |
| B | pyinfra-dev__pyinfra-1679_interface | 0.0 | 25 | stopped at the 25-turn cap |
| B | copier-org__copier-2646 | 0.0 | 25 | stopped at the 25-turn cap |

Each folder has `result.json`, `trajectory.json`, `reward.txt` and `SOURCE.txt` (the Harbor job it came from).
