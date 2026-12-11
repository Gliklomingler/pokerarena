#!/usr/bin/env bash
# v2 vs GTO Wizard (auction): baseline, ~85 min of "gtow" tuning (cohort v3, starts from v2), then the after-checks.
# Usage: ./gtow_run.sh [MINUTES=120] [THREADS=16]     Started by start_gtow.bat.
set -euo pipefail
cd "$(dirname "$0")"
MIN=${1:-120}; THREADS=${2:-16}
TS=$(date +%Y%m%d-%H%M); OUT=results/gtow_$TS; mkdir -p "$OUT"
m() { python3 -c "print(round($MIN * $1 / 120, 2))"; }
HARD=hpi1_mc,neuron_50_70,equity100,fh_shark
V2=tuning/iro/champion.cfg
[[ -f $V2 ]] || { echo "missing $V2 (run the iro tuning first)"; exit 1; }
make -s check
a() { local name=$1; shift; echo "== $name"; ./arena --threads "$THREADS" --csv "$OUT/$name" "$@" | tee "$OUT/$name.txt"; }

echo "### before: v2 vs GTO Wizard, auction"
a before_h2h --variant auction --param-bot v2=$V2 --bots v2,gtow_fast --deals 500 --minutes "$(m 8)"

echo "### tuning v3 (cohort gtow): must beat gtow_fast head-to-head, guards vs the other hard bots"
TUNE_EVAL_MIN=2 ./tune.py run --cohort gtow --minutes "$(m 85)" --threads "$THREADS" | tee "$OUT/tune.log"

V3=tuning/gtow/champion.cfg
PB=(--param-bot v2=$V2 --param-bot v3=$V3)
echo "### after"
a after_vs_gtow   --variant auction "${PB[@]}" --compare v3,v2 --bots gtow_fast --deals 500 --minutes "$(m 9)"
a after_rr_auction --variant auction "${PB[@]}" --bots v3,v2,gtow_fast,$HARD --deals 500 --minutes "$(m 9)"
for v in nlhe toss auction; do
    a "after_vs_hard_$v" --variant "$v" "${PB[@]}" --compare v3,v2 --bots $HARD --deals 500 --minutes "$(m 3)"
done
a after_sng --format sng "${PB[@]}" --compare v3,v2 --bots $HARD --tables 64 --minutes "$(m 3)"

set +e  # the summary is best-effort
{
  echo "# v2/v3 vs GTO Wizard ($TS)"
  echo; echo "Before, v2 vs gtow_fast (auction, bb/100 for each bot):"; grep -E "^(v2|gtow_fast) " "$OUT/before_h2h.txt"
  echo; echo "Tuning:"; ./tune.py status | sed -n '/^gtow/,$p'
  echo; echo "v3 champion:"; diff <(./arena --print-params $V2) <(./arena --print-params $V3) | grep '^>' || echo "(same as v2)"
  echo; echo "After:"; grep -h "minus" "$OUT"/after_*.txt
  echo; echo "Auction round robin (bb/100 vs the field):"; grep -E "^(v3|v2|gtow_fast|hpi1_mc|neuron_50_70|equity100|fh_shark) " "$OUT/after_rr_auction.txt"
  echo; echo "Head-to-head v3 vs gtow_fast (row vs column, bb/100):"
  python3 - "$OUT/after_rr_auction_pairs.csv" <<'PY'
import csv, sys
r = list(csv.reader(open(sys.argv[1]))); h = r[0][1:]
for row in r[1:]:
    if row[0] in ("v3", "v2"): print(row[0], "vs gtow_fast:", row[1 + h.index("gtow_fast")])
PY
} > "$OUT/summary.md"
cat "$OUT/summary.md"
echo "Summary: $OUT/summary.md"
