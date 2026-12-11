// Engine tests: evaluators against known hand counts, chip conservation and side pots in every variant,
// short all-in rules, normalized history, auction/discard phases, duplicate isolation, ICM and tournaments.
#include <chrono>
#include <cstdio>
#include <random>

#include "arena.hpp"
#include "bots/common.hpp"

static int failures = 0;
#define CHECK(cond, ...)                                                   \
    do {                                                                   \
        if (!(cond)) { ++failures; std::printf("FAIL %s:%d ", __FILE__, __LINE__); std::printf(__VA_ARGS__); std::puts(""); } \
    } while (0)

static void test_evaluator() {
    const long c5[9] = {1302540, 1098240, 123552, 54912, 10200, 5108, 3744, 624, 40};
    const long c7[9] = {23294460, 58627800, 31433400, 6461620, 6180020, 4047644, 3473184, 224848, 41584};
    long n5[9] = {}, n7[9] = {};
    Card h[7];
    for (h[0] = 0; h[0] < 52; ++h[0]) for (h[1] = h[0] + 1; h[1] < 52; ++h[1])
    for (h[2] = h[1] + 1; h[2] < 52; ++h[2]) for (h[3] = h[2] + 1; h[3] < 52; ++h[3])
    for (h[4] = h[3] + 1; h[4] < 52; ++h[4]) ++n5[hand_category(evaluate(h, 5))];
    auto t0 = std::chrono::steady_clock::now();
    for (h[0] = 0; h[0] < 52; ++h[0]) for (h[1] = h[0] + 1; h[1] < 52; ++h[1])
    for (h[2] = h[1] + 1; h[2] < 52; ++h[2]) for (h[3] = h[2] + 1; h[3] < 52; ++h[3])
    for (h[4] = h[3] + 1; h[4] < 52; ++h[4]) for (h[5] = h[4] + 1; h[5] < 52; ++h[5])
    for (h[6] = h[5] + 1; h[6] < 52; ++h[6]) ++n7[hand_category(evaluate(h, 7))];
    double s = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    for (int c = 0; c < 9; ++c) {
        CHECK(n5[c] == c5[c], "5-card category %d: %ld vs %ld", c, n5[c], c5[c]);
        CHECK(n7[c] == c7[c], "7-card category %d: %ld vs %ld", c, n7[c], c7[c]);
    }
    std::printf("evaluator: all 133,784,560 7-card hands in %.2f s (%.0f M evals/s)\n", s, 133.78456 / s);

    // Short deck (36 cards), counted by category code. Codes 5 and 6 are swapped there: 6 = flush, 5 = full house.
    // Expected counts from combinatorics, e.g. flushes = 4 suits x (C(9,5) - 6 straights) = 480.
    const long sd[9] = {122400, 193536, 36288, 16128, 6120, 1728, 480, 288, 24};
    long ns[9] = {};
    std::vector<Card> deck;
    for (int c = 16; c < 52; ++c) deck.push_back(Card(c));
    Card x[5];
    for (int a = 0; a < 36; ++a) for (int b = a + 1; b < 36; ++b) for (int c = b + 1; c < 36; ++c)
    for (int d = c + 1; d < 36; ++d) for (int e = d + 1; e < 36; ++e) {
        x[0] = deck[a]; x[1] = deck[b]; x[2] = deck[c]; x[3] = deck[d]; x[4] = deck[e];
        ++ns[hand_category(evaluate(x, 5, true))];
    }
    for (int c = 0; c < 9; ++c) CHECK(ns[c] == sd[c], "short-deck category code %d: %ld vs %ld", c, ns[c], sd[c]);

    auto v = [](std::initializer_list<int> cs, bool sdk = false) {
        std::vector<Card> h(cs.begin(), cs.end());
        return evaluate(h.data(), int(h.size()), sdk);
    };
    auto c = [](int r, int s) { return int(make_card(r, s)); };
    CHECK(v({c(12,0), c(0,1), c(1,2), c(2,3), c(3,0)}) < v({c(4,0), c(0,1), c(1,2), c(2,3), c(3,0)}), "wheel < 6-high straight");
    CHECK(v({c(12,0), c(12,1), c(11,2), c(5,3), c(3,0)}) > v({c(12,2), c(12,3), c(10,2), c(9,3), c(8,0)}), "pair kicker");
    CHECK(v({c(5,0), c(5,1), c(5,2), c(2,0), c(2,1), c(2,2), c(1,3)}) == v({c(5,0), c(5,1), c(5,2), c(2,0), c(2,1), c(9,2), c(1,3)}),
          "trips+trips = full house, same as trips+pair");
    CHECK(v({c(8,0), c(8,1), c(5,2), c(5,3), c(3,0), c(3,1), c(12,0)}) > v({c(8,0), c(8,1), c(5,2), c(5,3), c(3,0), c(3,1), c(11,0)}),
          "two pair: third pair does not play over a higher kicker");
    CHECK(hand_category(v({c(12,0), c(4,1), c(5,2), c(6,3), c(7,0)}, true)) == STRAIGHT, "short deck: A-6-7-8-9 is a straight");
    CHECK(v({c(12,0), c(4,1), c(5,2), c(6,3), c(7,0)}, true) < v({c(4,0), c(5,1), c(6,2), c(7,3), c(8,0)}, true), "short deck: A6789 < 6-T");
    CHECK(v({c(4,0), c(6,0), c(8,0), c(10,0), c(12,0)}, true) > v({c(9,0), c(9,1), c(9,2), c(5,0), c(5,1)}, true), "short deck: flush > full house");
}

struct RandomBot : Bot {
    std::mt19937_64 rng;
    void new_match(int, uint64_t s) override { rng.seed(s); }
    Action act(const Observation& o) override {
        const ActionSpec& sp = o.legal[rng() % o.legal.size()];  // biased towards all-ins: side pots happen often
        int amt = (rng() % 3 == 0) ? sp.max : sp.min + int(rng() % uint64_t(sp.max - sp.min + 1));
        return {sp.type, amt, sp.id};
    }
};
struct CallBot : Bot {
    Action act(const Observation& o) override {
        for (auto& s : o.legal) if (s.type == ActType::Custom) return {ActType::Custom, s.min, s.id};
        return {ActType::Call};
    }
};

// Random play with uneven stacks in every variant: chips conserved, nobody loses more than their stack,
// side-pot bound holds, and a unique best hand at showdown wins exactly what it covers (bounty excluded).
static void test_random_hands() {
    std::mt19937_64 rng(7);
    long hands = 0, showdowns = 0;
    for (const char* var : {"nlhe", "shortdeck", "bounty", "auction", "toss", "exposed", "discard17"}) {
        for (int n = 2; n <= 6; ++n) {
            for (int trial = 0; trial < 6000; ++trial) {
                HoldemConfig cfg;
                variant_config(var, cfg);
                cfg.players = n;
                for (int i = 0; i < n; ++i) cfg.stacks.push_back(1 + int(rng() % 300));
                Holdem g(cfg);
                std::vector<RandomBot> bots(n);
                for (int i = 0; i < n; ++i) bots[i].new_match(n, rng());
                g.reset(rng());
                int steps = 0;
                while (!g.terminal() && steps++ < 1000) {
                    Observation o = g.observe(g.to_act());
                    Action a = bots[g.to_act()].act(o);
                    CHECK(is_legal(o.legal, a), "%s: random bot chose illegal action", var);
                    g.apply(a);
                }
                CHECK(g.terminal(), "%s: hand did not end", var);
                ++hands;
                auto pay = g.payoffs();
                Observation o = g.observe(0);
                long sum = 0;
                for (int q = 0; q < n; ++q) {
                    sum += pay[q];
                    int contrib = o.total_bets[q], won = pay[q] + contrib;
                    CHECK(pay[q] >= -cfg.stacks[q], "%s: lost more than stack", var);
                    CHECK(o.stacks[q] == cfg.stacks[q] - contrib, "%s: stack bookkeeping", var);
                    if (cfg.bounty || cfg.auction) continue;  // bonuses and dead money break the side-pot bound
                    CHECK(!o.folded[q] || won == 0, "%s: folded player won chips", var);
                    long cover = 0;
                    for (int r = 0; r < n; ++r) cover += std::min(o.total_bets[r], contrib);
                    CHECK(won <= cover, "%s: won more than side-pot bound", var);
                }
                CHECK(sum == 0, "%s: chips not conserved: %ld", var, sum);
                int live = 0;
                for (int q = 0; q < n; ++q) live += !o.folded[q];
                if (live < 2 || cfg.bounty || cfg.auction) continue;
                ++showdowns;
                int board_size = 0;
                for (int k : cfg.board_per_round) board_size += k;
                for (auto& ev : o.history) board_size += ev.action.type == ActType::Custom && ev.action.id == DISCARD;
                std::vector<uint32_t> val(n, 0);
                int best = -1, ties = 0;
                for (int q = 0; q < n; ++q) {
                    if (o.folded[q]) continue;
                    CHECK(!o.shown[q].empty(), "%s: live hand not shown", var);
                    std::vector<Card> cs = o.shown[q];
                    cs.insert(cs.end(), o.board.begin(), o.board.end());
                    CHECK(int(o.board.size()) == board_size, "%s: board has %zu cards, expected %d", var, o.board.size(), board_size);
                    val[q] = o.rules->eval(cs.data(), int(cs.size()));
                    if (best < 0 || val[q] > val[best]) { best = q; ties = 0; }
                    else if (val[q] == val[best]) ++ties;
                }
                if (ties == 0) {
                    long cover = 0;
                    for (int r = 0; r < n; ++r) cover += std::min(o.total_bets[r], o.total_bets[best]);
                    CHECK(pay[best] + o.total_bets[best] == cover, "%s: best hand did not win its full cover", var);
                }
            }
        }
    }
    std::printf("random hands: %ld hands (5 variants, 2-6 players, uneven stacks), %ld showdowns checked\n", hands, showdowns);
}

static void test_scripted() {
    HoldemConfig hu;
    hu.stack = 200;
    Holdem g(hu);
    g.reset(1);
    CHECK(g.to_act() == 0, "button/small blind acts first preflop heads-up");
    g.apply({ActType::Fold});
    CHECK(g.terminal() && g.payoffs() == std::vector<int>({-1, 1}), "SB fold");

    g.reset(2);
    auto o = g.observe(0);
    CHECK(o.find(ActType::Raise)->min == 4 && o.find(ActType::Raise)->max == 200, "preflop raise range");
    g.apply({ActType::Raise, 6});
    o = g.observe(1);
    CHECK(o.find(ActType::Raise)->min == 10, "min re-raise = last raise size");
    CHECK(fallback_action(o).type == ActType::Fold, "fallback facing a bet is fold, not call");
    g.apply({ActType::Fold});
    CHECK(g.payoffs() == std::vector<int>({2, -2}), "raise, fold");

    g.reset(3);
    g.apply({ActType::Call});  // SB limps
    CHECK(g.observe(1).history.back().action.amount == 1, "history records chips actually called");
    CHECK(fallback_action(g.observe(1)).type == ActType::Call, "fallback with nothing to call is check");
    g.apply({ActType::Call});  // BB checks
    CHECK(g.observe(1).board.size() == 3 && g.to_act() == 1, "flop dealt, big blind acts first postflop");

    // A short all-in raise does not reopen betting for a player who already acted.
    HoldemConfig shortie = hu;
    shortie.stacks = {200, 3};
    Holdem s(shortie);
    s.reset(4);
    s.apply({ActType::Call});      // SB limps to 2
    s.apply({ActType::Raise, 3});  // BB all-in for 3: a raise of 1, less than a full raise of 2
    o = s.observe(0);
    CHECK(o.find(ActType::Call) && !o.find(ActType::Raise), "short all-in: caller may call or fold but not re-raise");

    // A raise is capped at what the opponent can call.
    HoldemConfig deep = hu;
    deep.stacks = {200, 50};
    Holdem dp(deep);
    dp.reset(8);
    o = dp.observe(0);
    CHECK(o.find(ActType::Raise)->max == 50, "raise capped at the opponent's stack (got %d)", o.find(ActType::Raise)->max);

    // Auction: second-price, the winner gets a third hole card, bids go into the pot and are revealed.
    HoldemConfig au = hu;
    au.auction = true;
    Holdem a(au);
    a.reset(5);
    a.apply({ActType::Call});
    a.apply({ActType::Call});
    o = a.observe(a.to_act());
    CHECK(a.to_act() == 1 && o.find(ActType::Custom, BID) && o.board.size() == 3, "auction starts after the flop, big blind first");
    a.apply({ActType::Custom, 10, BID});
    CHECK(a.observe(0).bids[1] == -1, "bids stay sealed until everyone has bid");
    a.apply({ActType::Custom, 4, BID});
    o = a.observe(1);
    CHECK(o.hole.size() == 3 && o.hole_counts[0] == 2 && o.bids[0] == 4 && o.bids[1] == 10, "high bidder gets the card");
    CHECK(o.total_bets[1] == 2 + 4 && o.pot == 2 + 2 + 4, "winner pays the second-highest bid into the pot");
    CHECK(o.find(ActType::Call) && a.to_act() == 1, "betting follows the auction");
    a.reset(6);
    a.apply({ActType::Call});
    a.apply({ActType::Call});
    a.apply({ActType::Custom, 7, BID});
    a.apply({ActType::Custom, 7, BID});
    o = a.observe(0);
    CHECK(o.hole_counts[0] == 3 && o.hole_counts[1] == 3 && o.pot == 4 + 14, "tied bids: both pay and both get a card");

    // Toss: 3 hole cards, a 2-card flop, then each player discards one card face up onto the board.
    HoldemConfig to = hu;
    variant_config("toss", to);
    Holdem t(to);
    t.reset(7);
    CHECK(t.observe(0).hole.size() == 3, "toss: 3 hole cards");
    t.apply({ActType::Call});
    t.apply({ActType::Call});
    o = t.observe(1);
    CHECK(t.to_act() == 1 && o.find(ActType::Custom, DISCARD) && o.board.size() == 2 && o.board_total == 6,
          "toss: big blind discards first after a 2-card flop; 6 board cards expected");
    Card d1 = o.hole[2];
    t.apply({ActType::Custom, 2, DISCARD});
    CHECK(t.observe(0).board.back() == d1 && t.to_act() == 0, "toss: discard lands face up on the board");
    t.apply({ActType::Custom, 0, DISCARD});
    o = t.observe(1);
    CHECK(o.board.size() == 4 && o.hole.size() == 2 && o.find(ActType::Call) && t.to_act() == 1, "toss: betting after both discards");
}

// Counts hands seen by one bot instance, to prove a bot never plays both seatings of a deal.
static int max_hands_per_instance = 0;
struct CountingBot : CallBot {
    int seen = 0;
    void hand_start(int) override { max_hands_per_instance = std::max(max_hands_per_instance, ++seen); }
};

static void test_duplicate() {
    GameFactory gf = [] { return std::make_unique<Holdem>(); };
    BotFactory call = [] { return std::make_unique<CallBot>(); };
    BotFactory rnd = [] { return std::make_unique<RandomBot>(); };
    BotFactory counting = [] { return std::make_unique<CountingBot>(); };
    auto st = play_match(gf, {call, call}, 2000, 11);
    bool all_zero = true;
    for (double d : st[0].results) all_zero &= (d == 0);
    CHECK(all_zero, "identical bots must cancel exactly in duplicate");
    auto a = play_match(gf, {rnd, call}, 500, 5), b = play_match(gf, {rnd, call}, 500, 5);
    CHECK(a[0].results == b[0].results, "same seed must reproduce the match");
    CHECK(a[0].hands == 1000 && a[1].hands == 1000, "each deal played in both seatings");
    play_match(gf, {counting, counting}, 300, 3);
    CHECK(max_hands_per_instance == 300, "a bot instance sees each deal once (got %d hands for 300 deals)", max_hands_per_instance);
    max_hands_per_instance = 0;
    play_match(gf, {counting, counting}, 300, 3, Memory::Hand);
    CHECK(max_hands_per_instance == 1, "memory=hand: a fresh bot every hand");
    std::printf("duplicate: identical bots cancel; reproducible; rotations use fresh bots\n");
}

static void test_icm_and_sng() {
    auto e = icm({100, 100}, {1.0});
    CHECK(std::fabs(e[0] - 0.5) < 1e-12 && std::fabs(e[1] - 0.5) < 1e-12, "icm: equal stacks split");
    e = icm({300, 100, 100}, {50, 30, 20});
    CHECK(std::fabs(e[0] + e[1] + e[2] - 100) < 1e-9 && e[0] > e[1] && std::fabs(e[1] - e[2]) < 1e-12 && e[0] < 50,
          "icm: points sum to the payouts; chip leader below 1st prize");
    e = icm({0, 100, 100}, {50, 30, 20});
    CHECK(std::fabs(e[0] - 20) < 1e-12, "icm: no chips takes the last paid place");
    e = icm({0, 100, 100}, {50, 30});
    CHECK(e[0] == 0, "icm: no chips and no place left, no points");

    SngConfig c;
    c.players = 6;
    c.hand_cap = 120;
    for (const char* var : {"nlhe", "bounty", "auction", "toss"}) {
        variant_config(var, c.base = HoldemConfig{});
        BotFactory rnd = [] { return std::make_unique<RandomBot>(); };
        BotFactory call = [] { return std::make_unique<CallBot>(); };
        std::vector<BotFactory> f = {rnd, call, rnd, call, rnd, call};
        auto st = play_sng(c, f, 99, 6);
        double total = 0;
        for (auto& s : st) total += s.results[0];
        CHECK(std::fabs(total - 6 * 100.0) < 1e-6, "%s sng: points per tournament sum to the payouts (got %.3f)", var, total / 6);
    }
    std::printf("icm and sit-and-go: points conserved in 4 variants\n");
}


// Audit regressions (Neon, Sol): dead money with zero blinds, bounty paid once per hand, toss card accounting.
static void test_audit_regressions() {
    HoldemConfig z;
    z.auction = true;
    z.small_blind = z.big_blind = 0;
    z.stack = 200;
    Holdem g(z);
    g.reset(9);
    g.apply({ActType::Call});
    g.apply({ActType::Call});
    g.apply({ActType::Custom, 100, BID});
    g.apply({ActType::Custom, 100, BID});
    while (!g.terminal()) g.apply({ActType::Call});
    auto pay = g.payoffs();
    CHECK(pay[0] + pay[1] == 0, "zero blinds + tied auction: chips conserved (got %d, %d)", pay[0], pay[1]);

    // 3 players, side pot: seat 0 all-in for 30, seats 1 and 2 put in 60. A bounty-hitting winner of both pots
    // collects from the other big stack once: 0.5 * 60 + 10 / 2 = 35, not once per pot (old code: 20 + 25).
    HoldemConfig b;
    b.players = 3;
    b.bounty = true;
    b.stacks = {30, 200, 200};
    int checked = 0;
    for (uint64_t seed = 1; seed < 5000 && checked < 20; ++seed) {
        Holdem h(b);
        h.reset(seed);
        h.apply({ActType::Raise, 60});  // seat 2 (first to act preflop)
        h.apply({ActType::Call});        // seat 0 all-in for 30
        h.apply({ActType::Call});        // seat 1
        while (!h.terminal()) h.apply({ActType::Call});
        auto p = h.payoffs();
        Observation o = h.observe(0);
        for (int w : {1, 2}) {
            int other = 3 - w;
            Observation ow = h.observe(w);
            std::vector<Card> cw = o.shown[w];
            cw.insert(cw.end(), o.board.begin(), o.board.end());
            uint32_t vw = evaluate(cw.data(), int(cw.size()));
            bool beats_all = true;
            for (int q : {0, other}) {
                std::vector<Card> cq = o.shown[q];
                cq.insert(cq.end(), o.board.begin(), o.board.end());
                beats_all &= vw > evaluate(cq.data(), int(cq.size()));
            }
            bool hit = false;
            for (Card c : cw) hit |= rank_of(c) == ow.bounty_rank;
            if (!beats_all || !hit) continue;
            ++checked;
            CHECK(p[other] == -60 - 35 && p[0] == -30 && p[w] == 30 + 60 + 35,
                  "bounty once per hand: got %d %d %d (seed %llu)", p[0], p[1], p[2], (unsigned long long)seed);
        }
    }
    CHECK(checked >= 5, "bounty scenario found only %d times", checked);

    // Toss, 3 players, first discarder: unknown cards drawn = opponents' kept cards + board to come (incl. their discards).
    HoldemConfig t;
    variant_config("toss", t);
    t.players = 3;
    Holdem th(t);
    th.reset(11);
    while (th.observe(th.to_act()).legal[0].type != ActType::Custom) th.apply({ActType::Call});
    Observation o = th.observe(th.to_act());
    EqQuery q = query_from(o);
    int draws = int(q.board_total) - int(q.board.size());
    for (int h : q.opp_holes) draws += h;
    CHECK(draws == 8 && q.mine.size() == 3, "toss 3-way discard: %d unknown cards modelled, 8 exist", draws);
    std::printf("audit regressions: zero-blind auction, bounty once per hand (%d hands), toss card accounting\n", checked);
}

// Exposed variant: everyone sees each player's first hole card; the equity model fixes it for live opponents
// and treats it as dead for folded ones; a known card changes equity the right way.
static void test_exposed() {
    HoldemConfig c;
    variant_config("exposed", c);
    c.players = 3;
    Holdem g(c);
    g.reset(5);
    Observation o0 = g.observe(0), o1 = g.observe(1), o2 = g.observe(2);
    CHECK(o0.exposed.size() == 3 && o0.exposed[1].size() == 1 && o0.exposed[1][0] == o1.hole[0] && o0.exposed[2][0] == o2.hole[0],
          "exposed: seat 0 sees the others' first hole cards");
    CHECK(o0.hole.size() == 2 && o0.exposed[0][0] == o0.hole[0], "exposed: own face-up card is the first hole card");
    EqQuery q = query_from(o0);
    CHECK(q.opp_known.size() == 2 && q.opp_known[0][0] == o1.hole[0], "exposed: known cards passed to the equity model");
    CHECK(query_from(o0, true, false).opp_known.empty(), "exposed: module off ignores them");
    while (g.to_act() != 2 && !g.terminal()) g.apply({ActType::Call});
    g.apply({ActType::Fold});  // seat 2 folds preflop
    Observation f = g.observe(g.to_act());
    EqQuery qf = query_from(f);
    CHECK(qf.opp_known.size() == 1 && qf.dead.size() == 1 && qf.dead[0] == o2.hole[0], "exposed: folded player's card is dead");
    // AA vs a hand known to hold an ace: equity rises versus the same hand with nothing known (fewer aces to hit).
    std::mt19937_64 rng(3);
    EqQuery a;
    a.mine = {make_card(12, 0), make_card(12, 1)};
    a.opp_holes = {2};
    a.samples = 20000;
    double blind = mc_equity(a, rng).eq;
    a.opp_known = {{make_card(0, 2)}};  // opponent shows a deuce
    double vs2 = mc_equity(a, rng).eq;
    CHECK(vs2 > blind + 0.005 && vs2 < 1.0, "exposed: AA vs a shown deuce %.3f should beat AA vs random %.3f", vs2, blind);
    std::printf("exposed variant: face-up cards observed, modelled and dead when folded (AA %.3f -> %.3f)\n", blind, vs2);
}

// MIT 2017 discard hold'em: optional hidden swaps after the flop and after the turn, in post-flop order.
static void test_discard17() {
    HoldemConfig c;
    variant_config("discard17", c);
    Holdem g(c);
    g.reset(9);
    CHECK(g.observe(0).stacks[0] == 199 && g.observe(1).stacks[1] == 198, "discard17: 200-chip stacks, blinds 1/2");
    g.apply({ActType::Call});  // small blind completes
    g.apply({ActType::Call});  // big blind checks -> flop, draw phase, big blind first
    Observation o = g.observe(g.to_act());
    auto d = o.find(ActType::Custom, DRAW);
    CHECK(g.to_act() == 1 && o.board.size() == 3 && d && d->min == 0 && d->max == 2 && o.legal.size() == 1,
          "discard17: big blind's draw decision after the flop (keep / swap card 1 / swap card 2)");
    const Card old = o.hole[1];
    g.apply({ActType::Custom, 2, DRAW});
    Observation me = g.observe(1), opp = g.observe(0);
    CHECK(me.hole[1] != old && me.hole[0] == o.hole[0] && me.mucked.size() == 1 && me.mucked[0] == old,
          "discard17: swapped card replaced in place and remembered as mucked");
    CHECK(opp.mucked.empty() && opp.history.back().action.amount == 1 && opp.history.back().action.id == DRAW,
          "discard17: the opponent sees that a card was swapped, not which");
    CHECK(g.to_act() == 0 && opp.find(ActType::Custom, DRAW), "discard17: then the small blind draws");
    g.apply({ActType::Custom, 0, DRAW});
    CHECK(g.observe(1).find(ActType::Call) && g.to_act() == 1, "discard17: betting after both draws, big blind first");
    g.apply({ActType::Call});
    g.apply({ActType::Call});  // checked through -> turn, second draw phase
    CHECK(g.observe(g.to_act()).find(ActType::Custom, DRAW) && g.observe(0).board.size() == 4, "discard17: draw after the turn");
    g.apply({ActType::Custom, 0, DRAW});
    g.apply({ActType::Custom, 0, DRAW});
    g.apply({ActType::Call});
    g.apply({ActType::Call});  // river: no draw
    CHECK(!g.terminal() && !g.observe(g.to_act()).find(ActType::Custom, DRAW) && g.observe(0).board.size() == 5,
          "discard17: no draw on the river");
    std::printf("discard17: draw phases after flop and turn, hidden swaps, 200-chip stacks\n");
}

int main() {
    test_evaluator();
    test_random_hands();
    test_scripted();
    test_duplicate();
    test_icm_and_sng();
    test_audit_regressions();
    test_exposed();
    test_discard17();
    std::printf(failures ? "%d FAILURES\n" : "all tests passed\n", failures);
    return failures != 0;
}
