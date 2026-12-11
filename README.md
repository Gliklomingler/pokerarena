# pokerarena

A C++17 simulator for comparing poker bots across rule variants and formats. Heads-up matches are played in duplicate (each deal twice, seats swapped, fresh bots for each seating), tournaments with every seat rotation. Every decision is timed against the contest's speed budget.

## Quick start

On Windows, use WSL2 (Ubuntu): `wsl --install`, then inside Ubuntu `sudo apt install build-essential python3`.

```
make -j16 check       # builds ./arena and ./tests and runs all tests (first build ~1 min: vendored GTO Wizard)
./train.sh 60         # tune both cohorts (v1, v2), then the full study -> tuning/, results/<time>/report.md
./run_experiments.sh 30          # the study alone (includes v1/v2 if tuning/ exists)
./tune.py status                 # what each cohort has learned so far
```

On Euler: copy the folder, then `sbatch euler.sbatch` (both cohorts in parallel on 48 cores, then the study; check the gcc module line once).

## The arena

```
./arena --variant nlhe|shortdeck|bounty|auction|toss|exposed  --format hu|sng
        [--bots a,b,c] [--hero X | --compare A,B] [--minutes M] [--memory match|hand] [--csv PREFIX]
```

- **Round robin** (default): every pair (hu) or random 8-player tables (sng).
- **`--hero X`**: X against each bot in `--bots`.
- **`--compare A,B`**: A and B each play the field on identical deals; prints the paired difference A − B with its 95% CI. This is how module values are measured (`--compare mod,mod-noauction`).
- **`--minutes M`**: after one full pass (every pair plays), keeps starting batches until M minutes have passed (`--deals` / `--tables` = batch size).
- **`--param-bot NAME=FILE`**: adds a modular bot with the parameters in FILE (e.g. a tuned champion).
- **`--memory hand`**: a fresh bot every hand, for contests whose bots keep no state.

Output per bot: score (bb/100 heads-up, points per table in tournaments; fair share = 100 / 8 = 12.5) with a 95% CI computed per opponent and combined, hands, decisions per hand, median and p99 decision time, ms per hand, illegal actions, exceptions, and a speed verdict.

## Variants and formats

| Variant | Rules | Based on |
|---|---|---|
| `nlhe` | No-limit Hold'em, 400 chips (200 bb), blinds 1/2 | MIT Pokerbots base game |
| `shortdeck` | 36 cards (6–A), flush beats full house, A-6-7-8-9 lowest straight; straight still beats trips | Common short-deck rules |
| `bounty` | Secret bounty rank per player; winning a pot with it in hand or on board collects 50% of each loser's contribution + 5 bb (capped by their stack) | MIT 2025 (as ported in aniketxdey/pokerbots) |
| `auction` | After the flop, sealed second-price bids for a 3rd hole card; ties both get one; bids are dead money in the pot | MIT 2024 engine |
| `toss` | 3 hole cards; 2-card flop; then each player discards one card face up onto the board, in post-flop order (heads-up: big blind first, as in MIT 2026; multiway: small blind first); then turn and river | MIT 2026 engine |
| `exposed` | invented: like nlhe, but each player's first hole card is dealt face up (`Observation::exposed`); a folded player's face-up card is a known dead card | invented (overnight variant test) |

Format `sng`: 8 players, 2,000 chips, blinds 10/20 ×1.5 every 25 hands, 200-hand cap, points 50/30/20 by place, ICM split at the cap (the No Limit 2026 format as reported by entrants; all of it is configurable).

## Bots

| Bot | What it is | Source |
|---|---|---|
| `mod` | Modular bot, `eq` core: Monte Carlo equity + pot odds, with modules `rules`, `auction`, `discard`, `bounty`, `icm`; `mod-noX` switches one off, `mod-none` all | Ours |
| `hybrid` | Modular bot, `hpi` core: the HPI 2025 winner's thresholds with our modules attached | Ours + HPI |
| `v1`, `v2` (+ `_gen0`) | Tuned champions of the two cohorts (and their starting versions), loaded from `tuning/` with `--param-bot` | Tuner |
| `bandit` | Picks tight / default / loose style of `mod` per hand by UCB1 on results | Ours |
| `gtow`, `gtow_fast` | GTO Wizard AI's MIT 2024 entry: real-time CFR on depth-limited subgames, range tracking. Full bot in `auction`; preflop only in `nlhe` (its postflop solver needs a 3-card hand); equity fallback elsewhere. 30 ms vs 4.5 ms per hand | [gtowizard-ai/mitpoker-2024](https://github.com/gtowizard-ai/mitpoker-2024), MIT licence, vendored with patches (see `third_party/gtowizard/PATCHES.md`) |
| `hpi1_mc` | HPI Showdown 2025 winner: Monte Carlo equity with fixed thresholds | [HPI-Poker/competition-2025-winners](https://github.com/HPI-Poker/competition-2025-winners) (no licence: private use only) |
| `hpi2_harry` | HPI 2025 2nd place: preflop ranges, bluffs, MC postflop | same |
| `hpi_blindbandit` | HPI sample opponent: all-in or fold preflop | same |
| `fh_shark`, `fh_aggressor`, `fh_mathematician` | Fullhouse Hackathon reference bots | uzlez/fullhouse-engine via aniketxdey/pokerbots, MIT |
| `mit_muscle` | MIT Pokerbots 2024 lecture reference bot | mitpokerbots, MIT |
| `neuron_50_70` | neuron_poker equity-threshold agent | dickreuter/neuron_poker, MIT |
| `equity100/1000`, `call`, `random`, `minraise`, `allin` | Baselines | Ours |

None of the HPI 2025 top 3 used CFR (the 3rd-place code is not in their repo), so GTO Wizard's bot is the CFR entry. The MIT 2017 CFR winner (Fro116/Pokerbots) was not ported: Java plus a 37 MB strategy for a different variant.

## Tuning cohorts: v1 (total bankroll) and v2 (instant run-off)

All of the modular bot's numbers live in a parameter file (`bots/modular.hpp` lists every key; `params/` has the two
starting points). `tune.py` improves them in two separate cohorts, each with its own champion and history:

| Cohort | Version | Starts from | Opponent pool | Promotion rule (all on fresh deals) |
|---|---|---|---|---|
| `tb` | v1 | `eq` core | hard bots + weak bots (a realistic field) | average gain vs the pool > 0 at 95%, and beats the current champion head-to-head |
| `iro` | v2 | `hpi` core | hard bots only | outlasts the champion in a bankroll instant run-off, gain > 0 at 95% against the opponents still in when the first of the two is eliminated, and beats the champion head-to-head |

Each step changes one parameter of one module (or the core) and tests it where it matters: core in nlhe and auction,
`auction` in auction, `bounty` in bounty, `discard` in toss, `exposed` (known cards in the equity model + `exposed_bluff`/`exposed_respect`) in exposed, `icm`/`multiway` in 8-max tournaments (points instead of bb).
Promotions are saved as `tuning/<cohort>/gen_XXX.cfg`; `log.csv` records every evaluation with its seed.

- Hand-edited modules: change the code or a parameter file, then gate it the same way:
  `./tune.py eval --cohort iro --cand my.cfg --variant nlhe,auction`.
- Runs resume where they stopped; delete `tuning/<cohort>/` to restart a cohort.
- `TUNE_EVAL_MIN` (default 1.5) sets minutes per candidate per variant: shorter = more candidates, noisier decisions.

## Writing a bot

Create `bots/<name>.cpp` (picked up automatically). `bots/common.hpp` has Monte Carlo equity that follows the game's deck and ranking, a preflop table, and helpers.

```cpp
#include "common.hpp"
namespace {
struct MyBot : Bot {
    std::mt19937_64 rng;
    void new_match(int, uint64_t seed) override { rng.seed(seed); }  // fresh bot per match and seating
    Action act(const Observation& o) override {
        if (o.find(ActType::Custom, BID)) return {ActType::Custom, 0, BID};          // auction
        if (o.find(ActType::Custom, DISCARD)) return {ActType::Custom, 0, DISCARD};           // toss: index
        EqQuery q = query_from(o);
        double eq = mc_equity(q, rng).eq;
        if (eq > 0.7) return raise_to(o, max_round_bet(o) + o.pot);                          // raise TO
        return eq * (o.pot + o.to_call()) >= o.to_call() ? Action{ActType::Call} : check_fold(o);
    }
};
const bool reg = (bot_registry()["mybot"] = [] { return std::make_unique<MyBot>(); }, true);
}
```

Illegal actions and exceptions become check if free, else fold, and are counted. `o.history` amounts are normalized (chips actually called).

## Speed budget

Heads-up: 100 teams round robin, 1,000 hands per pair, 48 Euler cores for 1 hour at 50% efficiency → about 17 ms per hand for both bots on the cluster → **about 5 ms per hand per bot on a laptop** (÷2, ÷1.7 for Euler's 2.3 GHz cores). Change with `--teams --cores --hours --efficiency --contest-hands --slowdown`. Tournaments: p99 decision time against `--decision-ms` (default 1 ms, the No Limit limit). Timing is wall-clock: for budget checks run with `--threads` ≤ physical cores.

## Assumptions and simplifications

- Heads-up stacks reset every hand; seat 0 posts the small blind (button heads-up).
- A raise is capped at what the deepest other live player can call (as in the MIT engine).
- Bounty: paid once per hand per winner (half the chips won from each beaten player + a 5 bb flat bonus split
  across them), capped by the loser's chips behind; also paid on uncontested pots.
- A short all-in raise does not reopen betting. Two short all-ins that together make a full raise don't reopen it either (real rules would).
- Bounty ranks are drawn per hand (MIT 2025 kept them for 25 hands) and pay on any pot win, including uncontested ones.
- All live hands are shown at showdown (no mucking).
- Decision time is measured, not enforced; a segfaulting bot ends the run (bots run in-process).
- Bots must not share mutable globals: matches run on parallel threads.

## MIT 2017 discard hold'em and the 2017 winner (`--variant discard17`, bot `fro116`)

Heads-up, 200 chips, blinds 1/2; after the flop and after the turn each player may swap one hole card for a hidden
new card (Custom action `DRAW`: 0 keep, k swap card k). `fro116` is a C++ port of the 2017 winning bot
(github.com/Fro116/Pokerbots, CFR strategy + precomputed tables; no licence: private use only). `make` unpacks its
tables to data/fro116 (~250 MB). Bots without their own DRAW logic get a shared Monte Carlo default from the arena;
the modular bots have a `draw` module (`draw_margin`, `draw_samples`). `./target_run.sh fro` (or start_fro.bat) tunes
v4 to beat it head-to-head; `./target_run.sh gtow` does the same for GTO Wizard in auction (v3).

## Splitting runs across machines

`arena --shard K/N` plays only the round-robin pairings with index % N == K and writes `<csv>_pairs_long.csv` with raw
sums; `tools/merge_shards.py` merges any number of shards. Euler job scripts for teammates: see euler/README.md.

## PSRO (Policy-Space Response Oracles)

`./psro_run.sh VARIANT [MINUTES] [THREADS] [ITERATIONS]` (or start_psro.bat, or `sbatch euler/psro.sbatch`):
round robin of the pool -> `tools/nash.py` solves the zero-sum meta-game (LP) for the Nash mix -> the `psro` tuning
cohort trains a best response (score = paired gain over the champion against each bot in the mix, weighted by the mix)
-> the new bot (`psro<k>`) plays the pool and joins it -> repeat. Report: `results/psro_<variant>_<time>/report.md`.
`tools/merge_shards.py` also prints each bot's Nash weight.
