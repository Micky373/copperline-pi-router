#!/usr/bin/env bash
# Show where the newest Harbor job is: phase, time elapsed, and how much the agent has done.
# Run it once, or keep it on screen in a second terminal:   watch -n 15 tools/status.sh
cd "$(dirname "$0")/.."
JOB=$(ls -dt jobs/*/ 2>/dev/null | head -1)
[ -n "$JOB" ] || { echo "no jobs yet"; exit 0; }
TRIAL=$(ls -dt "$JOB"*/ 2>/dev/null | head -1)
START=$(stat -c %W "${JOB%/}")
NOW=$(date +%s)
printf "job      %s\n" "$(basename "$JOB")"
printf "elapsed  %dm %02ds   (now %s)\n" $(( (NOW-START)/60 )) $(( (NOW-START)%60 )) "$(date +%T)"
if [ -f "${JOB}result.json" ] && python3 -c "import json,sys; r=json.load(open('${JOB}result.json')); sys.exit(0 if r.get('finished_at') else 1)" 2>/dev/null; then
  echo "phase    FINISHED (see the summary printed by Harbor, or ${JOB}result.json)"
elif [ -z "$TRIAL" ] || [ ! -f "${TRIAL}trial.log" ]; then
  echo "phase    starting"
elif ! grep -q "pi.txt" "${TRIAL}trial.log"; then
  echo "phase    INSTALLING Node and Pi in the container (normally 5 to 9 minutes)"
  grep -i "attempt" "${TRIAL}trial.log" | tail -2 | cut -c1-160
elif [ -f "${TRIAL}verifier/reward.txt" ]; then
  echo "phase    FINISHED, reward $(cat "${TRIAL}verifier/reward.txt")"
else
  echo "phase    AGENT RUNNING (or being graded)"
  [ -f "${TRIAL}agent/trace.jsonl" ] && echo "router   $(wc -l < "${TRIAL}agent/trace.jsonl") decisions so far"
  [ -f "${TRIAL}agent/pi.txt" ] && echo "agent    $(grep -c '"type":"turn_start"' "${TRIAL}agent/pi.txt") model turns so far (max 25)"
fi
docker ps --format 'container {{.Names}}  {{.Status}}' 2>/dev/null | head -2
