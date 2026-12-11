"""Matrix -> contest-style scores and the Nash mix (PSRO step 2).

  python -m mccarena.report --variant bazaar [--min-deals 100]
Prints and writes reports/<variant>.md: per bot the field score (average bb/100 vs every other pool bot, each
capped at +-150 like the contest), its Nash weight, its result against the Nash mix, faults and speed.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pool as P  # noqa: E402
import nash  # noqa: E402


def cap(x):
    return max(-P.CAP, min(P.CAP, x))


def compute(variant, min_deals=50, only=None):
    bots = P.pool(only=only)
    acc, health = P.load_results(variant, bots)
    names = sorted(bots)
    M, SE, N = {}, {}, {}
    for a in names:
        for b in names:
            if a != b:
                st = P.pair_stats(acc, a, b)
                if st and st[2] >= min_deals:
                    M[a, b], SE[a, b], N[a, b] = st
    # Nash over the capped matrix (the contest caps each opponent at +-150), on the bots whose matches are complete
    core = [a for a in names if any((a, b) in M for b in names)]
    while core:
        miss = {a: sum(1 for b in core if b != a and (a, b) not in M) for a in core}
        worst = max(core, key=lambda a: miss[a])
        if miss[worst] == 0:
            break
        core.remove(worst)
    w = {a: 0.0 for a in names}
    if len(core) > 1:
        mat = [[cap(M[a, b]) if a != b else None for b in core] for a in core]
        p, value, A = nash.solve(mat)
        w.update(dict(zip(core, p)))
    elif core:
        w[core[0]] = 1.0
    rows = []
    for a in names:
        opp = [b for b in names if b != a and (a, b) in M]
        field = sum(cap(M[a, b]) for b in opp) / len(opp) if opp else float("nan")
        se = (sum(SE[a, b] ** 2 for b in opp) ** 0.5 / len(opp)) if opp else float("nan")
        vs_mix = sum(w[b] * cap(M[a, b]) for b in opp)
        h = health.get(a, {"faults": 0, "deals": 0, "ms": 0.0, "max_ms": 0.0})
        rows.append({"bot": a, "field": field, "se": se, "nash": w[a], "vs_mix": vs_mix, "pairs": len(opp),
                     "missing": len(names) - 1 - len(opp), "faults_per_1k_deals": 1000 * h["faults"] / max(1, h["deals"]),
                     "ms_per_deal": h["ms"] / max(1, h["deals"]), "max_ms": h["max_ms"]})
    rows.sort(key=lambda r: -r["field"] if r["field"] == r["field"] else 1e9)
    return {"names": names, "M": M, "SE": SE, "N": N, "nash": w, "rows": rows, "bots": bots, "core": core}


def render(variant, R):
    L = [f"# {variant}: {len(R['names'])} bots ({len(R['core'])} with complete matches used for the Nash mix)", "",
         "| Bot | Field score (capped avg bb/100) | ±95% | Nash weight | vs Nash mix | pairs | missing | faults/1k deals | ms/deal | max ms |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for r in R["rows"]:
        L.append(f"| {r['bot']} | {r['field']:+.1f} | {1.96 * r['se']:.1f} | {r['nash']:.2f} | {r['vs_mix']:+.1f} | "
                 f"{r['pairs']} | {r['missing']} | {r['faults_per_1k_deals']:.1f} | {r['ms_per_deal']:.1f} | {r['max_ms']:.0f} |")
    names = R["names"]
    L += ["", "Matrix (row vs column, bb/100, uncapped):", "", "| | " + " | ".join(names) + " |",
          "|---" * (len(names) + 1) + "|"]
    for a in names:
        L.append(f"| {a} | " + " | ".join("" if a == b else (f"{R['M'][a, b]:+.0f}" if (a, b) in R["M"] else "?")
                                          for b in names) + " |")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--variant", default="bazaar")
    ap.add_argument("--min-deals", type=int, default=50)
    a = ap.parse_args()
    R = compute(a.variant, a.min_deals)
    txt = render(a.variant, R)
    d = os.path.join(P.HERE, "reports")
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, f"{a.variant}.md"), "w").write(txt)
    print(txt)


if __name__ == "__main__":
    main()
