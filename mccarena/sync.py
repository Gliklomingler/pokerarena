"""Team sync (every ~15 min): pull everyone's bots and results, play your share of the missing matches, push.

  python -m mccarena.sync --variant bazaar --shard K/N --minutes 10 [--loop 15]
K = your number (0..N-1), N = number of laptops. Results go to a file unique to your machine (set MCC_NAME to
your name), bots are separate files, so pushes never conflict. Then prints the report (field score + Nash mix).
"""
import argparse
import os
import subprocess
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import matrix  # noqa: E402
import pool as P  # noqa: E402
import report  # noqa: E402

REPO = os.path.dirname(P.HERE)


def git(*args, check=False):
    r = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True)
    if check and r.returncode != 0:
        print("git", " ".join(args), "failed:", r.stderr.strip()[:300])
    return r.returncode == 0


def once(a, k, n):
    git("pull", "--rebase", "--autostash", "-q", check=True)
    matrix.run(a.variant, a.target, workers=a.workers or None, shard=(k, n), minutes=a.minutes)
    git("add", "mccarena/results", "mccarena/bots")
    if git("commit", "-q", "-m", f"mcc sync {P.machine()} ({a.variant})"):
        for _ in range(3):
            if git("push", "-q"):
                break
            git("pull", "--rebase", "-q", check=True)
    R = report.compute(a.variant)
    print(report.render(a.variant, R).split("\n\nMatrix")[0])


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", default="bazaar")
    ap.add_argument("--shard", default="0/1")
    ap.add_argument("--target", type=int, default=400)
    ap.add_argument("--minutes", type=float, default=10)
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--loop", type=float, default=0, help="repeat every this many minutes")
    a = ap.parse_args()
    k, n = (int(x) for x in a.shard.split("/"))
    while True:
        t0 = time.time()
        once(a, k, n)
        if not a.loop:
            break
        time.sleep(max(0, a.loop * 60 - (time.time() - t0)))


if __name__ == "__main__":
    main()
