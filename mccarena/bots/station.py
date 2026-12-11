"""Archetype: calling station. Never folds a pair or better, calls almost everything, never bets."""
import mcc


class Bot:
    def pick(self, state):
        mine, market = state["hole"][0], state["market"]
        return max(range(3), key=lambda i: mcc.preflop_strength([mine, market[i]]))

    def act(self, state):
        if state["to_call"] == 0:
            return {"action": "check"}
        if state["board"]:
            dead = [c for c in state.get("market", []) if c not in state["hole"]]
            s = mcc.equity(state["hole"], state["board"], sims=60, dead=dead)
            if s < 0.2 and state["to_call"] > state["pot"] * 0.8:
                return {"action": "fold"}
        return {"action": "call"}
