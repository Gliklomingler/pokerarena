#pragma once
// Hold'em family for 2..9 players with side pots, plus the rule options of past contest variants:
//   short deck, bounty (MIT 2025), auction (MIT 2024), toss/discard (MIT 2026).
// Seat 0 = small blind (= button heads-up), seat 1 = big blind. Every hand starts from the configured stacks.
#include <algorithm>
#include <cassert>
#include <random>
#include <utility>

#include "game.hpp"

struct HoldemConfig {
    int players = 2;
    int stack = 400;           // chips per seat at the start of every hand (MIT: 400 = 200 big blinds)
    std::vector<int> stacks;   // optional per-seat override (tournaments)
    int small_blind = 1, big_blind = 2;
    int hole_cards = 2;
    std::vector<int> board_per_round = {0, 3, 1, 1};  // cards dealt at the start of each betting round
    bool short_deck = false;   // 36 cards (6..A), flush beats full house, A-6-7-8-9 lowest straight
    bool auction = false;      // MIT 2024: after the flop is dealt, sealed second-price bids for an extra hole card
    int discard_round = -1;    // MIT 2026: at the start of this round everyone discards a hole card face up onto the board
    bool bounty = false;       // MIT 2025: secret bounty rank; winning with it in hand or on board pays a bonus
    int bounty_bonus_bb = 5;
    int exposed = 0;           // invented "exposed" variant: each player's first this-many hole cards are dealt face up
    std::vector<int> draw_rounds;  // MIT 2017 discard hold'em: at the start of these rounds each live player may swap
                                   // one hole card for a new one from the deck (hidden), in post-flop order
};

// Named variants. Returns false for an unknown name.
inline bool variant_config(const std::string& name, HoldemConfig& c) {
    if (name == "nlhe") return true;
    if (name == "shortdeck") { c.short_deck = true; return true; }
    if (name == "bounty") { c.bounty = true; return true; }
    if (name == "auction") { c.auction = true; return true; }
    if (name == "toss") { c.hole_cards = 3; c.board_per_round = {0, 2, 1, 1}; c.discard_round = 1; return true; }
    if (name == "exposed") { c.exposed = 1; return true; }
    if (name == "discard17") { c.stack = 200; c.draw_rounds = {1, 2}; return true; }  // MIT 2017: 200 chips, blinds 1/2
    return false;
}

class Holdem : public Game {
public:
    explicit Holdem(HoldemConfig c = {}) : cfg(std::move(c)) { rules.short_deck = cfg.short_deck; }

    int num_players() const override { return cfg.players; }
    int big_blind() const override { return cfg.big_blind; }
    bool terminal() const override { return done; }
    int to_act() const override { return cur; }
    std::vector<int> payoffs() const override { return payoff; }
    const HandRules& hand_rules() const { return rules; }
    const TourInfo* tour = nullptr;  // set by tournament runners

    void reset(uint64_t seed) override {
        const int n = cfg.players;
        deck.clear();
        for (int i = 0; i < 52; ++i) if (rules.in_deck(Card(i))) deck.push_back(Card(i));
        std::mt19937_64 rng(seed);
        for (int i = int(deck.size()) - 1; i > 0; --i) std::swap(deck[i], deck[rng() % uint64_t(i + 1)]);
        deck_pos = 0;
        hole.assign(n, {});
        for (int p = 0; p < n; ++p)
            for (int k = 0; k < cfg.hole_cards; ++k) hole[p].push_back(deck[deck_pos++]);
        up.assign(n, {});
        for (int p = 0; p < n; ++p)
            for (int k = 0; k < std::min(cfg.exposed, int(hole[p].size())); ++k) up[p].push_back(hole[p][k]);
        std::mt19937_64 brng(seed ^ 0xB0B7B0B7B0B7ull);  // separate stream: bounty never changes the cards
        bounty.assign(n, -1);
        if (cfg.bounty)
            for (int p = 0; p < n; ++p) bounty[p] = rules.min_rank() + int(brng() % uint64_t(13 - rules.min_rank()));
        board.clear();
        stack = cfg.stacks.empty() ? std::vector<int>(n, cfg.stack) : cfg.stacks;
        assert(int(stack.size()) == n);
        start_stack = stack;
        round_bet.assign(n, 0);
        total.assign(n, 0);
        dead.assign(n, 0);
        folded.assign(n, false);
        acted.assign(n, false);
        bids.assign(n, -1);
        bids_shown.assign(n, -1);
        shown.assign(n, {});
        mucked.assign(n, {});
        draw_done = -1;
        payoff.assign(n, 0);
        history.clear();
        done = auction_done = discard_done = false;
        phase = Phase::Bet;
        round = 0;
        put(0, std::min(cfg.small_blind, stack[0]));
        put(1, std::min(cfg.big_blind, stack[1]));
        current_bet = std::max(round_bet[0], round_bet[1]);
        last_raise = cfg.big_blind;
        deal_board(cfg.board_per_round[0]);
        start_phases(2 % n);
        settle();
    }

    Observation observe(int seat) const override {
        Observation o;
        o.seat = seat;
        o.num_players = cfg.players;
        o.round = round;
        o.big_blind = cfg.big_blind;
        o.rules = &rules;
        o.hole = hole[seat];
        o.board = board;
        o.board_total = int(board.size()) + cards_to_come();
        for (int c : total) o.pot += c;
        o.stacks = stack;
        o.round_bets = round_bet;
        o.total_bets = total;
        o.folded = folded;
        for (auto& h : hole) o.hole_counts.push_back(int(h.size()));
        o.bids = bids_shown;
        o.bounty_rank = bounty[seat];
        for (int q = 0; q < cfg.players; ++q) o.discard_pending.push_back(discard_pending(q));
        o.tour = tour;
        if (!done && seat == cur) o.legal = legal_actions();
        o.history = history;
        if (done) o.shown = shown;
        o.mucked = mucked[seat];
        if (cfg.exposed > 0) {  // the face-up cards dealt first, as long as the player still holds them
            o.exposed.assign(cfg.players, {});
            for (int q = 0; q < cfg.players; ++q)
                for (Card c : up[q])
                    if (std::find(hole[q].begin(), hole[q].end(), c) != hole[q].end()) o.exposed[q].push_back(c);
        }
        return o;
    }

    void apply(const Action& a) override {
        assert(!done);
        const int p = cur;
        if (phase != Phase::Bet) return apply_phase(p, a);
        Action logged = a;
        switch (a.type) {
            case ActType::Fold:
                folded[p] = true;
                logged.amount = 0;
                break;
            case ActType::Call: {
                int amt = std::min(current_bet - round_bet[p], stack[p]);
                put(p, amt);
                logged.amount = amt;
                break;
            }
            case ActType::Raise: {
                int raise_size = a.amount - current_bet;
                put(p, a.amount - round_bet[p]);
                current_bet = a.amount;
                if (raise_size >= last_raise) {  // a full raise reopens betting; a short all-in does not
                    last_raise = raise_size;
                    for (int q = 0; q < cfg.players; ++q) if (q != p) acted[q] = false;
                }
                break;
            }
            case ActType::Custom: assert(false && "no custom action during betting");
        }
        acted[p] = true;
        history.push_back({p, round, logged});
        cur = next_pending(p + 1);
        settle();
    }

private:
    enum class Phase { Bet, Bid, Discard, Draw };
    HoldemConfig cfg;
    HandRules rules;
    std::vector<Card> deck;
    int deck_pos = 0, round = 0, cur = 0, current_bet = 0, last_raise = 0;
    bool done = false, auction_done = false, discard_done = false;
    Phase phase = Phase::Bet;
    std::vector<int> phase_order;
    size_t phase_idx = 0;
    std::vector<std::vector<Card>> hole, shown, up, mucked;
    int draw_done = -1;  // last round whose draw phase has been played
    std::vector<Card> board;
    std::vector<int> stack, start_stack, round_bet, total, dead, payoff, bids, bids_shown, bounty;
    std::vector<bool> folded, acted;
    std::vector<Event> history;

    bool can_act(int q) const { return !folded[q] && stack[q] > 0; }
    void put(int p, int amt) { stack[p] -= amt; round_bet[p] += amt; total[p] += amt; }
    void deal_board(int k) { while (k-- > 0) board.push_back(deck[deck_pos++]); }
    int first_seat_postflop() const { return cfg.players == 2 ? 1 : 0; }

    // Will seat q still discard a hole card onto the board this hand?
    bool discard_pending(int q) const {
        if (cfg.discard_round < 0 || folded[q]) return false;
        if (round < cfg.discard_round) return true;
        if (round > cfg.discard_round || phase != Phase::Discard) return false;
        for (size_t i = phase_idx; i < phase_order.size(); ++i) if (phase_order[i] == q) return true;
        return false;
    }

    int cards_to_come() const {
        int k = 0;
        for (int r = round + 1; r < int(cfg.board_per_round.size()); ++r) k += cfg.board_per_round[r];
        bool discards_pending = round < cfg.discard_round || (round == cfg.discard_round && phase == Phase::Discard);
        if (discards_pending) {
            if (round < cfg.discard_round) {
                for (int q = 0; q < cfg.players; ++q) k += !folded[q];
            } else {
                k += int(phase_order.size() - phase_idx);
            }
        }
        return k;
    }

    // First seat from `from` (wrapping) that still has to act this betting round, or -1.
    int next_pending(int from) const {
        const int n = cfg.players;
        for (int i = 0; i < n; ++i) {
            int q = (from + i) % n;
            if (can_act(q) && (!acted[q] || round_bet[q] < current_bet)) return q;
        }
        return -1;
    }

    std::vector<ActionSpec> legal_actions() const {
        const int p = cur;
        if (phase == Phase::Bid) return {{ActType::Custom, 0, stack[p], BID}};
        if (phase == Phase::Discard) return {{ActType::Custom, 0, int(hole[p].size()) - 1, DISCARD}};
        if (phase == Phase::Draw) return {{ActType::Custom, 0, int(hole[p].size()), DRAW}};
        std::vector<ActionSpec> v;
        const int to_call = current_bet - round_bet[p];
        if (to_call > 0) v.push_back({ActType::Fold});
        int call = std::min(to_call, stack[p]);
        v.push_back({ActType::Call, call, call});
        // A raise is capped at what the deepest other live player can match (as in the MIT engine):
        // chips nobody can call would only come back.
        int others_max = 0;
        for (int q = 0; q < cfg.players; ++q)
            if (q != p && can_act(q)) others_max = std::max(others_max, round_bet[q] + stack[q]);
        const int max_to = std::min(round_bet[p] + stack[p], others_max);
        // acted[p] is still true only if no full raise happened since p acted (a short all-in does not reopen).
        if (max_to > current_bet && !acted[p])
            v.push_back({ActType::Raise, std::min(current_bet + last_raise, max_to), max_to});
        return v;
    }

    bool round_complete() const {
        int n_can = 0, lone = -1;
        for (int q = 0; q < cfg.players; ++q) if (can_act(q)) { ++n_can; lone = q; }
        if (n_can == 0) return true;
        if (n_can == 1) return round_bet[lone] >= current_bet;  // nobody left to bet against
        return next_pending(0) < 0;
    }

    // Enter the non-betting phases of the current round (auction, discards), else start betting from `bet_from`.
    void start_phases(int bet_from) {
        phase_order.clear();
        phase_idx = 0;
        const int n = cfg.players, first = first_seat_postflop();
        auto live_in_order = [&] {
            std::vector<int> v;
            for (int i = 0; i < n; ++i) if (!folded[(first + i) % n]) v.push_back((first + i) % n);
            return v;
        };
        int live = 0;
        for (int q = 0; q < n; ++q) live += !folded[q];
        if (live >= 2 && cfg.auction && round == 1 && !auction_done) {
            auction_done = true;
            phase = Phase::Bid;
            phase_order = live_in_order();
        } else if (live >= 2 && draw_done != round &&
                   std::find(cfg.draw_rounds.begin(), cfg.draw_rounds.end(), round) != cfg.draw_rounds.end()) {
            draw_done = round;
            phase = Phase::Draw;
            phase_order = live_in_order();
        } else if (live >= 2 && round == cfg.discard_round && !discard_done) {
            discard_done = true;
            phase = Phase::Discard;
            phase_order = live_in_order();
        } else {
            phase = Phase::Bet;
            cur = next_pending(bet_from);
            return;
        }
        cur = phase_order[0];
    }

    void apply_phase(int p, const Action& a) {
        if (phase == Phase::Bid) {
            bids[p] = a.amount;
        } else if (phase == Phase::Draw) {  // swap hole[k-1] for the next deck card; others only see whether p drew
            if (a.amount > 0) {
                mucked[p].push_back(hole[p][a.amount - 1]);
                hole[p][a.amount - 1] = deck[deck_pos++];
            }
            history.push_back({p, round, {ActType::Custom, a.amount > 0 ? 1 : 0, DRAW}});
        } else {  // Discard: the card goes face up onto the board
            Card c = hole[p][a.amount];
            hole[p].erase(hole[p].begin() + a.amount);
            board.push_back(c);
            history.push_back({p, round, a});
        }
        if (++phase_idx < phase_order.size()) {
            cur = phase_order[phase_idx];
            return;
        }
        if (phase == Phase::Bid) resolve_auction();
        start_phases(round == 0 ? 2 % cfg.players : first_seat_postflop());
        if (phase == Phase::Bet) settle();
    }

    // Second-price: the top bidder pays the second-highest bid; tied top bidders each pay their bid and all get a card.
    void resolve_auction() {
        int top = -1;
        for (int q : phase_order) top = std::max(top, bids[q]);
        std::vector<int> winners;
        int second = 0;
        for (int q : phase_order) {
            if (bids[q] == top) winners.push_back(q);
            else second = std::max(second, bids[q]);
        }
        for (int w : winners) {
            int pay = winners.size() > 1 ? top : second;
            stack[w] -= pay;
            total[w] += pay;
            dead[w] += pay;  // dead money: goes to whoever wins the main pot
            hole[w].push_back(deck[deck_pos++]);
        }
        for (int q : phase_order) {
            bids_shown[q] = bids[q];
            history.push_back({q, round, {ActType::Custom, bids[q], BID}});
        }
    }

    // Advance through finished rounds until someone must act or the hand ends.
    void settle() {
        while (true) {
            int live = 0;
            for (int q = 0; q < cfg.players; ++q) live += !folded[q];
            if (live == 1) return finish(false);
            if (phase != Phase::Bet || !round_complete()) return;
            if (round + 1 >= int(cfg.board_per_round.size())) return finish(true);
            ++round;
            round_bet.assign(cfg.players, 0);
            acted.assign(cfg.players, false);
            current_bet = 0;
            last_raise = cfg.big_blind;
            deal_board(cfg.board_per_round[round]);
            start_phases(first_seat_postflop());
        }
    }

    bool bounty_hit(int q) const {
        if (bounty[q] < 0) return false;
        for (Card c : hole[q]) if (rank_of(c) == bounty[q]) return true;
        for (Card c : board) if (rank_of(c) == bounty[q]) return true;
        return false;
    }

    void finish(bool showdown) {
        const int n = cfg.players;
        std::vector<int> win(n, 0), bounty_in(n, 0), bounty_out(n, 0);
        std::vector<uint32_t> value(n, 0);
        if (showdown) {
            for (int q = 0; q < n; ++q) {
                if (folded[q]) continue;
                shown[q] = hole[q];
                std::vector<Card> cs = hole[q];
                cs.insert(cs.end(), board.begin(), board.end());
                value[q] = rules.eval(cs.data(), int(cs.size()));
            }
        }
        // Pots: slice betting contributions at each distinct level (side pots); auction payments (dead money)
        // join the main pot. lost[w][l] = chips of loser l that went to winner w (for bounties).
        std::vector<int> bets(n), levels;
        int dead_money = 0;
        for (int q = 0; q < n; ++q) { bets[q] = total[q] - dead[q]; dead_money += dead[q]; if (bets[q] > 0) levels.push_back(bets[q]); }
        std::sort(levels.begin(), levels.end());
        levels.erase(std::unique(levels.begin(), levels.end()), levels.end());
        if (levels.empty()) levels.push_back(0);  // no bets at all (zero blinds): the dead money is the only pot
        std::vector<std::vector<double>> lost(n, std::vector<double>(n, 0.0));
        int prev = 0;
        for (size_t li = 0; li < levels.size(); ++li) {
            const int lvl = levels[li];
            std::vector<int> part(n);
            int slice = 0;
            for (int q = 0; q < n; ++q) { part[q] = std::min(bets[q], lvl) - std::min(bets[q], prev); slice += part[q]; }
            if (li == 0) { slice += dead_money; for (int q = 0; q < n; ++q) part[q] += dead[q]; }
            std::vector<int> winners;
            uint32_t best = 0;
            for (int q = 0; q < n; ++q) {
                if (folded[q] || bets[q] < lvl) continue;
                if (winners.empty() || value[q] > best) { winners = {q}; best = value[q]; }
                else if (value[q] == best) winners.push_back(q);
            }
            if (winners.empty())  // only folded players reached this level: give it back to live players
                for (int q = 0; q < n; ++q) if (!folded[q]) winners.push_back(q);
            int share = slice / int(winners.size()), rest = slice % int(winners.size());
            for (int w : winners) win[w] += share + (rest-- > 0 ? 1 : 0);  // odd chips to lowest seats
            for (int q = 0; q < n; ++q)
                if (part[q] > 0 && std::find(winners.begin(), winners.end(), q) == winners.end())
                    for (int w : winners) lost[w][q] += double(part[q]) / double(winners.size());
            prev = lvl;
        }
        // Bounty, once per hand: a winner whose bounty shows takes, from each loser it beat, half of the chips it won
        // from them plus a share of the flat bonus (split over those losers, weighted by how much of their chips it won).
        if (cfg.bounty) {
            const double flat = double(cfg.bounty_bonus_bb * cfg.big_blind);
            for (int w = 0; w < n; ++w) {
                if (!bounty_hit(w)) continue;
                int beaten = 0;
                for (int l = 0; l < n; ++l) beaten += lost[w][l] > 0;
                for (int l = 0; l < n && beaten; ++l) {
                    if (lost[w][l] <= 0) continue;
                    double frac = total[l] > 0 ? lost[w][l] / double(total[l]) : 0;
                    int extra = int(0.5 * lost[w][l] + flat * frac / beaten);
                    extra = std::min(extra, stack[l] - bounty_out[l]);  // capped by the loser's chips behind
                    if (extra <= 0) continue;
                    bounty_out[l] += extra;
                    bounty_in[w] += extra;
                }
            }
        }
        for (int q = 0; q < n; ++q) payoff[q] = win[q] - total[q] + bounty_in[q] - bounty_out[q];
        done = true;
        cur = -1;
    }
};
