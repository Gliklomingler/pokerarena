#!/usr/bin/env bash
# Trains both cohorts, then checks the champions against everything.
#   ./train.sh [minutes=60] [threads=all cores] [parallel]
#   v1 = total-bankroll cohort (tuning/tb), v2 = instant-run-off cohort (tuning/iro).
#   Without "parallel": tb, then iro, each 40% of the time, then a 20% check (run_experiments.sh).
#   With "parallel" (big machines, e.g. Euler 48 cores): both cohorts at once on half the threads each.
# Runs resume: champions and history stay in tuning/ between runs.
set -euo pipefail
cd "$(dirname "$0")"
MINUTES=${1:-60}
THREADS=${2:-$(nproc)}
MODE=${3:-serial}
make -s -j"$THREADS" arena
t() { python3 -c "print(round($MINUTES * $1, 2))"; }
mkdir -p tuning
if [[ $MODE == parallel ]]; then
    half=$(( THREADS / 2 ))
    ./tune.py run --cohort tb  --minutes "$(t 0.8)" --threads "$half" > tuning/tb_run.log 2>&1 &
    ./tune.py run --cohort iro --minutes "$(t 0.8)" --threads "$half" > tuning/iro_run.log 2>&1 &
    wait
else
    ./tune.py run --cohort tb  --minutes "$(t 0.4)" --threads "$THREADS" | tee -a tuning/tb_run.log
    ./tune.py run --cohort iro --minutes "$(t 0.4)" --threads "$THREADS" | tee -a tuning/iro_run.log
fi
./tune.py status
./run_experiments.sh "$(t 0.2)" "$THREADS"
