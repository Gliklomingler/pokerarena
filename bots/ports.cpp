// C++ ports of public bots, used as opponents and baselines. Strategy logic follows the originals;
// only the interface glue changed. Sources:
//   hpi1_mc        HPI Showdown 2025, 1st place "Der Graph von Monte Carlo" (roehrt, PonderKoKo)
//                  github.com/HPI-Poker/competition-2025-winners/tree/main/bots/graph_von_monte_carlo
//   hpi2_harry     HPI Showdown 2025, 2nd place "Harry" (ko-redtruck, Tonybodo)
//                  github.com/HPI-Poker/competition-2025-winners/tree/main/bots/harry
//   hpi_blindbandit HPI Showdown 2025 sample opponent "blind bandit" (all-in or fold preflop)
//   fh_shark, fh_aggressor, fh_mathematician  Fullhouse Hackathon reference bots (MIT licence),
//                  github.com/uzlez/fullhouse-engine, via github.com/aniketxdey/pokerbots
//   mit_muscle     MIT Pokerbots 2024 lecture-3 reference bot (MIT licence)
//   neuron_50_70   neuron_poker equity agent, call >= 0.5, bet >= 0.7 (Nicolas Dickreuter, MIT licence)
// The HPI repository has no licence file: keep these two ports for private testing, do not publish them.
// Not ported: the HPI bots' "win by folding" rule needs the match bankroll, which these matches don't expose.
#include "common.hpp"

namespace {

std::uniform_real_distribution<double> U01(0, 1);

// --- HPI 2025 #1: Monte Carlo equity with fixed thresholds -----------------------------------------
struct Hpi1MonteCarlo : Bot {
    std::mt19937_64 rng;
    void new_match(int, uint64_t s) override { rng.seed(s); }
    double equity(const Observation& o) {
        if (o.board.empty() && o.hole.size() == 2 && !o.rules->short_deck) return preflop_equity(o.hole[0], o.hole[1]);
        EqQuery q = query_from(o);
        q.samples = 1000;  // the original sampled until +-0.2% or a time budget of ~18 ms; 1000 fits our budget
        return mc_equity(q, rng).eq;
    }
    Action act(const Observation& o) override {
        if (o.find(ActType::Custom, BID)) return {ActType::Custom, 0, BID};
        if (o.find(ActType::Custom, DISCARD)) return {ActType::Custom, 0, DISCARD};
        const int pip = o.total_bets[o.seat];  // the original's pip(): chips committed this hand
        int opp_pip = 0;
        for (int s = 0; s < o.num_players; ++s) if (s != o.seat) opp_pip = std::max(opp_pip, o.total_bets[s]);
        auto r = o.find(ActType::Raise);
        double eq = equity(o);
        if (o.round == 0 && eq > 0.45 && pip == o.round_bets[o.seat] && pip * 2 == o.big_blind && r)
            return raise_to(o, 5 - pip);
        if (o.to_call() == 0) {
            if (eq >= 0.55 && r) {
                double wish = 1.67 * pip;
                if (eq >= 0.6) wish = 2 * pip;
                if (eq >= 0.7) wish = 3 * pip;
                return raise_to(o, wish - pip);
            }
            return {ActType::Call};
        }
        double eqp = eq - 0.001 * (opp_pip - pip);
        return eqp >= 0.5 ? Action{ActType::Call} : Action{ActType::Fold};
    }
};

// --- HPI 2025 #2: "Harry" (scaredy cat): preflop ranges, bluffs, Monte Carlo postflop strength ------
struct Hpi2Harry : Bot {
    std::mt19937_64 rng;
    double strength = 0.5;
    int last_round = -1;
    bool bluffing = false;
    static constexpr int open_raise_range = 169 * 20 / 100, limp_range = 169 * 66 / 100;
    void new_match(int, uint64_t s) override { rng.seed(s); }
    void hand_start(int) override { last_round = -1; bluffing = false; }
    double u() { return U01(rng); }
    int legal_raise_to(const Observation& o, int amount) {
        auto r = o.find(ActType::Raise);
        return r ? std::clamp(amount, r->min, r->max) : -1;
    }
    Action raise_or_call(const Observation& o, int amount) {
        int a = legal_raise_to(o, amount);
        return a < 0 ? Action{ActType::Call} : Action{ActType::Raise, a};
    }
    int open_bet(const Observation& o) {
        auto r = o.find(ActType::Raise);
        if (!r) return 0;
        if (u() < 0.05) return r->max;
        return int(std::uniform_real_distribution<double>(2, 2.5)(rng) * r->min);
    }
    int three_bet(const Observation& o) {
        auto r = o.find(ActType::Raise);
        return r ? int(std::uniform_real_distribution<double>(3, 4)(rng) * r->min) : 0;
    }
    Action preflop(const Observation& o) {
        const int cost = o.to_call(), pot = o.pot;
        const double pot_odds = cost / double(pot + cost);
        int rank = o.hole.size() == 2 ? preflop_rank(o.hole[0], o.hole[1]) : 85;
        int limp = limp_range + int(rng() % 11) - 5, open = open_raise_range + int(rng() % 5) - 2;
        bool bad = rank > limp, medium = !bad && rank > open;
        if (bad) {
            if (u() < 0.3 && cost <= 1) { bluffing = true; return raise_or_call(o, open_bet(o)); }
            return check_fold(o);
        }
        if (medium) {
            if (strength > pot_odds + 0.1 && cost == 1) return {ActType::Call};
            return check_fold(o);
        }
        if (u() < 0.5) return {ActType::Call};  // slow-play premium hands
        if (o.find(ActType::Raise)) return raise_or_call(o, cost <= 1 ? open_bet(o) : three_bet(o));
        return {ActType::Call};
    }
    static bool heavy_flop(const std::vector<Card>& b) {
        if (b.size() < 3) return false;
        int suits[4] = {}, ranks[3];
        for (int i = 0; i < 3; ++i) { ++suits[suit_of(b[i])]; ranks[i] = rank_of(b[i]); }
        std::sort(ranks, ranks + 3);
        bool flush_draw = *std::max_element(suits, suits + 4) >= 2;
        bool straight_draw = ranks[2] - ranks[0] <= 4 || (ranks[2] == 12 && ranks[0] == 0 && ranks[1] == 1);
        bool paired = ranks[0] == ranks[1] || ranks[1] == ranks[2];
        return 3 * flush_draw + 3 * straight_draw + 2 * paired >= 5;
    }
    Action act(const Observation& o) override {
        if (o.find(ActType::Custom, BID)) return {ActType::Custom, 0, BID};
        if (o.find(ActType::Custom, DISCARD)) return {ActType::Custom, 0, DISCARD};
        if (o.round != last_round) {
            last_round = o.round;
            if (o.round == 0 && o.hole.size() == 2 && !o.rules->short_deck) strength = preflop_equity(o.hole[0], o.hole[1]);
            else { EqQuery q = query_from(o); q.samples = 1000; strength = mc_equity(q, rng).eq; }
        }
        if (o.round == 0) return preflop(o);
        const int cost = o.to_call(), pot = o.pot, my_pip = o.round_bets[o.seat];
        int amount;
        if (o.round == 1) amount = int(my_pip + cost + (heavy_flop(o.board) ? 0.75 : 0.3) * (pot + cost));
        else if (o.round == 2) amount = int(my_pip + cost + std::uniform_real_distribution<double>(0.6, 1)(rng) * pot);
        else amount = my_pip + cost + pot;
        if (cost > 0) {
            double pot_odds = cost / double(pot + cost);
            if (strength > pot_odds) {
                if (u() < strength && strength > 0.5) return raise_or_call(o, amount);
                return {ActType::Call};
            }
            if (bluffing) return raise_or_call(o, amount);
            return check_fold(o);
        }
        if (u() < strength) return raise_or_call(o, amount);
        return {ActType::Call};
    }
};

// --- HPI sample opponent: all-in with "decent" hands, else check/fold (20% of the time it flips) --------
struct HpiBlindBandit : Bot {
    std::mt19937_64 rng;
    void new_match(int, uint64_t s) override { rng.seed(s); }
    Action act(const Observation& o) override {
        if (o.find(ActType::Custom, BID)) return {ActType::Custom, 0, BID};
        if (o.find(ActType::Custom, DISCARD)) return {ActType::Custom, 0, DISCARD};
        Card a = o.hole[0], b = o.hole[1];
        bool good = suit_of(a) == suit_of(b) || rank_of(a) == rank_of(b) || std::abs(rank_of(a) - rank_of(b)) == 1 ||
                    rank_of(a) >= 10 || rank_of(b) >= 10;
        if (U01(rng) < 0.2) good = !good;
        if (!good) return check_fold(o);
        if (auto r = o.find(ActType::Raise)) return {ActType::Raise, r->max};
        return {ActType::Call};
    }
};

// --- Fullhouse Hackathon reference bots --------------------------------------------------------------
double position(const Observation& o) { return double(o.seat) / std::max(o.num_players - 1, 1); }

struct FhShark : Bot {
    std::mt19937_64 rng;
    void new_match(int, uint64_t s) override { rng.seed(s); }
    Action act(const Observation& o) override {
        if (o.find(ActType::Custom, BID)) return {ActType::Custom, 0, BID};
        if (o.find(ActType::Custom, DISCARD)) return {ActType::Custom, 0, DISCARD};
        const int owed = o.to_call(), pot = o.pot;
        auto r = o.find(ActType::Raise);
        if (o.round == 0) {
            int hi = std::max(rank_of(o.hole[0]), rank_of(o.hole[1])), lo = std::min(rank_of(o.hole[0]), rank_of(o.hole[1]));
            bool strong = (hi == lo && hi >= 8) || (hi == 12 && lo >= 9) || (hi == 11 && lo == 10);
            bool suited = suit_of(o.hole[0]) == suit_of(o.hole[1]);
            if (strong && r) return raise_to(o, r->min * 3);
            if (strong) return {ActType::Call};
            if ((hi >= 8 || suited) && position(o) > 0.5 && owed < pot * 0.2) return {ActType::Call};
            return check_fold(o);
        }
        if (owed == 0) {
            if (r && position(o) > 0.6 && U01(rng) < 0.4) return raise_to(o, std::max(int(pot * 0.6), r->min));
            return {ActType::Call};
        }
        double threshold = position(o) > 0.5 ? 0.25 : 0.15;
        return pot > 0 && owed / double(pot) <= threshold ? Action{ActType::Call} : Action{ActType::Fold};
    }
};

struct FhAggressor : Bot {
    std::mt19937_64 rng;
    void new_match(int, uint64_t s) override { rng.seed(s); }
    Action act(const Observation& o) override {
        if (o.find(ActType::Custom, BID)) return {ActType::Custom, 0, BID};
        if (o.find(ActType::Custom, DISCARD)) return {ActType::Custom, 0, DISCARD};
        if (auto r = o.find(ActType::Raise); r && U01(rng) < 0.7) return raise_to(o, r->min * double(2 + rng() % 3));
        return {ActType::Call};
    }
};

struct FhMathematician : Bot {
    Action act(const Observation& o) override {
        if (o.find(ActType::Custom, BID)) return {ActType::Custom, 0, BID};
        if (o.find(ActType::Custom, DISCARD)) return {ActType::Custom, 0, DISCARD};
        int owed = o.to_call();
        if (owed == 0) return {ActType::Call};
        return o.pot / double(owed) >= 3.0 ? Action{ActType::Call} : Action{ActType::Fold};
    }
};

// --- MIT Pokerbots 2024 reference bot "muscle" ----------------------------------------------------
struct MitMuscle : Bot {
    Action act(const Observation& o) override {
        if (auto s = o.find(ActType::Custom, BID)) return {ActType::Custom, s->max / 2, BID};
        if (o.find(ActType::Custom, DISCARD)) return {ActType::Custom, 0, DISCARD};
        auto r = o.find(ActType::Raise);
        if (r && o.hole.size() == 3) return {ActType::Raise, r->max};
        int a = rank_of(o.hole[0]), b = rank_of(o.hole[1]);
        bool strong = a == b || (a >= 8 && b >= 8);
        if (strong && r) return {ActType::Raise, int(r->min + (r->max - r->min) * 0.1)};
        if (o.to_call() == 0) return {ActType::Call};
        if (!strong) return {ActType::Fold};
        return {ActType::Call};
    }
};

// --- neuron_poker equity agent (min_call_equity 0.5, min_bet_equity 0.7) ---------------------------
struct Neuron5070 : Bot {
    std::mt19937_64 rng;
    void new_match(int, uint64_t s) override { rng.seed(s); }
    Action act(const Observation& o) override {
        if (o.find(ActType::Custom, BID)) return {ActType::Custom, 0, BID};
        if (o.find(ActType::Custom, DISCARD)) return {ActType::Custom, 0, DISCARD};
        EqQuery q = query_from(o);
        q.samples = 1000;  // the original computed equity with 1000 Monte Carlo runs
        double eq = mc_equity(q, rng).eq;
        auto r = o.find(ActType::Raise);
        const double cur = max_round_bet(o), pot = o.pot;
        if (r && eq > 0.9) return {ActType::Raise, r->max};
        if (r && eq > 0.8) return raise_to(o, cur + 2 * pot);
        if (r && eq > 0.7) return raise_to(o, cur + pot);
        if (r && eq > 0.6) return raise_to(o, cur + pot / 2);
        if (eq > 0.5) return {ActType::Call};
        return check_fold(o);
    }
};

const bool registered = [] {
    auto& r = bot_registry();
    r["hpi1_mc"] = [] { return std::make_unique<Hpi1MonteCarlo>(); };
    r["hpi2_harry"] = [] { return std::make_unique<Hpi2Harry>(); };
    r["hpi_blindbandit"] = [] { return std::make_unique<HpiBlindBandit>(); };
    r["fh_shark"] = [] { return std::make_unique<FhShark>(); };
    r["fh_aggressor"] = [] { return std::make_unique<FhAggressor>(); };
    r["fh_mathematician"] = [] { return std::make_unique<FhMathematician>(); };
    r["mit_muscle"] = [] { return std::make_unique<MitMuscle>(); };
    r["neuron_50_70"] = [] { return std::make_unique<Neuron5070>(); };
    return true;
}();

}  // namespace
