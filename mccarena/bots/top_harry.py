"""HPI 2025 runner-up ('Harry') style in Python: starting-hand ranges with jitter, slow-plays and 3-bets with premium
hands, bluff-raises some trash, post-flop bets that grow by street and actions randomized by hand strength."""
import random

import mcc


class Bot:
    def __init__(self):
        self.rng = random.Random(27)
        self.bluffing = False
        self.hand = None

    def seesaw(self, state):
        return "high" if mcc.equity(state["hole"], state["board"], sims=200) > 0.5 else "low"

    def act(self, state):
        if state["hand"] != self.hand:
            self.hand, self.bluffing = state["hand"], False
        legal, hole, board, r = state["legal"], state["hole"], state["board"], self.rng.random
        if "my_side" in state and state["my_side"] != state["opp_side"]:
            return {"action": "call"} if "call" in legal else {"action": "check"}

        def raise_to(x):
            if "raise" not in legal:
                return {"action": "check"} if "check" in legal else {"action": "call"}
            return {"action": "raise", "amount": max(state["min_raise"], min(state["max_raise"], int(round(x))))}

        to_call, pot = state["to_call"], state["pot"]
        if not board:
            s = mcc.preflop_strength(hole) + self.rng.uniform(-0.02, 0.02)
            if s >= 0.62:                                   # premium
                if to_call > 1:
                    return raise_to(state["opp_street_bet"] * self.rng.choice((3, 4)))
                if r() < 0.5:
                    return {"action": "call"} if "call" in legal else {"action": "check"}
                return raise_to(state["min_raise"] * self.rng.choice((2, 2.5)))
            if s >= 0.42:                                   # medium: limp / call cheaply
                if to_call == 0:
                    return {"action": "check"}
                return {"action": "call"} if s > mcc.pot_odds(to_call, pot) + 0.1 else {"action": "fold"}
            if to_call <= 1 and r() < 0.3:                  # trash: occasional bluff-raise, then keep firing
                self.bluffing = True
                return raise_to(state["min_raise"])
            return {"action": "check"} if to_call == 0 else {"action": "fold"}
        s = mcc.equity(hole, board, sims=250)
        if "my_side" in state and state["my_side"] == "low":
            s = 1.0 - s
        frac = {3: 0.3, 4: 0.8, 5: 1.0}[len(board)]
        if to_call == 0:
            if self.bluffing or r() < s:
                return raise_to(state["my_street_bet"] + frac * pot)
            return {"action": "check"}
        if self.bluffing or s > mcc.pot_odds(to_call, pot):
            if self.bluffing or (s > 0.5 and r() < s):
                return raise_to(state["opp_street_bet"] + pot)
            return {"action": "call"}
        return {"action": "fold"}
