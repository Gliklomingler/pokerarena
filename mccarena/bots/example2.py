"""The example bot of round 2 (Seesaw), from the round page."""
import mcc


class Bot:
    def seesaw(self, state):
        strength = mcc.equity(state["hole"], state["board"], sims=200)
        return "high" if strength > 0.5 else "low"

    def act(self, state):
        strength = mcc.equity(state["hole"], state["board"], sims=200)
        if "my_side" in state:
            if state["my_side"] != state["opp_side"]:
                free = state["to_call"] == 0
                return {"action": "check" if free else "call"}
            if state["my_side"] == "low":
                strength = 1.0 - strength
        if "raise" in state["legal"] and strength > 0.7:
            return {"action": "raise", "amount": state["min_raise"]}
        if state["to_call"] == 0:
            return {"action": "check"}
        if strength > mcc.pot_odds(state["to_call"], state["pot"]):
            return {"action": "call"}
        return {"action": "fold"}
