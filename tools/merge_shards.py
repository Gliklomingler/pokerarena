#!/usr/bin/env python3
"""Merge round-robin shards (arena --shard K/N --csv PREFIX) from several machines into one result.

Usage:  python3 tools/merge_shards.py DIR_OR_FILES... [--strong a,b,c] [--out merged]
Reads every *_pairs_long.csv (raw sums per ordered pairing) and *_summary.csv (speed, illegal actions) found,
adds the sums exactly (shards may have played different numbers of deals), and writes:
  merged_pairs.csv   bb/100 row vs column
  merged_report.md   per bot: bankroll (mean over opponents, 95% CI), pairings won, instant run-off place,
                     vs-strong average (--strong), worst speed and illegal actions over all shards; missing pairings.
"""
import argparse
import csv
import glob
import math
import os
import sys
from collections import defaultdict

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import nash  # noqa: E402


def files(paths, suffix):
    out = []
    for p in paths:
        if os.path.isdir(p):
            out += glob.glob(os.path.join(p, "**", f"*{suffix}"), recursive=True)
        elif p.endswith(suffix):
            out.append(p)
    return sorted(set(out))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--strong", default="", help="comma list of strong bots for the vs-strong column")
    ap.add_argument("--out", default="merged", help="output prefix (default: merged -> merged_pairs.csv, merged_report.md)")
    a = ap.parse_args()

    acc = defaultdict(lambda: [0.0, 0.0, 0.0])  # (row, col) -> n, sum, sumsq
    variants, shards = set(), files(a.paths, "_pairs_long.csv")
    if not shards:
        raise SystemExit("no *_pairs_long.csv found (run arena with --csv)")
    for f in shards:
        for r in csv.DictReader(open(f, newline="")):
            variants.add(r["variant"])
            s = acc[(r["row"], r["col"])]
            s[0] += float(r["n"]); s[1] += float(r["sum"]); s[2] += float(r["sumsq"])
    if len(variants) > 1:
        raise SystemExit(f"shards from different variants: {sorted(variants)}")
    bots = sorted({b for k in acc for b in k})

    def pair(r, c):  # mean, se
        n, s, ss = acc.get((r, c), (0, 0, 0))
        if n == 0:
            return None
        m = s / n
        var = max(0.0, (ss - n * m * m) / (n - 1)) if n > 1 else 0.0
        return m, math.sqrt(var / n)

    M = {r: {c: pair(r, c) for c in bots if c != r} for r in bots}
    missing = sorted({tuple(sorted((r, c))) for r in bots for c in bots if r != c and M[r][c] is None})

    health = defaultdict(lambda: {"ms": 0.0, "illegal": 0, "errors": 0, "slow": False})
    for f in files(a.paths, "_summary.csv"):
        for r in csv.DictReader(open(f, newline="")):
            h = health[r["bot"]]
            h["ms"] = max(h["ms"], float(r["ms_per_hand"]))
            h["illegal"] += int(r["illegal"]); h["errors"] += int(r["errors"])
            h["slow"] |= r["speed"] != "ok"

    def bankroll(b, among):
        xs = [M[b][o] for o in among if o != b and M[b][o]]
        if not xs:
            return float("nan"), float("nan")
        return sum(x[0] for x in xs) / len(xs), 1.96 * math.sqrt(sum(x[1] ** 2 for x in xs)) / len(xs)

    # Instant run-off: repeatedly drop the lowest average bb/100 against the bots still in.
    alive, out_order = list(bots), []
    while len(alive) > 1:
        worst = min(alive, key=lambda b: bankroll(b, alive)[0])
        out_order.append(worst)
        alive.remove(worst)
    place = {b: len(bots) - i for i, b in enumerate(out_order)}
    place[alive[0]] = 1
    strong = [s for s in a.strong.split(",") if s in bots]
    weight = dict(zip(bots, nash.solve([[M[r][c][0] if c != r and M[r][c] else None for c in bots] for r in bots])[0]))

    with open(f"{a.out}_pairs.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["bb/100 row vs col"] + bots)
        for r in bots:
            w.writerow([r] + ["" if r == c or not M[r][c] else f"{M[r][c][0]:.2f}" for c in bots])

    lines = [f"# Merged round robin: {next(iter(variants))}, {len(shards)} shard files, {len(bots)} bots", "",
             "| Bot | Bankroll bb/100 | 95% CI | Pairings won | Run-off place | Nash weight |" + (" vs strong |" if strong else "")
             + " worst ms/hand | illegal | errors |",
             "|---|---|---|---|---|---|" + ("---|" if strong else "") + "---|---|---|"]
    for b in sorted(bots, key=lambda b: -bankroll(b, bots)[0]):
        m, ci = bankroll(b, bots)
        wins = sum(1 for o in bots if o != b and M[b][o] and M[b][o][0] > 0)
        h = health.get(b, {"ms": float("nan"), "illegal": 0, "errors": 0, "slow": False})
        vs_m = bankroll(b, strong)[0] if strong else float("nan")
        vs = (f" {vs_m:+.1f} |" if vs_m == vs_m else " - |") if strong else ""
        lines.append(f"| {b} | {m:+.1f} | ±{ci:.1f} | {wins} of {len(bots) - 1} | {place[b]} | {weight[b]:.2f} |{vs} "
                     f"{h['ms']:.3f}{' TOO SLOW' if h['slow'] else ''} | {h['illegal']} | {h['errors']} |")
    lines += ["", f"Total-bankroll winner: **{max(bots, key=lambda b: bankroll(b, bots)[0])}**; "
                  f"instant run-off winner: **{alive[0]}**."]
    if missing:
        lines += ["", "Missing pairings (no shard played them): " + ", ".join(f"{x}-{y}" for x, y in missing)]
    open(f"{a.out}_report.md", "w").write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
