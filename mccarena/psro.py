"""PSRO loop on one laptop: fill the matrix -> Nash mix -> best response -> new bot joins the pool -> repeat.

  python -m mccarena.psro --variant bazaar --name tony --iterations 3 --minutes 20
Each iteration writes bots/<name>_br<k>.py. With teammates, run sync.py in between so everyone's bots and
results meet in the shared repo.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matrix  # noqa: E402
import pool as P  # noqa: E402
import report  # noqa: E402
import tune  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", default="bazaar")
    ap.add_argument("--name", default=P.machine())
    ap.add_argument("--iterations", type=int, default=3)
    ap.add_argument("--minutes", type=float, default=20, help="best-response minutes per iteration")
    ap.add_argument("--target", type=int, default=400, help="deals per pair in the matrix")
    ap.add_argument("--base", default="template")
    ap.add_argument("--lam", type=float, default=0.5)
    ap.add_argument("--workers", type=int, default=0)
    a = ap.parse_args()
    base = a.base
    for k in range(1, a.iterations + 1):
        print(f"\n=== iteration {k}: matrix")
        matrix.run(a.variant, a.target, workers=a.workers or None)
        R = report.compute(a.variant)
        print(report.render(a.variant, R).split("\n\nMatrix")[0])
        out = f"{a.name}_br{k}"
        print(f"=== iteration {k}: best response {out}")
        tune.run(a.variant, base, out, a.minutes, a.lam, workers=a.workers or None)
        base = out
    print("\n=== final matrix")
    matrix.run(a.variant, a.target, workers=a.workers or None)
    print(report.render(a.variant, report.compute(a.variant)))


if __name__ == "__main__":
    main()
