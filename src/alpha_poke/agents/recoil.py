"""Life Orb evidence (2026-11-10, a ladder loss): a damaging hit with no Life Orb recoil after it
means no Life Orb.

Showdown (data/items.ts, lifeorb): ``onAfterMoveSecondarySelf(source, target, move) { if (source
&& source !== target && move && move.category !== 'Status' && !source.forceSwitchFlag)
this.damage(source.baseMaxhp / 10, ...) }`` -- shown as ``-damage|<attacker>|<hp>|[from] item:
Life Orb`` right after the move's effects (sim/battle-actions.ts: the AfterMoveSecondarySelf
event runs once the move hit a target, ``moveResult``). No recoil though held:

* Magic Guard (data/abilities.ts: ``onDamage`` drops every non-move damage);
* Sheer Force on a move with secondaries (``move.hasSheerForce``: the AfterMoveSecondarySelf
  event is skipped);
* the item ignored (sim/pokemon.ts ``ignoringItem``: Klutz, Magic Room, Embargo);
* the attacker fainted first (a Rocky Helmet, Rough Skin, a Destiny Bond: no HP to lose), or was
  forced out (``forceSwitchFlag``: the target's Red Card).

So a hit read here is a damaging move (its category, not Status) whose damage line on the
opposing active (no ``[from]``: the move's own) came, with the attacker alive and still in
until the next move / turn / switch, no Red Card ended, no Magic Room up, and no Life Orb recoil
line for it. Its ability decides the rest when the evidence is read (``may_have``): an ability
the log showed at the hit is that one, else the caller's (the species' possible ones).

Identity, abilities, Transform and Illusion suspects are the shared field state's
(``logtrack.Track``, issue #49); a transformed attacker (its ability its target's) or an Illusion
suspect gives no evidence. Read incrementally, as agents/hazards."""

from __future__ import annotations

from dataclasses import dataclass

from alpha_poke.analysis.roles import to_id

_BOUNDARY = {"move", "turn", "upkeep", "win", "tie", "cant", "switch", "drag"}


def _future_hit(f: list[str]) -> bool:
    """A Future Sight / Doom Desire landing (data/conditions.ts, futuremove: "-end|<target>|move:
    Future Sight" before its hit, in the residual phase; its damage line has no "[from]") -- no
    hit of a pending move (an audit of 2026-11-10: a Protected Life Orb Garchomp's turn read with
    the Future Sight's damage, no recoil -- Life Orb ruled out)."""
    return len(f) > 3 and f[1] == "-end" and f[3] in ("move: Future Sight", "move: Doom Desire")


def _move(mid: str) -> dict:
    from poke_env.data import GenData

    return GenData.from_gen(9).moves.get(mid) or {}


@dataclass
class Hit:
    side: str
    key: str
    move: str
    ability: str | None  # the attacker's ability at the hit, if shown
    damaged: bool = False  # its damage line on the opposing active
    recoil: bool = False
    doubt: bool = False  # fainted, forced out, Magic Room, Transform, Illusion: no evidence


class _Reader:
    def __init__(self) -> None:
        from alpha_poke.agents.logtrack import Track

        self.n = 0
        self.track = Track()
        self.magic_room = False
        self.pending: Hit | None = None
        self.slot = ""  # the pending hit's attacker slot
        # (side, key) -> its hits without recoil (the latest per key decides with its ability)
        self.clean: dict[tuple[str, str], Hit] = {}

    def _close(self) -> None:
        h, self.pending = self.pending, None
        if h is not None and h.damaged and not h.recoil and not h.doubt:
            self.clean[(h.side, h.key)] = h

    def feed(self, f: list[str]) -> None:
        if len(f) < 2:
            return
        tag = f[1]
        if self.pending is not None and (tag in _BOUNDARY or _future_hit(f)):
            self._close()
        self.track.feed(f)
        p = self.pending
        if tag in ("-fieldstart", "-fieldend") and len(f) > 2 and "Magic Room" in f[2]:
            self.magic_room = tag == "-fieldstart"
        elif tag == "move" and len(f) > 4:
            slot = f[2][:3]
            mv = _move(to_id(f[3]))
            # (a called / Magic Bounced / missed / failed move: not read)
            if (mv.get("category") in (None, "Status") or any(
                    x.startswith("[from]") and "lockedmove" not in x for x in f[5:])
                    or "[still]" in f[5:] or "[miss]" in f[5:] or "[notarget]" in f[5:]):  # fmt: skip
                return
            key = self.track.active.get(slot)
            if not key:
                return
            side = slot[:2]
            self.pending = Hit(
                side,
                key,
                to_id(f[3]),
                self.track.ability(side, key),
                doubt=(
                    self.magic_room
                    or slot in self.track.transformed
                    or bool(self.track.illusion.ambiguous.get(slot))
                ),
            )
            self.slot = slot
        elif p is None:
            return
        elif tag == "-damage" and len(f) > 3:
            target = f[2][:3]
            if target == self.slot:
                if "[from] item: Life Orb" in f[4:]:
                    p.recoil = True
            elif target[:2] != p.side and not any(x.startswith("[from]") for x in f[4:]):
                p.damaged = True
        elif tag == "faint" and len(f) > 2 and f[2][:3] == self.slot:
            p.doubt = True  # (no HP to lose)
        elif tag == "-enditem" and len(f) > 3 and "Red Card" in f[3]:
            p.doubt = True  # (forced out)
        elif tag == "replace" and len(f) > 2 and f[2][:3] == self.slot:
            p.doubt = True


def decide(h: Hit, may_have) -> bool:
    """Whether a hit without recoil rules Life Orb out."""

    def has(ability: str) -> bool:
        if h.ability is not None:
            return h.ability == ability
        return bool(may_have(h.side, h.key, ability))

    if has("magicguard") or has("klutz"):
        return False
    mv = _move(h.move)
    # (a "secondary: {}" counts: Stone Axe / Ceaseless Edge's, "Sheer Force-boosted" -- data/moves.ts;
    # an empty dict is falsy: a Sheer Force Kleavor's Life Orb was ruled out, the audit of 11-10)
    if (mv.get("secondary") is not None or mv.get("secondaries")) and has("sheerforce"):
        return False
    return True


def no_life_orb(battle, may_have=None) -> set[tuple[str, str]]:
    """{(side, species key)} of the mons a hit without Life Orb recoil rules Life Orb out for, from
    the battle's log so far (``_Reader``, ``decide``); the reader kept on the battle
    (``battle._alpha_recoil``: its ``track`` maps poke-env's mons to the keys)."""
    data = battle._replay_data
    r = getattr(battle, "_alpha_recoil", None)
    if r is None or r.n > len(data):
        r = _Reader()
    battle._alpha_recoil = r
    for m in data[r.n :]:
        r.feed(m)
    r.n = len(data)
    may_have = may_have or (lambda side, key, ability: False)
    return {k for k, h in r.clean.items() if decide(h, may_have)}
