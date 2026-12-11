"""Paired test: every candidate plays every opponent on the same deals (same seeds), so the differences between
versions of a bot are measured with much less noise; results also go to the shared matrix.
usage: python3 paired.py BASE,CAND1,CAND2 OPP1,OPP2,... ["*=400,OPP1=2000"] [variant]
       (deals per opponent, default 400; variant default seesaw)"""
import multiprocessing as mp, os, random, sys, time
_HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _HERE); sys.path.insert(0, os.path.join(_HERE, "shim"))
import pool as P

CANDS = sys.argv[1].split(",")
OPPS = sys.argv[2].split(",")
DEALS = {o: int(x) for o, x in (p.split("=") for p in sys.argv[3].split(","))} if len(sys.argv) > 3 else {}
BLOCK, VAR = 200, (sys.argv[4] if len(sys.argv) > 4 else "seesaw")
bots = P.pool()

def task(a):
    c, o, n, seed = a
    from engine import play_match
    r = play_match(bots[c][0], bots[o][0], VAR, n, seed)
    d = r["d"]
    res = {"v": VAR, "a": c, "ah": bots[c][1], "b": o, "bh": bots[o][1], "n": len(d), "s": sum(d), "ss": sum(x * x for x in d),
           "fa": r["faults_a"], "fb": r["faults_b"], "msa": round(r["ms_a"], 3), "msb": round(r["ms_b"], 3),
           "mxa": round(r["max_ms_a"], 1), "mxb": round(r["max_ms_b"], 1), "seed": seed, "machine": P.machine(), "t": int(time.time())}
    return c, o, seed, d, res

if __name__ == "__main__":
    rng = random.Random()
    tasks = []
    for o in OPPS:
        for k in range(DEALS.get(o, DEALS.get("*", 400)) // BLOCK):
            seed = rng.randrange(1, 2**62)
            tasks += [(c, o, BLOCK, seed) for c in CANDS if c != o]
    rng.shuffle(tasks)
    D = {}
    t0 = time.time()
    with mp.Pool(2) as pl:
        for i, (c, o, seed, d, res) in enumerate(pl.imap_unordered(task, tasks), 1):
            P.write_result(VAR, res)
            D[(c, o, seed)] = d
            if i % max(1, len(tasks) // 5) == 0:
                print(f"  {i}/{len(tasks)} blocks  {time.time() - t0:.0f}s", flush=True)
    cap = lambda x: max(-150.0, min(150.0, x))
    base = CANDS[0]
    common = [o for o in OPPS if o not in CANDS]
    print(f"\n{VAR}, paired deals; bb/100 for the row bot; field = capped average over {len(common)} opponents")
    print(f"{'':14s}" + "".join(f"{o[:11]:>12s}" for o in OPPS) + f"{'field':>9s}{'Δfield':>9s}{'±95%':>7s}")
    for c in CANDS:
        row, field, dvar, dsum = [], [], 0.0, 0.0
        for o in OPPS:
            if o == c:
                row.append(f"{'':>12s}"); continue
            ds = [x for (cc, oo, s), d in D.items() if cc == c and oo == o for x in d]
            m = 25 * sum(ds) / len(ds)
            row.append(f"{m:+12.0f}")
            if o in common:
                field.append(m)
                if c != base:   # paired difference to the base candidate on the same seeds
                    diff = [x - y for (cc, oo, s), d in D.items() if cc == c and oo == o for x, y in zip(d, D[(base, o, s)])]
                    md = sum(diff) / len(diff)
                    sd = (sum((x - md) ** 2 for x in diff) / max(1, len(diff) - 1)) ** 0.5
                    dvar += (25 * sd / len(diff) ** 0.5 / len(common)) ** 2
        f = sum(cap(x) for x in field) / len(field)
        if c == base:
            fb = f
            print(f"{c:14s}" + "".join(row) + f"{f:+9.1f}")
        else:
            print(f"{c:14s}" + "".join(row) + f"{f:+9.1f}{f - fb:+9.1f}{1.96 * dvar ** 0.5:7.1f}")
