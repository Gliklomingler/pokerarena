#!/usr/bin/env bash
# Beat one top bot in its own variant: baseline v2 vs the target, ~85 min of target tuning (starts from v2), then checks.
# Usage: ./target_run.sh TARGET [MINUTES=120] [THREADS=16]     TARGET: gtow (GTO Wizard, auction) | fro (MIT 2017 winner,
# discard hold'em). Started by start_fro.bat (fro). gtow_run.sh is the older script for gtow only.
set -euo pipefail
cd "$(dirname "$0")"
TARGET=${1:?usage: ./target_run.sh gtow|fro [MINUTES] [THREADS]}; MIN=${2:-120}; THREADS=${3:-16}
case $TARGET in
    gtow) BOT=gtow_fast; VARIANT=auction; NAME=v3 ;;
    fro)  BOT=fro116;    VARIANT=discard17; NAME=v4 ;;
    *) echo "unknown target $TARGET"; exit 1 ;;
esac
TS=$(date +%Y%m%d-%H%M); OUT=results/${TARGET}_$TS; mkdir -p "$OUT"
m() { python3 -c "print(round($MIN * $1 / 120, 2))"; }
HARD=hpi1_mc,neuron_50_70,equity100,fh_shark
V2=tuning/iro/champion.cfg
[[ -f $V2 ]] || { echo "missing $V2 (run the iro tuning first)"; exit 1; }
make -s check
a() { local name=$1; shift; echo "== $name"; ./arena --threads "$THREADS" --csv "$OUT/$name" "$@" | tee "$OUT/$name.txt"; }

echo "### before: v2 vs $BOT, $VARIANT"
a before_h2h --variant $VARIANT --param-bot v2=$V2 --bots v2,$BOT --deals 500 --minutes "$(m 8)"
a before_draw_module --variant $VARIANT --compare mod,mod-nodraw --bots $HARD,$BOT --deals 500 --minutes "$(m 3)" || true

echo "### tuning $NAME (cohort $TARGET): must beat $BOT head-to-head, guards vs the other hard bots"
TUNE_EVAL_MIN=2 ./tune.py run --cohort $TARGET --minutes "$(m 82)" --threads "$THREADS" | tee "$OUT/tune.log"

VN=tuning/$TARGET/champion.cfg
PB=(--param-bot v2=$V2 --param-bot $NAME=$VN)
echo "### after"
a after_vs_target  --variant $VARIANT "${PB[@]}" --compare $NAME,v2 --bots $BOT --deals 500 --minutes "$(m 9)"
a after_rr         --variant $VARIANT "${PB[@]}" --bots $NAME,v2,$BOT,$HARD --deals 500 --minutes "$(m 9)"
for v in nlhe toss $VARIANT; do
    a "after_vs_hard_$v" --variant "$v" "${PB[@]}" --compare $NAME,v2 --bots $HARD --deals 500 --minutes "$(m 3)"
done

set +e  # the summary is best-effort
{
  echo "# v2/$NAME vs $BOT in $VARIANT ($TS)"
  echo; echo "Before, v2 vs $BOT (bb/100 for each bot):"; grep -E "^(v2|$BOT) " "$OUT/before_h2h.txt"
  echo; echo "Tuning:"; ./tune.py status | sed -n "/^$TARGET/,\$p"
  echo; echo "$NAME champion (differences from v2):"; diff <(./arena --print-params $V2) <(./arena --print-params $VN) | grep '^>' || echo "(same as v2)"
  echo; echo "After:"; grep -h "minus" "$OUT"/after_*.txt
  echo; echo "Round robin in $VARIANT (bb/100 vs the field):"; grep -E "^($NAME|v2|$BOT|hpi1_mc|neuron_50_70|equity100|fh_shark) " "$OUT/after_rr.txt"
  echo; echo "Head-to-head vs $BOT (bb/100):"
  python3 - "$OUT/after_rr_pairs.csv" "$BOT" "$NAME" <<'PY'
import csv, sys
r = list(csv.reader(open(sys.argv[1]))); h = r[0][1:]
for row in r[1:]:
    if row[0] in (sys.argv[3], "v2"): print(row[0], "vs", sys.argv[2] + ":", row[1 + h.index(sys.argv[2])])
PY
} > "$OUT/summary.md"
cat "$OUT/summary.md"
echo "Summary: $OUT/summary.md"
