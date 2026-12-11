#!/usr/bin/env python3
"""Tuning cohorts for the modular bot (stdlib only).

Two cohorts evolve separately, each with its own champion and history:
  tb   v1, total bankroll: maximize average bb/100 against a realistic field (hard + weak bots)
  iro  v2, bankroll instant run-off: win the decisive stage of an instant run-off against hard bots

Each step changes one parameter of the current champion (one module or the core), evaluates the candidate
on fresh deals against the cohort's pool AND head-to-head against the champion (the previous version),
and promotes it only if it is better on both. Every promotion is saved as tuning/<cohort>/gen_XXX.cfg.

  ./tune.py run  --cohort tb  --minutes 60 [--threads N] [--variants nlhe,auction,toss,shortdeck,bounty,sng,exposed]
  ./tune.py eval --cohort iro --cand my_edit.cfg        # gate a hand-edited parameter file the same way
  ./tune.py status                                      # history of both cohorts
"""
import argparse
import csv
import json
import math
import os
import random
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
ARENA = str(ROOT / "arena")
HARD = ["hpi1_mc", "neuron_50_70", "equity100", "fh_shark"]
HARD_CFR = ["gtow_fast"]  # only in variants where GTO Wizard is meaningful
WEAK = ["mit_muscle", "hpi2_harry", "hpi_blindbandit", "fh_mathematician", "call", "random", "fh_aggressor"]
HARD_VARIANT = {"discard17": ["fro116"]}  # variant-native top bots (MIT 2017 winner), hard opponents in their variant
START = {"tb": "params/base_eq.cfg", "iro": "params/base_hpi.cfg",
         "gtow": "tuning/iro/champion.cfg", "fro": "tuning/iro/champion.cfg"}
# Target cohorts start from v2 and must beat one top bot head-to-head in its own variant (paired cand vs champ against
# that bot only), while not getting significantly worse against the other hard bots in that variant (core keys: also
# nlhe, toss, sng). gtow (v3): GTO Wizard in auction. fro (v4): the MIT 2017 winner in discard hold'em.
CORE_HPI_KEYS = ["hpi_open", "hpi_bet", "hpi_call", "hpi_penalty", "hpi_size", "hpi_open_bb"]
TARGETS = {
    "gtow": {"bot": "gtow_fast", "variant": "auction",
             "moves": {"auction": ["bid_mult", "bid_cap", "bid_geom", "bid_model"], "core_hpi": CORE_HPI_KEYS}},
    "fro": {"bot": "fro116", "variant": "discard17",
            "moves": {"draw": ["draw_margin", "draw_samples"], "core_hpi": CORE_HPI_KEYS}},
}
TARGET_STEPS = {"bid_geom": 0.25, "bid_model": "bool"}
# psro: best response to the Nash mix of a round-robin pool (tools/nash.py --write tuning/psro/mix.json, see psro_run.sh).
# A candidate is scored by its paired gain over the champion against each bot in the mix, weighted by the mix.
START["psro"] = "tuning/iro/champion.cfg"
PSRO_MIX = ROOT / "tuning" / "psro" / "mix.json"


def psro_mix():
    if not PSRO_MIX.exists():
        sys.exit(f"{PSRO_MIX} missing: run tools/nash.py ... --write {PSRO_MIX} first (psro_run.sh does)")
    return json.loads(PSRO_MIX.read_text())

# Parameter groups: which keys, their step, and the variants (or "sng") that measure them.
# "guard": variants that must not get significantly WORSE against the HARD bots (diff + ci > 0); checked only after the
# main variants passed. Loop 1: raise_pot 1 -> 1.75 won nlhe/auction but cost v1 -29 bb/100 in toss vs hard bots.
# Loop 2: guards measured against the tb pool (weak bots included) let toss drift to -103 vs hard, so guards now use
# the hard bots only; and auction became a guard for the core groups, because its run-off stage (vs gtow_fast, +-12)
# was pure noise that blocked clear nlhe wins (hpi_size 1.25: nlhe stage +4.2 +-1.8, rejected by auction h2h -0.5).
GUARD = ["auction", "toss", "sng"]
GROUPS = {
    "core_eq":  {"core": "eq",  "variants": ["nlhe"], "guard": GUARD,
                 "keys": {"raise_thr": 0.03, "raise_pot": 0.25, "bluff": 0.04, "call_margin": 0.02, "bet_penalty": 0.05, "samples": "x2"}},
    "core_hpi": {"core": "hpi", "variants": ["nlhe"], "guard": GUARD,
                 "keys": {"hpi_open": 0.03, "hpi_bet": 0.03, "hpi_call": 0.02, "hpi_penalty": 0.0005, "samples": "x2",
                          "hpi_size": 0.25, "hpi_open_bb": 0.5}},
    "auction":  {"variants": ["auction"], "keys": {"bid_mult": 0.3, "bid_cap": 0.15}},
    "bounty":   {"variants": ["bounty"], "keys": {"bounty_weight": 0.25}},
    "discard":  {"variants": ["toss"], "keys": {"discard_samples": "steps:0,50,100,200,400"}},
    "icm":      {"variants": ["sng"], "keys": {"icm_margin": 0.3}},
    "draw":     {"variants": ["discard17"], "keys": {"draw_margin": 0.02, "draw_samples": "steps:0,100,200,400"}},
    # invented variant (each player's first hole card face up): the exposed module's two strategic knobs
    "exposed":  {"variants": ["exposed"], "keys": {"exposed_bluff": 0.05, "exposed_respect": 0.03}},
    "multiway": {"core": "hpi", "variants": ["sng"], "keys": {"multiway": 0.25, "hpi_penalty_tour": 0.005}},
}
LIMITS = {"samples": (100, 2400), "raise_pot": (0.25, 3), "bluff": (0, 0.5), "bid_cap": (0.05, 1), "bounty_weight": (0, 3),
          "bid_mult": (0, 5), "raise_thr": (0, 0.8), "hpi_open": (0.3, 0.7), "hpi_bet": (0.4, 0.85), "hpi_call": (0.35, 0.7),
          "hpi_penalty": (0, 0.01), "multiway": (0, 1), "hpi_penalty_tour": (0, 0.06), "bet_penalty": (0, 0.8), "call_margin": (-0.1, 0.3), "icm_margin": (-2, 5),
          "hpi_size": (0.5, 4), "hpi_open_bb": (2, 5), "exposed_bluff": (0, 0.5), "exposed_respect": (-0.15, 0.3),
          "bid_geom": (0, 1), "draw_margin": (-0.1, 0.2)}


def arena(args, threads):
    out = subprocess.run([ARENA, "--threads", str(threads)] + args, capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit(f"arena failed: {' '.join(args)}\n{out.stderr}")
    return out.stdout


def read_params(path):
    txt = subprocess.run([ARENA, "--print-params", str(path)], capture_output=True, text=True, check=True).stdout
    return dict(line.split(" = ", 1) for line in txt.strip().splitlines())


def write_params(p, path):
    Path(path).write_text("".join(f"{k} = {v}\n" for k, v in p.items()))


def rows(path):
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def healthy(summary_csv, bot):
    """Speed budget met and no illegal actions or exceptions (else the comparison is not a fair one)."""
    r = {x["bot"]: x for x in rows(summary_csv)}[bot]
    return r["speed"] == "ok" and int(r["illegal"]) == 0 and int(r["errors"]) == 0, r


def pool_for(cohort, variant):
    hard = HARD + (HARD_CFR if variant in ("nlhe", "auction") else []) + HARD_VARIANT.get(variant, [])
    return hard + WEAK if cohort == "tb" else hard  # tournaments ("sng") too: iro = hard bots only


def instant_runoff(bots, M):
    """Elimination order (first out first) using average bb/100 against the bots still in."""
    alive, out = list(bots), []
    while len(alive) > 1:
        bank = {a: sum(M[a][b] for b in alive if b != a) / (len(alive) - 1) for a in alive}
        worst = min(bank, key=bank.get)
        out.append((worst, list(alive)))
        alive.remove(worst)
    return out + [(alive[0], list(alive))]


def pool_matrix(cdir, cohort, variant, threads, minutes):
    """Pool-vs-pool results don't change between candidates: computed once per cohort and variant."""
    path = cdir / "cache" / f"pool_{variant}_pairs.csv"
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"  caching pool-vs-pool matrix for {variant} ({minutes} min)", flush=True)
        arena(["--variant", variant, "--bots", ",".join(pool_for(cohort, variant)), "--deals", "300",
               "--minutes", str(minutes), "--csv", str(path).replace("_pairs.csv", "")], threads)
    with open(path, newline="") as f:
        r = list(csv.reader(f))
    names = r[0][1:]
    return {row[0]: {names[j]: float(x) for j, x in enumerate(row[1:]) if x} for row in r[1:]}


def evaluate(cohort, cdir, cand_cfg, champ_cfg, variant, threads, minutes, tmp, seed, guard=False):
    """Returns (accepted, metrics) for one variant. Fresh deals every call (seed), so no deal set is overfitted.
    guard=True: only checks that the candidate is not significantly worse than the champion against the pool."""
    pb = ["--param-bot", f"cand={cand_cfg}", "--param-bot", f"champ={champ_cfg}", "--seed", str(seed)]
    blank = {"h2h": "", "h2h_ci": "", "stage": "", "stage_ci": ""}
    orig = cohort
    if guard:
        cohort = "iro"  # guards are always measured against the hard bots only
    if guard and variant != "sng":
        gpool = [b for b in pool_for(cohort, variant) if not (orig in TARGETS and b == TARGETS[orig]["bot"])]  # the others
        arena(pb + ["--variant", variant, "--compare", "cand,champ", "--bots", ",".join(gpool),
                    "--deals", "300", "--minutes", str(minutes * 0.75), "--csv", f"{tmp}/grd"], threads)
        c = rows(f"{tmp}/grd_compare.csv")[0]
        d, ci = float(c["diff"]), float(c["ci95"])
        ok_h, r = healthy(f"{tmp}/grd_summary.csv", "cand")
        return ok_h and d + ci > 0, {"diff": d, "ci": ci, **blank,
                                     "health": "ok" if ok_h else f"{r['speed']}/illegal {r['illegal']}/errors {r['errors']}"}
    if cohort == "psro" and not guard:  # weighted by the Nash mix, against the bots in its support
        m = psro_mix()
        mix = m["mix"]
        pbs = [x for n, f in m["param_bots"].items() if n in mix for x in ("--param-bot", f"{n}={f}")]
        arena(pb + pbs + ["--variant", variant, "--compare", "cand,champ", "--bots", ",".join(mix), "--deals", "300",
                          "--minutes", str(minutes), "--csv", f"{tmp}/ps"], threads)
        d = se2 = wsum = 0.0
        for r in rows(f"{tmp}/ps_compare_by_opp.csv"):
            w = mix.get(r["opponent"], 0.0)
            d += w * float(r["diff"]); se2 += (w * float(r["ci95"]) / 1.96) ** 2; wsum += w
        d, ci = d / wsum, 1.96 * se2 ** 0.5 / wsum
        ok_h, r = healthy(f"{tmp}/ps_summary.csv", "cand")
        return ok_h and d - ci > 0, {"diff": d, "ci": ci, **blank,
                                     "health": "ok" if ok_h else f"{r['speed']}/illegal {r['illegal']}/errors {r['errors']}"}
    if cohort in TARGETS:  # primary test: paired cand vs champ against the target bot only, in its variant
        arena(pb + ["--variant", variant, "--compare", "cand,champ", "--bots", TARGETS[cohort]["bot"], "--deals", "300",
                    "--minutes", str(minutes), "--csv", f"{tmp}/gt"], threads)
        c = rows(f"{tmp}/gt_compare.csv")[0]
        d, ci = float(c["diff"]), float(c["ci95"])
        ok_h, r = healthy(f"{tmp}/gt_summary.csv", "cand")
        return ok_h and d - ci > 0, {"diff": d, "ci": ci, **blank,
                                     "health": "ok" if ok_h else f"{r['speed']}/illegal {r['illegal']}/errors {r['errors']}"}
    if variant == "sng":
        pool = pool_for(cohort, "sng")
        arena(pb + ["--format", "sng", "--compare", "cand,champ", "--bots", ",".join(pool), "--tables", "16",
                    "--minutes", str(minutes), "--csv", f"{tmp}/sng"], threads)
        c = rows(f"{tmp}/sng_compare.csv")[0]
        d, ci = float(c["diff"]), float(c["ci95"])
        ok_h, r = healthy(f"{tmp}/sng_summary.csv", "cand")
        return ok_h and (d + ci > 0 if guard else d - ci > 0), {"diff": d, "ci": ci, "h2h": "", "h2h_ci": "", "stage": "", "stage_ci": "",
                                     "health": "ok" if ok_h else f"{r['speed']}/illegal {r['illegal']}/errors {r['errors']}"}
    pool = pool_for(cohort, variant)
    arena(pb + ["--variant", variant, "--compare", "cand,champ", "--bots", ",".join(pool), "--deals", "300",
                "--minutes", str(minutes * 0.75), "--csv", f"{tmp}/cmp"], threads)
    arena(pb + ["--variant", variant, "--bots", "cand,champ", "--deals", "300",
                "--minutes", str(minutes * 0.25), "--csv", f"{tmp}/h2h"], threads)
    c = rows(f"{tmp}/cmp_compare.csv")[0]
    d, ci = float(c["diff"]), float(c["ci95"])
    h = {x["bot"]: x for x in rows(f"{tmp}/h2h_summary.csv")}
    h2h, h2h_ci = float(h["cand"]["bb/100"]), float(h["cand"]["ci95"])
    ok_h, r = healthy(f"{tmp}/cmp_summary.csv", "cand")
    m = {"diff": d, "ci": ci, "h2h": h2h, "h2h_ci": h2h_ci, "stage": "", "stage_ci": "",
         "health": "ok" if ok_h else f"{r['speed']}/illegal {r['illegal']}/errors {r['errors']}"}
    if not ok_h:  # over the speed budget, or illegal actions: never promote
        return False, m
    if cohort == "tb":  # better against the field on average, and beats the previous version
        return d - ci > 0 and h2h > 0, m
    # iro. Run-offs are computed separately for cand and champ (two near-clones in one run-off would double-weight
    # their style). The decisive stage (opponents still in when the champion goes out) is chosen from EARLIER data
    # (the champion's results stored by the previous evaluation + the cached pool matrix), so this evaluation's
    # noise cannot pick the opponents its own confidence interval is computed on.
    by = {x["opponent"]: x for x in rows(f"{tmp}/cmp_compare_by_opp.csv")}
    M = pool_matrix(cdir, cohort, variant, threads, max(1.0, minutes))

    def with_bot(name, res):
        N = {a: dict(M[a]) for a in pool}
        for o in pool:
            N[o][name] = -res[o]
        N[name] = dict(res)
        return N

    cur_cand = {o: float(by[o]["a_bb100"]) for o in pool}
    cur_champ = {o: float(by[o]["b_bb100"]) for o in pool}
    place = lambda name, res: [x[0] for x in instant_runoff(pool + [name], with_bot(name, res))].index(name)
    outlasts = place("cand", cur_cand) >= place("champ", cur_champ)
    prev_path = cdir / "cache" / f"champ_{variant}.json"
    prev = json.loads(prev_path.read_text()) if prev_path.exists() else None
    if prev and set(prev) >= set(pool):
        order = instant_runoff(pool + ["champ"], with_bot("champ", prev))
        names = [x[0] for x in order]
        stage = [o for o in order[names.index("champ")][1] if o in pool]
        if not stage:  # the champion won the run-off: the decisive opponent is the runner-up
            stage = [names[-2]] if names[-2] in pool else pool
    else:
        stage = list(pool)  # no earlier data yet: all hard opponents
    ds = [float(by[o]["diff"]) for o in stage]
    se = math.sqrt(sum((float(by[o]["ci95"]) / 1.96) ** 2 for o in stage)) / len(stage)
    sd, sci = sum(ds) / len(ds), 1.96 * se
    m.update(stage=sd, stage_ci=sci, outlasts=outlasts, stage_bots="+".join(stage))
    ok = sd - sci > 0 and h2h > 0 and outlasts
    prev_path.write_text(json.dumps(cur_cand if ok else cur_champ))  # the (next) champion's results, for next time
    return ok, m


def neighbours(p, key, step, direction):
    v = p[key]
    if step == "bool":
        return "false" if v == "true" else "true"
    if step == "x2":
        new = int(v) * 2 if direction > 0 else max(1, int(v) // 2)
    elif isinstance(step, str) and step.startswith("steps:"):
        opts = [int(x) for x in step[6:].split(",")]
        i = opts.index(int(v)) if int(v) in opts else 0
        j = min(max(i + direction, 0), len(opts) - 1)
        new = opts[j]
    else:
        new = round(float(v) + direction * step, 5)
    lo, hi = LIMITS.get(key, (-1e9, 1e9))
    new = min(max(float(new), lo), hi)
    if key in ("samples", "discard_samples", "draw_samples"):
        new = int(new)
    return str(new)


def cohort_dir(cohort):
    d = ROOT / "tuning" / cohort
    d.mkdir(parents=True, exist_ok=True)
    if not (d / "champion.cfg").exists():
        start = ROOT / START[cohort]
        if not start.exists():
            start = ROOT / START["iro"]
        write_params(read_params(start), d / "champion.cfg")
        shutil.copy(d / "champion.cfg", d / "gen_000.cfg")
    return d


def log(d, entry):
    path = d / "log.csv"
    new = not path.exists()
    with open(path, "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(entry))
        if new:
            w.writeheader()
        w.writerow(entry)


def cmd_run(a):
    d = cohort_dir(a.cohort)
    state_path = d / "state.json"
    state = json.loads(state_path.read_text()) if state_path.exists() else {"gen": 0, "dir": {}, "scale": {}, "i": 0}
    variants = set(a.variants.split(","))
    deadline = time.time() + a.minutes * 60
    rng = random.Random(a.seed + state["i"])  # resumed runs continue with new deals
    tmp = d / "tmp"
    tmp.mkdir(exist_ok=True)
    while time.time() < deadline:
        champ = read_params(d / "champion.cfg")
        if a.cohort == "psro":
            pv = psro_mix()["variant"]
            moves = [(g, k, s) for g, G in GROUPS.items() if G.get("core", champ["core"]) == champ["core"]
                     and (pv in G["variants"] or g.startswith("core")) for k, s in G["keys"].items()]
            main_vs = [pv]
        elif a.cohort in TARGETS:
            T = TARGETS[a.cohort]
            moves = [(g, k, TARGET_STEPS.get(k) or GROUPS[g]["keys"][k]) for g, ks in T["moves"].items() for k in ks]
            main_vs = [T["variant"]]
        else:
            moves = [(g, k, s) for g, G in GROUPS.items() if G.get("core", champ["core"]) == champ["core"]
                     and set(G["variants"]) & variants for k, s in G["keys"].items()]
        if not moves:
            sys.exit("no parameter groups match --variants")
        g, key, step = moves[state["i"] % len(moves)]
        state["i"] += 1
        if a.cohort == "psro":
            guard_vs = []
        elif a.cohort in TARGETS:
            guard_vs = [TARGETS[a.cohort]["variant"]] + (["nlhe", "toss", "sng"] if g.startswith("core") else [])
        else:
            main_vs = [x for x in GROUPS[g]["variants"] if x in variants]
            guard_vs = [x for x in GROUPS[g].get("guard", []) if x in variants and x not in GROUPS[g]["variants"]]
        tag = f"{g}.{key}"
        direction = state["dir"].get(tag, 1)
        scale = state["scale"].get(tag, 1.0)
        st = step * scale if isinstance(step, float) else step
        cand = dict(champ)
        if a.cohort not in TARGETS and a.cohort != "psro" and rng.random() < 0.05 and variants & {"nlhe", "auction"}:  # occasionally try the other core
            g, key, tag = "core_eq", "core", "core.switch"
            cand["core"] = "hpi" if champ["core"] == "eq" else "eq"
        else:
            cand[key] = neighbours(champ, key, st, direction)
        if cand == champ:  # clamped at a limit: counts as a failed move in this direction
            state["dir"][tag] = -direction
            if direction < 0:
                state["scale"][tag] = max(0.25, scale / 2)
            continue
        write_params(cand, tmp / "cand.cfg")
        ok_all, results = True, {}
        if g == "core_eq" and key == "core":  # core.switch: the core group's own variants and guards
            main_vs = [x for x in GROUPS[g]["variants"] if x in variants]
            guard_vs = [x for x in GROUPS[g].get("guard", []) if x in variants and x not in GROUPS[g]["variants"]]
        for v in main_vs:
            seed = rng.randrange(1, 2**62)
            ok, m = evaluate(a.cohort, d, tmp / "cand.cfg", d / "champion.cfg", v, a.threads, a.eval_min, tmp, seed)
            m["seed"] = seed
            results[v] = m
            ok_all &= ok
            if not ok:
                break
        for v in guard_vs if ok_all else []:
            seed = rng.randrange(1, 2**62)
            ok, m = evaluate(a.cohort, d, tmp / "cand.cfg", d / "champion.cfg", v, a.threads, a.eval_min, tmp, seed, guard=True)
            m["seed"] = seed
            results[v + ":guard"] = m
            ok_all &= ok
            if not ok:
                break
        if ok_all:
            state["scale"] = {}  # a new champion opens new territory: back to full step sizes
            state["gen"] += 1
            write_params(cand, d / "champion.cfg")
            shutil.copy(d / "champion.cfg", d / f"gen_{state['gen']:03d}.cfg")
        else:  # next time try the other direction; after both failed, take smaller steps
            state["dir"][tag] = -direction
            if direction < 0:
                state["scale"][tag] = max(0.25, scale / 2)
        for v, m in results.items():
            log(d, {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "gen": state["gen"], "variant": v, "change": tag,
                    "old": champ[key], "new": cand[key],
                    "diff_vs_pool": round(m["diff"], 2), "ci": round(m["ci"], 2),
                    "h2h_vs_champion": m["h2h"] if m["h2h"] == "" else round(m["h2h"], 2),
                    "h2h_ci": m["h2h_ci"] if m["h2h_ci"] == "" else round(m["h2h_ci"], 2),
                    "iro_stage_diff": m["stage"] if m["stage"] == "" else round(m["stage"], 2),
                    "iro_stage_ci": m["stage_ci"] if m["stage_ci"] == "" else round(m["stage_ci"], 2),
                    "seed": m["seed"], "health": m.get("health", ""), "stage_bots": m.get("stage_bots", ""),
                    "accepted": ok_all})
        print(f"[{a.cohort} gen {state['gen']}] {tag}: {champ.get(key)} -> {cand.get(key)}  "
              + "; ".join(f"{v}: pool {m['diff']:+.1f}±{m['ci']:.1f}"
                          + (f", h2h {m['h2h']:+.1f}" if m['h2h'] != '' else "")
                          + (f", iro stage {m['stage']:+.1f}±{m['stage_ci']:.1f}" if m['stage'] != '' else "")
                          for v, m in results.items())
              + ("  ACCEPTED" if ok_all else ""), flush=True)
        state_path.write_text(json.dumps(state, indent=1))


def cmd_eval(a):
    d = cohort_dir(a.cohort)
    tmp = d / "tmp"
    tmp.mkdir(exist_ok=True)
    vs = a.variant.split(",")
    for v in vs:
        ok, m = evaluate(a.cohort, d, Path(a.cand).resolve(), d / "champion.cfg", v, a.threads, a.eval_min, tmp,
                         random.randrange(1, 2**62))
        print(f"{v}: {'PASS' if ok else 'fail'}  {m}")


def cmd_status(_):
    for cohort in ("tb", "iro", *TARGETS, "psro"):
        d = ROOT / "tuning" / cohort
        if not (d / "log.csv").exists():
            print(f"{cohort}: not started")
            continue
        L = rows(d / "log.csv")
        acc = [x for x in L if x["accepted"] == "True"]
        print(f"{cohort}: {len(L)} evaluations, {len({x['gen'] for x in acc})} promotions, champion = gen {L[-1]['gen']}")
        for x in acc[-10:]:
            print(f"   gen {x['gen']}: {x['change']} {x['old']} -> {x['new']} ({x['variant']}: pool {x['diff_vs_pool']}, h2h {x['h2h_vs_champion']})")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--cohort", choices=["tb", "iro", *TARGETS, "psro"], required=True)
    r.add_argument("--minutes", type=float, default=30)
    r.add_argument("--variants", default="nlhe,auction,toss,shortdeck,bounty,sng,exposed")
    r.add_argument("--eval-min", type=float, default=float(os.environ.get("TUNE_EVAL_MIN", 1.5)),
                   help="minutes per candidate per variant (env TUNE_EVAL_MIN)")
    r.add_argument("--threads", type=int, default=os.cpu_count())
    r.add_argument("--seed", type=int, default=1)
    e = sub.add_parser("eval")
    e.add_argument("--cohort", choices=["tb", "iro", *TARGETS, "psro"], required=True)
    e.add_argument("--cand", required=True)
    e.add_argument("--variant", default="nlhe")
    e.add_argument("--eval-min", type=float, default=2)
    e.add_argument("--threads", type=int, default=os.cpu_count())
    sub.add_parser("status")
    a = ap.parse_args()
    {"run": cmd_run, "eval": cmd_eval, "status": cmd_status}[a.cmd](a)


if __name__ == "__main__":
    main()
