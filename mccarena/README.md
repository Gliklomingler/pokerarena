# mccarena: PSRO + portfolio testing for the MCC rounds (Python, contest bot format)

Any file you would submit to MCC (`class Bot` with `act`, optionally `pick`, hooks) runs here unchanged.
Python 3.9+, standard library only. Run everything from the repo root (`pokerarena/`).

## What is here
| File | Purpose |
|---|---|
| `engine.py` | The round rules: blinds 1/2, 100 chips, min-raise rule, faults (illegal / >100 ms / bank of 15 ms per deal + 500 ms), duplicate matches (same deals, seats and cards swapped, bots restarted), all-in hands scored by the average over the remaining boards, result 25/n·Σd bb/100 |
| `variants.py` | Round rules: `plain`, `bazaar` (round 1), `seesaw` (round 2). A new round = a new class here |
| `shim/mcc.py` | Stand-in for the platform's `mcc` module (equity, preflop_strength, pot_odds) |
| `bots/` | The pool. One file per bot; the file name is the bot's name |
| `matrix.py` | Plays every pair that has fewer than `--target` deals (only the missing ones), in parallel |
| `report.py` | Field score (average vs everyone, each capped at ±150 like the contest), **Nash mix**, result vs the mix, faults, speed |
| `tune.py` | **Best response**: tunes a template bot against the Nash mix + field and writes `bots/<out>.py` |
| `paired.py` | Compares versions of a bot on the same deals (e.g. `python3 paired.py live,live_sv_wc lag,v2s,top_shover`) |
| `psro.py` | The PSRO loop on one laptop: matrix → Nash → best response → add → repeat |
| `sync.py` | Team sync: git pull → play your share of missing matches → push → report |

Round 2 (Seesaw): run everything with `--variant seesaw`. `v2s` is the submission candidate: v2 + a high/low call
that models the opponent's call (the example rule, adjusted to how often this opponent actually says high), river
betting against the hands that made the same call, and, when the calls differ, all-in (a showdown would be split, so
calling cannot lose and a fold by the opponent wins the pot). `example2` is the round's example bot.

Starting pool: `v2` (our promoted Bazaar bot), `template` (= v2 with tunable PARAMS), `lag`, `tag`, `loosecall`,
`portfolio` (template + safe opponent modelling), `nopick`, `middle` (a strong third-party-style bot), the round's
`example` bot, and archetypes `station`, `maniac`, `nit`, `randombot`.

## Team workflow (every ~15 minutes)
1. Once: `git clone https://github.com/Gliklomingler/pokerarena && cd pokerarena`, and set your name:
   `export MCC_NAME=tony` (PowerShell: `$env:MCC_NAME="tony"`).
2. Write bots as new files `mccarena/bots/<yourname>_<idea>.py`. Never edit someone else's bot: copy it to a new
   name (a changed file gets a new fingerprint and its old results stop counting).
3. Every 15 minutes each laptop runs, with its own number K of N laptops:
   `python -m mccarena.sync --variant bazaar --shard K/N --minutes 10`
   (or once with `--loop 15`). It pulls everyone's bots and results, plays its share of the missing pairs, pushes,
   and prints the report. Result files are named after your machine, so pushes never conflict.
4. Read the report: the **field score** is what the contest rewards (average vs everyone, capped). The **Nash
   weight** shows which bots nothing in the pool beats; a new bot is worth keeping if it beats the Nash mix.
5. Best responses: `python -m mccarena.tune --variant bazaar --base template --out <yourname>_br1 --minutes 20`
   (or a hand-written counter to the bots with Nash weight). It appears in everyone's pool at the next sync.
6. To promote on MCC: pick the bot with the best field score whose result vs the Nash mix is not negative, check
   faults = 0 and ms/deal well under 15, paste its file.

One laptop alone: `python -m mccarena.psro --variant bazaar --name tony --iterations 3 --minutes 20`.

## Noise
A pair with 200 deals has roughly ±35 bb/100 (95%) on the field score; use `--target 1000` for decisions.
`tune.py` compares the candidate and the champion on the same deals, which is much more precise.

## Portfolio (safe opponent modelling)
`portfolio` keeps v2 as its blueprint and tracks, within the half, how often the opponent folds to our post-flop
bets and how often it raises. Only when a 90% interval clears a threshold does it move toward an exploit
(bluff more vs over-folders, value-bet thinner and bigger vs calling stations, call lighter vs maniacs, respect
bets from passive players), and only by a share that grows with the number of observations (`p_n0`).
Memory is wiped between the two halves of a match, as on the platform.

## Limits
- `shim/mcc.py` follows the documented meaning of the platform functions; its exact numbers may differ.
- Timing is measured in-process on your laptop; use `--time-scale 2` to be stricter if the platform is slower.
