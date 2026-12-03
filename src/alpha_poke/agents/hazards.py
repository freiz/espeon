"""Entry hazard evidence (issue #50): an entry hazard that does nothing to a switch-in it would hit
means Heavy-Duty Boots; one that hits it means no Boots.

Showdown (data/moves.ts, the side conditions' ``onSwitchIn``), on every switch-in (switch, drag:
Roar / Whirlwind / Dragon Tail, a pivot's, a faint's replacement):

* Stealth Rock: ``if (pokemon.hasItem('heavydutyboots')) return; this.damage(...)`` -- every mon,
  Flying types included: ``-damage|<mon>|<hp>|[from] Stealth Rock``;
* Spikes: ``if (!pokemon.isGrounded() || pokemon.hasItem('heavydutyboots')) return;
  this.damage(...)`` -- ``-damage|...|[from] Spikes``;
* Sticky Web: grounded and no Boots -- ``-activate|<mon>|move: Sticky Web`` (then the drop, which
  Clear Body / Mirror Armor may stop: the activate comes first);
* Toxic Spikes: grounded, not Poison (a Poison type absorbs them: ``-sideend ... [of]``), not
  Steel, no Boots -- ``trySetStatus`` psn / tox: ``-status|<mon>|psn``. Read one way only: the
  status set is no Boots; none set says little (a status already on, Misty Terrain, Safeguard,
  Immunity, Pastel Veil, Purifying Salt, Comatose, Leaf Guard ...).

Grounded (sim/pokemon.ts ``isGrounded``): always under Gravity; else not a Flying type (its tera
type once terastallized), no Levitate, no Air Balloon (data/items.ts: ``onStart`` shows
``-item|<mon>|Air Balloon`` on its entry -- not shown, not held; Magnet Rise / Telekinesis /
Ingrain / Smack Down end on the switch-out).

The exceptions:

* no damage without Boots: Magic Guard (data/abilities.ts: ``onDamage`` drops every non-move
  damage) -- a clean entry under Stealth Rock or Spikes of a mon that may have it is no evidence
  from those (Sticky Web's still is);
* an effect with Boots: the item ignored (sim/pokemon.ts ``hasItem`` -> ``ignoringItem``: Klutz,
  Magic Room; Embargo ends on the switch-out) -- a hit entry of a mon that may have Klutz, or any
  entry under Magic Room, is no evidence;
* no effect, no check: a mon that faints on its entry before an effect shows (Spikes set before
  the rocks: their damage first) -- no evidence (the difftest cache's 555 false Boots).

"May have" an ability: its ability at the entry shown -- that one; not shown -- the caller's
``may_have(side, key, ability id)``, asked when the evidence is read (an ability shown later
decides then).

The hazards on each side follow the log: ``-sidestart|<side>|<hazard>`` (Spikes' layers: one per
line), ``-sideend|<side>|<hazard>`` (Defog, Rapid Spin, Mortal Spin, Tidy Up; Toxic Spikes
absorbed), ``-swapsideconditions`` (Court Change: the two sides' conditions exchanged).

Identity, abilities, tera types and Illusion suspects are the shared field state's
(``logtrack.Track``, issue #49): a mon keyed (side, the species it first came in as); a switch-in
that may be an Illusion holder in disguise, or whose Illusion breaks before the entry is decided,
gives no evidence.

The log is read incrementally (cached on the battle, as ``timers.battle_timers``)."""

from __future__ import annotations

from dataclasses import dataclass, field

from alpha_poke.analysis.roles import to_id

# a switch-in's entry is decided at the next of these (the entry effects of start-of-turn
# switches run after all of them, before the first move; a faint's replacement's before the turn)
_BOUNDARY = {"move", "turn", "upkeep", "win", "tie", "cant"}
BOOTS = "heavydutyboots"
_HAZARDS = {"Stealth Rock": "rocks", "Spikes": "spikes", "Toxic Spikes": "tspikes",
            "Sticky Web": "web"}  # fmt: skip


def _no_hazards() -> dict[str, int]:
    return {"rocks": 0, "spikes": 0, "tspikes": 0, "web": 0}


def _flying(species: str, tera: str | None) -> bool:
    """A Flying type: its tera type once terastallized (Stellar: its own types), else its
    species'."""
    if tera and tera != "stellar":
        return tera == "flying"
    from poke_env.data import GenData

    entry = GenData.from_gen(9).pokedex.get(to_id(species)) or {}
    return "Flying" in entry.get("types", [])


@dataclass
class Entry:
    """A switch-in under entry hazards, as the log showed it."""

    side: str
    key: str | None  # its species key (Track)
    ability: str | None  # its ability at the entry, if shown
    hazards: dict[str, int] = field(default_factory=_no_hazards)  # on its side at the entry
    flying: bool = False  # a Flying type at the entry (its tera type once terastallized)
    gravity: bool = False
    balloon: bool = False  # its Air Balloon shown on the entry
    hit: bool = False  # a hazard's effect on it: rock / Spikes damage, the web, the poison
    fainted: bool = False
    doubt: bool = False  # Illusion possible / broken, Magic Room: no evidence


class _Reader:
    def __init__(self) -> None:
        from alpha_poke.agents.logtrack import Track

        self.n = 0
        self.track = Track()
        self.hazards = {"p1": _no_hazards(), "p2": _no_hazards()}
        self.magic_room = False
        self.gravity = False
        self.pending: dict[str, Entry] = {}  # slot -> its entry, not decided yet
        self.entries: dict[tuple[str, str], Entry] = {}  # (side, key) -> its latest entry

    def feed(self, f: list[str]) -> None:
        if len(f) < 2:
            return
        tag = f[1]
        if self.pending and tag in _BOUNDARY:
            for slot in list(self.pending):
                self._close(slot)
        if tag in ("switch", "drag") and len(f) > 2 and f[2][:3] in self.pending:
            self._close(f[2][:3])  # (out again before its entry was decided: decided now)
        self.track.feed(f)
        p = self.pending.get(f[2][:3]) if len(f) > 2 else None
        if tag in ("-sidestart", "-sideend") and len(f) > 3 and f[2][:2] in self.hazards:
            h = _HAZARDS.get(f[3].removeprefix("move: "))
            if h is not None:
                on = self.hazards[f[2][:2]]
                on[h] = on[h] + 1 if tag == "-sidestart" else 0
        elif tag == "-swapsideconditions":
            self.hazards = {"p1": self.hazards["p2"], "p2": self.hazards["p1"]}
        elif tag in ("-fieldstart", "-fieldend") and len(f) > 2:
            if "Magic Room" in f[2]:
                self.magic_room = tag == "-fieldstart"
            elif "Gravity" in f[2]:
                self.gravity = tag == "-fieldstart"
        elif tag in ("switch", "drag") and len(f) > 4:
            slot, side = f[2][:3], f[2][:2]
            if any(self.hazards[side].values()):
                key = self.track.active.get(slot)
                t = self.track
                self.pending[slot] = Entry(
                    side,
                    key,
                    t.ability(side, key) if key else None,
                    hazards=dict(self.hazards[side]),
                    flying=_flying(t.forme.get((side, key), key or ""), t.tera.get((side, key))),
                    gravity=self.gravity,
                    doubt=bool(t.illusion.ambiguous.get(slot)) or self.magic_room,
                )
        elif p is None:
            return
        elif tag == "replace":
            p.doubt = True  # (whose entry it was: unclear)
        elif tag == "-damage" and len(f) > 3:
            if "[from] Stealth Rock" in f[4:] or "[from] Spikes" in f[4:]:
                p.hit = True
        elif tag == "-activate" and len(f) > 3 and f[3] == "move: Sticky Web":
            p.hit = True
        elif tag == "-status" and len(f) > 3 and f[3] in ("psn", "tox") and len(f) == 4:
            if p.hazards["tspikes"]:  # (no [from]: Toxic Spikes' trySetStatus)
                p.hit = True
        elif tag == "-item" and len(f) > 3 and f[3] == "Air Balloon":
            p.balloon = True
        elif tag == "faint":
            p.fainted = True

    def _close(self, slot: str) -> None:
        e = self.pending.pop(slot)
        # (a doubtful one not kept: an Illusion's would be filed under its disguise's key)
        if e.key and not e.doubt:
            self.entries[(e.side, e.key)] = e


def decide(e: Entry, may_have) -> bool | None:
    """An entry's evidence: True -- Boots; False -- no Boots; None -- none."""
    if e.doubt:
        return None

    def has(ability: str) -> bool:
        if e.ability is not None:
            return e.ability == ability
        return bool(may_have(e.side, e.key, ability))

    if e.hit:
        return None if has("klutz") else False
    if e.fainted:  # (before an effect showed: a hazard after the fatal one never checked)
        return None
    grounded = e.gravity or not (e.flying or e.balloon or has("levitate"))
    if e.hazards["web"] and grounded:
        return True
    if (e.hazards["rocks"] or (e.hazards["spikes"] and grounded)) and not has("magicguard"):
        return True
    return None


def hazard_evidence(battle, may_have=None) -> dict[tuple[str, str], bool]:
    """{(side, species key): True -- holds Boots / False -- does not} from the battle's log so
    far: each mon's latest entry under entry hazards (``_Reader``, ``decide``). The reader is
    kept on the battle (``battle._alpha_hazards``: its ``track`` maps poke-env's mons to the
    keys). ``may_have(side, key, ability id)``: whether a mon whose ability the log did not show
    at the entry may have that ability (None: no)."""
    data = battle._replay_data
    r = getattr(battle, "_alpha_hazards", None)
    if r is None or r.n > len(data):
        r = _Reader()
    battle._alpha_hazards = r
    for m in data[r.n :]:
        r.feed(m)
    r.n = len(data)
    # (an entry pending at the end of the log: decided by what follows, next time)
    may_have = may_have or (lambda side, key, ability: False)
    out = {}
    for k, e in r.entries.items():
        v = decide(e, may_have)
        if v is not None:
            out[k] = v
    return out
