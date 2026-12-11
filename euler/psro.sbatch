#!/bin/bash
# PSRO on Euler (one teammate, 48 cores): round robin -> Nash mix -> best response -> add to pool -> repeat.
#   sbatch --time=02:30:00 euler/psro.sbatch VARIANT MINUTES ITERATIONS      e.g.  discard17 120 3
# Report: results/psro_<variant>_<time>/report.md; best responses: tuning/psro/br_<k>.cfg (copy back to the shared code).
#SBATCH --job-name=pa-psro
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=48
#SBATCH --mem-per-cpu=1G
#SBATCH --time=02:30:00
#SBATCH --output=euler/logs/%x-%j.out
set -euo pipefail
module load stack/2024-06 gcc/12.2.0 2>/dev/null || module load gcc 2>/dev/null || true
cd "${SLURM_SUBMIT_DIR:-$PWD}"
bash ./psro_run.sh "$1" "$2" "${SLURM_CPUS_PER_TASK:-48}" "${3:-3}"
