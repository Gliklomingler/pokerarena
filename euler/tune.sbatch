#!/bin/bash
# One teammate tunes one cohort on Euler (48 cores, own account).
#   sbatch --time=01:15:00 euler/tune.sbatch COHORT VARIANTS MINUTES
#   COHORT: tb (v1, total bankroll) | iro (v2, run-off) | gtow (v3, beat GTO Wizard) | fro (v4, beat the MIT 2017 winner)
#   VARIANTS: comma list the cohort is tuned on, e.g. the contest's variant (target cohorts ignore it)
# The new champion is tuning/<cohort>/champion.cfg: copy it back into the shared copy of the code.
#SBATCH --job-name=pa-tune
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=48
#SBATCH --mem-per-cpu=1G
#SBATCH --time=01:15:00
#SBATCH --output=euler/logs/%x-%j.out
set -euo pipefail
COHORT=$1 VARIANTS=$2 MINUTES=$3
module load stack/2024-06 gcc/12.2.0 2>/dev/null || module load gcc 2>/dev/null || true
cd "${SLURM_SUBMIT_DIR:-$PWD}"
make -s -j8 all
./tune.py run --cohort "$COHORT" --variants "$VARIANTS" --minutes "$MINUTES" --threads "${SLURM_CPUS_PER_TASK:-48}"
./tune.py status
