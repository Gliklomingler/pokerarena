# MIT Pokerbots 2017 winner (Kundan Chintamaneni), vendored data

Source: https://github.com/Fro116/Pokerbots (no licence file: private use only, do not redistribute).
- `data.zip`: the bot's precomputed tables and CFR strategy (player/javabot_1/data.zip). `make` unpacks it to data/fro116/.
- `report.pdf`: the author's strategy report.
The C++ port of player/javabot_1/src/pokerbots/player/Player.java is bots/fro116.cpp (registered as `fro116`).
Game: MIT 2017 discard hold'em, heads-up, 200 chips, blinds 1/2; after the flop and after the turn each player may
swap one hole card for a hidden new card from the deck. In pokerarena: `--variant discard17`.
