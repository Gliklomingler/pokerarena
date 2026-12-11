"""Round rules ("variants"). Each variant decides how cards are dealt, what happens before the betting, and which
extra fields bots see. Add a new round's rules here (copy Bazaar as a template) and register it in VARIANTS."""


class Plain:
    """Heads-up no-limit hold'em, as in the 'Plain' rules."""
    name = "plain"
    allin_ev = True  # all-in with cards to come is scored by the average over the remaining boards

    def before_betting(self, ctx, street_index, ask, pot):  # after the street's cards, before its betting
        pass

    def showdown(self, ctx, v0, v1):  # +1: role 0 wins, -1: role 1 wins, 0: split
        return (v0 > v1) - (v0 < v1)

    def deal(self, deck):
        return {"hole": [list(deck[0:2]), list(deck[2:4])], "board": list(deck[4:9]), "excluded": []}

    def start_hole(self, ctx, role):  # hole cards shown in on_hand_start
        return ctx["hole"][role]

    def start_extras(self, ctx, role):
        return {}

    def pre_betting(self, ctx, ask):  # ask(role, method, state, validate, default) -> answer
        pass

    def state_extras(self, ctx, role):
        return {}

    def end_extras(self, ctx, role):
        return {}


class Bazaar(Plain):
    """Round 1 'Bazaar': 1 private card each, 3 face-up market cards, simultaneous pick by index; a clash gives
    both a private card from the deck instead and all market cards are out of play."""
    name = "bazaar"

    def deal(self, deck):
        return {"private": [deck[0], deck[1]], "market": list(deck[2:5]), "extra": [deck[5], deck[6]],
                "board": list(deck[7:12]), "hole": [[deck[0]], [deck[1]]], "excluded": list(deck[2:5]),
                "picks": [0, 0], "clash": False}

    def start_extras(self, ctx, role):
        from cards import name
        return {"market": [name(c) for c in ctx["market"]]}

    def pre_betting(self, ctx, ask):
        from cards import name
        picks = []
        for role in (0, 1):
            st = {"hand": ctx["hand"], "hole": [name(ctx["private"][role])], "board": [],
                  "market": [name(c) for c in ctx["market"]], "button": ctx["button"] == role, "variant": self.name}
            picks.append(ask(role, "pick", st, lambda r: isinstance(r, int) and not isinstance(r, bool) and 0 <= r <= 2,
                             0, missing_is_fault=False))
        ctx["picks"] = picks
        ctx["clash"] = picks[0] == picks[1]
        if ctx["clash"]:
            ctx["hole"] = [[ctx["private"][r], ctx["extra"][r]] for r in (0, 1)]
            ctx["excluded"] = list(ctx["market"])
        else:
            ctx["hole"] = [[ctx["private"][r], ctx["market"][picks[r]]] for r in (0, 1)]
            ctx["excluded"] = [c for i, c in enumerate(ctx["market"]) if i not in picks]

    def state_extras(self, ctx, role):
        from cards import name
        return {"market": [name(c) for c in ctx["market"]], "my_pick": ctx["picks"][role],
                "opp_pick": ctx["picks"][1 - role], "clash": ctx["clash"]}

    def end_extras(self, ctx, role):
        return {"my_pick": ctx["picks"][role], "opp_pick": ctx["picks"][1 - role], "clash": ctx["clash"]}


class Seesaw(Plain):
    """Round 2 'Seesaw': after the river card (before its betting) both say "high" or "low" at the same time.
    Showdown: both high -> better hand wins; both low -> worse hand wins; different -> split (0 for both).
    All-in hands score their actual result (the whole board is dealt before the call)."""
    name = "seesaw"
    allin_ev = False

    def deal(self, deck):
        ctx = Plain.deal(self, deck)
        ctx["sides"] = None
        return ctx

    def before_betting(self, ctx, street_index, ask, pot):
        if street_index != 3:
            return
        from cards import name
        sides = []
        for role in (0, 1):
            st = {"hand": ctx["hand"], "hole": [name(c) for c in ctx["hole"][role]],
                  "board": [name(c) for c in ctx["board"]], "pot": pot, "button": ctx["button"] == role,
                  "variant": self.name}
            sides.append(ask(role, "seesaw", st, lambda r: r in ("high", "low"), "high", missing_is_fault=False))
        ctx["sides"] = sides

    def state_extras(self, ctx, role):
        if not ctx.get("sides"):
            return {}
        return {"my_side": ctx["sides"][role], "opp_side": ctx["sides"][1 - role]}

    def end_extras(self, ctx, role):
        return self.state_extras(ctx, role)

    def showdown(self, ctx, v0, v1):
        a, b = ctx["sides"] or ("high", "high")
        if a != b:
            return 0
        c = (v0 > v1) - (v0 < v1)
        return c if a == "high" else -c


VARIANTS = {v.name: v for v in (Plain(), Bazaar(), Seesaw())}
