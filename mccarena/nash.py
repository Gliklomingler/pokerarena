#!/usr/bin/env python3
"""Nash equilibrium of the meta-game "pick a bot" over a round-robin matrix (PSRO step 2).

  python3 tools/nash.py DIR_OR_FILES... [--write mix.json] [--variant V] [--param-bots name=cfg,...] [--min 0.01]

Reads every *_pairs_long.csv (arena --csv, shards and hero runs all merge), builds the bb/100 matrix M[i][j] (row vs
column), makes it exactly zero-sum ((M - M^T) / 2) and solves the symmetric zero-sum game by linear programming. Prints
each bot's equilibrium weight and how it does against the mix; --write saves {"variant", "mix", "param_bots", "value"}
for the psro tuning cohort. Pure Python (no numpy), fine up to ~100 bots.
"""
import argparse
import csv
import glob
import json
import os
from collections import defaultdict


def long_files(paths):
    out = []
    for p in paths:
        if os.path.isdir(p):
            out += glob.glob(os.path.join(p, "**", "*_pairs_long.csv"), recursive=True)
        elif p.endswith("_pairs_long.csv"):
            out.append(p)
    return sorted(set(out))


def load_matrix(paths):
    """bots, M (bb/100 row vs col; None where never played), variants seen, n deals per ordered pair."""
    acc = defaultdict(lambda: [0.0, 0.0])
    variants = set()
    for f in long_files(paths):
        for r in csv.DictReader(open(f, newline="")):
            variants.add(r["variant"])
            a = acc[(r["row"], r["col"])]
            a[0] += float(r["n"]); a[1] += float(r["sum"])
    bots = sorted({b for k in acc for b in k})
    M = [[acc[(r, c)][1] / acc[(r, c)][0] if acc.get((r, c), [0])[0] > 0 else None for c in bots] for r in bots]
    return bots, M, variants


def solve(M):
    """Symmetric zero-sum game: returns (p, value) with p maximizing min_j sum_i p_i A[i][j], A = (M - M^T) / 2.
    LP: shift A by c so it is positive, maximize sum(v) s.t. B v <= 1, v >= 0 (simplex, Bland's rule);
    the column strategy q = v / sum(v) is an equilibrium strategy of the symmetric game, value = 1/sum(v) - c."""
    n = len(M)
    A = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(n):
            if i != j:
                a = M[i][j] if M[i][j] is not None else 0.0
                b = M[j][i] if M[j][i] is not None else -a
                A[i][j] = (a - b) / 2
    c = 1.0 - min(min(row) for row in A)
    # tableau: rows = constraints (B v + s = 1), last row = objective (maximize sum v)
    T = [[A[i][j] + c for j in range(n)] + [1.0 if k == i else 0.0 for k in range(n)] + [1.0] for i in range(n)]
    T.append([-1.0] * n + [0.0] * n + [0.0])
    basis = [n + i for i in range(n)]
    eps = 1e-12
    for _ in range(10000):
        col = next((j for j in range(2 * n) if T[-1][j] < -eps), None)  # Bland: lowest index entering
        if col is None:
            break
        best, row = None, None
        for i in range(n):
            if T[i][col] > eps:
                ratio = T[i][-1] / T[i][col]
                if best is None or ratio < best - eps or (abs(ratio - best) <= eps and basis[i] < basis[row]):
                    best, row = ratio, i
        if row is None:
            raise RuntimeError("unbounded LP (should not happen)")
        piv = T[row][col]
        T[row] = [x / piv for x in T[row]]
        for i in range(n + 1):
            if i != row and abs(T[i][col]) > eps:
                f = T[i][col]
                T[i] = [x - f * y for x, y in zip(T[i], T[row])]
        basis[row] = col
    v = [0.0] * n
    for i, b in enumerate(basis):
        if b < n:
            v[b] = T[i][-1]
    s = sum(v)
    q = [x / s for x in v]
    return q, 1.0 / s - c, A


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--write", default="")
    ap.add_argument("--variant", default="")
    ap.add_argument("--param-bots", default="", help="name=cfg,... needed to recreate pool bots (saved in --write)")
    ap.add_argument("--min", type=float, default=0.01, help="weights below this are dropped from the saved mix")
    a = ap.parse_args()
    bots, M, variants = load_matrix(a.paths)
    if not bots:
        raise SystemExit("no *_pairs_long.csv found")
    if len(variants) > 1:
        raise SystemExit(f"matrices from different variants: {sorted(variants)}")
    missing = [(bots[i], bots[j]) for i in range(len(bots)) for j in range(len(bots)) if i < j and M[i][j] is None and M[j][i] is None]
    p, value, A = solve(M)
    vs_mix = [sum(A[i][j] * p[j] for j in range(len(bots))) for i in range(len(bots))]
    order = sorted(range(len(bots)), key=lambda i: (-p[i], -vs_mix[i]))
    print(f"Nash mix over {len(bots)} bots ({next(iter(variants))}); game value {value:+.2f} (0 for a symmetric game)")
    print(f"{'bot':18s} {'weight':>7s} {'bb/100 vs mix':>14s}")
    for i in order:
        print(f"{bots[i]:18s} {p[i]:7.3f} {vs_mix[i]:+14.1f}")
    if missing:
        print("not played (counted as 0):", ", ".join(f"{x}-{y}" for x, y in missing))
    if a.write:
        mix = {bots[i]: p[i] for i in range(len(bots)) if p[i] >= a.min}
        t = sum(mix.values())
        mix = {k: w / t for k, w in mix.items()}
        pb = dict(x.split("=", 1) for x in a.param_bots.split(",") if "=" in x)
        os.makedirs(os.path.dirname(os.path.abspath(a.write)), exist_ok=True)
        json.dump({"variant": a.variant or next(iter(variants)), "mix": mix, "param_bots": pb, "value": value},
                  open(a.write, "w"), indent=1)
        print("mix written to", a.write)


if __name__ == "__main__":
    main()
