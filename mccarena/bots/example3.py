"""Round 3 (Gavel) example bot from the round rules."""
import mcc


class Bot:
    def gavel(self, state):
        hole, board, lots = state["hole"], state["board"], state["lots"]
        values = []
        for lot in lots:
            others = [card for card in lots if card != lot]
            with_lot = board + [lot]
            values.append(
                mcc.equity(hole, with_lot, sims=100, dead=others)
            )
        best = max(range(3), key=lambda i: values[i])
        gain = values[best] - sum(values) / 3
        return [int(gain * state["pot"] / 2), best]

    def act(self, state):
        board = state["board"]
        if len(board) == 4 and "river" in state:
            board = board + [state["river"]]
        lots = state.get("lots", [])
        dead = [card for card in lots if card not in board]
        strength = mcc.equity(state["hole"], board, sims=200, dead=dead)
        if "raise" in state["legal"] and strength > 0.7:
            return {"action": "raise", "amount": state["min_raise"]}
        if state["to_call"] == 0:
            return {"action": "check"}
        if strength > mcc.pot_odds(state["to_call"], state["pot"]):
            return {"action": "call"}
        return {"action": "fold"}
