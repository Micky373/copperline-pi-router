#!/usr/bin/env bash
# Run one configuration (A, B or Best) over the held-out ids, one task at a time, and collect each
# finished trial into runs/<config>/<task id>/. Safe to re-run: a task that is already collected is skipped.
#
#   ENV_FILE=../pi_router/.env tools/run_config.sh A            # all five held-out ids
#   ENV_FILE=../pi_router/.env tools/run_config.sh B copier-org__copier-2646
#
# All three configs run through the adapter (same Pi retry settings). A and B pin one model with the plugin
# switched off (router_enabled=false); Best loads the plugin.
# Retries: none by Harbor (-r 1 would not retry install errors). The adapter retries only the container install itself.
# Every install retry is logged in the trial log and disclosed in KNOWN_GAPS.md.
set -uo pipefail

CONFIG="${1:?usage: run_config.sh A|B|Best [task id ...]}"; shift
cd "$(dirname "$0")/.."
ENV_FILE="${ENV_FILE:-.env}"
[ -f "$ENV_FILE" ] || { echo "no env file at $ENV_FILE (set ENV_FILE=...)"; exit 1; }
set -a; . "$ENV_FILE"; set +a

if [ "$#" -gt 0 ]; then IDS=("$@"); else
  mapfile -t IDS < <(sed -nE 's/^[[:space:]]*[0-9]+[.)][[:space:]]+([A-Za-z0-9_.-]+)[[:space:]]*$/\1/p' HELDOUT.md)
fi
[ "${#IDS[@]}" -gt 0 ] || { echo "no task ids found"; exit 1; }

ADAPTER=harbor_adapter.copperline_pi:CopperlinePi   # all three configs use it, so retry settings match
COMMON=(--skip-credential-checks --ak version=1.9.1 --ak max_turns=25
        --agent-setup-timeout-multiplier 3 -n 1 -r 0 -o jobs)
case "$CONFIG" in
  A)    export PYTHONPATH=.
        CMD=(harbor run -a "$ADAPTER" -m google/gemini-3.5-flash-lite "${COMMON[@]}" --ak router_enabled=false
             --ae GEMINI_API_KEY="$GEMINI_API_KEY") ;;
  B)    export PYTHONPATH=.
        CMD=(harbor run -a "$ADAPTER" -m nvidia/nemotron-3.5-lightning-30b-a3b "${COMMON[@]}" --ak router_enabled=false
             --ae NVIDIA_API_KEY="$NVIDIA_API_KEY") ;;
  Best) export PYTHONPATH=.
        CMD=(harbor run -a "$ADAPTER" -m copperline/router "${COMMON[@]}"
             --ak router_config=best --ae GEMINI_API_KEY="$GEMINI_API_KEY" --ae NVIDIA_API_KEY="$NVIDIA_API_KEY") ;;
  *)    echo "config must be A, B or Best"; exit 1 ;;
esac

mkdir -p jobs
SUMMARY=()
trap 'echo; echo "interrupted: stopping the loop"; exit 130' INT TERM   # Ctrl+C stops the whole loop, not just one task
for id in "${IDS[@]}"; do
  if [ -f "runs/$CONFIG/$id/result.json" ]; then echo "[skip] $CONFIG $id already collected"; continue; fi
  job="${CONFIG}__${id}__$(date +%H%M%S)"
  echo "[run ] $CONFIG $id  ($(date +%T))  job=$job   (watch it from another terminal: tools/status.sh)"
  started=$(date +%s)
  "${CMD[@]}" -t "swe-rebench/$id" --job-name "$job" 2>&1 | tail -n 25 >> "jobs/run_config.log"
  took=$(( $(date +%s) - started ))
  if python3 tools/make_results.py collect "jobs/$job" --config "$CONFIG"; then
    reward=$(cat "runs/$CONFIG/$id/reward.txt" 2>/dev/null || echo "?")
    echo "[ok  ] $CONFIG $id collected, reward $reward, took $((took/60))m$((took%60))s"
    SUMMARY+=("ok    $id  reward $reward  $((took/60))m")
  else
    echo "[FAIL] $CONFIG $id: nothing collected (took $((took/60))m$((took%60))s); see jobs/$job and jobs/run_config.log"
    SUMMARY+=("FAIL  $id  $((took/60))m")
  fi
done
echo; echo "done: $CONFIG"; printf "  %s\n" "${SUMMARY[@]:-nothing run}"
