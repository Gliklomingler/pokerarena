#pragma once
// Generic game and bot interfaces. Any variant implements Game; bots only see Observation.
#include <cstdint>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <vector>

#include "cards.hpp"

enum class ActType : uint8_t { Fold, Call, Raise, Custom };  // Call also means check

// Ids of variant-specific (Custom) actions.
enum CustomId : int {
    BID = 1,      // sealed bid; amount = chips
    DISCARD = 2,  // discard a hole card face up onto the board; amount = index into Observation::hole
    DRAW = 3,     // MIT 2017 discard hold'em: amount 0 = keep both cards, k = swap hole[k-1] for a hidden new card
};

struct Action {
    ActType type = ActType::Call;
    int amount = 0;  // chips; for Raise: the total this round to raise TO; for a call in history: chips added
    int id = 0;      // which variant-specific action (Custom only)
};

// One kind of legal action with its allowed amount range [min, max].
struct ActionSpec {
    ActType type;
    int min = 0, max = 0;
    int id = 0;
};

struct Event {
    int seat, round;
    Action action;  // amounts are normalized: chips actually added for a call, 0 for a fold or check
};

// Tournament context (sit-and-go formats only).
struct TourInfo {
    std::vector<double> payouts;  // points for 1st, 2nd, ... place
    int hand_num = 0, hand_cap = 0;
};

// Everything one seat may see. A game fills the fields that apply to it.
struct Observation {
    int seat = 0, num_players = 0;
    int round = 0;        // betting round index (0 = preflop)
    int big_blind = 1;    // unit for reporting
    const HandRules* rules = nullptr;  // deck and hand ranking of this game; never null
    std::vector<Card> hole, board;
    int board_total = 0;  // board size at showdown, counting cards that come from discards
    int pot = 0;
    std::vector<int> stacks;       // chips behind, per seat
    std::vector<int> round_bets;   // committed this round, per seat
    std::vector<int> total_bets;   // committed this hand, per seat
    std::vector<bool> folded;
    std::vector<int> hole_counts;  // hole cards held, per seat
    std::vector<int> bids;         // auction bids once revealed, else -1
    int bounty_rank = -1;          // own secret bounty rank (bounty variant), else -1
    std::vector<bool> discard_pending;  // per seat: will still discard a hole card face up onto the board
    const TourInfo* tour = nullptr;
    std::vector<ActionSpec> legal;          // empty unless it is this seat's turn
    std::vector<Event> history;             // every action this hand, in order
    std::vector<std::vector<Card>> shown;   // hole cards revealed at showdown (hand end only)
    std::vector<std::vector<Card>> exposed; // face-up hole cards per seat, still held (exposed variant), else empty
    std::vector<Card> mucked;               // my own cards swapped away in draw rounds (known dead to me only)

    const ActionSpec* find(ActType t, int id = 0) const {
        for (auto& s : legal)
            if (s.type == t && (t != ActType::Custom || s.id == id)) return &s;
        return nullptr;
    }
    int to_call() const {
        auto c = find(ActType::Call);
        return c ? c->min : 0;
    }
};

// All chance comes from the deal seed, so duplicate matches replay identical cards.
class Game {
public:
    virtual ~Game() = default;
    virtual int num_players() const = 0;
    virtual int big_blind() const = 0;
    virtual void reset(uint64_t deal_seed) = 0;
    virtual bool terminal() const = 0;
    virtual int to_act() const = 0;
    virtual Observation observe(int seat) const = 0;
    virtual void apply(const Action& a) = 0;       // a must be legal
    virtual std::vector<int> payoffs() const = 0;  // net chips per seat, once terminal
};

class Bot {
public:
    virtual ~Bot() = default;
    virtual void new_match(int /*num_players*/, uint64_t /*seed*/) {}  // a fresh bot is made per match
    virtual void hand_start(int /*seat*/) {}
    virtual Action act(const Observation& obs) = 0;
    virtual bool handles_draw() const { return false; }  // false: the arena answers DRAW decisions for this bot
    virtual void hand_end(const Observation& /*obs*/, const std::vector<int>& /*payoffs*/) {}
};

using GameFactory = std::function<std::unique_ptr<Game>()>;
using BotFactory = std::function<std::unique_ptr<Bot>()>;

// Filled during static initialization, read-only afterwards (safe to read from worker threads).
inline std::map<std::string, BotFactory>& bot_registry() {
    static std::map<std::string, BotFactory> r;
    return r;
}

inline bool is_legal(const std::vector<ActionSpec>& legal, const Action& a) {
    for (auto& s : legal) {
        if (s.type != a.type || (a.type == ActType::Custom && s.id != a.id)) continue;
        if (a.type == ActType::Fold || a.type == ActType::Call) return true;  // amount ignored
        if (a.amount >= s.min && a.amount <= s.max) return true;
    }
    return false;
}

// What an illegal action or a crash becomes: check if free, else fold; for a custom phase, its minimum.
inline Action fallback_action(const Observation& obs) {
    auto c = obs.find(ActType::Call);
    if (c && c->min == 0) return {ActType::Call};
    if (obs.find(ActType::Fold)) return {ActType::Fold};
    if (c) return {ActType::Call};
    return {obs.legal.at(0).type, obs.legal[0].min, obs.legal[0].id};
}

// Independent chip model (Malmuth-Harville): expected points per player from stacks and place payouts.
inline std::vector<double> icm(const std::vector<int>& stacks, const std::vector<double>& payouts) {
    const int n = int(stacks.size());
    std::vector<double> eq(n, 0.0);
    std::vector<bool> out(n, false);
    // Recursion over who takes each paid place; depth = paid places, so cheap for top-3 payouts.
    std::function<void(int, double)> rec = [&](int place, double prob) {
        if (place >= int(payouts.size()) || place >= n) return;
        double total = 0;
        int alive = 0;
        for (int i = 0; i < n; ++i) if (!out[i]) { total += stacks[i]; ++alive; }
        for (int i = 0; i < n; ++i) {
            if (out[i]) continue;
            double p = total > 0 ? stacks[i] / total : 1.0 / alive;
            if (p <= 0) continue;
            eq[i] += prob * p * payouts[place];
            out[i] = true;
            rec(place + 1, prob * p);
            out[i] = false;
        }
    };
    rec(0, 1.0);
    return eq;
}
