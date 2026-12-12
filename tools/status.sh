#!/usr/bin/env bash
# Show every Harbor job still running (and the last finished one): phase and time elapsed, plus memory.
# Run it once, or keep it on screen in a second terminal:   watch -n 15 tools/status.sh
cd "$(dirname "$0")/.."
NOW=$(date +%s); shown=0
finished() { python3 -c "import json,sys; r=json.load(open('$1')); sys.exit(0 if r.get('finished_at') else 1)" 2>/dev/null; }
for JOB in $(ls -dt jobs/*/ 2>/dev/null | head -4); do
  NAME=$(basename "$JOB"); START=$(stat -c %W "${JOB%/}"); E=$(( NOW-START ))
  TRIAL=$(ls -dt "$JOB"*/ 2>/dev/null | head -1)
  if [ -f "${JOB}result.json" ] && finished "${JOB}result.json"; then
    [ "$shown" -gt 0 ] && continue          # only show one finished job, the newest
    phase="FINISHED"; [ -f "${TRIAL}verifier/reward.txt" ] && phase="FINISHED, reward $(cat "${TRIAL}verifier/reward.txt")"
  elif [ -z "$TRIAL" ] || [ ! -f "${TRIAL}trial.log" ]; then phase="BUILDING the task image (first time for a task: 3 to 8 min)"
  elif grep -q "pi.txt" "${TRIAL}trial.log"; then phase="AGENT RUNNING or being graded"
  elif grep -q "nvm-sh/nvm" "${TRIAL}trial.log"; then phase="INSTALLING Node and Pi in the container (5 to 9 min)"
  else phase="BUILDING the task image / starting the container"; fi
  printf "%-62s %3dm %02ds  %s\n" "$NAME" $((E/60)) $((E%60)) "$phase"
  shown=$((shown+1))
done
[ "$shown" -eq 0 ] && echo "no jobs yet"
echo; free -h | awk 'NR==1||NR==2'
docker ps --format 'container {{.Names}}  {{.Status}}' 2>/dev/null | head -4
