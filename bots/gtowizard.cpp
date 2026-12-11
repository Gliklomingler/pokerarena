// Adapter for GTO Wizard AI's MIT Pokerbots 2024 entry (real-time CFR on depth-limited subgames,
// range tracking, equity-based auction bids). Vendored in third_party/gtowizard (MIT licence, see PATCHES.md).
// It replays our hand history through the bot's own MIT-style state machine, like the original runner did.
// Supported: heads-up, standard deck, 400-chip stacks, blinds 1/2 (what the bot was built for).
//   auction: the full bot.  nlhe: GTO Wizard preflop only; its postflop solver needs a 3-card hand on one side
//   ("2 vs. 2 cards computations are not supported"), which only the auction creates, so postflop it uses
//   a plain Monte Carlo equity policy. Any other variant/format: that equity policy throughout.
//   gtow       time budget of the original contest: 30 s per 1000 hands (30 ms/hand, over our budget)
//   gtow_fast  3.5 ms per hand target (measured ~4.6 ms with overheads), inside our ~5 ms laptop budget
#include "common.hpp"
#include "../third_party/gtowizard/main_bot.h"

namespace gw = gtowizard;

namespace {

class GtoWizardBot : public Bot {
public:
    explicit GtoWizardBot(double ms_per_hand) : ms_per_hand(ms_per_hand) {}

    void new_match(int, uint64_t s) override {
        bot = std::make_unique<gw::MainBot>();
        bot->seed(s);
        rng.seed(s);
        hands_played = 0;
    }
    void hand_start(int s) override {
        seat = s;
        processed = 0;
        state = nullptr;
    }
    void hand_end(const Observation&, const std::vector<int>&) override { ++hands_played; }

    Action act(const Observation& o) override {
        if (!supported(o)) return fallback_policy(o);
        const bool auction_happened = o.bids[0] >= 0 || o.find(ActType::Custom, BID);
        if (o.round >= 1 && !auction_happened) return fallback_policy(o);  // 2 vs 2 cards postflop: unsupported
        sync(o);
        auto rs = std::dynamic_pointer_cast<const gw::RoundState>(state);
        if (!rs) return fallback_policy(o);
        gw::Action a = bot->get_action(info, rs, seat);
        switch (a.type) {
            case gw::Action::Type::FOLD: return {ActType::Fold};
            case gw::Action::Type::CALL:
            case gw::Action::Type::CHECK: return {ActType::Call};
            case gw::Action::Type::RAISE: return {ActType::Raise, a.amount};
            case gw::Action::Type::BID: return {ActType::Custom, a.amount, BID};
        }
        return fallback_action(o);
    }

private:
    double ms_per_hand;
    std::unique_ptr<gw::MainBot> bot;
    gw::GameInfo info{0, 0.0, 1000};
    gw::StatePtr state;
    size_t processed = 0;
    int seat = 0, hands_played = 0;
    std::mt19937_64 rng;

    static bool supported(const Observation& o) {
        return o.num_players == 2 && !o.rules->short_deck && o.big_blind == 2 && o.bounty_rank < 0 && !o.tour &&
               o.stacks[0] + o.total_bets[0] == gw::STARTING_STACK && o.stacks[1] + o.total_bets[1] == gw::STARTING_STACK &&
               (o.round > 0 || o.hole.size() == 2) && o.board_total == 5;
    }

    Action fallback_policy(const Observation& o) {
        for (auto& s : o.legal) if (s.type == ActType::Custom) return {ActType::Custom, s.min, s.id};
        EqQuery q = query_from(o);
        double eq = mc_equity(q, rng).eq;
        int to_call = o.to_call();
        if (o.find(ActType::Raise) && eq > 0.65) return raise_to(o, max_round_bet(o) + o.pot + to_call);
        if (to_call == 0 || eq >= double(to_call) / (o.pot + to_call)) return {ActType::Call};
        return {ActType::Fold};
    }

    static std::string cards_str(const std::vector<Card>& cs) {
        std::string s;
        for (Card c : cs) s += card_str(c);
        return s;
    }

    std::shared_ptr<const gw::RoundState> round_state() const { return std::dynamic_pointer_cast<const gw::RoundState>(state); }

    // Replace the current state with a copy that differs in the given fields (as the original runner did).
    void rebuild(const std::vector<gw::card_t>& board, bool auction, std::array<std::optional<int>, 2> bids,
                 std::array<int, 2> stacks, std::array<std::string, 2> hands) {
        auto rs = round_state();
        state = std::make_shared<gw::RoundState>(rs->button, auction, bids, rs->bets, stacks, hands, board, rs->previous_state);
    }

    void set_board(const Observation& o, int round) {
        auto rs = round_state();
        if (!rs) return;
        static const int prefix[4] = {0, 3, 4, 5};
        size_t want = size_t(prefix[std::min(round, 3)]);
        if (rs->board_cards.size() == want || o.board.size() < want) return;
        std::vector<gw::card_t> board;
        for (size_t i = 0; i < want; ++i) board.push_back(gw::card_t(o.board[i]));  // same 0..51 encoding: rank*4+suit, "cdhs"
        rebuild(board, rs->auction, rs->bids, rs->stacks, rs->hands);
    }

    // No auction in this variant: the bot's state machine expects one after the preflop, so switch it off.
    void drop_auction() {
        auto rs = round_state();
        if (rs && rs->auction) rebuild(rs->board_cards, false, rs->bids, rs->stacks, rs->hands);
    }

    void sync(const Observation& o) {
        if (!state) {
            std::array<std::string, 2> hands = {"", ""};
            hands[size_t(seat)] = cards_str(o.hole);
            state = std::make_shared<gw::RoundState>(0, false, gw::EMPTY_BIDS, gw::BLINDS, gw::STARTING_STACKS, hands);
            info.hand_num = hands_played % info.num_hands_in_match;
            info.game_clock = ms_per_hand / 1000.0 * info.num_hands_left_in_match();
            bot->handle_new_hand(info, round_state(), seat);
        }
        std::vector<int> bid_amounts;
        for (; processed < o.history.size(); ++processed) {
            const Event& e = o.history[processed];
            if (!round_state()) return;  // hand already over in the bot's model
            set_board(o, e.round);
            const bool is_bid = e.action.type == ActType::Custom && e.action.id == BID;
            if (e.round == 1 && !is_bid) drop_auction();
            auto rs = round_state();
            if (is_bid) {
                bid_amounts.push_back(e.action.amount);
                state = rs->proceed({gw::Action::Type::BID, e.action.amount});
                if (bid_amounts.size() == 2) apply_auction_result(o);
                continue;
            }
            gw::Action a{gw::Action::Type::CHECK};
            if (e.action.type == ActType::Fold) a = {gw::Action::Type::FOLD};
            else if (e.action.type == ActType::Raise) a = {gw::Action::Type::RAISE, e.action.amount};
            else if (rs->bets[0] != rs->bets[1]) a = {gw::Action::Type::CALL};
            state = rs->proceed(a);
        }
        set_board(o, o.round);
        if (o.round >= 1 && !o.find(ActType::Custom, BID) && o.bids[0] < 0) drop_auction();
    }

    // The original runner's 'N' message: stacks after paying, both bids, and our (possibly 3-card) hand.
    void apply_auction_result(const Observation& o) {
        auto rs = round_state();
        std::array<int, 2> stacks = rs->stacks;
        const int b0 = o.bids[0], b1 = o.bids[1];
        if (b0 == b1) { stacks[0] -= b0; stacks[1] -= b1; }
        else if (b0 > b1) stacks[0] -= b1;
        else stacks[1] -= b0;
        std::array<std::string, 2> hands = {"", ""};
        hands[size_t(seat)] = cards_str(o.hole);
        rebuild(rs->board_cards, rs->auction, {b0, b1}, stacks, hands);
    }
};

const bool registered = [] {
    auto& r = bot_registry();
    r["gtow"] = [] { return std::make_unique<GtoWizardBot>(30.0); };
    r["gtow_fast"] = [] { return std::make_unique<GtoWizardBot>(3.5); };
    return true;
}();

}  // namespace
