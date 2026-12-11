"""Template bot (tunable): pokerarena v2 + optional exploits + optional portfolio (safe opponent modelling).
With the default PARAMS it plays exactly like v2. tune.py / freeze write copies with other PARAMS.

Core = the tuned HPI-2025-winner logic (equity thresholds): open 2.5-type min-raise with equity > 0.45 as the button,
bet when equity >= 0.55 (bigger at +0.05 / +0.15, sizes scaled by 1.25), never re-raise, call when
equity - 0.002 per big blind to call >= 0.50. Tuned values: hpi_open 0.45, hpi_bet 0.55, hpi_call 0.50,
hpi_penalty 0.002, hpi_size 1.25, exposed_respect 0.015.

Bazaar additions:
- equity is computed against the opponent's KNOWN market card (own fast Monte Carlo / exact river enumeration);
  the unused market cards are dead; after a clash all three market cards are dead and the opponent is unknown.
- pick(): expected-value pick over the 3 market cards against a model of the opponent's pick (mostly "best card for
  its private card", like the example bot, plus "always 0" and "random"), updated from the picks it shows.
Time: adaptive sample counts (a few ms per decision), checks clock_ms; every method is wrapped so it never faults.
"""
import bisect
import math
import random
import time

try:
    import mcc  # provided by the platform; only used as a fallback
except Exception:  # pragma: no cover
    mcc = None

RANKS = "23456789TJQKA"
SUITS = "cdhs"
START_STACK = 100
BB = 2
# PARAMS-BEGIN (tune.py rewrites this block; keep it a plain dict literal)  best response by tune.py from template
PARAMS = {
    'open': 0.45, 'bet': 0.55, 'call': 0.5, 'penalty': 0.002, 'size': 1.125, 'open_bb': 2.0,
    'respect': 0.015, 'limp': 1.0, 'threebet': 1.01, 'raise_eq': 1.01, 'raise_pot': 1.0, 'bluff': 0.08,
    'bluff_eq': 0.35, 'bluff_size': 0.6, 'pick_best': 0.6, 'pick_zero': 0.3, 'pick_rand': 0.1, 'target_ms': 4.0,
    'portfolio': 0, 'p_n0': 60.0, 'x_bluff': 0.35, 'x_station_bet': 0.52, 'x_station_size': 1.6, 'x_aggr_call': 0.45,
    'x_passive_call': 0.56, 'ss_soft': 0.04, 'ss_split_shove': 1, 'pf_odds': 1, 'pf_margin': 0.08, 'post_odds': 0,
    'post_margin': 0.05,
}
# PARAMS-END
_S169 = {
    (0,0,0):0.5037, (1,0,0):0.3240, (1,0,1):0.3604, (1,1,0):0.5380, (2,0,0):0.3325, (2,0,1):0.3695, (2,1,0):0.3534,
    (2,1,1):0.3850, (2,2,0):0.5706, (3,0,0):0.3427, (3,0,1):0.3804, (3,1,0):0.3636, (3,1,1):0.3979, (3,2,0):0.3824,
    (3,2,1):0.4149, (3,3,0):0.6026, (4,0,0):0.3408, (4,0,1):0.3767, (4,1,0):0.3625, (4,1,1):0.3960, (4,2,0):0.3818,
    (4,2,1):0.4135, (4,3,0):0.3999, (4,3,1):0.4312, (4,4,0):0.6327, (5,0,0):0.3449, (5,0,1):0.3830, (5,1,0):0.3672,
    (5,1,1):0.4000, (5,2,0):0.3862, (5,2,1):0.4182, (5,3,0):0.4052, (5,3,1):0.4375, (5,4,0):0.4247, (5,4,1):0.4546,
    (5,5,0):0.6618, (6,0,0):0.3664, (6,0,1):0.4017, (6,1,0):0.3741, (6,1,1):0.4091, (6,2,0):0.3952, (6,2,1):0.4260,
    (6,3,0):0.4139, (6,3,1):0.4461, (6,4,0):0.4332, (6,4,1):0.4641, (6,5,0):0.4505, (6,5,1):0.4782, (6,6,0):0.6904,
    (7,0,0):0.3911, (7,0,1):0.4225, (7,1,0):0.4008, (7,1,1):0.4340, (7,2,0):0.4073, (7,2,1):0.4386, (7,3,0):0.4256,
    (7,3,1):0.4573, (7,4,0):0.4447, (7,4,1):0.4731, (7,5,0):0.4625, (7,5,1):0.4935, (7,6,0):0.4810, (7,6,1):0.5080,
    (7,7,0):0.7202, (8,0,0):0.4164, (8,0,1):0.4484, (8,1,0):0.4244, (8,1,1):0.4560, (8,2,0):0.4339, (8,2,1):0.4628,
    (8,3,0):0.4424, (8,3,1):0.4724, (8,4,0):0.4601, (8,4,1):0.4898, (8,5,0):0.4782, (8,5,1):0.5053, (8,6,0):0.4956,
    (8,6,1):0.5231, (8,7,0):0.5150, (8,7,1):0.5405, (8,8,0):0.7494, (9,0,0):0.4441, (9,0,1):0.4738, (9,1,0):0.4542,
    (9,1,1):0.4841, (9,2,0):0.4610, (9,2,1):0.4894, (9,3,0):0.4722, (9,3,1):0.4999, (9,4,0):0.4786, (9,4,1):0.5060,
    (9,5,0):0.4946, (9,5,1):0.5235, (9,6,0):0.5155, (9,6,1):0.5398, (9,7,0):0.5317, (9,7,1):0.5571, (9,8,0):0.5530,
    (9,8,1):0.5765, (9,9,0):0.7747, (10,0,0):0.4722, (10,0,1):0.5004, (10,1,0):0.4817, (10,1,1):0.5099,
    (10,2,0):0.4913, (10,2,1):0.5177, (10,3,0):0.5015, (10,3,1):0.5270, (10,4,0):0.5105, (10,4,1):0.5351,
    (10,5,0):0.5169, (10,5,1):0.5408, (10,6,0):0.5358, (10,6,1):0.5606, (10,7,0):0.5547, (10,7,1):0.5761,
    (10,8,0):0.5724, (10,8,1):0.5953, (10,9,0):0.5824, (10,9,1):0.6032, (10,10,0):0.7994, (11,0,0):0.5037,
    (11,0,1):0.5334, (11,1,0):0.5156, (11,1,1):0.5400, (11,2,0):0.5240, (11,2,1):0.5489, (11,3,0):0.5323,
    (11,3,1):0.5586, (11,4,0):0.5424, (11,4,1):0.5648, (11,5,0):0.5506, (11,5,1):0.5743, (11,6,0):0.5601,
    (11,6,1):0.5841, (11,7,0):0.5744, (11,7,1):0.6022, (11,8,0):0.5976, (11,8,1):0.6173, (11,9,0):0.6062,
    (11,9,1):0.6261, (11,10,0):0.6141, (11,10,1):0.6346, (11,11,0):0.8248, (12,0,0):0.5491, (12,0,1):0.5731,
    (12,1,0):0.5588, (12,1,1):0.5809, (12,2,0):0.5659, (12,2,1):0.5899, (12,3,0):0.5757, (12,3,1):0.5987,
    (12,4,0):0.5754, (12,4,1):0.6002, (12,5,0):0.5887, (12,5,1):0.6091, (12,6,0):0.6002, (12,6,1):0.6200,
    (12,7,0):0.6076, (12,7,1):0.6258, (12,8,0):0.6265, (12,8,1):0.6459, (12,9,0):0.6377, (12,9,1):0.6553,
    (12,10,0):0.6428, (12,10,1):0.6606, (12,11,0):0.6538, (12,11,1):0.6713, (12,12,0):0.8519,
}


def _card(s):
    return RANKS.index(s[0]) * 4 + SUITS.index(s[1])


# ---- 7-card evaluator: rank-multiset table + flush table (values compare as ints) --------------------------------
_P5 = [5 ** (c >> 2) for c in range(52)]      # rank multiset key: sum of 5**rank
_SC = [1 << (4 * (c & 3)) for c in range(52)]  # suit counts in nibbles
_BIT = [1 << (c >> 2) for c in range(52)]


def _straight_top(m):
    for hi in range(12, 3, -1):
        if (m >> (hi - 4)) & 0x1F == 0x1F:
            return hi
    if m & 0x100F == 0x100F:  # A-2-3-4-5
        return 3
    return -1


def _pack(cat, rs):
    v = cat
    for i in range(5):
        v = (v << 4) | (rs[i] if i < len(rs) else 0)
    return v


def _value_counts(cnt):
    desc = [r for r in range(12, -1, -1) if cnt[r]]
    quads = [r for r in desc if cnt[r] == 4]
    trips = [r for r in desc if cnt[r] == 3]
    pairs = [r for r in desc if cnt[r] == 2]
    if quads:
        q = quads[0]
        return _pack(7, [q, next(r for r in desc if r != q)])
    if trips and (len(trips) >= 2 or pairs):
        t = trips[0]
        return _pack(6, [t, max(trips[1:] + pairs)])
    mask = 0
    for r in desc:
        mask |= 1 << r
    st = _straight_top(mask)
    if st >= 0:
        return _pack(4, [st])
    if trips:
        t = trips[0]
        return _pack(3, [t] + [r for r in desc if r != t][:2])
    if len(pairs) >= 2:
        a, b = pairs[0], pairs[1]
        return _pack(2, [a, b, next(r for r in desc if r != a and r != b)])
    if pairs:
        p = pairs[0]
        return _pack(1, [p] + [r for r in desc if r != p][:3])
    return _pack(0, desc[:5])


_T7 = {}


def _build(cnt, r, left, key):
    if r == 13:
        if left == 0:
            _T7[key] = _value_counts(cnt)
        return
    for k in range(min(4, left) + 1):
        cnt[r] = k
        _build(cnt, r + 1, left - k, key + k * 5 ** r)
    cnt[r] = 0


_build([0] * 13, 0, 7, 0)
_FL = {}
for _m in range(1 << 13):
    if bin(_m).count("1") >= 5:
        _st = _straight_top(_m)
        _FL[_m] = _pack(8, [_st]) if _st >= 0 else _pack(5, [r for r in range(12, -1, -1) if _m >> r & 1][:5])


def _flush_value(cards, s):
    for su in range(4):
        if (s >> (4 * su)) & 0xF >= 5:
            m = 0
            for c in cards:
                if c & 3 == su:
                    m |= _BIT[c]
            return _FL[m]
    return 0


def _eval7(cards):
    k = 0
    s = 0
    for c in cards:
        k += _P5[c]
        s += _SC[c]
    if (s + 0x3333) & 0x8888:
        return _flush_value(cards, s)
    return _T7[k]


# ---- equity ---------------------------------------------------------------------------------------------------------
_rng = random.Random(20261211)


def equity(mine, board, known, dead, samples):
    """P(win) + P(tie)/2 of my 2 cards vs one opponent holding `known` + random cards; exact on the river when the
    opponent has one unknown card, Monte Carlo otherwise."""
    used = set(mine) | set(board) | set(known) | set(dead)
    deck = [c for c in range(52) if c not in used]
    need_o = 2 - len(known)
    need_b = 5 - len(board)
    if need_b == 0:
        mv = _eval7(mine + board)
        if need_o == 1:
            win = 0.0
            for c in deck:
                ov = _eval7(known + [c] + board)
                win += 1.0 if mv > ov else 0.5 if mv == ov else 0.0
            return win / len(deck)
    k = need_o + need_b
    mk0 = sum(_P5[c] for c in mine + board)
    ms0 = sum(_SC[c] for c in mine + board)
    ok0 = sum(_P5[c] for c in known + board)
    os0 = sum(_SC[c] for c in known + board)
    win = 0.0
    sample = _rng.sample
    P5, SC, T7 = _P5, _SC, _T7
    for _ in range(samples):
        s = sample(deck, k)
        o = s[:need_o]
        b = s[need_o:]
        bk = 0
        bs = 0
        for c in b:
            bk += P5[c]
            bs += SC[c]
        ms = ms0 + bs
        if (ms + 0x3333) & 0x8888:
            mv = _flush_value(mine + board + b, ms)
        else:
            mv = T7[mk0 + bk]
        okk = ok0 + bk
        oss = os0 + bs
        for c in o:
            okk += P5[c]
            oss += SC[c]
        if (oss + 0x3333) & 0x8888:
            ov = _flush_value(known + o + board + b, oss)
        else:
            ov = T7[okk]
        win += 1.0 if mv > ov else 0.5 if mv == ov else 0.0
    return win / max(1, samples)


def strength(a, b):
    """Equity of a 2-card hand vs a random hand (no dead cards), from the 169-class table."""
    r1, r2 = a >> 2, b >> 2
    hi, lo = (r1, r2) if r1 >= r2 else (r2, r1)
    return _S169[(hi, lo, 1 if (hi != lo and (a & 3) == (b & 3)) else 0)]


def avg_strength(a, exclude):
    """Average strength of `a` plus a random other card (the clash case)."""
    tot = n = 0
    for c in range(52):
        if c != a and c not in exclude:
            tot += strength(a, c)
            n += 1
    return tot / n


# ---- the bot --------------------------------------------------------------------------------------------------------
P = PARAMS


class _Beta:
    """Beta(1,1)-posterior of a rate with a crude 90% interval (normal approximation)."""

    def __init__(self):
        self.k = 0.0
        self.n = 0.0

    def add(self, hit):
        self.n += 1
        self.k += 1 if hit else 0

    def mean(self):
        return (self.k + 1) / (self.n + 2)

    def lo(self):
        m = self.mean()
        return m - 1.645 * (m * (1 - m) / (self.n + 3)) ** 0.5

    def hi(self):
        m = self.mean()
        return m + 1.645 * (m * (1 - m) / (self.n + 3)) ** 0.5


class Bot:
    def __init__(self):
        self.w = {"best": P["pick_best"], "zero": P["pick_zero"], "rand": P["pick_rand"]}
        self.us_per_sample = 8.0
        self.last_market = None
        self.last_mine = None
        self.learned = True
        self.rng = random.Random(0xC0FFEE)
        # portfolio statistics (this half only: memory is wiped between halves)
        self.fold_to_bet = _Beta()   # opponent folds when we bet/raise after the flop
        self.aggr = _Beta()          # opponent raises among its post-flop actions
        self.hand_hist = []
        self.my_last = None
        self.bet_this_hand = False
        self.river = None
        self.opp_high = 0   # how often the opponent said high (this half)
        self.opp_sides = 0
        self.side_seen = False

    # -- seesaw (round 2): high or low after the river card ----------------------------------------------------
    def _river_model(self, hole, board):
        """Against every possible opponent hand: the chance that it says high (the example rule: high when its
        strength vs a random hand is above 0.5, softened), and whether we beat it. Returns the value of saying
        high / low and our win probability against the hands that make the same call."""
        used = set(hole) | set(board)
        deck = [c for c in range(52) if c not in used]
        vals = []
        for i in range(len(deck)):
            a = deck[i]
            for j in range(i + 1, len(deck)):
                vals.append(_eval7([a, deck[j]] + board))
        mine = _eval7(hole + board)
        sv = sorted(vals)
        n = len(sv)
        width = max(1e-3, P["ss_soft"])
        # opponent model: the example rule, mixed with "always high" / "always low" as its own calls suggest
        n_obs = self.opp_sides
        f = (self.opp_high + 1.0) / (n_obs + 2.0)
        shrink = n_obs / (n_obs + 10.0)
        a_hi = max(0.0, 2 * f - 1) * shrink
        a_lo = max(0.0, 1 - 2 * f) * shrink
        wh = lh = th = wl = ll = tl = 0.0
        for v in vals:
            lo = bisect.bisect_left(sv, v)
            hi = bisect.bisect_right(sv, v)
            pct = (lo + 0.5 * (hi - lo)) / n
            ph = a_hi + (1 - a_hi - a_lo) / (1.0 + math.exp(-(pct - 0.5) / width))
            pl = 1.0 - ph
            if mine > v:
                wh += ph
                ll += pl
            elif mine < v:
                lh += ph
                wl += pl
            else:
                th += ph
                tl += pl
        return {"ev_high": (wh - lh) / n, "ev_low": (wl - ll) / n,
                "eq_high": (wh + 0.5 * th) / max(1e-9, wh + lh + th),
                "eq_low": (wl + 0.5 * tl) / max(1e-9, wl + ll + tl)}

    def seesaw(self, state):
        try:
            hole = [_card(c) for c in state["hole"]]
            board = [_card(c) for c in state["board"]]
            self.river = self._river_model(hole, board)
            return "high" if self.river["ev_high"] >= self.river["ev_low"] else "low"
        except Exception:
            return "high"

    # -- pick (expected value against a model of the opponent's pick, learned from its picks) ---------------------
    def _opp_pick_dist(self, x, m):
        best = max(range(3), key=lambda i: strength(x, m[i]))
        p = [self.w["rand"] / 3.0] * 3
        p[best] += self.w["best"]
        p[0] += self.w["zero"]
        return p

    def pick(self, state):
        try:
            mine = _card(state["hole"][0])
            m = [_card(c) for c in state["market"]]
            self.last_market, self.last_mine = m, mine
            self.learned = False
            xs = [c for c in range(52) if c != mine and c not in m]
            clash_me = avg_strength(mine, m)
            val = [0.0, 0.0, 0.0]
            for x in xs:
                p = self._opp_pick_dist(x, m)
                clash_opp = avg_strength(x, m + [mine])
                for j in range(3):
                    v = 0.0
                    for o in range(3):
                        if o == j:
                            v += p[o] * (clash_me - clash_opp)
                        else:
                            v += p[o] * (strength(mine, m[j]) - strength(x, m[o]))
                    val[j] += v
            return max(range(3), key=lambda j: val[j])
        except Exception:
            return 0

    def _learn_pick(self, opp_pick):
        m, mine = self.last_market, self.last_mine
        if m is None or opp_pick not in (0, 1, 2):
            return
        xs = [c for c in range(52) if c != mine and c not in m]
        lik_best = sum(1 for x in xs if max(range(3), key=lambda i: strength(x, m[i])) == opp_pick) / len(xs)
        lik = {"best": lik_best, "zero": 1.0 if opp_pick == 0 else 0.0, "rand": 1.0 / 3}
        tot = sum(self.w[k] * (0.02 + lik[k]) for k in self.w)
        self.w = {k: self.w[k] * (0.02 + lik[k]) / tot for k in self.w}
        for k in self.w:
            self.w[k] = max(self.w[k], 0.03)
        t = sum(self.w.values())
        self.w = {k: v / t for k, v in self.w.items()}

    # -- hooks -----------------------------------------------------------------------------------------------------
    def on_hand_start(self, hand):
        self.hand_hist = []
        self.my_last = None
        self.bet_this_hand = False
        self.river = None
        self.side_seen = False

    def _see_side(self, opp_side):
        if opp_side in ("high", "low") and not self.side_seen:
            self.side_seen = True
            self.opp_sides += 1
            self.opp_high += opp_side == "high"

    def on_hand_end(self, result):
        try:
            self._see_side(result.get("opp_side"))
            if not self.learned:
                self._learn_pick(result.get("opp_pick"))
                self.learned = True
            # portfolio statistics
            for st, who, act, _amt in self.hand_hist:
                if who == "opp" and st != "preflop" and act in ("raise", "call", "check"):
                    self.aggr.add(act == "raise")
            if self.bet_this_hand:
                folded = (not result.get("showdown")) and (result.get("delta") or 0) > 0 and \
                    self.my_last is not None and self.my_last[1] == "raise"
                self.fold_to_bet.add(folded)
        except Exception:
            pass

    # -- equity ----------------------------------------------------------------------------------------------------
    def _samples(self, state):
        clock = state.get("clock_ms", 10000)
        t = P["target_ms"]
        target_ms = t if clock > 3000 else t / 2 if clock > 1200 else 0.6 if clock > 400 else 0.0
        if target_ms == 0:
            return 0
        n = int(target_ms * 1000 / max(2.0, self.us_per_sample))
        return max(40, min(n, 600))

    def _equity(self, state):
        hole = [_card(c) for c in state["hole"]]
        board = [_card(c) for c in state["board"]]
        market = [_card(c) for c in state.get("market", []) or []]
        known, dead = [], []
        if market:
            if not self.learned:
                self._learn_pick(state.get("opp_pick"))
                self.learned = True
            if state.get("clash"):
                dead = [c for c in market if c not in hole]
            else:
                op = state.get("opp_pick")
                if op in (0, 1, 2) and market[op] not in hole:
                    known = [market[op]]
                dead = [c for c in market if c not in hole and c not in known]
        if not board and not known:
            return strength(hole[0], hole[1]), known
        n = self._samples(state)
        if n == 0:
            return (strength(hole[0], hole[1]) if not board else 0.5), known
        t0 = time.perf_counter()
        eq = equity(hole, board, known, dead, n)
        if len(board) < 5 or not known:
            per = (time.perf_counter() - t0) * 1e6 / n
            self.us_per_sample = 0.8 * self.us_per_sample + 0.2 * per
        return eq, known

    # -- portfolio: blueprint values moved toward an exploit only as far as the evidence allows -------------------
    def _effective(self):
        q = dict(P)
        if not P["portfolio"]:
            return q
        w_f = min(1.0, self.fold_to_bet.n / P["p_n0"])
        w_a = min(1.0, self.aggr.n / P["p_n0"])
        if self.fold_to_bet.lo() > 0.5:      # folds too much to bets: bluff more
            q["bluff"] = P["bluff"] + w_f * (P["x_bluff"] - P["bluff"])
        elif self.fold_to_bet.hi() < 0.25:   # calling station: no bluffs, thinner and bigger value bets
            q["bluff"] = 0.0
            q["bet"] = P["bet"] + w_f * (P["x_station_bet"] - P["bet"])
            q["size"] = P["size"] + w_f * (P["x_station_size"] - P["size"])
        if self.aggr.lo() > 0.45:            # hyper-aggressive: call lighter
            q["call"] = P["call"] + w_a * (P["x_aggr_call"] - P["call"])
        elif self.aggr.hi() < 0.15:          # passive: its bets mean strength
            q["call"] = P["call"] + w_a * (P["x_passive_call"] - P["call"])
        return q

    # -- act -------------------------------------------------------------------------------------------------------
    def act(self, state):
        try:
            self.hand_hist = state.get("history") or []
            a = self._act(state)
        except Exception:
            legal = state.get("legal", [])
            a = {"action": "check"} if "check" in legal else {"action": "fold"}
        self.my_last = (state.get("street"), a.get("action"))
        if a.get("action") == "raise" and state.get("street") != "preflop":
            self.bet_this_hand = True
        return a

    def _act(self, state):
        q = self._effective()
        legal = state["legal"]
        side, opp_side = state.get("my_side"), state.get("opp_side")
        self._see_side(opp_side)
        if side and opp_side and side != opp_side and P["ss_split_shove"]:
            # Different calls: a showdown is split (0 for both), so calling cannot lose and folding can.
            # Betting everything is free too: a call gets it back, a fold gives us the pot.
            if "raise" in legal:
                return {"action": "raise", "amount": state["max_raise"]}
            return {"action": "call"} if "call" in legal else {"action": "check"}
        if side and opp_side:
            if self.river is None:
                self.river = self._river_model([_card(c) for c in state["hole"]], [_card(c) for c in state["board"]])
            eq, known = (self.river["eq_high"] if side == "high" else self.river["eq_low"]), []
        else:
            eq, known = self._equity(state)
        to_call = state["to_call"]
        pip = START_STACK - state["my_stack"]
        opp_pip = START_STACK - state["opp_stack"]
        can_raise = "raise" in legal
        preflop = state["street"] == "preflop"
        pot = state["pot"]

        def raise_to(x):
            if not can_raise:
                return {"action": "check"} if "check" in legal else {"action": "call"}
            amt = int(round(x))
            amt = max(state["min_raise"], min(state["max_raise"], amt))
            return {"action": "raise", "amount": amt}

        if preflop and pip == state["my_street_bet"] and pip * 2 == BB:  # button's first decision
            if can_raise and eq > q["open"]:
                return raise_to(q["open_bb"] * BB)
            if eq > q["limp"] and "call" in legal:
                return {"action": "call"}
        if to_call == 0:
            if can_raise and eq >= q["bet"]:
                wish = 1.67 * pip
                if eq >= q["bet"] + 0.05:
                    wish = 2 * pip
                if eq >= q["bet"] + 0.15:
                    wish = 3 * pip
                wish = pip + q["size"] * (wish - pip)
                return raise_to(wish - pip)
            if can_raise and not preflop and eq < q["bluff_eq"] and q["bluff"] > 0 and self.rng.random() < q["bluff"]:
                return raise_to(q["bluff_size"] * pot)
            return {"action": "check"} if "check" in legal else {"action": "call"}
        if can_raise and preflop and eq >= q["threebet"]:
            return raise_to(3 * state["opp_street_bet"])
        if can_raise and not preflop and eq >= q["raise_eq"]:
            return raise_to(state["opp_street_bet"] + q["raise_pot"] * (pot + to_call))
        eqp = eq - q["penalty"] * (opp_pip - pip) / BB
        if known and (known[0] >> 2) >= 10 and state["opp_street_bet"] > state["my_street_bet"]:
            eqp -= q["respect"]
        thr = q["call"]
        odds = to_call / float(pot + to_call)
        if preflop and q["pf_odds"]:        # defend the big blind by pot odds instead of a flat 50% equity
            thr = min(thr, odds + q["pf_margin"])
        if not preflop and q["post_odds"]:  # same after the flop
            thr = min(thr, odds + q["post_margin"])
        if eqp >= thr and "call" in legal:
            return {"action": "call"}
        return {"action": "fold"} if "fold" in legal else {"action": "check"}
