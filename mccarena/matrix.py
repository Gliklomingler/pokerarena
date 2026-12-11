"""Fill the win-rate matrix: play duplicate matches for every pair of pool bots that has fewer than --target deals.

  python -m mccarena.matrix --variant bazaar [--target 400] [--block 100] [--workers 8] [--shard K/N]
                            [--minutes 10] [--hero NAME] [--only a,b,c]
Results append to results/<variant>/<machine>-<pid>.jsonl (unique per run, so teammates never conflict in git).
"""
import argparse
import hashlib
import multiprocessing as mp
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pool as P  # noqa: E402


def _task(args):
    variant, a, pa, ah, b, pb, bh, deals, seed, scale = args
    from engine import play_match
    r = play_match(pa, pb, variant, deals, seed, scale)
    d = r["d"]
    return {"v": variant, "a": a, "ah": ah, "b": b, "bh": bh, "n": len(d), "s": sum(d), "ss": sum(x * x for x in d),
            "fa": r["faults_a"], "fb": r["faults_b"], "msa": round(r["ms_a"], 3), "msb": round(r["ms_b"], 3),
            "mxa": round(r["max_ms_a"], 1), "mxb": round(r["max_ms_b"], 1), "seed": seed, "machine": P.machine(),
            "t": int(time.time())}


def plan(variant, bots, target, block, shard=(0, 1), hero=None):
    acc, _ = P.load_results(variant, bots)
    names = sorted(bots)
    todo = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            if hero and hero not in (a, b):
                continue
            key = f"{a}|{bots[a][1]}|{b}|{bots[b][1]}"
            if int(hashlib.md5(key.encode()).hexdigest(), 16) % shard[1] != shard[0]:
                continue
            have = acc.get((a, b), [0])[0]
            need = max(0, target - have)
            todo += [(a, b)] * ((need + block - 1) // block)
    return todo


def run(variant, target=400, block=100, workers=None, shard=(0, 1), minutes=None, hero=None, only=None,
        time_scale=1.0, quiet=False):
    bots = P.pool(only=only)
    todo = plan(variant, bots, target, block, shard, hero)
    if not todo:
        if not quiet:
            print("matrix complete for", variant, f"({len(bots)} bots, target {target} deals per pair)")
        return 0
    rng = random.Random()
    rng.shuffle(todo)
    tasks = [(variant, a, bots[a][0], bots[a][1], b, bots[b][0], bots[b][1], block, rng.randrange(1, 2**62), time_scale)
             for a, b in todo]
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    deadline = time.time() + minutes * 60 if minutes else None
    done = 0
    if not quiet:
        print(f"{len(tasks)} blocks of {block} deals ({len(set(todo))} pairs) on {workers} workers")
    with mp.Pool(workers) as pool:
        for res in pool.imap_unordered(_task, tasks):
            P.write_result(variant, res)
            done += 1
            if not quiet and (done % max(1, len(tasks) // 20) == 0 or done == len(tasks)):
                print(f"  {done}/{len(tasks)}  last: {res['a']} vs {res['b']} {25 * res['s'] / res['n']:+.0f} bb/100")
            if deadline and time.time() > deadline:
                pool.terminate()
                break
    return done


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", default="bazaar")
    ap.add_argument("--target", type=int, default=400, help="deals per pair to reach")
    ap.add_argument("--block", type=int, default=100, help="deals per match (one task)")
    ap.add_argument("--workers", type=int, default=0)
    ap.add_argument("--shard", default="0/1", help="K/N: this machine plays the pairs with hash %% N == K")
    ap.add_argument("--minutes", type=float, default=0)
    ap.add_argument("--hero", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--time-scale", type=float, default=1.0, help=">1 makes the time limits stricter (slow platform)")
    a = ap.parse_args()
    k, n = (int(x) for x in a.shard.split("/"))
    run(a.variant, a.target, a.block, a.workers or None, (k, n), a.minutes or None, a.hero or None,
        set(a.only.split(",")) if a.only else None, a.time_scale)


if __name__ == "__main__":
    main()
