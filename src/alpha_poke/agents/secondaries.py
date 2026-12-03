"""A sure secondary effect that did not come (issue #48): Covert Cloak / Shield Dust evidence.

Showdown: a move's ``secondary`` with ``chance: 100`` always applies to a target it hit, unless
the target's Covert Cloak (data/items.ts, ``onModifySecondaries``: every secondary that is not
``self`` dropped) or Shield Dust (data/abilities.ts, the same) removes it -- or a Substitute took
the hit, the effect cannot apply (already on; blocked: ``-block`` / ``-immune``), the attacker's
Sheer Force deleted it, or the hit knocked the target out. A hit by such a move with none of these
and no effect is evidence of the cloak (or Shield Dust).

Only effects with a plain start message and no other condition are read here (a status or a stat
drop has many more ways to fail):

* Salt Cure -- volatile ``saltcure``: ``-start|<target>|Salt Cure``;
* Psychic Noise -- volatile ``healblock``: ``-start|<target>|move: Heal Block`` (Aroma Veil's
  ``-block`` on the target's side: not evidence).

The log's semantics are the shared trackers' (two 2026-11-09 reviews: a reader of its own missed
Skill Swap's protocol and Illusion), not re-derived here:

* abilities: ``damage_obs._Abilities`` (Showdown's setAbility / skillSwap: Trace, Role Play,
  Entrainment, Doodle -- ``-ability ... [from]``; Skill Swap / Wandering Spirit -- ``-activate
  ... Skill Swap A B [of]``; Mummy / Lingering Aroma; ``-endability``), each till its mon
  switches out. The attacker's ability at the hit decides Sheer Force on either side; with no
  change and no reveal, ``may_sheer_force(side, species id)`` -- the caller's knowledge (our
  team's request; an unknown ability that could be Sheer Force: True). A Transform, the
  attacker's or the target's: unknown, no evidence (a target's is not its species' either: a
  copied Shield Dust). The target's ability at the hit likewise: Shield Dust there is the reason, no item
  evidence; known and not Shield Dust, the item evidence is sure.
* identity, abilities, Transform: the shared field-state reader ``logtrack.Track`` (issue #49) --
  a mon keyed (side, the species it first came in as); an Illusion broken by the hit
  (``replace``, printed after it) gives the evidence to the mon that was really there, and is no
  switch (the mon's states stay).

The log is read incrementally (cached on the battle, as ``timers.battle_timers``)."""

from __future__ import annotations

from alpha_poke.agents.recoil import _future_hit
from alpha_poke.analysis.roles import to_id

# move id -> the start message's effect name
SURE_VOLATILES = {"saltcure": "Salt Cure", "psychicnoise": "move: Heal Block"}
# a pending hit ends at the next of these (not ``replace``: an Illusion the hit broke), or at a
# Future Sight's landing (recoil._future_hit; an audit of 2026-11-10: a Protected Salt Cure, then
# the Future Sight's damage read as its hit without the effect -- Covert Cloak inferred)
_BOUNDARY = {"move", "switch", "drag", "turn", "upkeep", "cant", "win", "tie"}


class _Reader:
    def __init__(self) -> None:
        from alpha_poke.agents.logtrack import Track

        self.n = 0
        self.track = Track()  # (who is in each slot, abilities, Transform: the shared reader)
        self.started: dict[str, set[str]] = {}  # slot -> the effects on its mon
        self.pending: dict | None = None
        # (side, species id) -> whether its ability at the hit was known (and not Shield Dust)
        self.evidence: dict[tuple[str, str], bool] = {}
        self.may_sheer_force = lambda side, species: False

    def feed(self, f: list[str]) -> None:
        if len(f) < 2:
            return
        tag = f[1]
        # (a pending hit is decided on the state before the line that ends it: a transformed
        # target switching out is still the transformed one)
        if self.pending is not None and (
            tag in _BOUNDARY or (tag == "faint" and self._on_target(f)) or _future_hit(f)
        ):
            self._close(fainted=tag == "faint")
        self.track.feed(f)
        if tag in ("switch", "drag") and len(f) > 3:
            self.started[f[2][:3]] = set()
        elif tag == "replace" and len(f) > 3:  # (an Illusion broken: the same mon, its true name)
            slot = f[2][:3]
            if self.pending is not None and self.pending["slot"] == slot:
                self.pending["species"] = self.track.active.get(slot, self.pending["species"])
        elif tag == "-start" and len(f) > 3:
            self.started.setdefault(f[2][:3], set()).add(f[3])
            if self._on_target(f) and f[3] == self.pending["effect"]:
                self.pending["effect_seen"] = True
        elif tag == "-end" and len(f) > 3:
            self.started.setdefault(f[2][:3], set()).discard(f[3])
        if tag == "move" and len(f) > 4:
            mid, target = to_id(f[3]), f[4]
            if (
                mid in SURE_VOLATILES
                and target[:2] in ("p1", "p2")
                and target[:2] != f[2][:2]
                and target[:3] in self.track.active
                and not any(x in ("[miss]", "[still]") for x in f[5:])
            ):
                slot, effect = target[:3], SURE_VOLATILES[mid]
                self.pending = {"slot": slot, "species": self.track.active[slot], "effect": effect,
                                "hit": False, "blocked": False, "effect_seen": False,
                                "already": effect in self.started.get(slot, set()),
                                # (the attacker's ability at the hit: a change after it no matter)
                                "sheer": self._may_sheer_force(f[2][:3])}  # fmt: skip
            return
        if self.pending is None:
            return
        if tag == "-damage" and self._on_target(f) and not any("[from]" in x for x in f[4:]):
            if f[3].startswith("0") and "fnt" in f[3]:
                self.pending["blocked"] = True  # (knocked out: no effect to come)
            self.pending["hit"] = True
        elif tag == "-activate" and self._on_target(f) and "Substitute" in f[3]:
            self.pending["blocked"] = True
        elif tag in ("-block", "-immune", "-miss", "-fail"):
            self.pending["blocked"] = True

    def _on_target(self, f: list[str]) -> bool:
        return self.pending is not None and len(f) > 2 and f[2][:3] == self.pending["slot"]

    def _may_sheer_force(self, slot: str) -> bool:
        tr = self.track
        if slot in tr.transformed or slot not in tr.active:
            return True
        ab = tr.ability(slot[:2], tr.active[slot])
        if ab is not None:
            return ab == "sheerforce"
        return bool(self.may_sheer_force(slot[:2], tr.active[slot]))

    def _close(self, fainted: bool = False) -> None:
        q, self.pending = self.pending, None
        if (
            not q["hit"]
            or q["blocked"]
            or q["effect_seen"]
            or q["already"]
            or q["sheer"]
            or fainted
        ):
            return
        side, sp = q["slot"][:2], q["species"]
        if q["slot"] in self.track.transformed:
            # (a transformed target has its target's ability -- unknown, but not its own species'
            # either: no item evidence; the third 2026-11-09 review, a Ditto with a copied Shield
            # Dust read as a Covert Cloak through Ditto's Limber)
            return
        ab = self.track.ability(side, sp)
        if ab == "shielddust":
            return  # (its ability did it: no item evidence)
        key = (side, sp)
        self.evidence[key] = self.evidence.get(key, False) or ab is not None


def blocked_secondaries(battle, may_sheer_force=None) -> dict[tuple[str, str], bool]:
    """{(side, species id): its ability known at the hit (and not Shield Dust)} of the mons whose
    sure secondary did not come when hit -- Covert Cloak, or Shield Dust where its ability was not
    known -- from the battle's log so far. ``may_sheer_force(side, species id)``: whether an
    attacker whose ability the log does not show may have Sheer Force (None: no)."""
    data = battle._replay_data
    r = getattr(battle, "_alpha_secondaries", None)
    if r is None or r.n > len(data):
        r = _Reader()
    battle._alpha_secondaries = r  # (before reading: a caller's callback may look at its state)
    if may_sheer_force is not None:
        r.may_sheer_force = may_sheer_force
    for m in data[r.n :]:
        r.feed(m)
    r.n = len(data)
    battle._alpha_secondaries = r
    # (a hit pending at the end of the log: decided by what follows, next time)
    return dict(r.evidence)
