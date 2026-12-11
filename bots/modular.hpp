#pragma once
// Parameters of the modular bot. Every tunable number lives here, so the tuner (tune.py) and humans
// can change a module by editing a parameter file (key = value) instead of the code.
#include <string>

#include "../game.hpp"

struct ModParams {
    // --- core: how bet/call/fold decisions are made ---------------------------------------------
    std::string core = "eq";   // "eq": equity vs pot odds | "hpi": HPI 2025 winner's thresholds (+ our modules)
    int samples = 300;         // Monte Carlo samples per decision
    // eq core
    double raise_thr = 0.24;   // raise if equity > fair + raise_thr * (1 - fair), fair = 1 / players in hand
    double raise_pot = 1.0;    // raise size: to current bet + raise_pot * (pot + call)
    double bluff = 0.12;       // probability of a half-pot bluff when checked to with below-fair equity
    double call_margin = 0.0;  // extra EV, as a fraction of the pot after calling, required to call
    double bet_penalty = 0.0;  // equity discount per (bet faced / pot): bets signal strength vs random-hand equity
    // hpi core (HU values; rescaled to the fair share in multiway pots)
    double hpi_open = 0.45;     // small blind opens to 2 bb above this preflop equity
    double hpi_bet = 0.55;      // value-bet threshold when checked to (bets 0.67x / 1x / 2x committed at +0, +0.05, +0.15)
    double hpi_call = 0.50;     // call threshold facing a bet
    double hpi_penalty = 0.002; // equity discount per big blind the opponent has committed beyond us
    double hpi_penalty_tour = 0.02; // same, in tournaments (deep stacks in big blinds: the HPI bot's per-chip
                                    // penalty works out ~10x harsher there, and that tightness wins tables)
    double hpi_size = 1.0;      // scales the postflop bet sizes (1 = the original 0.67x/1x/2x of what we committed)
    double hpi_open_bb = 2.0;   // preflop open size in big blinds (2 = the original min-raise)
    double multiway = 0.0;      // 0 = keep the HU thresholds in multiway pots (the original: very tight),
                                // 1 = rescale them to the fair share 1/players; in between = blend

    // --- modules ------------------------------------------------------------------------------
    bool rules = true, auction = true, discard = true, bounty = true, icm = true, exposed = true, draw = true;
    double bid_mult = 1.8;      // auction: bid = bid_mult * (equity gain from the extra card) * pot
    double bid_cap = 1.0;       // auction: at most this fraction of the stack
    // Ideas taken from GTO Wizard's MIT 2024 auction bot (third_party/gtowizard/auction.cpp, MIT licence):
    double bid_geom = 0.0;      // auction: 0 = value linear in the equity gain g (g * pot); 1 = GTO Wizard's geometric value
                                //   (1/(1-g) - 1) * pot, which counts the equity won back on the bid itself; in between = blend
    bool bid_model = false;     // auction: model the opponent's bids over the match (heads-up): after 5 observed bids, bid
                                //   their stack - 10 against an always-all-in bidder (they pay almost everything), and match a
                                //   near-constant bid (absolute, or as a fraction of the pot) so we win the card at their price
    int discard_samples = 0;    // discard: samples per candidate discard (0 = samples / hole cards)
    double bounty_weight = 1.0; // bounty: weight on the expected bounty bonus and penalty
    double icm_margin = 0.0;    // icm: extra ICM points required to call (tournaments)
    double exposed_bluff = 0.0;   // exposed: extra bluff probability when my own face-up card is Q, K or A (a scare card)
    double exposed_respect = 0.0; // exposed: equity discount facing a bet from an opponent showing Q, K or A (<0: call lighter)
    double draw_margin = 0.0;   // draw (MIT 2017 discard hold'em): swap a card only if its equity gain exceeds this
    int draw_samples = 0;       // draw: Monte Carlo samples per option (0 = samples / 3)
};

// key = value lines; '#' starts a comment; unknown keys are an error (so typos don't pass silently).
bool load_mod_params(const std::string& path, ModParams& p, std::string& err);
std::string mod_params_to_string(const ModParams& p);
BotFactory mod_bot_factory(const ModParams& p);
