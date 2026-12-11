#!/bin/bash
# Euler (ETH) batch job: both tuning cohorts in parallel, then the full study, on the free public share
# (max 48 cores, 128 GiB per user).
#   Upload:  scp -r pokerarena <nethz>@euler.ethz.ch:~/      (or git clone on Euler)
#   Submit:  cd ~/pokerarena && sbatch euler.sbatch
#   Watch:   squeue -u $USER ; tail -f tuning/tb_run.log tuning/iro_run.log
#   Results: tuning/ (champions, history) and results/<timestamp>/report.md
#SBATCH --job-name=pokerarena
#SBATCH --ntasks=1
#SBATCH --cpus-per-task=48
#SBATCH --mem-per-cpu=1G
#SBATCH --time=04:00:00

# Compiler: module names change between Euler software stacks. Check once with `module avail gcc`
# and put the right line here; the fallbacks below just try common names.
module load stack/2024-06 gcc/12.2.0 2>/dev/null || module load gcc 2>/dev/null || true
g++ --version | head -1

cd "${SLURM_SUBMIT_DIR:-$PWD}"
make clean >/dev/null && make -s -j8 check
# 220 minutes: 80% tuning (both cohorts at once, 24 threads each), 20% study. Resubmit to continue tuning.
./train.sh 220 "${SLURM_CPUS_PER_TASK:-48}" parallel
