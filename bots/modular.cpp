// The modular bot: a core plus one module per kind of rule change, all driven by ModParams (modular.hpp).
//   cores:   eq  - Monte Carlo equity vs pot odds, pot-sized value raises, some bluffs
//            hpi - the HPI Showdown 2025 winner's thresholds, with our modules attached
//   modules: rules (game's deck/ranking), auction (equity-gain bids), discard (best-equity discard),
//            bounty (own bonus and opponents' bounties), icm (tournament points instead of chips)
// Registered: mod (eq core), hybrid (hpi core), mod-noX ablations, bandit. Tuned versions are loaded at run time
// with arena --param-bot NAME=FILE (see params/ and tune.py).
#include "modular.hpp"

#include <cmath>
#include <fstream>
#include <sstream>

#include "common.hpp"

namespace {

class ModBot : public Bot {
public:
    explicit ModBot(ModParams p) : P(std::move(p)) {}
    void new_match(int, uint64_t seed) override {
        rng.seed(seed);
        vb = VillainBids{};
        pending = false;
    }

    Action act(const Observation& o) override {
        record_villain_bid(o);
        if (auto s = o.find(ActType::Custom, BID)) return {ActType::Custom, bid(o, *s), BID};
        if (o.find(ActType::Custom, DISCARD)) return {ActType::Custom, discard(o), DISCARD};
        if (o.find(ActType::Custom, DRAW)) return {ActType::Custom, draw(o), DRAW};
        return P.core == "hpi" ? bet_hpi(o) : bet_eq(o);
    }

    bool handles_draw() const override { return true; }  // without the module: always keep

    ModParams P;

private:
    std::mt19937_64 rng;

    // Opponent bid model (heads-up only), as in GTO Wizard's Auctioneer::update_exploits.
    struct VillainBids {
        int count = 0, abs_min = 1 << 30, abs_max = -1;
        double pct_min = 1e9, pct_max = -1;
        bool excessive = true;  // every bid so far within 10 chips of their stack
    } vb;
    bool pending = false;  // we bid this hand and have not seen the revealed bids yet
    int bid_pot = 0, bid_opp_stack = 0;

    int villain(const Observation& o) const {
        if (o.num_players != 2) return -1;
        return 1 - o.seat;
    }
    void record_villain_bid(const Observation& o) {
        if (o.round == 0) pending = false;  // a new hand
        const int v = villain(o);
        if (!pending || v < 0 || v >= int(o.bids.size()) || o.bids[v] < 0) return;
        pending = false;
        const int b = o.bids[v];
        vb.count++;
        vb.abs_min = std::min(vb.abs_min, b);
        vb.abs_max = std::max(vb.abs_max, b);
        const double pct = b / double(std::max(1, bid_pot));
        vb.pct_min = std::min(vb.pct_min, pct);
        vb.pct_max = std::max(vb.pct_max, pct);
        if (bid_opp_stack - b > 10) vb.excessive = false;
    }

    EqQuery base_query(const Observation& o, int n) const {
        EqQuery q = query_from(o, P.rules, P.exposed);
        q.samples = std::max(n, 10);
        return q;
    }

    EqOut equity(const Observation& o) {
        EqQuery q = base_query(o, P.samples);
        if (P.bounty && o.bounty_rank >= 0) {
            q.bounty_rank = o.bounty_rank;
            q.opp_bounty = true;
        }
        return mc_equity(q, rng);
    }

    int bid(const Observation& o, const ActionSpec& s) {
        if (!P.auction) return 0;
        EqQuery me = base_query(o, P.samples / 2), opp = me;
        me.extra_mine = 1;
        if (!opp.opp_holes.empty()) opp.opp_holes[0] += 1;  // the strongest rival gets the card instead
        double diff = std::max(0.0, mc_equity(me, rng).eq - mc_equity(opp, rng).eq);
        int cap = std::clamp(int(P.bid_cap * s.max), s.min, s.max);
        const double lin = diff * o.pot, geo = (1.0 / (1.0 - std::min(diff, 0.9)) - 1.0) * o.pot;
        int want = int(std::lround(P.bid_mult * ((1 - P.bid_geom) * lin + P.bid_geom * geo)));
        const int v = villain(o);
        if (v >= 0) {
            pending = true;
            bid_pot = o.pot;
            bid_opp_stack = o.stacks[v];
        }
        if (P.bid_model && v >= 0 && vb.count >= 5) {
            if (vb.excessive) want = std::max(want, o.stacks[o.seat] - 10);  // they always shove: make them pay
            else if (vb.abs_max - vb.abs_min < 2) want = std::max(want, vb.abs_min);
            else if (vb.pct_max - vb.pct_min < 0.1) want = std::max(want, int(vb.pct_min * o.pot));
            return std::clamp(want, s.min, s.max);  // the exploit may go beyond bid_cap, as GTO Wizard's does
        }
        return std::clamp(want, s.min, cap);
    }

    // Draw module: keep, or swap the hole card whose replacement gives the most equity (by at least draw_margin).
    int draw(const Observation& o) {
        if (!P.draw) return 0;
        EqQuery base = base_query(o, P.draw_samples > 0 ? P.draw_samples : P.samples / 3 + 1);
        const double keep = mc_equity(base, rng).eq;
        int best_k = 0;
        double best = keep + P.draw_margin;
        for (size_t i = 0; i < o.hole.size(); ++i) {
            EqQuery q = base;
            q.mine.erase(q.mine.begin() + long(i));
            q.dead.push_back(o.hole[i]);
            q.extra_mine = 1;
            const double e = mc_equity(q, rng).eq;
            if (e > best) { best = e; best_k = int(i) + 1; }
        }
        return best_k;
    }

    int discard(const Observation& o) {
        int n = int(o.hole.size()), best_i = 0;
        if (!P.discard) {
            for (int i = 1; i < n; ++i) if (rank_of(o.hole[i]) < rank_of(o.hole[best_i])) best_i = i;
            return best_i;
        }
        double best = -1;
        for (int i = 0; i < n; ++i) {
            EqQuery q = base_query(o, P.discard_samples > 0 ? P.discard_samples : P.samples / n + 1);
            q.mine.erase(q.mine.begin() + i);
            q.board.push_back(o.hole[i]);  // the discard becomes a board card for everyone
            double e = mc_equity(q, rng).eq;
            if (e > best) { best = e; best_i = i; }
        }
        return best_i;
    }

    // Expected bounty chips as an equity adjustment for a pot of `pot_after` (bonus when winning, penalty when losing).
    double bounty_eq(const Observation& o, int cost, const EqOut& e) const {
        if (!P.bounty || o.bounty_rank < 0) return 0;
        // Bounties are paid on every pot win, so folding has a bounty cost too: compare calling with folding.
        const int pot_after = o.pot + cost;
        const int mine = o.total_bets[o.seat] + cost, theirs = pot_after - mine;
        double bonus = e.win_hit * (0.5 * theirs + 5.0 * o.big_blind);
        double penalty = e.lose_hit * (0.5 * mine + 5.0 * o.big_blind);
        double fold_penalty = e.fold_hit * (0.5 * o.total_bets[o.seat] + 5.0 * o.big_blind);
        return P.bounty_weight * (bonus - penalty + fold_penalty) / std::max(1, pot_after);
    }

    double icm_value(const Observation& o, int my_chips, int rival, int rival_chips) const {
        std::vector<int> st(o.stacks.begin(), o.stacks.end());
        st[o.seat] = my_chips;
        if (rival >= 0) st[rival] = rival_chips;
        std::vector<double> pay(o.tour->payouts.begin(), o.tour->payouts.begin() + std::min(o.tour->payouts.size(), st.size()));
        return icm(st, pay)[o.seat];
    }

    // Tournament: is putting `cost` more chips in worth it in ICM points, with equity eq?
    bool icm_ok(const Observation& o, int cost, double eq) const {
        int rival = -1;
        for (int s = 0; s < o.num_players; ++s)
            if (s != o.seat && !o.folded[s] && (rival < 0 || o.total_bets[s] > o.total_bets[rival])) rival = s;
        const int me = o.stacks[o.seat], pot_after = o.pot + cost;
        double win = icm_value(o, me - cost + pot_after, rival, o.stacks[rival]);
        double lose = icm_value(o, me - cost, rival, o.stacks[rival] + pot_after);
        double fold = icm_value(o, me, rival, o.stacks[rival] + o.pot);
        return eq * win + (1 - eq) * lose > fold + P.icm_margin;
    }

    // Is putting `cost` more chips in worth it? (chips, or ICM points in tournaments)
    bool worth_it(const Observation& o, int cost, double eq, double margin) const {
        if (P.icm && o.tour) return icm_ok(o, cost, eq);
        const int pot_after = o.pot + cost;
        return eq * pot_after - cost > margin * pot_after;
    }

    // Exposed module: is a face-up Q/K/A showing for seat s?
    static bool high_up(const Observation& o, int s) {
        if (s >= int(o.exposed.size())) return false;
        for (Card c : o.exposed[s]) if (rank_of(c) >= 10) return true;
        return false;
    }
    double exposed_bluff_bonus(const Observation& o) const { return P.exposed && high_up(o, o.seat) ? P.exposed_bluff : 0.0; }
    double exposed_discount(const Observation& o) const {  // facing a bet from someone showing a high card
        if (!P.exposed || o.to_call() == 0) return 0.0;
        for (int s = 0; s < o.num_players; ++s)
            if (s != o.seat && !o.folded[s] && o.round_bets[s] > o.round_bets[o.seat] && high_up(o, s)) return P.exposed_respect;
        return 0.0;
    }

    Action bet_eq(const Observation& o) {
        const EqOut e = equity(o);
        const int to_call = o.to_call();
        double eq = e.eq - P.bet_penalty * to_call / double(std::max(1, o.pot)) - exposed_discount(o);
        const double fair = 1.0 / (live_opponents(o) + 1);
        std::uniform_real_distribution<double> U(0, 1);
        if (auto r = o.find(ActType::Raise); r && eq > fair + P.raise_thr * (1 - fair)) {
            double target = max_round_bet(o) + P.raise_pot * (o.pot + to_call);
            int cost = std::clamp(int(target), r->min, r->max) - o.round_bets[o.seat];
            if (worth_it(o, cost, eq + bounty_eq(o, cost, e), P.call_margin)) return raise_to(o, target);
        }
        if (to_call == 0) {
            if (o.find(ActType::Raise) && eq < fair && U(rng) < P.bluff + exposed_bluff_bonus(o)) return raise_to(o, max_round_bet(o) + 0.5 * o.pot);
            return {ActType::Call};
        }
        return worth_it(o, to_call, eq + bounty_eq(o, to_call, e), P.call_margin) ? Action{ActType::Call} : Action{ActType::Fold};
    }

    Action bet_hpi(const Observation& o) {
        double eq;
        EqOut e;
        const bool bounty_live = P.bounty && o.bounty_rank >= 0;  // the preflop table has no bounty estimates
        bool any_up = false;  // the preflop table assumes nothing else is known
        for (auto& x : o.exposed) any_up = any_up || !x.empty();
        if (o.round == 0 && o.hole.size() == 2 && !o.rules->short_deck && !bounty_live && !(any_up && P.exposed))
            eq = preflop_equity(o.hole[0], o.hole[1]);
        else { e = equity(o); eq = e.eq; }
        const double fair = 1.0 / (live_opponents(o) + 1);
        auto thr = [&](double hu) {  // HU threshold, optionally rescaled to the fair share in multiway pots
            return (1 - P.multiway) * hu + P.multiway * (fair + (hu - 0.5) * (1 - fair) / 0.5);
        };
        const int pip = o.total_bets[o.seat], to_call = o.to_call();
        int opp_pip = 0;
        for (int s = 0; s < o.num_players; ++s) if (s != o.seat && !o.folded[s]) opp_pip = std::max(opp_pip, o.total_bets[s]);
        auto r = o.find(ActType::Raise);
        if (o.round == 0 && r && eq > thr(P.hpi_open) && pip == o.round_bets[o.seat] && pip * 2 == o.big_blind)
            return raise_to(o, P.hpi_open_bb * o.big_blind);
        if (to_call == 0) {
            if (r && eq + bounty_eq(o, 0, e) >= thr(P.hpi_bet)) {
                double wish = 1.67 * pip;
                if (eq >= thr(P.hpi_bet + 0.05)) wish = 2 * pip;
                if (eq >= thr(P.hpi_bet + 0.15)) wish = 3 * pip;
                wish = pip + P.hpi_size * (wish - pip);  // hpi_size scales the bet itself (wish - pip)
                return raise_to(o, wish - pip);
            }
            std::uniform_real_distribution<double> U(0, 1);
            if (const double b = exposed_bluff_bonus(o); r && o.round > 0 && b > 0 && U(rng) < b)
                return raise_to(o, P.hpi_size * 0.67 * pip);
            return {ActType::Call};
        }
        const double penalty = o.tour ? P.hpi_penalty_tour : P.hpi_penalty;
        double eqp = eq - penalty * (opp_pip - pip) / double(o.big_blind) + bounty_eq(o, to_call, e) - exposed_discount(o);
        // In tournaments the ICM module is an extra filter on top of the threshold (it never loosens calls).
        bool call = eqp >= thr(P.hpi_call) && (!P.icm || !o.tour || icm_ok(o, to_call, eqp));
        return call ? Action{ActType::Call} : Action{ActType::Fold};
    }
};

// Picks one of three styles per hand with UCB1 on the hand's result (learns only while memory lasts).
class BanditBot : public Bot {
public:
    BanditBot() {
        ModParams tight, def, loose;
        tight.raise_thr += 0.08; tight.bluff = 0.04; tight.call_margin = 0.05;
        loose.raise_thr -= 0.08; loose.bluff = 0.30; loose.call_margin = -0.02;
        arms.emplace_back(tight);
        arms.emplace_back(def);
        arms.emplace_back(loose);
    }
    void new_match(int n, uint64_t seed) override {
        rng.seed(seed);
        sum.fill(0);
        count.fill(0);
        for (auto& a : arms) a.new_match(n, seed);
    }
    void hand_start(int seat) override {
        int total = 0;
        for (int c : count) total += c;
        cur = int(rng() % arms.size());
        if (total >= int(arms.size())) {
            double best = -1e18;
            for (size_t i = 0; i < arms.size(); ++i) {
                double ucb = sum[i] / count[i] + 0.5 * std::sqrt(2 * std::log(double(total)) / count[i]);
                if (ucb > best) { best = ucb; cur = int(i); }
            }
        } else {
            for (size_t i = 0; i < arms.size(); ++i) if (count[i] == 0) { cur = int(i); break; }
        }
        arms[size_t(cur)].hand_start(seat);
    }
    Action act(const Observation& o) override { return arms[size_t(cur)].act(o); }
    bool handles_draw() const override { return true; }
    void hand_end(const Observation& o, const std::vector<int>& pay) override {
        double bb = std::max(1, o.big_blind);
        sum[size_t(cur)] += std::clamp(pay[size_t(o.seat)] / bb, -50.0, 50.0) / 100.0 + 0.5;
        ++count[size_t(cur)];
    }

private:
    std::vector<ModBot> arms;
    std::array<double, 3> sum{};
    std::array<int, 3> count{};
    int cur = 1;
    std::mt19937_64 rng;
};

const bool registered = [] {
    auto& r = bot_registry();
    auto add = [&](const std::string& name, ModParams p) { r[name] = mod_bot_factory(p); };
    ModParams d;
    add("mod", d);
    ModParams h;
    h.core = "hpi";
    add("hybrid", h);
    ModParams m;
    m = d; m.rules = false;   add("mod-norules", m);
    m = d; m.auction = false; add("mod-noauction", m);
    m = d; m.discard = false; add("mod-nodiscard", m);
    m = d; m.bounty = false;  add("mod-nobounty", m);
    m = d; m.icm = false;     add("mod-noicm", m);
    m = d; m.exposed = false; add("mod-noexposed", m);
    m = d; m.draw = false;    add("mod-nodraw", m);
    m = d; m.rules = m.auction = m.discard = m.bounty = m.icm = m.exposed = m.draw = false; add("mod-none", m);
    r["bandit"] = [] { return std::make_unique<BanditBot>(); };
    return true;
}();

}  // namespace

BotFactory mod_bot_factory(const ModParams& p) {
    return [p] { return std::make_unique<ModBot>(p); };
}

namespace {
template <class T>
bool parse_value(const std::string& v, T& out) {  // the whole value must parse ("300junk" is rejected)
    std::istringstream ss(v);
    ss >> std::boolalpha >> out;
    if (ss.fail()) return false;
    ss >> std::ws;
    return ss.eof();
}
}  // namespace

bool load_mod_params(const std::string& path, ModParams& p, std::string& err) {
    std::ifstream in(path);
    if (!in) { err = "cannot open " + path; return false; }
    std::string line;
    int ln = 0;
    while (std::getline(in, line)) {
        ++ln;
        if (auto h = line.find('#'); h != std::string::npos) line.resize(h);
        auto eq = line.find('=');
        auto trim = [](std::string s) {
            s.erase(0, s.find_first_not_of(" \t\r"));
            s.erase(s.find_last_not_of(" \t\r") + 1);
            return s;
        };
        if (trim(line).empty()) continue;
        if (eq == std::string::npos) { err = path + ":" + std::to_string(ln) + ": expected key = value"; return false; }
        std::string k = trim(line.substr(0, eq)), v = trim(line.substr(eq + 1));
        bool ok;
        if (k == "core") { ok = v == "eq" || v == "hpi"; p.core = v; }
        else if (k == "samples") ok = parse_value(v, p.samples);
        else if (k == "raise_thr") ok = parse_value(v, p.raise_thr);
        else if (k == "raise_pot") ok = parse_value(v, p.raise_pot);
        else if (k == "bluff") ok = parse_value(v, p.bluff);
        else if (k == "call_margin") ok = parse_value(v, p.call_margin);
        else if (k == "bet_penalty") ok = parse_value(v, p.bet_penalty);
        else if (k == "hpi_open") ok = parse_value(v, p.hpi_open);
        else if (k == "hpi_bet") ok = parse_value(v, p.hpi_bet);
        else if (k == "hpi_call") ok = parse_value(v, p.hpi_call);
        else if (k == "hpi_penalty") ok = parse_value(v, p.hpi_penalty);
        else if (k == "hpi_size") ok = parse_value(v, p.hpi_size);
        else if (k == "hpi_open_bb") ok = parse_value(v, p.hpi_open_bb);
        else if (k == "multiway") ok = parse_value(v, p.multiway);
        else if (k == "hpi_penalty_tour") ok = parse_value(v, p.hpi_penalty_tour);
        else if (k == "rules") ok = parse_value(v, p.rules);
        else if (k == "auction") ok = parse_value(v, p.auction);
        else if (k == "discard") ok = parse_value(v, p.discard);
        else if (k == "bounty") ok = parse_value(v, p.bounty);
        else if (k == "icm") ok = parse_value(v, p.icm);
        else if (k == "exposed") ok = parse_value(v, p.exposed);
        else if (k == "draw") ok = parse_value(v, p.draw);
        else if (k == "draw_margin") ok = parse_value(v, p.draw_margin);
        else if (k == "draw_samples") ok = parse_value(v, p.draw_samples);
        else if (k == "exposed_bluff") ok = parse_value(v, p.exposed_bluff);
        else if (k == "exposed_respect") ok = parse_value(v, p.exposed_respect);
        else if (k == "bid_mult") ok = parse_value(v, p.bid_mult);
        else if (k == "bid_cap") ok = parse_value(v, p.bid_cap);
        else if (k == "bid_geom") ok = parse_value(v, p.bid_geom);
        else if (k == "bid_model") ok = parse_value(v, p.bid_model);
        else if (k == "discard_samples") ok = parse_value(v, p.discard_samples);
        else if (k == "bounty_weight") ok = parse_value(v, p.bounty_weight);
        else if (k == "icm_margin") ok = parse_value(v, p.icm_margin);
        else { err = path + ":" + std::to_string(ln) + ": unknown key '" + k + "'"; return false; }
        if (!ok) { err = path + ":" + std::to_string(ln) + ": bad value for " + k + ": '" + v + "'"; return false; }
    }
    // Ranges: values outside them are configuration mistakes (they could only produce illegal or absurd play).
    struct R { const char* k; double v, lo, hi; };
    const R ranges[] = {{"samples", double(p.samples), 10, 20000}, {"discard_samples", double(p.discard_samples), 0, 20000},
                        {"raise_thr", p.raise_thr, -1, 1}, {"raise_pot", p.raise_pot, 0.1, 10}, {"bluff", p.bluff, 0, 1},
                        {"call_margin", p.call_margin, -1, 1}, {"bet_penalty", p.bet_penalty, 0, 2},
                        {"hpi_open", p.hpi_open, 0, 1}, {"hpi_bet", p.hpi_bet, 0, 1}, {"hpi_call", p.hpi_call, 0, 1},
                        {"hpi_penalty", p.hpi_penalty, 0, 0.1}, {"hpi_penalty_tour", p.hpi_penalty_tour, 0, 0.2},
                        {"multiway", p.multiway, 0, 1}, {"hpi_size", p.hpi_size, 0.1, 10}, {"hpi_open_bb", p.hpi_open_bb, 1, 20}, {"bid_mult", p.bid_mult, 0, 10}, {"bid_cap", p.bid_cap, 0, 1}, {"bid_geom", p.bid_geom, 0, 1},
                        {"bounty_weight", p.bounty_weight, 0, 5}, {"icm_margin", p.icm_margin, -10, 10},
                        {"exposed_bluff", p.exposed_bluff, 0, 1}, {"draw_margin", p.draw_margin, -0.5, 0.5},
                        {"draw_samples", double(p.draw_samples), 0, 20000}, {"exposed_respect", p.exposed_respect, -0.5, 0.5}};
    for (auto& r : ranges)
        if (!(r.v >= r.lo && r.v <= r.hi)) {
            err = path + ": " + r.k + " = " + std::to_string(r.v) + " is outside [" + std::to_string(r.lo) + ", " + std::to_string(r.hi) + "]";
            return false;
        }
    return true;
}

std::string mod_params_to_string(const ModParams& p) {
    std::ostringstream s;
    s << std::boolalpha << "core = " << p.core << "\nsamples = " << p.samples << "\nraise_thr = " << p.raise_thr
      << "\nraise_pot = " << p.raise_pot << "\nbluff = " << p.bluff << "\ncall_margin = " << p.call_margin
      << "\nbet_penalty = " << p.bet_penalty << "\nhpi_open = " << p.hpi_open << "\nhpi_bet = " << p.hpi_bet
      << "\nhpi_call = " << p.hpi_call << "\nhpi_penalty = " << p.hpi_penalty << "\nhpi_penalty_tour = " << p.hpi_penalty_tour << "\nhpi_size = " << p.hpi_size << "\nhpi_open_bb = " << p.hpi_open_bb << "\nmultiway = " << p.multiway << "\nrules = " << p.rules
      << "\nauction = " << p.auction << "\ndiscard = " << p.discard << "\nbounty = " << p.bounty << "\nicm = " << p.icm
      << "\nbid_mult = " << p.bid_mult << "\nbid_cap = " << p.bid_cap << "\nbid_geom = " << p.bid_geom << "\nbid_model = " << p.bid_model << "\ndiscard_samples = " << p.discard_samples
      << "\nbounty_weight = " << p.bounty_weight << "\nicm_margin = " << p.icm_margin
      << "\nexposed = " << p.exposed << "\nexposed_bluff = " << p.exposed_bluff << "\nexposed_respect = " << p.exposed_respect
      << "\ndraw = " << p.draw << "\ndraw_margin = " << p.draw_margin << "\ndraw_samples = " << p.draw_samples << "\n";
    return s.str();
}
