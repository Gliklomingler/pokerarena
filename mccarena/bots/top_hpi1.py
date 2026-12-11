"""HPI 2025 winner ('Der Graph von Monte Carlo') logic in Python: equity thresholds, open 2.5 bb with equity
> 0.45, bet >= 0.55 (2/3, 1x, 2x of what it has in), never re-raises, call if equity - 0.001/chip >= 0.5.
Seesaw: example rule for the call; calls (never folds) when the calls differ."""
import mcc


class Bot:
    def seesaw(self, state):
        return "high" if mcc.equity(state["hole"], state["board"], sims=200) > 0.5 else "low"

    def act(self, state):
        legal, hole, board = state["legal"], state["hole"], state["board"]
        if "my_side" in state and state["my_side"] != state["opp_side"]:
            return {"action": "call"} if "call" in legal else {"action": "check"}
        eq = mcc.preflop_strength(hole) if not board else mcc.equity(hole, board, sims=300)
        if "my_side" in state and state["my_side"] == "low":
            eq = 1.0 - eq
        pip = 100 - state["my_stack"]
        opp_pip = 100 - state["opp_stack"]

        def raise_to(x):
            if "raise" not in legal:
                return {"action": "check"} if "check" in legal else {"action": "call"}
            return {"action": "raise", "amount": max(state["min_raise"], min(state["max_raise"], int(round(x))))}

        if not board and pip == 1 and "raise" in legal and eq > 0.45:
            return raise_to(5)
        if state["to_call"] == 0:
            if "raise" in legal and eq >= 0.55:
                wish = 1.67 * pip
                if eq >= 0.60:
                    wish = 2 * pip
                if eq >= 0.70:
                    wish = 3 * pip
                return raise_to(wish - pip)
            return {"action": "check"}
        if eq - 0.001 * (opp_pip - pip) >= 0.5:
            return {"action": "call"}
        return {"action": "fold"}
