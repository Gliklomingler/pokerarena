#!/usr/bin/env python3
"""Turns a results/<timestamp>/ folder from run_experiments.sh into a markdown report (stdlib only).

Heads-up round robins are scored four ways, because the contest's scoring rule decides the winner:
  bankroll   average bb/100 against the whole field (total-bankroll scoring)
  run-off    place in a bankroll instant run-off (bottom bot out each round, re-scored among the rest)
  wins       matches won (positive head-to-head result)
  vs strong  average bb/100 against the strong bots only
"""
import csv
import sys
from pathlib import Path

KEY = ["v1", "v1_gen0", "v2", "v2_gen0", "mod", "hybrid", "bandit", "hpi1_mc", "neuron_50_70", "fh_shark", "gtow_fast"]
# External strong bots only, so every row is scored against the same opponents (ours are not in this list).
STRONG = ["hpi1_mc", "neuron_50_70", "equity100", "fh_shark", "gtow_fast"]
MODULE = {"nlhe_control": "all modules (control: none should matter)", "shortdeck": "rules (short-deck deck + ranking)",
          "bounty": "bounty", "auction": "auction bidding", "toss": "discard choice",
          "exposed": "exposed cards (equity + bluff/respect)", "discard17": "draw (swap a card after flop/turn)"}


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def matrix(path):
    with open(path, newline="") as f:
        r = list(csv.reader(f))
    names = r[0][1:]
    return names, {row[0]: {names[j]: float(x) for j, x in enumerate(row[1:]) if x} for row in r[1:]}


def run_off(names, M):
    alive, out = list(names), []
    while len(alive) > 1:
        bank = {a: sum(M[a].get(b, 0) for b in alive if b != a) / (len(alive) - 1) for a in alive}
        worst = min(bank, key=bank.get)
        out.append(worst)
        alive.remove(worst)
    order = alive + out[::-1]
    return {b: i + 1 for i, b in enumerate(order)}


def main(folder):
    d = Path(folder)
    out = [f"# pokerarena results: {d.name}", ""]

    out += ["## Heads-up round robins, scored four ways", "",
            "bankroll = bb/100 vs the whole field (± 95% CI); run-off = place in a bankroll instant run-off; "
            "wins = matches won; vs strong = bb/100 vs the strong bots only.", ""]
    for f in sorted(d.glob("rr_*_pairs.csv")):
        v = f.stem[3:-6]
        names, M = matrix(f)
        summ = {x["bot"]: x for x in rows(d / f"rr_{v}_summary.csv")}
        ro = run_off(names, M)
        strong = [s for s in STRONG if s in names]
        out += [f"### {v}", "", "| Bot | Bankroll | Run-off place | Wins | vs strong |", "|---|---|---|---|---|"]
        for b in sorted([k for k in KEY if k in names], key=lambda b: ro[b]):
            wins = sum(1 for o in names if o != b and M[b].get(o, 0) > 0)
            vs = [M[b][o] for o in strong if o != b and o in M[b]]
            vs_txt = f"{sum(vs) / len(vs):+.0f}" if vs else "–"
            out.append(f"| {b} | {float(summ[b]['bb/100']):+.0f} ± {float(summ[b]['ci95']):.0f} | {ro[b]} of {len(names)} | "
                       f"{wins} of {len(names) - 1} | {vs_txt} |")
        best_ro = min(ro, key=ro.get)
        best_bank = max(summ, key=lambda b: float(summ[b]["bb/100"]))
        out += ["", f"Total-bankroll winner: **{best_bank}**; instant run-off winner: **{best_ro}**.", ""]

    out += ["## Value of each rule module (paired: mod minus mod-without-it, same deals)", "",
            "| Variant | Module | Gain | 95% CI | Significant |", "|---|---|---|---|---|"]
    for f in sorted(d.glob("ablate_*_compare.csv")):
        for x in rows(f):
            key = f.stem[len("ablate_"):-len("_compare")]
            m, ci = float(x["diff"]), float(x["ci95"])
            out.append(f"| {x['variant']} | {MODULE.get(key, key)} | {m:+.1f} bb/100 | ±{ci:.1f} | {'yes' if abs(m) > ci else 'no'} |")
    out.append("")

    selfs = sorted(d.glob("self_*_compare.csv"))
    if selfs:
        out += ["## Tuned champions vs their starting version (paired, vs the hard bots)", "",
                "| Version | Variant | Gain | 95% CI |", "|---|---|---|---|"]
        for f in selfs:
            x = rows(f)[0]
            out.append(f"| {x['a']} | {x['variant']} | {float(x['diff']):+.1f} bb/100 | ±{float(x['ci95']):.1f} |")
        out.append("")

    sng = d / "sng_rr_summary.csv"
    if sng.exists():
        out += ["## 8-max sit-and-go (points per table; fair share = 12.5)", "", "| Bot | Points | 95% CI | p99 decision ms | Speed |",
                "|---|---|---|---|---|"]
        for x in rows(sng):
            out.append(f"| {x['bot']} | {float(x['pts/table']):.1f} | ±{float(x['ci95']):.1f} | {float(x['p99_ms']):.3f} | {x['speed']} |")
        out.append("")
    for name, label in [("sng_icm", "ICM module in tournaments"), ("memory_match", "bandit minus mod, memory per match"),
                        ("memory_hand", "bandit minus mod, memory wiped every hand")]:
        p = d / f"{name}_compare.csv"
        if p.exists():
            x = rows(p)[0]
            unit = "pts/table" if x["format"] == "sng" else "bb/100"
            out.append(f"- **{label}:** {float(x['diff']):+.2f} {unit} (±{float(x['ci95']):.2f})")
    out.append("")

    slow = []
    for f in sorted(d.glob("*_summary.csv")):
        for x in rows(f):
            if x["speed"] != "ok":
                slow.append(f"{x['bot']} in {f.stem[:-8]} ({float(x['ms_per_hand']):.2f} ms/hand, p99 {float(x['p99_ms']):.2f} ms)")
    illegal = [f"{x['bot']} in {f.stem[:-8]} ({x['illegal']} illegal, {x['errors']} errors)"
               for f in sorted(d.glob("*_summary.csv")) for x in rows(f) if int(x["illegal"]) or int(x["errors"])]
    out += ["## Health", "", "Over budget: " + ("; ".join(sorted(set(slow))) if slow else "none"),
            "", "Illegal actions or exceptions: " + ("; ".join(illegal) if illegal else "none"), ""]
    print("\n".join(out))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else ".")
