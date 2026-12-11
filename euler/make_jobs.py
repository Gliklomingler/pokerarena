#!/usr/bin/env python3
"""Print the Euler commands for each teammate (one variant, several accounts at once).

  python3 euler/make_jobs.py --variant discard17 --teammates 4 --minutes 50 [--mode rr|tune|mix] [--bots a,b,c] [--tag day1]

rr   (default) every teammate plays one shard of the same round robin (pairings split by index % N); then merge.
tune every teammate tunes one cohort on the variant (tb, iro, then the target cohorts that fit, then repeats).
mix  teammate 1 tunes iro on the variant, the others split the round robin.
The commands are also written to euler/jobs_<variant>_<tag>.md to paste into the team chat.
"""
import argparse
import os

HARD = ["hpi1_mc", "neuron_50_70", "equity100", "fh_shark"]
NATIVE = {"nlhe": ["gtow_fast"], "auction": ["gtow_fast"], "discard17": ["fro116"]}
WEAK = ["mit_muscle", "hpi2_harry", "fh_mathematician"]
VERSIONS = [("tb", "v1"), ("iro", "v2"), ("gtow", "v3"), ("fro", "v4")]
TARGET_COHORT = {"auction": "gtow", "discard17": "fro"}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", required=True)
    ap.add_argument("--teammates", type=int, default=4)
    ap.add_argument("--minutes", type=float, default=50)
    ap.add_argument("--mode", choices=["rr", "tune", "mix"], default="rr")
    ap.add_argument("--bots", default="")
    ap.add_argument("--tag", default="run")
    a = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    have = [v for c, v in VERSIONS if os.path.exists(os.path.join(root, "tuning", c, "champion.cfg"))]
    bots = a.bots.split(",") if a.bots else have + ["mod", "hybrid"] + HARD + NATIVE.get(a.variant, []) + WEAK
    wall = int(a.minutes) + 15
    time_arg = f"--time={wall // 60:02d}:{wall % 60:02d}:00"
    N = a.teammates
    lines = [f"# Euler jobs: variant {a.variant}, {N} teammates, {a.minutes:g} min each, mode {a.mode}", "",
             "Everyone: same copy of pokerarena (incl. tuning/) in ~/pokerarena on Euler, then `cd ~/pokerarena`.", ""]
    jobs = []
    if a.mode == "tune":
        cohorts = ["iro", "tb"] + ([TARGET_COHORT[a.variant]] if a.variant in TARGET_COHORT else [])
        for k in range(N):
            c = cohorts[k % len(cohorts)]
            jobs.append(f"sbatch {time_arg} euler/tune.sbatch {c} {a.variant} {a.minutes:g}")
    else:
        tuners = 1 if a.mode == "mix" else 0
        shards = N - tuners
        if shards < 1:
            raise SystemExit("mix needs at least 2 teammates")
        if tuners:
            jobs.append(f"sbatch {time_arg} euler/tune.sbatch iro {a.variant} {a.minutes:g}")
        for k in range(shards):
            jobs.append(f"sbatch {time_arg} euler/rr_shard.sbatch {a.variant} {','.join(bots)} {k} {shards} "
                        f"{a.minutes:g} {a.tag}")
    for i, j in enumerate(jobs):
        lines += [f"Teammate {i + 1}:", "```", j, "```", ""]
    if a.mode != "tune":
        lines += ["Afterwards: everyone sends `results/euler_%s_%s/shard_*` to one person, who puts them in one folder and runs"
                  % (a.variant, a.tag), "```",
                  f"python3 tools/merge_shards.py <folder> --strong {','.join(HARD + NATIVE.get(a.variant, []))}", "```",
                  f"Bots ({len(bots)}): {', '.join(bots)}  ({len(bots) * (len(bots) - 1) // 2} pairings)"]
    out = os.path.join(root, "euler", f"jobs_{a.variant}_{a.tag}.md")
    open(out, "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))
    print(f"\n(written to {out})")


if __name__ == "__main__":
    main()
