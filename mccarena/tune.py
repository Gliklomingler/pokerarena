"""Best response (PSRO step 3): tune a template bot's PARAMS against the current Nash mix (+ the whole field).

  python -m mccarena.tune --variant bazaar --base template --out br_tony_1 --minutes 20 [--lam 0.5] [--deals 120]
A move is kept when the candidate beats the current champion on the same deals:
  objective = sum_j w_j * (cap(cand vs j) - cap(champ vs j)),  w = lam * Nash mix + (1 - lam) * uniform field,
accepted if objective - 1.96 * SE > 0. Each accepted champion is written to bots/<out>.py at once (a normal,
submittable bot file), so it joins everyone's pool at the next sync.
"""
import argparse
import ast
import multiprocessing as mp
import os
import random
import re
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pool as P  # noqa: E402
import report  # noqa: E402

STEPS = {"pf_odds": [0, 1], "pf_margin": [0.04, 0.08, 0.12, 0.16], "post_odds": [0, 1],
         "post_margin": [0.0, 0.05, 0.10, 0.15], "open": 0.03, "bet": 0.03, "call": 0.02, "size": 0.25, "open_bb": 0.5,
         "limp": [1.0, 0.42, 0.38, 0.34], "threebet": [1.01, 0.78, 0.72, 0.66], "raise_eq": [1.01, 0.88, 0.82, 0.76],
         "bluff": [0.0, 0.08, 0.16, 0.25, 0.35], "bluff_size": [0.4, 0.6, 0.8, 1.0], "portfolio": [0, 1]}
LIMITS = {"open": (0.30, 0.60), "bet": (0.45, 0.70), "call": (0.40, 0.60), "size": (0.5, 3.0), "open_bb": (2.0, 5.0)}
BLOCK = re.compile(r"# PARAMS-BEGIN.*?# PARAMS-END\n", re.S)


def read_params(path):
    src = open(path).read()
    m = BLOCK.search(src)
    if not m:
        raise SystemExit(f"{path} has no '# PARAMS-BEGIN ... # PARAMS-END' block")
    body = m.group(0).split("PARAMS =", 1)[1].rsplit("# PARAMS-END", 1)[0]
    return src, ast.literal_eval(body.strip())


def freeze(src, params, dst, note=""):
    lines = ["# PARAMS-BEGIN (tune.py rewrites this block; keep it a plain dict literal)" + (f"  {note}" if note else ""),
             "PARAMS = {"]
    items = [f"{k!r}: {v!r}" for k, v in params.items()]
    for i in range(0, len(items), 6):
        lines.append("    " + ", ".join(items[i:i + 6]) + ",")
    lines += ["}", "# PARAMS-END", ""]
    open(dst, "w").write(BLOCK.sub(lambda _m: "\n".join(lines), src, count=1))


def neighbour(params, key, direction, scale):
    v, step = params[key], STEPS[key]
    if isinstance(step, list):
        i = min(range(len(step)), key=lambda j: abs(step[j] - v))
        j = i + direction
        return step[j] if 0 <= j < len(step) else v
    lo, hi = LIMITS.get(key, (-1e9, 1e9))
    return round(min(hi, max(lo, v + direction * step * scale)), 4)


def _match(args):
    variant, path, opp_path, deals, seed = args
    from engine import play_match
    return play_match(path, opp_path, variant, deals, seed)


def evaluate(variant, cand, champ, opponents, deals, workers, rng):
    """opponents: {name: (path, weight)} -> objective, se, per-opponent details"""
    seeds = {j: rng.randrange(1, 2**62) for j in opponents}
    tasks = []
    for j, (path, _w) in opponents.items():
        tasks.append((variant, cand, path, deals, seeds[j]))
        tasks.append((variant, champ, path, deals, seeds[j]))
    with mp.Pool(workers) as pool:
        res = pool.map(_match, tasks)
    obj = var = 0.0
    detail = {}
    health = 0
    for k, (j, (_p, w)) in enumerate(opponents.items()):
        rc, rh = res[2 * k], res[2 * k + 1]
        dc, dh = rc["d"], rh["d"]
        diff = [x - y for x, y in zip(dc, dh)]
        n = len(diff)
        mc, mh = 25 * sum(dc) / n, 25 * sum(dh) / n
        md = sum(diff) / n
        sd = (sum((x - md) ** 2 for x in diff) / max(1, n - 1)) ** 0.5
        se = 25 * sd / n ** 0.5
        obj += w * (report.cap(mc) - report.cap(mh))
        var += (w * se) ** 2
        detail[j] = (mc, mh)
        health += rc["faults_a"] - rh["faults_a"]
    return obj, var ** 0.5, detail, health


def weights(variant, lam, exclude):
    R = report.compute(variant)
    names = [n for n in R["names"] if n not in exclude and any((n, b) in R["M"] for b in R["names"])]
    if not names:
        names = [n for n in R["bots"] if n not in exclude]
    nash_w = {n: R["nash"].get(n, 0.0) for n in names}
    t = sum(nash_w.values()) or 1.0
    w = {n: lam * nash_w[n] / t + (1 - lam) / len(names) for n in names}
    w = {n: x for n, x in w.items() if x >= 0.02}
    t = sum(w.values())
    return {n: (R["bots"][n][0], x / t) for n, x in w.items()}


def run(variant, base, out, minutes, lam=0.5, deals=120, workers=None, seed=None, quiet=False):
    bots = P.pool()
    base_path = bots[base][0] if base in bots else base
    src, champ = read_params(base_path)
    out_path = os.path.join(P.BOTS, out + ".py")
    opponents = weights(variant, lam, exclude={out})
    workers = workers or max(1, (os.cpu_count() or 2) - 1)
    rng = random.Random(seed)
    tmp = tempfile.mkdtemp(prefix="mcc_tune_")
    champ_path = os.path.join(tmp, "champ.py")
    freeze(src, champ, champ_path)
    if not quiet:
        print(f"best response '{out}' from {base}: {len(opponents)} opponents, weights " +
              ", ".join(f"{n} {w:.2f}" for n, (_p, w) in sorted(opponents.items(), key=lambda x: -x[1][1])))
    keys = list(STEPS)
    state = {k: 1 for k in keys}
    scale = {k: 1.0 for k in keys}
    deadline = time.time() + minutes * 60
    i = accepted = 0
    while time.time() < deadline:
        key = keys[i % len(keys)]
        i += 1
        cand = dict(champ)
        cand[key] = neighbour(champ, key, state[key], scale[key])
        if cand[key] == champ[key]:
            state[key] = -state[key]
            if state[key] > 0:
                scale[key] = max(0.25, scale[key] / 2)
            continue
        cand_path = os.path.join(tmp, "cand.py")
        freeze(src, cand, cand_path)
        obj, se, detail, health = evaluate(variant, cand_path, champ_path, opponents, deals, workers, rng)
        ok = obj - 1.96 * se > 0 and health <= 0
        if not quiet:
            print(f"  {key}: {champ[key]} -> {cand[key]}  objective {obj:+.1f} ± {1.96 * se:.1f}"
                  f"{'  ACCEPTED' if ok else ''}")
        if ok:
            champ = cand
            freeze(src, champ, champ_path)
            freeze(src, champ, out_path, note=f"best response by tune.py from {base}")
            accepted += 1
        else:
            state[key] = -state[key]
            if state[key] > 0:
                scale[key] = max(0.25, scale[key] / 2)
    if accepted == 0 and not os.path.exists(out_path):
        freeze(src, champ, out_path, note=f"tune.py found no improvement over {base}")
    if not quiet:
        print(f"{accepted} improvements; wrote {out_path}")
    return out_path


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", default="bazaar")
    ap.add_argument("--base", default="template", help="pool bot (name) or file with a PARAMS block")
    ap.add_argument("--out", required=True, help="name of the new bot, e.g. br_tony_1")
    ap.add_argument("--minutes", type=float, default=20)
    ap.add_argument("--lam", type=float, default=0.5, help="weight of the Nash mix vs the uniform field")
    ap.add_argument("--deals", type=int, default=120, help="deals per opponent per evaluation")
    ap.add_argument("--workers", type=int, default=0)
    a = ap.parse_args()
    run(a.variant, a.base, a.out, a.minutes, a.lam, a.deals, a.workers or None)


if __name__ == "__main__":
    main()
