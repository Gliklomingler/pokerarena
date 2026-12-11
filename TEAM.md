# pokerarena in one page (for teammates)

**What it is.** A C++ simulator to test poker bots before the contest.

- **Engine:** one generic hold'em engine with the variants we expect or have seen: no-limit, short deck, bounty,
  auction (MIT 2024), toss, discard hold'em (MIT 2017) and an invented "exposed" variant; any number of players.
- **Sparring partners:** strong public bots ported to C++: GTO Wizard's MIT 2024 bot, the MIT 2017 winner, the top 2
  of HPI 2025, and reference bots. Our own bot is modular: a core (equity vs pot odds) plus one module per rule
  (auction bidding, discards, bounty, tournament play, ...).
- **Testing:** duplicate matches (same cards, seats swapped) for low noise; scored by total bankroll, instant run-off
  and results vs strong bots, with speed and illegal-move checks.
- **Tuning:** automatic tuners adjust module settings. v1 = max bankroll, v2 = survive the run-off vs strong bots
  (best all-round), v3/v4 = trained to beat GTO Wizard / the 2017 winner. PSRO (`psro_run.sh`) builds a Nash mix of
  the whole pool and trains a best response to it, round after round.
- **Contest day:** implement the variant's rules so the shared equity code models them (that is where most of the gain
  is), then tune and run round robins on Euler, split across our accounts: see euler/README.md.

**Quick start (WSL or Euler):** `make check`, then e.g.
`./arena --variant nlhe --bots mod,hybrid,hpi1_mc,neuron_50_70 --minutes 2`.
