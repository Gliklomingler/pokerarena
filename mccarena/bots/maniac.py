"""Archetype: hyper-aggressive. Raises or bets about pot most of the time, rarely folds."""
import random

import mcc


class Bot:
    def __init__(self):
        self.rng = random.Random(7)

    def pick(self, state):
        return self.rng.randrange(3)

    def act(self, state):
        legal = state["legal"]
        if "raise" in legal and self.rng.random() < 0.65:
            amt = state["opp_street_bet"] + state["pot"] + state["to_call"]
            return {"action": "raise", "amount": max(state["min_raise"], min(state["max_raise"], int(amt)))}
        if state["to_call"] == 0:
            return {"action": "check"}
        if self.rng.random() < 0.85:
            return {"action": "call"}
        return {"action": "fold"}
