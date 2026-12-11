// Example bots. Add your own in new files under bots/ and register them the same way.
#include "common.hpp"

namespace {

// In a custom phase (auction bid, discard) simple bots take the minimum: bid 0, discard the first card.
bool custom_phase(const Observation& o, Action& a) {
    for (auto& s : o.legal)
        if (s.type == ActType::Custom) { a = {ActType::Custom, s.min, s.id}; return true; }
    return false;
}

struct RandomBot : Bot {
    std::mt19937_64 rng;
    void new_match(int, uint64_t seed) override { rng.seed(seed); }
    Action act(const Observation& o) override {
        const ActionSpec& s = o.legal[rng() % o.legal.size()];
        int amt = s.min + int(rng() % uint64_t(s.max - s.min + 1));
        return {s.type, amt, s.id};
    }
};

struct CallBot : Bot {
    Action act(const Observation& o) override {
        Action a;
        return custom_phase(o, a) ? a : Action{ActType::Call};
    }
};

struct MinRaiseBot : Bot {
    Action act(const Observation& o) override {
        Action a;
        if (custom_phase(o, a)) return a;
        if (auto r = o.find(ActType::Raise)) return {ActType::Raise, r->min};
        return {ActType::Call};
    }
};

struct AllInBot : Bot {
    Action act(const Observation& o) override {
        Action a;
        if (custom_phase(o, a)) return a;
        if (auto r = o.find(ActType::Raise)) return {ActType::Raise, r->max};
        return {ActType::Call};
    }
};

// Monte Carlo equity against random hands of every live opponent; compares it with pot odds.
struct EquityBot : Bot {
    int samples;
    std::mt19937_64 rng;
    explicit EquityBot(int s) : samples(s) {}
    void new_match(int, uint64_t seed) override { rng.seed(seed); }
    Action act(const Observation& o) override {
        Action a;
        if (custom_phase(o, a)) return a;
        EqQuery q = query_from(o);
        q.samples = samples;
        const double eq = mc_equity(q, rng).eq;
        const int to_call = o.to_call();
        if (o.find(ActType::Raise) && eq > 0.65) return raise_to(o, max_round_bet(o) + o.pot + to_call);  // pot-sized
        if (to_call == 0 || eq >= double(to_call) / (o.pot + to_call)) return {ActType::Call};
        return {ActType::Fold};
    }
};

const bool registered = [] {
    auto& r = bot_registry();
    r["random"] = [] { return std::make_unique<RandomBot>(); };
    r["call"] = [] { return std::make_unique<CallBot>(); };
    r["minraise"] = [] { return std::make_unique<MinRaiseBot>(); };
    r["allin"] = [] { return std::make_unique<AllInBot>(); };
    r["equity100"] = [] { return std::make_unique<EquityBot>(100); };
    r["equity1000"] = [] { return std::make_unique<EquityBot>(1000); };
    return true;
}();

}  // namespace
