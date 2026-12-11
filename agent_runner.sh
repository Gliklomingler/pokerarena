#!/usr/bin/env bash
# Job runner for unattended loops. Start once in WSL, from this folder:   ./agent_runner.sh
# It polls queue/ for *.job files (one line each) and runs ONLY these allowlisted commands:
#   train MINUTES                      ./train.sh MINUTES <all cores>
#   tune  tb|iro MINUTES [VARIANTS]    ./tune.py run --cohort ... (VARIANTS: comma list of variant names)
#   study MINUTES                      ./run_experiments.sh MINUTES <all cores>
#   check                              make check
#   stop                               stop the runner
# Status: queue/status.txt; logs: queue/logs/; finished jobs: queue/done/ (with exit code). Ctrl+C stops it.
set -uo pipefail
cd "$(dirname "$0")"
mkdir -p queue/logs queue/done queue/running
THREADS=$(nproc)
status() { printf '%s\n' "$(date '+%F %T') $*" > queue/status.txt; }
status "idle (runner pid $$, $THREADS threads)"
echo "pokerarena runner: watching $(pwd)/queue ($THREADS threads). Ctrl+C to stop."
while true; do
    job=$(ls queue/*.job 2>/dev/null | sort | head -1)
    if [[ -z $job ]]; then sleep 20; continue; fi
    name=$(basename "$job" .job)
    read -r cmd a1 a2 a3 extra < "$job" || true
    mv "$job" "queue/running/$name.job"
    log="queue/logs/$(date +%Y%m%d-%H%M%S)_$name.log"
    num='^[0-9]+([.][0-9]+)?$'
    run=()
    case "$cmd" in
        train) [[ ${a1:-} =~ $num && -z ${a2:-} ]] && run=(./train.sh "$a1" "$THREADS") ;;
        tune)  [[ ${a1:-} =~ ^(tb|iro)$ && ${a2:-} =~ $num && ( -z ${a3:-} || ${a3:-} =~ ^[a-z,]+$ ) && -z ${extra:-} ]] &&
                   run=(./tune.py run --cohort "$a1" --minutes "$a2" --threads "$THREADS" ${a3:+--variants "$a3"}) ;;
        study) [[ ${a1:-} =~ $num && -z ${a2:-} ]] && run=(./run_experiments.sh "$a1" "$THREADS") ;;
        check) [[ -z ${a1:-} ]] && run=(make -j"$THREADS" check) ;;
        stop)  mv "queue/running/$name.job" queue/done/; status "stopped"; echo "stopped"; exit 0 ;;
    esac
    if [[ ${#run[@]} -eq 0 ]]; then
        echo "rejected (not on the allowlist): $(cat "queue/running/$name.job")" > "$log"
        mv "queue/running/$name.job" "queue/done/$name.rejected"
        status "idle (rejected $name)"
        continue
    fi
    status "running $name: ${run[*]} (log $log)"
    echo "$(date '+%F %T') start $name: ${run[*]}"
    make -s -j"$THREADS" arena >> "$log" 2>&1
    "${run[@]}" >> "$log" 2>&1
    rc=$?
    mv "queue/running/$name.job" "queue/done/$name.exit$rc"
    status "idle (last: $name exit $rc at $(date '+%T'))"
    echo "$(date '+%F %T') done $name (exit $rc)"
done
