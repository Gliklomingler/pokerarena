#!/usr/bin/env bash
# PSRO on one variant: round robin of the pool -> Nash mix -> best response (tuning cohort psro) -> add it to the pool
# -> repeat. Usage: ./psro_run.sh VARIANT [MINUTES=120] [THREADS=16] [ITERATIONS=3]
# Time split (of MINUTES, for 3 iterations): 13% first round robin; per iteration 17% best response + 6% for the new
# bot's matches (about 80% in all, the rest absorbs overruns);
# then the final Nash report. Results in results/psro_<variant>_<time>/ (report.md), best responses tuning/psro/br_<k>.cfg.
set -euo pipefail
cd "$(dirname "$0")"
V=${1:?usage: ./psro_run.sh VARIANT [MINUTES] [THREADS] [ITERATIONS]}; MIN=${2:-120}; THREADS=${3:-16}; IT=${4:-3}
TS=$(date +%Y%m%d-%H%M); OUT=results/psro_${V}_$TS; mkdir -p "$OUT" tuning/psro
m() { python3 -c "print(round($MIN * $1 / 120, 2))"; }
make -s all

# The pool: our tuned versions (if present), our base bots, the strong and some weak references, the variant's top bot.
PB=(); PBS=""; POOL=""
for c in tb:v1 iro:v2 gtow:v3 fro:v4; do
    f=$PWD/tuning/${c%%:*}/champion.cfg
    [[ -f $f ]] || continue
    PB+=(--param-bot "${c##*:}=$f"); PBS+="${c##*:}=$f,"; POOL+="${c##*:},"
done
POOL+="mod,hybrid,hpi1_mc,neuron_50_70,equity100,fh_shark,mit_muscle,hpi2_harry"
case $V in nlhe|auction) POOL+=",gtow_fast" ;; discard17) POOL+=",fro116" ;; esac

echo "### round robin of the pool ($POOL)"
./arena --variant "$V" --bots "$POOL" "${PB[@]}" --deals 500 --minutes "$(m 16)" --threads "$THREADS" --csv "$OUT/rr0" | tee "$OUT/rr0.txt"

# Each best response starts from the previous one (first: v2); a fresh tuning state per iteration.
[[ -f tuning/psro/champion.cfg ]] || cp tuning/iro/champion.cfg tuning/psro/champion.cfg 2>/dev/null || cp params/base_hpi.cfg tuning/psro/champion.cfg
for k in $(seq 1 "$IT"); do
    echo "### iteration $k: Nash mix"
    python3 tools/nash.py "$OUT" --variant "$V" --param-bots "$PBS" --write tuning/psro/mix.json | tee "$OUT/nash_$k.txt"
    rm -f tuning/psro/state.json
    echo "### iteration $k: best response to the mix"
    ./tune.py run --cohort psro --minutes "$(m 20)" --threads "$THREADS" | tee "$OUT/br_$k.log"
    cp tuning/psro/champion.cfg "tuning/psro/br_$k.cfg"
    NAME=psro$k
    PB+=(--param-bot "$NAME=$PWD/tuning/psro/br_$k.cfg"); PBS+="$NAME=$PWD/tuning/psro/br_$k.cfg,"; POOL+=",$NAME"
    echo "### iteration $k: $NAME against the pool"
    ./arena --variant "$V" --hero "$NAME" --bots "$POOL" "${PB[@]}" --deals 500 --minutes "$(m 7)" --threads "$THREADS" \
            --csv "$OUT/hero_$k" | tee "$OUT/hero_$k.txt"
done

set +e  # the report is best-effort
python3 tools/nash.py "$OUT" --variant "$V" > "$OUT/nash_final.txt"
python3 tools/merge_shards.py "$OUT" --strong hpi1_mc,neuron_50_70,fh_shark,gtow_fast,fro116 --out "$OUT/merged" > /dev/null
{
  echo "# PSRO on $V ($TS), $IT iterations"
  echo; echo "Final Nash mix (weight; bb/100 against the mix):"; echo '```'; cat "$OUT/nash_final.txt"; echo '```'
  for k in $(seq 1 "$IT"); do
      echo; echo "Iteration $k: mix the best response was trained against"; echo '```'
      sed -n '/^bot/,/^not played\|^mix written/p' "$OUT/nash_$k.txt" | awk '$2+0 > 0 || /^bot/'
      echo '```'; grep -E "promotions|ACCEPTED" "$OUT/br_$k.log" | tail -4
  done
  echo; cat "$OUT/merged_report.md"
} > "$OUT/report.md"
cat "$OUT/report.md"
echo "Report: $OUT/report.md"
