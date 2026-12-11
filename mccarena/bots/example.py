import mcc
class Bot:
    def pick(self, state):
        mine, market = state["hole"][0], state["market"]
        return max(range(3), key=lambda i: mcc.preflop_strength([mine, market[i]]))
    def act(self, state):
        hole, board = state["hole"], state["board"]
        if board:
            market = state.get("market", [])
            dead = [card for card in market if card not in hole]
            strength = mcc.equity(hole, board, sims=200, dead=dead)
        else:
            strength = mcc.preflop_strength(hole)
        if "raise" in state["legal"] and strength > 0.7:
            return {"action": "raise", "amount": state["min_raise"]}
        if state["to_call"] == 0:
            return {"action": "check"}
        if strength > mcc.pot_odds(state["to_call"], state["pot"]):
            return {"action": "call"}
        return {"action": "fold"}
