# Running on Euler with several teammates

Contest day has one variant, so the useful split is by **bot pairings**: every teammate submits one shard of the
same round robin on their own Euler account (48 cores each on the public share), and one person merges the shards.

1. Everyone copies the same pokerarena folder (including `tuning/`) to Euler:
   `scp -r pokerarena <nethz>@euler.ethz.ch:~/` (or `rsync -a --exclude data/fro116 ...`; `make` rebuilds that data).
2. One person prints the commands: `python3 euler/make_jobs.py --variant <variant> --teammates 4 --minutes 50`
   (writes `euler/jobs_<variant>_<tag>.md` to paste into the team chat). Modes:
   - `--mode rr` (default): N shards of one round robin (pairings split by index % N).
   - `--mode tune`: each teammate tunes one cohort (iro, tb, and the variant's target cohort if any).
   - `--mode mix`: teammate 1 tunes iro, the others split the round robin.
3. Each teammate runs their line (`sbatch ...`) in `~/pokerarena`; `squeue -u $USER` shows it, logs in `euler/logs/`.
4. Everyone sends their `results/euler_<variant>_<tag>/shard_*` files (small CSVs) to one person, who puts them in one
   folder and runs `python3 tools/merge_shards.py <folder> --strong hpi1_mc,neuron_50_70,...`
   -> `merged_report.md` (bankroll, pairings won, instant run-off place, speed, illegal actions) and `merged_pairs.csv`.

Notes: the compiler module line (`module load stack/2024-06 gcc/12.2.0`) is a guess; check `module avail gcc` once.
Shards that played different numbers of deals merge exactly (raw sums). A pairing no shard played is listed as missing.

PSRO on Euler (one teammate, one variant): `sbatch --time=02:30:00 euler/psro.sbatch <variant> 120 3`.
After unpacking an archive made on Windows, `make` restores the scripts' executable bits.
