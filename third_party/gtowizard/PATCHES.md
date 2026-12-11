# Vendored GTO Wizard AI MIT Pokerbots 2024 bot

Source: https://github.com/gtowizard-ai/mitpoker-2024 (MIT licence, see LICENSE), `csrc/src` without tests,
`main.cpp` and `runner.h`; bundled `fmt` and `pdqsort` headers from `csrc/libs`.

Changes for pokerarena:
- `fmt::print(` replaced by the no-op `gtow_log(` in main_bot.cpp, cfr.cpp, auction.cpp (no per-action logging).
- `definitions.h`: adds `gtow_log` and `thread_local bool g_auction_enabled` (default true; the adapter does not
  change it: in variants without an auction it switches the auction off per hand with `drop_auction()` instead).
- `states.cpp`: the auction after the preflop happens only if `g_auction_enabled`.
- `main_bot.cpp/.h`: fixed RNG seed plus `seed()` instead of `std::random_device`, so matches are reproducible.
The adapter that drives it from pokerarena observations is `bots/gtowizard.cpp`.
- equity_third_card.h: the table is loaded once per process (static) instead of per bot; data file in pokerarena/data/.
