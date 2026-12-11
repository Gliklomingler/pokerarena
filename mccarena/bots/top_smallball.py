"""Small-ball aggressor (the style of the featured hands of strong teams): raises to 2.5 bb with a wide range,
small continuation bets (1/3 pot) with most hands, big river bets and all-in raises with strong hands only.
Seesaw: example rule, shoves when the calls differ."""
import random

import mcc


class Bot:
    def __init__(self):
        self.rng = random.Random(11)

    def seesaw(self, state):
        return "high" if mcc.equity(state["hole"], state["board"], sims=200) > 0.5 else "low"

    def act(self, state):
        legal, hole, board = state["legal"], state["hole"], state["board"]

        def raise_to(x):
            if "raise" not in legal:
                return {"action": "check"} if "check" in legal else {"action": "call"}
            return {"action": "raise", "amount": max(state["min_raise"], min(state["max_raise"], int(round(x))))}

        if "my_side" in state and state["my_side"] != state["opp_side"]:
            if "raise" in legal:
                return raise_to(state["max_raise"])
            return {"action": "call"} if "call" in legal else {"action": "check"}
        to_call, pot = state["to_call"], state["pot"]
        if not board:
            s = mcc.preflop_strength(hole)
            if to_call <= 1 and "raise" in legal and s >= 0.42:
                return raise_to(5)
            if to_call == 0:
                return raise_to(8) if s >= 0.6 else {"action": "check"}
            if s >= 0.66 and state["opp_street_bet"] <= 12:
                return raise_to(state["opp_street_bet"] * 3)
            return {"action": "call"} if s >= 0.45 or (to_call <= 3 and s >= 0.38) else {"action": "fold"}
        s = mcc.equity(hole, board, sims=250)
        if "my_side" in state and state["my_side"] == "low":
            s = 1.0 - s
        river = len(board) == 5
        if to_call == 0:
            if river:
                if s >= 0.72:
                    return raise_to(state["my_street_bet"] + pot)
                if s < 0.25 and self.rng.random() < 0.25:
                    return raise_to(state["my_street_bet"] + pot)
                return {"action": "check"}
            if s >= 0.45 or self.rng.random() < 0.35:
                return raise_to(state["my_street_bet"] + max(2, pot / 3))
            return {"action": "check"}
        if s >= 0.85 and "raise" in legal:
            return raise_to(state["max_raise"])
        return {"action": "call"} if s > mcc.pot_odds(to_call, pot) + 0.03 else {"action": "fold"}
