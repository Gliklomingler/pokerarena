# Overnight loop notes

Each loop: ~2 h of runs on the WSL runner (16 threads), then review -> module edits -> next runs.

## Loop 1 (2026-12-10 23:43, `train 115`)

- Code: v4 (all Neon/Sol audit fixes, see AUDIT.md). Cohorts start fresh: v1 (tb) from `params/base_eq.cfg`, v2 (iro) from `params/base_hpi.cfg`.
- Run: 46 min tb, 46 min iro, 23 min study (round robins, ablations, tournaments, self-checks).
- Questions: does the fixed bounty module now help in both cohorts? Does v2 find any promotion over the HPI core? Is gtow_fast inside budget on 16 threads?

### Loop 1 results (reviewed 2026-12-11 01:45)

- tb (v1): 30 evaluations, 4 promotions. raise_pot 1 -> 1.25 -> 1.5 -> 1.75 (each +40..+110 bb/100 vs pool, +85..+150 h2h); bounty_weight 1 -> 0.75.
  v1 vs v1_gen0 vs hard bots: nlhe +115 ±8, auction +124 ±8, but toss -29 ±23; v1 sng 11.5 pts vs gen0 12.4. v1 wins total bankroll in all 5 variants.
- iro (v2): 27 evaluations, 1 promotion (bounty_weight 0.75, v2 now wins the bounty run-off). Core moves fail on the auction stage vs gtow_fast
  (hpi_penalty 0.0025: nlhe stage +2.1 ±0.6 but auction -31 ±12). v2 loses -67 bb/100 to gtow_fast in auction (v1 only -13).
  Run-off winners: nlhe v2_gen0, auction gtow_fast, bounty v2, shortdeck hpi1_mc, toss hybrid; v2/hybrid/hpi1_mc within noise of each other.
- Health: all bots in budget, no illegal actions. Modules: auction +591, shortdeck +391, toss discard +229, ICM +3.2 pts; bounty still -35 at weight 1 (tuners move it down).

### Loop 2 changes

1. hpi core gets sizing knobs (`hpi_size` scales postflop bets, `hpi_open_bb` preflop open; defaults 1 and 2 = unchanged). Sizing was v1's
   biggest lever and the HPI core had none. Quick check: hpi_size 1.5 + open 2.5 bb = +76 ±35 vs the hard pool (tiny sample).
2. tune.py guard variants: core moves must also be not significantly worse in toss and sng (pool diff + ci > 0), checked after the main variants pass.
3. Next run: `tune iro 55`, `tune tb 40`, `study 20` (~2 h). Questions: does v2 find a better sizing? Does the guard stop v1's toss/sng drift?

### Loop 2 results (reviewed 2026-12-11 03:55)

- tb (v1): 3 promotions: bounty_weight 0.75 -> 0.5; raise_pot 1.75 -> 2.0 -> 2.25 (guards passed: toss -4.5 ±11, -0.8 ±11; sng +0.1 ±0.3).
  v1 vs v1_gen0 vs hard bots: nlhe +152 ±9, auction +188 ±9, toss -103 ±30 (worse; the guards measured against the tb pool incl. weak bots
  and the per-step losses accumulated). v1 sng 11.1 pts (gen0 12.4).
- iro (v2): 0 promotions. hpi_size 1 -> 1.25: nlhe pool +46 ±3, h2h +4.1, stage +4.2 ±1.8 (passes) but auction h2h -0.5 / stage -6.6 ±12.7
  (fails); hpi_size 1.125 likewise; hpi_size 0.75 clearly worse (-49). hpi_open_bb 2.5: pool +19 but h2h -2.9. The auction stage vs gtow_fast
  has a +-12 CI and blocks real nlhe gains.
- v2 = 1st in sng (22.4 pts), bounty run-off winner; auction run-off flips between gtow_fast / mit_muscle (noise among the top).

### Loop 3 changes

1. Core groups (core_eq, core_hpi) are measured on nlhe only; auction, toss and sng are guards (must not be significantly worse).
2. Guards always use the hard bots only (both cohorts), so wins against weak bots can't hide losses against strong ones.
3. Known open issue: v1's raise_pot 2.25 costs -103 in toss vs hard bots; the guard stops it getting worse but won't undo it.
   For the contest this matters less (one variant, tuned on the day), but per-variant overrides would fix it.
4. Next run: `tune iro 50`, `tune tb 45`, `study 20`. Expect hpi_size ~1.25 to promote for v2.

### Loop 3 results (reviewed 2026-12-11 06:00)

- iro (v2): 2 promotions with the new rules: samples 300 -> 600 (gen 2) and **hpi_size 1 -> 1.25** (gen 3: nlhe pool +46 ±3, h2h +3.8,
  stage +5.0 ±1.9; guards auction +20 ±4, toss +69 ±6, sng +1.8 ±0.7). v2 vs v2_gen0 vs hard bots: nlhe +28.5 ±2.7, auction +21.5 ±2.7,
  toss +90.7 ±9.9. v2 now wins the instant run-off in 4 of 5 variants (nlhe, bounty, shortdeck, toss) and the sit-and-go (22.8 pts).
- tb (v1): no promotion in loop 3 (raise_pot etc. stuck; the hard-bot guards hold). v1 still -102 in toss vs hard bots.
- Auction run-off winner in the study is mit_muscle: the run-off among the top bots in auction is unstable (all within noise).

## Variant test (2026-12-11 06:00)

Candidates (from lists of real variants + invented ones), with the engine cost:
- config only: Royal hold'em (20-card deck), Pineapple (3 cards, discard before flop), "big board" (6th board card, extra betting round).
- small engine change: **exposed** (invented: first hole card face up), ante/straddle structures, "double bounty".
- larger: Omaha (exactly 2 hole + 3 board; evaluator change), double board (split pot), hi-lo split, Irish (4 cards, discard 2 after flop).

Implemented: **exposed** (engine: `HoldemConfig::exposed`, `Observation::exposed`; equity model: `EqQuery::opp_known`, folded players'
face-up cards dead; module `exposed` with knobs `exposed_bluff` and `exposed_respect`; ablation bot `mod-noexposed`; test `test_exposed`;
tune group `exposed`; study runs rr_exposed, ablate_exposed and self checks). Time to implement and test: ~35 min.
First measurement: mod minus mod-noexposed = +139 ±23 bb/100 (using the face-up cards; the knobs start at 0).
Run: `tune iro 40 exposed`, `tune tb 40 exposed`, `study 30`.

### Variant loop results (reviewed 2026-12-11 08:05)

- Module value: mod minus mod-noexposed = +269 ±9 bb/100 (study, vs the full pool): using the face-up cards is the big win, and it
  needed no tuning (it falls out of the existing Monte Carlo equity once known cards are fixed).
- iro (v2): 26 evaluations, 2 promotions: exposed_respect 0 -> 0.0075 (06:22, 17 min after start) -> 0.015 (06:35). Effects tiny
  (+0.5 / +0.3 bb/100 vs pool). v2 wins the exposed run-off (1st of 18; +99 vs strong); v2 vs gen0 in exposed +27.5 ±2.9
  (mostly from loop 3's hpi_size, carried over).
- tb (v1): 27 evaluations, 0 promotions: exposed_respect > 0 helps h2h but loses vs the weak bots and vice versa (tb needs both).
  v1 vs gen0 in exposed +90 ±7 (from raise_pot), wins total bankroll in exposed.
- Tuner flaw found: a knob at a limit (exposed_bluff = 0) never halves its step (the -0.05 move clamps to the same value and is skipped),
  so it retried +0.05 nine times. Fix next: shrink the step when a move is clamped, or start knobs mid-range.
- Health: all bots in budget, no illegal actions.

## v2 vs GTO Wizard (prepared 2026-12-11 11:30, run with start_gtow.bat)

- Borrowed from GTO Wizard's auction.cpp (MIT licence) into the auction module, both off by default:
  `bid_geom` (geometric bid value (1/(1-g) - 1) * pot, GTO Wizard's formula; 0..1 blend with ours) and `bid_model`
  (heads-up opponent bid model: after 5 bids, push an always-all-in bidder to stack - 10, match a near-constant bid).
- New tuning cohort `gtow` (v3): starts from v2; a move is accepted only if v3-candidate beats the v3 champion head-to-head
  against gtow_fast in auction (paired, diff - ci > 0), and is not significantly worse against the other hard bots in auction
  (and for core keys also nlhe, toss, sng). Keys: bid_mult, bid_cap, bid_geom, bid_model + the hpi core keys.
- Tuner fix: a move clamped at a limit now counts as a failed move (the step halves), see the variant-loop note.
- Noise: gtow_fast is not deterministic (its CFR solve is time-budgeted), so even identical bots differ against it:
  smoke test on 2 cores: identical v2/v3 differed by -42 +-78 bb/100. On 16 threads with 2-min evaluations expect +-20..30.

## MIT 2017 winner (prepared 2026-12-11 12:20, run with start_fro.bat)

- Engine: `discard17` (MIT 2017 discard hold'em: 200 chips, blinds 1/2, optional hidden swap after flop and turn).
- Bot: `fro116`, a line-by-line C++ port of the 2017 winner's Player.java (CFR strategy + bucket tables, its off-tree
  translation and quirks kept). 0.8% of its strategy lookups miss (off-tree states; the Java bot takes the same error path).
  Quick check (2 cores, 1.5 min): fro116 is best in discard17 (+124 vs the field) and beats v2 by about 77 bb/100.
- Module: `draw` (Monte Carlo keep vs swap, knobs draw_margin, draw_samples): mod minus mod-nodraw +210 ±35 bb/100.
- Tuning cohort `fro` (v4): starts from v2, must beat fro116 head-to-head in discard17, guards vs the other hard bots.
- Fix: the arena's default draw for other bots is now deterministic per state (paired comparisons stay exact).
- Euler: arena --shard K/N + tools/merge_shards.py + euler/ job scripts for teammates.

## PSRO (2026-12-11 16:30)

- tools/nash.py: Nash mix of the zero-sum meta-game from any *_pairs_long.csv (exact LP, pure Python).
- tune.py cohort `psro`: best response to the mix (weighted paired gain over the champion vs the mix's bots).
- psro_run.sh: rr -> Nash -> best response (17% of the time, ~20 min of 120) -> new bot vs pool -> repeat (3x).
- Smoke test (discard17, 2 cores, 5 min): Nash mix = 100% fro116 (it beats all 10 others), so the best response is
  "beat the 2017 winner"; in nlhe the quick 6-bot test gave 100% hpi1_mc. Pure mixes mean our pools are mostly
  transitive; PSRO matters more once adaptive bots (bid_model, the 2017 winner's all-in detection) create cycles.
- Makefile `perms`: restores executable bits lost when archives are made on Windows (the Euler exit-126 problem).
