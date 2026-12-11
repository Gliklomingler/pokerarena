"""Cards, a fast 7-card evaluator and equity helpers (pure Python).

Cards are ints 0..51: rank = c >> 2 (0 = '2' .. 12 = 'A'), suit = c & 3 ('c', 'd', 'h', 's').
eval7(cards) returns an int; a higher value is a better hand (exactly 7 cards).
"""
import random

RANKS = "23456789TJQKA"
SUITS = "cdhs"


def card(s):
    return RANKS.index(s[0].upper()) * 4 + SUITS.index(s[1].lower())


def name(c):
    return RANKS[c >> 2] + SUITS[c & 3]


_P5 = [5 ** (c >> 2) for c in range(52)]
_SC = [1 << (4 * (c & 3)) for c in range(52)]
_BIT = [1 << (c >> 2) for c in range(52)]


def _straight_top(m):
    for hi in range(12, 3, -1):
        if (m >> (hi - 4)) & 0x1F == 0x1F:
            return hi
    if m & 0x100F == 0x100F:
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


def eval7(cards):
    k = 0
    s = 0
    for c in cards:
        k += _P5[c]
        s += _SC[c]
    if (s + 0x3333) & 0x8888:
        return _flush_value(cards, s)
    return _T7[k]


def runout_equity(hole_a, hole_b, board, excluded, rng, mc_samples=1500):
    """Equity of hole_a vs hole_b (ties = 1/2) over the remaining boards: exact for <= 2 cards to come,
    Monte Carlo otherwise. `excluded` = cards that cannot come (market cards out of play etc.)."""
    used = set(hole_a) | set(hole_b) | set(board) | set(excluded)
    deck = [c for c in range(52) if c not in used]
    k = 5 - len(board)
    if k == 0:
        a, b = eval7(hole_a + board), eval7(hole_b + board)
        return 1.0 if a > b else 0.5 if a == b else 0.0
    win = 0.0
    n = 0
    if k == 1:
        for c in deck:
            fb = board + [c]
            a, b = eval7(hole_a + fb), eval7(hole_b + fb)
            win += 1.0 if a > b else 0.5 if a == b else 0.0
            n += 1
    elif k == 2:
        for i in range(len(deck)):
            for j in range(i + 1, len(deck)):
                fb = board + [deck[i], deck[j]]
                a, b = eval7(hole_a + fb), eval7(hole_b + fb)
                win += 1.0 if a > b else 0.5 if a == b else 0.0
                n += 1
    else:
        for _ in range(mc_samples):
            fb = board + rng.sample(deck, k)
            a, b = eval7(hole_a + fb), eval7(hole_b + fb)
            win += 1.0 if a > b else 0.5 if a == b else 0.0
            n += 1
    return win / n
