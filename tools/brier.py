"""Brier score of PREDICTIONS.md against what actually happened.

    python3 tools/brier.py evidence/failure_outcomes.json

The outcomes file maps each scenario id in PREDICTIONS.md to {"happened": true|false, "evidence": "<file or trace>"}.
The score is the mean of (p - outcome)^2 over the scenarios: 0 is perfect, 0.25 is what always saying 0.5 scores,
and 1 is always confidently wrong (Brier 1950). Every scenario in PREDICTIONS.md must have an outcome, and the
script refuses an outcome without evidence, so a score can only be computed from stated facts.
"""
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Tuple

REPO = Path(__file__).resolve().parents[1]
ROW = re.compile(r"^\|[^|]*\|\s*`([a-z0-9\-]+)`\s*\|[^|]*\|\s*([01](?:\.\d+)?)\s*\|\s*$")


def read_predictions(path: Path) -> Dict[str, float]:
    preds = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        m = ROW.match(line.strip())
        if m:
            preds[m.group(1)] = float(m.group(2))
    return preds


def brier(preds: Dict[str, float], outcomes: Dict[str, dict]) -> Tuple[float, List[Tuple[str, float, int, float]]]:
    missing = [s for s in preds if s not in outcomes]
    if missing:
        raise ValueError("no outcome recorded for: " + ", ".join(missing))
    rows = []
    for scenario, p in preds.items():
        o = outcomes[scenario]
        if not str(o.get("evidence", "")).strip():
            raise ValueError("outcome for %s has no evidence" % scenario)
        happened = 1 if o["happened"] else 0
        rows.append((scenario, p, happened, (p - happened) ** 2))
    return sum(r[3] for r in rows) / len(rows), rows


def format_table(score: float, rows) -> str:
    lines = ["| Scenario | Predicted P | Happened (1/0) | (P - outcome)^2 |", "|---|---|---|---|"]
    for scenario, p, happened, sq in rows:
        lines.append("| `%s` | %.2f | %d | %.4f |" % (scenario, p, happened, sq))
    lines.append("")
    lines.append("**Brier score: %.4f** (mean of the last column; 0 is perfect, 0.25 is always saying 0.5)." % score)
    return "\n".join(lines)


def main(argv: List[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    preds = read_predictions(REPO / "PREDICTIONS.md")
    outcomes = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    score, rows = brier(preds, outcomes)
    print(format_table(score, rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
