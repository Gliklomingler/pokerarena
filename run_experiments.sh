#!/usr/bin/env bash
# Runs the whole study in a fixed time budget and writes results/<timestamp>/ plus report.md.
#   ./run_experiments.sh [minutes=30] [threads=all cores]
# Experiments (time is split by the weights below):
#   1. per variant, heads-up round robin of the 5 bot types + the opponent pool        (which bot type wins where)
#   2. per variant, paired module ablation: mod vs mod-without-that-module             (which rule handling matters)
#   3. 8-max sit-and-go: round robin, and mod vs mod-noicm                             (tournament format)
#   4. bandit vs mod with memory kept per match vs wiped every hand                     (does opponent learning pay)
set -euo pipefail
cd "$(dirname "$0")"
MINUTES=${1:-30}
THREADS=${2:-$(nproc)}
OUT=results/$(date +%Y%m%d-%H%M)
mkdir -p "$OUT"
make -s -j"$THREADS" arena

POOL=hpi2_harry,hpi_blindbandit,fh_aggressor,fh_mathematician,mit_muscle,neuron_50_70,equity100,call,random
TYPES=mod,hybrid,bandit,hpi1_mc,fh_shark   # modular (eq core), hybrid (HPI core + modules), bandit, HPI #1, rule-based
# Tuned versions, if train.sh / tune.py has run: v1 = total-bankroll cohort, v2 = instant-run-off cohort,
# each with its starting version (gen 0) to show the improvement over the previous version.
PB=()
for c in tb:v1 iro:v2; do
    dir=tuning/${c%%:*}; name=${c##*:}
    if [[ -f $dir/champion.cfg ]]; then
        PB+=(--param-bot "$name=$dir/champion.cfg" --param-bot "${name}_gen0=$dir/gen_000.cfg")
        TYPES=$TYPES,$name,${name}_gen0
    fi
done
CFR=gtow_fast                               # GTO Wizard CFR: only meaningful heads-up in nlhe (preflop) and auction

# 38.5 for the base study (incl. exposed and discard17), plus 5 variants x 0.75 for each tuned cohort's self-check.
TOTAL_WEIGHT=38.5
for d in tuning/tb tuning/iro; do
    if [[ -f $d/champion.cfg ]]; then TOTAL_WEIGHT=$(python3 -c "print($TOTAL_WEIGHT + 3.75)"); fi
done
mins() { python3 -c "print(round($MINUTES * $1 / $TOTAL_WEIGHT, 3))"; }

run() {  # name weight args...
    local name=$1 w=$2; shift 2
    echo "== $name ($(mins "$w") min)"
    ./arena --minutes "$(mins "$w")" --threads "$THREADS" --csv "$OUT/$name" "${PB[@]}" "$@" | tee "$OUT/$name.txt"
}

for v in nlhe shortdeck bounty auction toss exposed discard17; do
    bots=$TYPES,$POOL
    [[ $v == nlhe || $v == auction ]] && bots=$bots,$CFR
    [[ $v == discard17 ]] && bots=$bots,fro116      # the MIT 2017 winner, in its own variant
    run "rr_${v}" 3 --variant "$v" --bots "$bots" --deals 500
done

run ablate_nlhe_control 1.5 --variant nlhe      --compare mod,mod-none      --bots $POOL --deals 500
run ablate_shortdeck    1.5 --variant shortdeck --compare mod,mod-norules   --bots $POOL --deals 500
run ablate_bounty       1.5 --variant bounty    --compare mod,mod-nobounty  --bots $POOL --deals 500
run ablate_auction      1.5 --variant auction   --compare mod,mod-noauction --bots $POOL --deals 500
run ablate_toss         1.5 --variant toss      --compare mod,mod-nodiscard --bots $POOL --deals 500
run ablate_exposed      1.5 --variant exposed   --compare mod,mod-noexposed --bots $POOL --deals 500
run ablate_discard17    1.5 --variant discard17 --compare mod,mod-nodraw    --bots $POOL,fro116 --deals 500

run sng_rr      3 --format sng --bots $TYPES,$POOL --tables 64
run sng_icm     2 --format sng --compare mod,mod-noicm --bots $POOL --tables 64

run memory_match 1 --variant nlhe --compare bandit,mod --bots $POOL --deals 500 --memory match
run memory_hand  1 --variant nlhe --compare bandit,mod --bots $POOL --deals 500 --memory hand

# Tuned champions vs their starting versions, against the hard bots (paired, same deals).
if [[ ${#PB[@]} -gt 0 ]]; then
    for v in nlhe auction toss exposed discard17; do
        for n in v1 v2; do
            [[ $TYPES == *",$n,"* || $TYPES == *",$n" ]] || continue
            run "self_${n}_${v}" 0.75 --variant "$v" --compare "$n,${n}_gen0" --bots hpi1_mc,neuron_50_70,equity100,fh_shark --deals 500
        done
    done
fi

python3 summarize.py "$OUT" > "$OUT/report.md"
echo "Report: $OUT/report.md"
