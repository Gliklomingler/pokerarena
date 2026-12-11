# v2 without a pick method (the platform then picks index 0): shows what the pick is worth.
"""pokerarena v2 ("iro" champion) for the Bazaar round: Python translation.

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
# v2 (pokerarena "iro" champion)
HPI_OPEN, HPI_BET, HPI_CALL, HPI_PENALTY, HPI_SIZE, HPI_OPEN_BB, RESPECT = 0.45, 0.55, 0.50, 0.002, 1.25, 2.0, 0.015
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
class Bot:
    def __init__(self):
        self.w = {"best": 0.6, "zero": 0.3, "rand": 0.1}  # opponent pick model (updated from its picks)
        self.us_per_sample = 8.0  # measured
        self.last_market = None
        self.last_mine = None

    # -- pick ------------------------------------------------------------------------------------------------------
    def _opp_pick_dist(self, x, m):
        """P(opponent picks i) for an opponent whose private card is x."""
        best = max(range(3), key=lambda i: strength(x, m[i]))
        p = [self.w["rand"] / 3.0] * 3
        p[best] += self.w["best"]
        p[0] += self.w["zero"]
        return p

    def _pick_unused(self, state):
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
                        if p[o] == 0:
                            continue
                        if o == j:
                            v += p[o] * (clash_me - clash_opp)
                        else:
                            v += p[o] * (strength(mine, m[j]) - strength(x, m[o]))
                    val[j] += v
            return max(range(3), key=lambda j: val[j])
        except Exception:
            try:
                mine, m = state["hole"][0], state["market"]
                return max(range(3), key=lambda i: mcc.preflop_strength([mine, m[i]]))
            except Exception:
                return 0

    def _learn_pick(self, opp_pick):
        """Bayes update of the opponent pick model from the index it chose (its private card is unknown)."""
        m, mine = self.last_market, self.last_mine
        if m is None or opp_pick not in (0, 1, 2):
            return
        xs = [c for c in range(52) if c != mine and c not in m]
        lik_best = sum(1 for x in xs if max(range(3), key=lambda i: strength(x, m[i])) == opp_pick) / len(xs)
        lik = {"best": lik_best, "zero": 1.0 if opp_pick == 0 else 0.0, "rand": 1.0 / 3}
        tot = sum(self.w[k] * (0.02 + lik[k]) for k in self.w)
        self.w = {k: self.w[k] * (0.02 + lik[k]) / tot for k in self.w}
        for k in self.w:  # keep every model possible
            self.w[k] = max(self.w[k], 0.03)
        t = sum(self.w.values())
        self.w = {k: v / t for k, v in self.w.items()}

    def on_hand_start(self, hand):
        self.learned = False

    def on_hand_end(self, result):
        try:
            if not getattr(self, "learned", True):
                self._learn_pick(result.get("opp_pick"))
                self.learned = True
        except Exception:
            pass

    # -- act -------------------------------------------------------------------------------------------------------
    def _samples(self, state, preflop):
        clock = state.get("clock_ms", 10000)
        target_ms = 4.0 if clock > 3000 else 2.0 if clock > 1200 else 0.6 if clock > 400 else 0.0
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
            if not getattr(self, "learned", True):
                self._learn_pick(state.get("opp_pick"))
                self.learned = True
            if state.get("clash"):
                dead = [c for c in market if c not in hole]
            else:
                op = state.get("opp_pick")
                if op in (0, 1, 2) and market[op] not in hole:
                    known = [market[op]]
                dead = [c for c in market if c not in hole and c not in known]
        preflop = not board
        if preflop and not known:
            return strength(hole[0], hole[1]), known
        n = self._samples(state, preflop)
        if n == 0:
            if preflop:
                return strength(hole[0], hole[1]), known
            return mcc.equity(state["hole"], state["board"], sims=50, dead=[RANKS[c >> 2] + SUITS[c & 3] for c in dead + known]), known
        t0 = time.perf_counter()
        eq = equity(hole, board, known, dead, n)
        if len(board) < 5 or len(known) == 0:
            per = (time.perf_counter() - t0) * 1e6 / n
            self.us_per_sample = 0.8 * self.us_per_sample + 0.2 * per
        return eq, known

    def act(self, state):
        try:
            return self._act(state)
        except Exception:
            legal = state.get("legal", [])
            return {"action": "check"} if "check" in legal else {"action": "fold"}

    def _act(self, state):
        legal = state["legal"]
        eq, known = self._equity(state)
        to_call = state["to_call"]
        pip = START_STACK - state["my_stack"]
        opp_pip = START_STACK - state["opp_stack"]
        can_raise = "raise" in legal

        def raise_to(x):
            if not can_raise:
                return {"action": "check"} if "check" in legal else {"action": "call"}
            amt = int(round(x))
            amt = max(state["min_raise"], min(state["max_raise"], amt))
            return {"action": "raise", "amount": amt}

        if state["street"] == "preflop" and can_raise and eq > HPI_OPEN and pip == state["my_street_bet"] and pip * 2 == BB:
            return raise_to(HPI_OPEN_BB * BB)
        if to_call == 0:
            if can_raise and eq >= HPI_BET:
                wish = 1.67 * pip
                if eq >= HPI_BET + 0.05:
                    wish = 2 * pip
                if eq >= HPI_BET + 0.15:
                    wish = 3 * pip
                wish = pip + HPI_SIZE * (wish - pip)
                return raise_to(wish - pip)
            return {"action": "check"} if "check" in legal else {"action": "call"}
        eqp = eq - HPI_PENALTY * (opp_pip - pip) / BB
        if known and (known[0] >> 2) >= 10 and state["opp_street_bet"] > state["my_street_bet"]:
            eqp -= RESPECT  # facing a bet from an opponent showing Q, K or A
        if eqp >= HPI_CALL and "call" in legal:
            return {"action": "call"}
        return {"action": "fold"} if "fold" in legal else {"action": "check"}
