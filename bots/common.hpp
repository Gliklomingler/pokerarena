#pragma once
// Helpers shared by bots: Monte Carlo equity (deck and ranking taken from the game's rules) and a preflop table.
#include <algorithm>
#include <array>
#include <random>

#include "../game.hpp"

// What to simulate: my cards, the known board, how many cards each live opponent holds, how many board cards to come.
struct EqQuery {
    std::vector<Card> mine, board, dead;  // dead: known cards out of play (e.g. shown discards already on board count as board)
    std::vector<int> opp_holes;           // hole-card count per live opponent
    std::vector<std::vector<Card>> opp_known;  // per live opponent (parallel to opp_holes, may be empty): known face-up hole cards
    int board_total = 5;
    bool short_deck = false;
    int extra_mine = 0;                   // extra random hole cards I will receive (auction analysis)
    int samples = 300;
    int bounty_rank = -1;                 // if >= 0: also estimate P(win and my bounty rank shows)
    bool opp_bounty = false;              // also estimate P(lose to an opponent whose (unknown) bounty rank shows)
};

struct EqOut {
    double eq = 0;       // share of the pot won (ties split)
    double win_hit = 0;  // probability of winning with the bounty rank in my hand or on the board
    double lose_hit = 0; // probability of losing to an opponent whose random bounty rank is in their hand or on the board
    double fold_hit = 0; // probability that the first live opponent's random bounty rank is already in their hand or on the board
};

inline EqQuery query_from(const Observation& o, bool use_rules = true, bool use_exposed = true) {
    EqQuery q;
    q.mine = o.hole;
    q.board = o.board;
    q.board_total = std::max(o.board_total, int(o.board.size()));
    q.short_deck = use_rules && o.rules && o.rules->short_deck;
    // Toss-style discards: a player who still has to discard keeps one card fewer, and that card reaches the board.
    // Opponents' future discards are drawn as random board cards (counted once: not also as their hole cards);
    // my own pending discard is one of my known cards, so it is not drawn again (I am scored on all my cards,
    // an upper bound until I choose the discard).
    auto pending = [&](int s) { return s < int(o.discard_pending.size()) && o.discard_pending[s]; };
    for (int s = 0; s < o.num_players; ++s)
        if (s != o.seat && !o.folded[s])
            q.opp_holes.push_back((o.hole_counts.empty() ? int(o.hole.size()) : o.hole_counts[s]) - (pending(s) ? 1 : 0));
    if (pending(o.seat)) q.board_total -= 1;
    for (Card c : o.mucked) q.dead.push_back(c);  // discard hold'em: cards I swapped away
    // Exposed variant: live opponents' face-up cards are fixed in the simulation; folded players' are dead cards.
    if (use_exposed && !o.exposed.empty()) {
        for (int s = 0; s < o.num_players; ++s) {
            if (s == o.seat) continue;
            if (o.folded[s]) { for (Card c : o.exposed[s]) q.dead.push_back(c); continue; }
            q.opp_known.push_back(o.exposed[s]);
        }
    }
    return q;
}

inline EqOut mc_equity(const EqQuery& q, std::mt19937_64& rng) {
    bool known[52] = {};
    for (Card c : q.mine) known[c] = true;
    for (Card c : q.board) known[c] = true;
    for (Card c : q.dead) known[c] = true;
    for (auto& k : q.opp_known) for (Card c : k) known[c] = true;
    auto n_known = [&](size_t i) { return i < q.opp_known.size() ? std::min(int(q.opp_known[i].size()), q.opp_holes[i]) : 0; };
    std::vector<Card> rest;
    const int lo = q.short_deck ? 4 : 0;
    for (int c = 0; c < 52; ++c) if (!known[c] && rank_of(Card(c)) >= lo) rest.push_back(Card(c));
    const int need_board = std::max(0, q.board_total - int(q.board.size()));
    int draw = q.extra_mine + need_board;
    for (size_t i = 0; i < q.opp_holes.size(); ++i) draw += q.opp_holes[i] - n_known(i);
    draw = std::min(draw, int(rest.size()));
    Card mine[24], theirs[24];
    EqOut out;
    if (q.opp_holes.empty()) { out.eq = 1; return out; }
    for (int it = 0; it < q.samples; ++it) {
        for (int i = 0; i < draw; ++i) std::swap(rest[i], rest[i + rng() % (rest.size() - i)]);
        int pos = 0, m = 0;
        for (Card c : q.mine) mine[m++] = c;
        for (int i = 0; i < q.extra_mine; ++i) mine[m++] = rest[pos++];
        const int my_hole = m;
        for (Card c : q.board) mine[m++] = c;
        for (int i = 0; i < need_board && pos < draw; ++i) mine[m++] = rest[pos++];
        const uint32_t me = evaluate(mine, m, q.short_deck);
        uint32_t best = 0;
        int ties = 0;
        bool best_opp_hits = false;
        for (const int& h : q.opp_holes) {
            int t = 0;
            const size_t oi = size_t(&h - q.opp_holes.data());
            const int nk = n_known(oi);
            for (int i = 0; i < nk; ++i) theirs[t++] = q.opp_known[oi][i];
            for (int i = nk; i < h && pos < draw; ++i) theirs[t++] = rest[pos++];
            for (int i = my_hole; i < m; ++i) theirs[t++] = mine[i];  // shared board
            uint32_t v = evaluate(theirs, t, q.short_deck);
            bool hits = false;
            if (q.opp_bounty) {  // the opponent's bounty rank is unknown: draw it uniformly from the deck's ranks
                int r = lo + int(rng() % uint64_t(13 - lo));
                for (int i = 0; i < t && !hits; ++i) hits = rank_of(theirs[i]) == r;
            }
            if (v > best) { best = v; ties = 1; best_opp_hits = hits; }
            else if (v == best) { ++ties; best_opp_hits = best_opp_hits || hits; }
            if (q.opp_bounty && &h == &q.opp_holes.front()) {  // if I fold now: does that opponent's bounty already show?
                int r = lo + int(rng() % uint64_t(13 - lo));
                bool now = false;
                for (int i = 0; i < h && !now; ++i) now = rank_of(theirs[i]) == r;
                for (Card c : q.board) now = now || rank_of(c) == r;
                out.fold_hit += now;
            }
        }
        double share = me > best ? 1.0 : me == best ? 1.0 / (1 + ties) : 0.0;
        if (q.opp_bounty && me < best && best_opp_hits) out.lose_hit += 1;
        out.eq += share;
        if (q.bounty_rank >= 0 && share > 0) {
            bool hit = false;
            for (int i = 0; i < m && !hit; ++i) hit = rank_of(mine[i]) == q.bounty_rank;
            if (hit) out.win_hit += share;
        }
    }
    out.eq /= q.samples;
    out.win_hit /= q.samples;
    out.lose_hit /= q.samples;
    out.fold_hit /= q.samples;
    return out;
}

// Preflop equity of a 2-card standard-deck hand against one random hand (169 classes, computed once).
inline double preflop_equity(Card a, Card b) {
    static const std::array<float, 169> table = [] {
        std::array<float, 169> t{};
        std::mt19937_64 rng(169);
        for (int hi = 0; hi < 13; ++hi)
            for (int lo = 0; lo <= hi; ++lo)
                for (int suited = 0; suited < (hi == lo ? 1 : 2); ++suited) {
                    EqQuery q;
                    q.mine = {make_card(hi, 0), make_card(lo, suited ? 0 : 1)};
                    q.opp_holes = {2};
                    q.samples = 4000;
                    int idx = suited ? hi * 13 + lo : lo * 13 + hi;
                    t[size_t(idx)] = float(mc_equity(q, rng).eq);
                }
        return t;
    }();
    int r1 = rank_of(a), r2 = rank_of(b), hi = std::max(r1, r2), lo = std::min(r1, r2);
    bool suited = suit_of(a) == suit_of(b);
    return table[size_t(suited ? hi * 13 + lo : lo * 13 + hi)];
}

// Rank 1..169 of a 2-card hand by preflop equity (1 = best).
inline int preflop_rank(Card a, Card b) {
    static const std::array<int, 169> ranks = [] {
        std::vector<std::pair<double, int>> v;
        for (int hi = 0; hi < 13; ++hi)
            for (int lo = 0; lo <= hi; ++lo)
                for (int suited = 0; suited < (hi == lo ? 1 : 2); ++suited)
                    v.push_back({preflop_equity(make_card(hi, 0), make_card(lo, suited ? 0 : 1)), suited ? hi * 13 + lo : lo * 13 + hi});
        std::sort(v.rbegin(), v.rend());
        std::array<int, 169> r{};
        for (size_t i = 0; i < v.size(); ++i) r[size_t(v[i].second)] = int(i) + 1;
        return r;
    }();
    int r1 = rank_of(a), r2 = rank_of(b), hi = std::max(r1, r2), lo = std::min(r1, r2);
    return ranks[size_t(suit_of(a) == suit_of(b) ? hi * 13 + lo : lo * 13 + hi)];
}

inline int live_opponents(const Observation& o) {
    int k = 0;
    for (int s = 0; s < o.num_players; ++s) k += s != o.seat && !o.folded[s];
    return k;
}

inline int max_round_bet(const Observation& o) { return *std::max_element(o.round_bets.begin(), o.round_bets.end()); }

inline Action raise_to(const Observation& o, double amount) {
    auto r = o.find(ActType::Raise);
    if (!r) return {ActType::Call};
    return {ActType::Raise, std::clamp(int(std::lround(amount)), r->min, r->max)};
}

inline Action check_fold(const Observation& o) { return o.to_call() == 0 ? Action{ActType::Call} : Action{ActType::Fold}; }

// Discard hold'em (DRAW): keep, or swap one hole card for a random new one, whichever has the highest Monte Carlo
// equity against random hands. The arena uses this for bots that don't handle DRAW themselves.
inline int default_draw(const Observation& o, std::mt19937_64& rng, int samples = 200) {
    EqQuery base = query_from(o);
    base.samples = samples;
    int best_k = 0;
    double best = mc_equity(base, rng).eq;
    for (size_t i = 0; i < o.hole.size(); ++i) {
        EqQuery q = base;
        q.mine.erase(q.mine.begin() + long(i));
        q.dead.push_back(o.hole[i]);
        q.extra_mine = 1;
        double e = mc_equity(q, rng).eq;
        if (e > best) { best = e; best_k = int(i) + 1; }
    }
    return best_k;
}
