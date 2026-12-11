"""The MCC match engine (heads-up NLHE + round variants), following the round rules page:

- 100 chips each per hand, blinds 1/2, button = small blind acts first preflop, big blind first after the flop.
- raise amount = "raise to" street total; min raise-to = opponent street bet + max(last increment, 2) (increment
  starts at 2 preflop, 0 later); max = all chips; a raise needs chips beyond the call and an opponent not all-in.
- illegal / late (> 100 ms) / missing answers -> default (check if legal, else fold), counted as faults;
  time bank per half = 15 ms per deal + 500 ms; an empty bank or a crash -> default actions for the rest of the half.
- duplicate matches: the deals are played twice with seats and cards swapped, bots restarted with no memory;
  d = chips won in both halves; result = 25 / n * sum(d) bb/100; all-in with cards to come is scored by the
  average over the remaining boards (bots are told the real result).
"""
import importlib.util
import os
import random
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
SHIM = os.path.join(HERE, "shim")
if SHIM not in sys.path:
    sys.path.insert(0, SHIM)  # `import mcc` inside bots -> our stand-in for the platform module

from cards import name, eval7, runout_equity  # noqa: E402
from variants import VARIANTS  # noqa: E402

STACK, SB, BB = 100, 1, 2
ANSWER_MS, BANK_PER_DEAL_MS, BANK_EXTRA_MS = 100.0, 15.0, 500.0
STREETS = ["preflop", "flop", "turn", "river"]
BOARD_AT = [0, 3, 4, 5]

_load_counter = [0]


def load_bot(path):
    """Fresh module instance (no memory carried over), like a restarted bot process."""
    _load_counter[0] += 1
    spec = importlib.util.spec_from_file_location(f"mccbot_{_load_counter[0]}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Bot()


class Seat:
    """One bot for one half: its time bank, faults and the timing of its answers."""

    def __init__(self, path, deals, time_scale=1.0):
        self.faults = 0
        self.hook_errors = 0
        self.ms = 0.0
        self.calls = 0
        self.max_ms = 0.0
        self.time_scale = time_scale
        self.bank = BANK_PER_DEAL_MS * deals + BANK_EXTRA_MS
        try:
            t0 = time.perf_counter()
            self.bot = load_bot(path)
            self.load_ms = (time.perf_counter() - t0) * 1000
            self.dead = False
        except Exception as e:  # fails to start: default actions for the whole half
            self.bot, self.dead, self.load_error = None, True, repr(e)

    def hook(self, method, payload):
        if self.dead or self.bot is None:
            return
        fn = getattr(self.bot, method, None)
        if fn is None:
            return
        try:
            fn(payload)
        except Exception:
            self.hook_errors += 1

    def ask(self, method, payload, validate, default, missing_is_fault=True):
        if self.dead or self.bank <= 0:
            self.faults += 1
            return default
        fn = getattr(self.bot, method, None)
        if fn is None:
            if missing_is_fault:
                self.faults += 1
            return default
        t0 = time.perf_counter()
        try:
            r = fn(payload)
            ok = validate(r)
        except Exception:
            r, ok = None, False
        dt = (time.perf_counter() - t0) * 1000 * self.time_scale
        self.ms += dt
        self.calls += 1
        self.max_ms = max(self.max_ms, dt)
        if dt > ANSWER_MS:
            self.bank -= dt
            self.faults += 1
            return default
        self.bank -= dt
        if not ok:
            self.faults += 1
            return default
        return r


def play_hand(seats, roles_to_seat, variant, deck, hand_no, button, rng, log=None):
    """One hand. seats: two Seat objects; roles_to_seat[role] = index into seats. Returns (real, ev) chips for
    role 0 (role 1 gets the negatives)."""
    V = VARIANTS[variant]
    ctx = V.deal(deck)
    ctx["hand"], ctx["button"] = hand_no, button
    S = lambda role: seats[roles_to_seat[role]]  # noqa: E731

    for role in (0, 1):
        S(role).hook("on_hand_start", {"hand": hand_no, "button": button == role,
                                        "hole": [name(c) for c in V.start_hole(ctx, role)], **V.start_extras(ctx, role)})
    V.pre_betting(ctx, lambda role, method, st, validate, default, missing_is_fault=True:
                  S(role).ask(method, st, validate, default, missing_is_fault))

    hole, board_all = ctx["hole"], ctx["board"]
    stacks, contrib = [STACK, STACK], [0, 0]
    history = []
    folded = None
    bb_role = 1 - button
    allin_board = None  # board size when no more betting was possible (all-in called)

    def put(role, amt):
        amt = min(amt, stacks[role])
        stacks[role] -= amt
        contrib[role] += amt
        return amt

    ask = lambda role, method, st, validate, default, missing_is_fault=True: \
        S(role).ask(method, st, validate, default, missing_is_fault)  # noqa: E731
    for si, street in enumerate(STREETS):
        board = board_all[:BOARD_AT[si]]
        V.before_betting(ctx, si, ask, contrib[0] + contrib[1])
        if si == 0:
            bets = [0, 0]
            bets[button] = put(button, SB)
            bets[bb_role] = put(bb_role, BB)
            last_inc, actor = BB, button
        else:
            bets, last_inc, actor = [0, 0], 0, bb_role
            if stacks[0] == 0 or stacks[1] == 0:
                continue  # no betting once someone is all-in
        acted = [False, False]
        while folded is None:
            p, q = actor, 1 - actor
            if stacks[p] == 0:
                if bets[q] >= bets[p] or stacks[q] == 0:
                    break
                actor = q
                continue
            to_call = max(0, bets[q] - bets[p])
            if to_call == 0 and (acted[p] or (stacks[q] == 0 and acted[q])):
                break
            legal = ["fold", "call"] if to_call > 0 else ["check"]
            can_raise = stacks[p] > to_call and stacks[q] > 0
            mn = mx = None
            if can_raise:
                legal.append("raise")
                mx = bets[p] + stacks[p]
                mn = min(bets[q] + max(last_inc, 2), mx)
            st = {"hand": hand_no, "street": street, "hole": [name(c) for c in hole[p]], "board": [name(c) for c in board],
                  "pot": contrib[0] + contrib[1], "to_call": min(to_call, stacks[p]), "my_stack": stacks[p],
                  "opp_stack": stacks[q], "my_street_bet": bets[p], "opp_street_bet": bets[q], "legal": list(legal),
                  "history": [[h[0], "me" if h[1] == p else "opp", h[2], h[3]] for h in history],
                  "clock_ms": int(max(0, S(p).bank)), "button": button == p, "variant": variant,
                  **V.state_extras(ctx, p)}
            if can_raise:
                st["min_raise"], st["max_raise"] = mn, mx

            def valid(a, legal=legal, mn=mn, mx=mx):
                if not isinstance(a, dict) or a.get("action") not in legal:
                    return False
                if a["action"] == "raise":
                    amt = a.get("amount")
                    return isinstance(amt, int) and not isinstance(amt, bool) and mn <= amt <= mx
                return True

            default = {"action": "check"} if "check" in legal else {"action": "fold"}
            a = S(p).ask("act", st, valid, default)
            act = a["action"]
            if act == "fold":
                folded = p
                history.append([street, p, "fold", 0])
            elif act == "check":
                history.append([street, p, "check", 0])
            elif act == "call":
                added = put(p, to_call)
                bets[p] += added
                history.append([street, p, "call", added])
            else:
                amt = a["amount"]
                inc = amt - bets[q]
                added = put(p, amt - bets[p])
                bets[p] += added
                if inc > 0:
                    last_inc = inc
                acted[q] = False
                history.append([street, p, "raise", amt])
            acted[p] = True
            actor = q
        if folded is not None:
            break
        if (stacks[0] == 0 or stacks[1] == 0) and allin_board is None and si < 3:
            allin_board = BOARD_AT[si]

    m = min(contrib)
    showdown = folded is None
    if not showdown:
        real = -contrib[0] if folded == 0 else contrib[1]
        ev = real
        shown_board = board_all[:BOARD_AT[si]]
    else:
        v0, v1 = eval7(hole[0] + board_all), eval7(hole[1] + board_all)
        real = m * V.showdown(ctx, v0, v1)
        ev = real
        if V.allin_ev and allin_board is not None and allin_board < 5:
            eq = runout_equity(hole[0], hole[1], board_all[:allin_board], ctx.get("excluded", []), rng)
            ev = (2 * eq - 1) * m
        shown_board = board_all
    pay = V.payment(ctx)  # Gavel: the auction payment is part of the result
    real += pay
    ev += pay
    for role in (0, 1):
        delta = real if role == 0 else -real
        S(role).hook("on_hand_end", {"hand": hand_no, "delta": delta, "showdown": showdown,
                                      "board": [name(c) for c in shown_board],
                                      "opp_hole": [name(c) for c in hole[1 - role]] if showdown else None,
                                      **V.end_extras(ctx, role)})
    if log is not None:
        log.append({"hand": hand_no, "button": button, "hole": [[name(c) for c in h] for h in hole],
                    "board": [name(c) for c in board_all if c is not None], "history": history, "real": real, "ev": ev,
                    **({"picks": ctx["picks"], "clash": ctx["clash"]} if "picks" in ctx else {}),
                    **({"sides": ctx["sides"]} if ctx.get("sides") else {}),
                    **({"auction": ctx["auction"]} if ctx.get("auction") else {})})
    return real, ev


def play_match(path_a, path_b, variant, deals, seed, time_scale=1.0, log=None):
    """Duplicate match A vs B. Returns a dict with per-deal d (chips for A, EV-scored), faults and timing."""
    rng = random.Random(seed)
    decks = [rng.sample(range(52), 52) for _ in range(deals)]
    d = [0.0] * deals
    stats = {"faults_a": 0, "faults_b": 0, "ms_a": 0.0, "ms_b": 0.0, "max_ms_a": 0.0, "max_ms_b": 0.0,
             "hook_errors_a": 0, "hook_errors_b": 0}
    for half in (0, 1):
        A, B = Seat(path_a, deals, time_scale), Seat(path_b, deals, time_scale)
        roles_to_seat = [0, 1] if half == 0 else [1, 0]  # role -> seat; seat 0 = A
        a_role = 0 if half == 0 else 1
        for s in (A, B):
            s.hook("on_match_start", {"variant": variant})
        evrng = random.Random(seed * 7 + 1)
        for i, deck in enumerate(decks):
            real, ev = play_hand([A, B], roles_to_seat, variant, deck, i, i % 2, evrng, log)
            d[i] += ev if a_role == 0 else -ev
        for key, s in (("a", A), ("b", B)):
            stats["faults_" + key] += s.faults
            stats["ms_" + key] += s.ms
            stats["max_ms_" + key] = max(stats["max_ms_" + key], s.max_ms)
            stats["hook_errors_" + key] += s.hook_errors
    stats["ms_a"] /= 2 * deals
    stats["ms_b"] /= 2 * deals
    return {"d": d, **stats}


def bb100(d):
    n = len(d)
    if n == 0:
        return 0.0, 0.0
    mean = sum(d) / n
    var = sum((x - mean) ** 2 for x in d) / max(1, n - 1)
    return 25.0 * mean, 25.0 * (var / n) ** 0.5  # 25/n * sum(d) = 25 * mean; second value = standard error
