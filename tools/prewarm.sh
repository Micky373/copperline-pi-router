#!/usr/bin/env bash
# Pre-build the Docker images of held-out tasks, in parallel, so the real runs find them in Docker's build cache.
#
# Why: every task's Dockerfile downloads the `uv` tool from GitHub, which runs at about 15 KB/s on this connection
# (about 20 minutes per task) but scales with the number of connections. Building the tasks side by side overlaps
# those downloads. This changes nothing about the tasks: it builds each task's own, unmodified Dockerfile, and
# Harbor then reuses the cached layers (Docker keeps the cache; Harbor only removes the finished containers).
#
#   tools/prewarm.sh                       # all five held-out ids
#   tools/prewarm.sh copier-org__copier-2646 ...      # chosen ids
# Logs: jobs/prewarm_<id>.log
set -uo pipefail
cd "$(dirname "$0")/.."
if [ "$#" -gt 0 ]; then IDS=("$@"); else
  mapfile -t IDS < <(sed -nE 's/^[[:space:]]*[0-9]+[.)][[:space:]]+([A-Za-z0-9_.-]+)[[:space:]]*$/\1/p' HELDOUT.md)
fi
DIR="$HOME/pi_sandbox/prewarm"; mkdir -p "$DIR" jobs
for id in "${IDS[@]}"; do
  (
    harbor task download "swe-rebench/$id" -o "$DIR" --overwrite true >"jobs/prewarm_$id.log" 2>&1 || { echo "[FAIL] $id: task download failed, see jobs/prewarm_$id.log"; exit 1; }
    # The GitHub download inside the build is reset now and then; every attempt keeps the layers that succeeded.
    for attempt in 1 2 3 4 5; do
      if docker build -t "prewarm-$id" "$DIR/$id/environment" >>"jobs/prewarm_$id.log" 2>&1; then
        echo "[ok  ] $id image cached (attempt $attempt, $(date +%T))"; exit 0
      fi
      echo "[retry] $id attempt $attempt failed ($(date +%T))"; sleep 10
    done
    echo "[FAIL] $id: 5 attempts failed, see jobs/prewarm_$id.log"
  ) &
done
echo "started ${#IDS[@]} builds in parallel; waiting (each about 5 to 20 minutes)..."
wait
echo "prewarm finished"
