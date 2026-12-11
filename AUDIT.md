# Audit guide (for Fable and Neon)

What changed since the first audit (which covered the heads-up NLHE engine only), where the risk is, and what to check.
Run `make check` first: unit tests plus a parameter-file round trip.

## Changes since the first audit

| Area | Change | Files |
|---|---|---|
| Review fixes (Gemini) | Fresh bots per seat rotation (no bot sees a deal twice); fallback = check if free, else fold; history stores chips actually called; stratified CIs (per opponent); multi-way tie split; portable popcount; int64 counters | `arena.hpp`, `game.hpp`, `arena.cpp`, `cards.hpp` |
| Short all-ins | A short all-in no longer reopens betting: players who already acted may only call or fold | `holdem.hpp` `apply`, `legal_actions` |
| Raise cap | A raise is capped at what the deepest other live player can call (MIT engine rule). Before this, GTO Wizard's capped raises were illegal for us: 666 illegal actions in one run, now 0 | `holdem.hpp` `legal_actions` |
| Variants | Short deck (evaluator mode), bounty, auction (auction payments are dead money in the main pot), toss (discard onto the board) | `cards.hpp`, `holdem.hpp` |
| Tournaments | 8-max sit-and-go runner: carried-over stacks, rising blinds, bust order, ICM at the hand cap | `arena.hpp` `play_sng`, `game.hpp` `icm` |
| Bots | Ports of HPI 2025 #1/#2 and reference bots; GTO Wizard's CFR bot vendored with an adapter | `bots/ports.cpp`, `bots/gtowizard.cpp`, `third_party/gtowizard/PATCHES.md` |
| Modular bot | Two cores (`eq`, `hpi`), five modules, every number in `ModParams`; bounty module now also counts opponents' (unknown) bounties | `bots/modular.*`, `bots/common.hpp` |
| Tuning | Two cohorts: `tb` (v1, total bankroll) and `iro` (v2, instant run-off), promotion against a pool and the previous champion | `tune.py`, `train.sh` |
| Reporting | Four scores per round robin: total bankroll, instant run-off place, matches won, vs strong bots | `summarize.py` |

## Second audit (Neon, Sol): resolutions

| Finding | Resolution | Regression check |
|---|---|---|
| Bounty module counted folding as free (Neon 1) | `bounty_eq` compares calling with folding (folding also pays an opponent's bounty) | ablation in report |
| Bounty flat bonus once per side pot (Neon 2) | Bounties computed once per hand from chips won per (winner, loser) | `test_audit_regressions` |
| NaN from rounding in variance (Neon 3) | variance clamped at 0 | – |
| HPI core ignored bounties preflop (Neon 4, Sol 8) | preflop table skipped when a bounty is live | – |
| Toss Monte Carlo drew impossible cards (Sol 1) | `Observation::discard_pending`; pending discards counted once | toss 3-way test (8 unknown cards) |
| CLI crashes / silent bad configs (Sol 2) | argument validation with messages | manual: Sol's five cases |
| Malformed or out-of-range parameters (Sol 3) | strict parsing, ranges per key, bids clamped to the stack | `make check` |
| Zero-blind auction lost dead money (Sol 4) | dead money always forms the main pot | `test_audit_regressions` |
| Multiway toss discard order (Sol 5) | documented: post-flop order (SB first multiway, BB first heads-up) | – |
| Run-off stage chosen from the same data (Sol 6) | stage chosen from the previous evaluation's champion results + cached pool | – |
| Run-off SNG pool (Sol 7) | iro tournaments use hard bots only | – |
| Bounty ties ignored later opponents (Sol 9) | tie ORs the hit flag | – |
| Study time weights (Sol 10) | weight added per cohort present | – |
| No speed/illegal gate in tuner (Neon) | candidates over budget or with illegal actions/exceptions are never promoted | – |
| Near-clone double weighting in run-off (Neon) | separate run-offs for candidate and champion | – |
| Step size never reset (Neon) | reset after each promotion | – |
| Minor: PATCHES.md, discard in round 0 seat order, bandit reset, file handles, `vs strong` asymmetry | fixed | – |

Not changed: `gtow_fast` speed is hardware-dependent and reported in the Health section (Sol 11).

## Highest-risk code: please check these first

1. **`Holdem::settle` / `start_phases` / `apply_phase`** (`holdem.hpp`): phase transitions with auction and discard,
   including hands where players are all-in before the phase, or fold during it. Discards from players who fold later stay on the board.
2. **`Holdem::finish`**: side pots with dead money (auction) and bounty transfers (capped by the loser's chips behind).
   Tests check conservation and stack bounds, but not that the bounty amounts match MIT 2025 exactly (our rule is an approximation).
3. **`bots/gtowizard.cpp` `sync`**: replays our history into GTO Wizard's state machine (board updates, auction result
   message, "no auction" switch for plain NLHE). A desync shows up as illegal actions: the report's Health section lists them.
4. **`tune.py` `evaluate`**: the promotion rules. In particular the instant run-off logic: the matrix is assembled
   from a cached pool-vs-pool run plus the candidate's and champion's paired results. Check signs (`M[o][cand] = -M[cand][o]`
   relies on duplicate matches being zero-sum) and the "decisive stage" choice.
5. **`play_sng`**: bust ordering for simultaneous busts, button movement over busted seats, ICM for the survivors at the cap.

## Statistical caveats to judge

- Each promotion needs a 95% one-sided-ish test to pass, but the tuner runs many tests: a few false promotions per
  long run are expected. The head-to-head requirement against the previous champion and the `self_*` checks in the
  report (champion vs gen 0) are the guard against drifting.
- Bots that play identically produce identical results on the same deals (e.g. `mod` vs `mod-none` in nlhe = exactly 0).
  Near-identical bots can still swap instant run-off places by noise (seen: `v2` vs `v2_gen0`, identical parameters, ranks 1 and 3).
- Timing is wall-clock with all threads busy; budget verdicts are conservative on a loaded machine.

## Known simplifications (deliberate)

Bounty ranks are drawn per hand (MIT 2025 kept them 25 hands); two short all-ins that add up to a full raise don't
reopen betting; all live hands are shown at showdown; decision time is measured, not enforced; bots run in-process
(a segfault ends the run); the HPI ports may only be used privately (their repo has no licence).
