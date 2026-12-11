#pragma once
// Match runners.
//  play_match: duplicate heads-up/ring matches; each seat rotation uses fresh bots, so no bot sees a deal twice.
//  play_sng:   sit-and-go tournaments (stacks carry over, rising blinds, hand cap, points by place, ICM at the cap).
#include <chrono>
#include <cmath>
#include <random>

#include "holdem.hpp"
#include "bots/common.hpp"

enum class Memory { Match, Hand };  // Hand: a fresh bot for every hand (stateless bots)

struct BotStats {
    std::vector<double> results;       // one entry per deal (or tournament seed), summed over seat rotations
    int64_t hands = 0, decisions = 0, illegal = 0, errors = 0;
    std::vector<float> decision_us;    // wall time of each act() call, microseconds
};

inline uint64_t mix_seed(uint64_t a, uint64_t b) {
    uint64_t z = a * 0x9E3779B97F4A7C15ull + b + 0x632BE59BD9B4E019ull;
    z = (z ^ (z >> 30)) * 0xBF58476D1CE4E5B9ull;
    z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
    return z ^ (z >> 31);
}

// Ask a bot for an action: times it, turns exceptions and illegal actions into the fallback, counts both.
inline Action ask(Bot& bot, const Observation& obs, BotStats& st) {
    Action a;
    if (!bot.handles_draw() && obs.find(ActType::Custom, DRAW)) {  // discard hold'em: a shared default for other bots
        uint64_t h = 0xD4A3 + uint64_t(obs.seat) * 131 + uint64_t(obs.round);  // deterministic: same state, same choice
        for (Card c : obs.hole) h = mix_seed(h, uint64_t(c) + 1);
        for (Card c : obs.board) h = mix_seed(h, uint64_t(c) + 101);
        std::mt19937_64 drng(h);
        return {ActType::Custom, default_draw(obs, drng), DRAW};
    }
    auto t0 = std::chrono::steady_clock::now();
    try {
        a = bot.act(obs);
    } catch (...) {
        ++st.errors;
        a = fallback_action(obs);
    }
    auto t1 = std::chrono::steady_clock::now();
    st.decision_us.push_back(std::chrono::duration<float, std::micro>(t1 - t0).count());
    ++st.decisions;
    if (!is_legal(obs.legal, a)) {
        ++st.illegal;
        a = fallback_action(obs);
    }
    return a;
}

// Plays one hand of `g` with bot_at[seat] -> index into bots/st. Returns payoffs per seat.
inline std::vector<int> play_hand(Game& g, uint64_t deal_seed, std::vector<std::unique_ptr<Bot>>& bots,
                                  const std::vector<int>& bot_at, std::vector<BotStats>& st) {
    const int n = g.num_players();
    g.reset(deal_seed);
    for (int s = 0; s < n; ++s) bots[bot_at[s]]->hand_start(s);
    while (!g.terminal()) {
        const int seat = g.to_act(), b = bot_at[seat];
        g.apply(ask(*bots[b], g.observe(seat), st[b]));
    }
    auto pay = g.payoffs();
    for (int s = 0; s < n; ++s) {
        ++st[bot_at[s]].hands;
        bots[bot_at[s]]->hand_end(g.observe(s), pay);
    }
    return pay;
}

inline std::vector<std::unique_ptr<Bot>> make_bots_for(const std::vector<BotFactory>& f, uint64_t seed) {
    std::vector<std::unique_ptr<Bot>> bots;
    for (size_t i = 0; i < f.size(); ++i) {
        bots.push_back(f[i]());
        bots.back()->new_match(int(f.size()), mix_seed(seed, i));
    }
    return bots;
}

// Duplicate match among make_bots (one per seat). Returns stats indexed like make_bots.
inline std::vector<BotStats> play_match(const GameFactory& make_game, const std::vector<BotFactory>& make_bots,
                                        int deals, uint64_t seed, Memory memory = Memory::Match) {
    auto game = make_game();
    const int n = game->num_players();
    std::vector<BotStats> st(n);
    for (auto& s : st) s.results.assign(deals, 0.0);
    std::vector<int> bot_at(n);
    for (int rot = 0; rot < n; ++rot) {
        auto bots = make_bots_for(make_bots, mix_seed(seed, 1000 + rot));
        for (int i = 0; i < n; ++i) bot_at[(i + rot) % n] = i;  // bot i sits in seat (i + rot) % n
        for (int d = 0; d < deals; ++d) {
            if (memory == Memory::Hand) bots = make_bots_for(make_bots, mix_seed(seed, 7919 * d + rot));
            auto pay = play_hand(*game, mix_seed(seed, d), bots, bot_at, st);
            for (int s = 0; s < n; ++s) st[bot_at[s]].results[d] += pay[s];
        }
    }
    return st;
}

struct SngConfig {
    HoldemConfig base;                       // variant rules; players/stacks/blinds are set per hand
    int players = 8, stack = 2000;
    int small_blind = 10, level_hands = 25;  // blinds start 10/20 and rise every level_hands hands
    double blind_growth = 1.5;
    int hand_cap = 200;
    std::vector<double> payouts = {50, 30, 20};
};

// One tournament per seat rotation for a single seed (rotations <= players). results[i] = points summed over rotations.
inline std::vector<BotStats> play_sng(const SngConfig& c, const std::vector<BotFactory>& make_bots, uint64_t seed,
                                      int rotations, Memory memory = Memory::Match) {
    const int P = c.players;
    std::vector<BotStats> st(P);
    for (auto& s : st) s.results.assign(1, 0.0);
    TourInfo tour;
    tour.payouts = c.payouts;
    tour.hand_cap = c.hand_cap;
    for (int rot = 0; rot < rotations; ++rot) {
        std::vector<int> bot_at_table(P);
        for (int i = 0; i < P; ++i) bot_at_table[(i + rot) % P] = i;
        auto bots = make_bots_for(make_bots, mix_seed(seed, 2000 + rot));
        std::vector<int> stacks(P, c.stack);
        std::vector<double> points(P, 0.0);  // by table seat
        int sb_seat = 0, alive = P;
        int h = 0;
        for (; h < c.hand_cap && alive > 1; ++h) {
            int level = h / c.level_hands;
            int sb = int(std::lround(c.small_blind * std::pow(c.blind_growth, level)));
            std::vector<int> order;  // table seats in game-seat order: SB first
            for (int i = 0; i < P; ++i) if (stacks[(sb_seat + i) % P] > 0) order.push_back((sb_seat + i) % P);
            HoldemConfig hc = c.base;
            hc.players = int(order.size());
            hc.small_blind = sb;
            hc.big_blind = 2 * sb;
            hc.stacks.clear();
            for (int t : order) hc.stacks.push_back(stacks[t]);
            Holdem g(hc);
            tour.hand_num = h;
            g.tour = &tour;
            std::vector<int> bot_at(order.size());
            for (size_t i = 0; i < order.size(); ++i) bot_at[i] = bot_at_table[order[i]];
            if (memory == Memory::Hand) bots = make_bots_for(make_bots, mix_seed(seed, 7919 * h + rot));
            auto pay = play_hand(g, mix_seed(seed, h), bots, bot_at, st);
            // Bust-outs: places go from the bottom; same-hand busts ordered by stack at the start of the hand.
            std::vector<std::pair<int, int>> busted;  // (start stack, table seat)
            for (size_t i = 0; i < order.size(); ++i) {
                int t = order[i], before = stacks[t];
                stacks[t] += pay[i];
                if (stacks[t] == 0) busted.push_back({before, t});
            }
            std::sort(busted.begin(), busted.end());  // smallest start stack = worst place
            for (size_t i = 0; i < busted.size();) {
                size_t j = i;
                while (j < busted.size() && busted[j].first == busted[i].first) ++j;
                double pts = 0;  // tied busts share the points of the places they cover
                for (size_t k = i; k < j; ++k) {
                    int place = alive - int(k);  // 1-based
                    if (place - 1 < int(c.payouts.size())) pts += c.payouts[place - 1];
                }
                for (size_t k = i; k < j; ++k) points[busted[k].second] = pts / double(j - i);
                i = j;
            }
            alive -= int(busted.size());
            do sb_seat = (sb_seat + 1) % P; while (stacks[sb_seat] == 0 && alive > 0);
        }
        // Survivors: winner takes 1st; at the hand cap the remaining places are split by ICM.
        std::vector<int> surv, surv_stacks;
        for (int t = 0; t < P; ++t) if (stacks[t] > 0) { surv.push_back(t); surv_stacks.push_back(stacks[t]); }
        std::vector<double> top(c.payouts.begin(), c.payouts.begin() + std::min(c.payouts.size(), surv.size()));
        auto eq = icm(surv_stacks, top);
        for (size_t i = 0; i < surv.size(); ++i) points[surv[i]] = eq[i];
        for (int t = 0; t < P; ++t) st[bot_at_table[t]].results[0] += points[t];
    }
    return st;
}
