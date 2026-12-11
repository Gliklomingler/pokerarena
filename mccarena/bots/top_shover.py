"""Archetype of the 'all-in' teams near the top of the leaderboard (ALL IN CUH, allin.exe, Team AllIn):
push/fold before the flop with 50 big blinds, shove strong hands after it, never fold when the seesaw calls differ."""
import mcc


class Bot:
    def seesaw(self, state):
        return "high" if mcc.equity(state["hole"], state["board"], sims=150) > 0.5 else "low"

    def act(self, state):
        legal, hole, board = state["legal"], state["hole"], state["board"]
        shove = {"action": "raise", "amount": state.get("max_raise", 0)} if "raise" in legal else None
        if "my_side" in state and state["my_side"] != state["opp_side"]:
            return shove or ({"action": "call"} if "call" in legal else {"action": "check"})
        if not board:
            s = mcc.preflop_strength(hole)
            if state["to_call"] <= 1:                      # first in (button) or big blind option
                if s >= 0.55 and shove:
                    return shove
                return {"action": "check"} if "check" in legal else {"action": "fold"}
            if state["to_call"] >= state["my_stack"] or not shove:   # facing a shove
                return {"action": "call"} if s >= 0.60 else {"action": "fold"}
            if s >= 0.55:
                return shove
            return {"action": "fold"}
        s = mcc.equity(hole, board, sims=150)
        if "my_side" in state and state["my_side"] == "low":
            s = 1.0 - s
        if s >= 0.68 and shove:
            return shove
        if state["to_call"] == 0:
            return {"action": "check"}
        return {"action": "call"} if s > mcc.pot_odds(state["to_call"], state["pot"]) + 0.05 else {"action": "fold"}
