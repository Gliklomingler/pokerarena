"""Archetype: random legal actions (a sanity floor)."""
import random


class Bot:
    def __init__(self):
        self.rng = random.Random(3)

    def pick(self, state):
        return self.rng.randrange(3)

    def act(self, state):
        a = self.rng.choice(state["legal"])
        if a == "raise":
            return {"action": "raise", "amount": self.rng.randint(state["min_raise"], state["max_raise"])}
        return {"action": a}
