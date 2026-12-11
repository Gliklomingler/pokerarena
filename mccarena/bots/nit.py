"""Archetype: nit. Plays only strong hands, bets them, folds everything else to pressure."""
import mcc


class Bot:
    def pick(self, state):
        mine, market = state["hole"][0], state["market"]
        return max(range(3), key=lambda i: mcc.preflop_strength([mine, market[i]]))

    def act(self, state):
        hole, board, legal = state["hole"], state["board"], state["legal"]
        if board:
            dead = [c for c in state.get("market", []) if c not in hole]
            s = mcc.equity(hole, board, sims=150, dead=dead)
        else:
            s = mcc.preflop_strength(hole)
        strong = 0.66 if not board else 0.72
        if s > strong and "raise" in legal:
            amt = state["opp_street_bet"] + 0.75 * (state["pot"] + state["to_call"])
            return {"action": "raise", "amount": max(state["min_raise"], min(state["max_raise"], int(amt)))}
        if state["to_call"] == 0:
            return {"action": "check"}
        if s > 0.6 or (state["to_call"] <= 1 and s > 0.5):
            return {"action": "call"}
        return {"action": "fold"}
