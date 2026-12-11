#!/bin/bash
# One teammate's share of a round robin on Euler (ETH), on that teammate's own account (48 cores each).
#   sbatch euler/rr_shard.sbatch VARIANT BOTS K N MINUTES [TAG]
#   e.g. sbatch --time=01:15:00 euler/rr_shard.sbatch discard17 v2,v4,fro116,hpi1_mc 0 4 60 day1
# Plays the pairings with index % N == K of the round robin of BOTS, keeps going until MINUTES have passed, and writes
# results/euler_<variant>_<tag>/shard_<K>of<N>_* (CSV). Collect all shards in one folder, then
#   python3 tools/merge_shards.py <folder> --strong hpi1_mc,neuron_50_70,...
# Tuned versions are loaded by name if their files exist: v1 = tuning/tb, v2 = tuning/iro, v3 = tuning/gtow,
# v4 = tuning/fro (champion.cfg). Every teammate must use the same copy of the code and tuning/ folder.
#SBATCH --job-name=pa-rr
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=48
#SBATCH --mem-per-cpu=1G
#SBATCH --time=01:15:00
#SBATCH --output=euler/logs/%x-%j.out
set -euo pipefail
VARIANT=$1 BOTS=$2 K=$3 N=$4 MINUTES=$5 TAG=${6:-run}
module load stack/2024-06 gcc/12.2.0 2>/dev/null || module load gcc 2>/dev/null || true
cd "${SLURM_SUBMIT_DIR:-$PWD}"
make -s -j8 all
PB=()
for c in tb:v1 iro:v2 gtow:v3 fro:v4; do
    f=tuning/${c%%:*}/champion.cfg
    [[ -f $f ]] && PB+=(--param-bot "${c##*:}=$f")
done
OUT=results/euler_${VARIANT}_${TAG}
mkdir -p "$OUT"
./arena --variant "$VARIANT" --bots "$BOTS" --shard "$K/$N" --minutes "$MINUTES" --deals 500 \
        --threads "${SLURM_CPUS_PER_TASK:-48}" --csv "$OUT/shard_${K}of${N}" "${PB[@]}" | tee "$OUT/shard_${K}of${N}.txt"
echo "done: $OUT/shard_${K}of${N}_*  (send this folder's shard files to whoever merges)"
