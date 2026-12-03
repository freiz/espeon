"""The battle log's field state, one shared reader (issue #49): who is in each field slot, its HP,
tera type, forme, Transform, item and ability as the log shows them, and the Illusion holders a
switch-in may be. The log inferences consume it instead of re-parsing Showdown's protocol each on
its own (two 2026-11-09 reviews of #48: a reader of its own missed Skill Swap's protocol and
Illusion's replace).

Its semantics are ``damage_obs.hits``' (moved here unchanged, the hits now a consumer):

* a mon is keyed (side, the species it first came in as under its nickname) -- poke-env's own
  key is (side, nickname): a Palafin back in as Palafin-Hero is the same mon in another forme
  (``forme`` keeps the shown one). A poke-env mon's species changes with its forme; ``key`` maps
  it to the log's key by its nickname (issue #49: matching by species lost a Mimikyu's hits once
  its Disguise broke);
* ``replace`` (an Illusion broken): the slot's mon is the real one from then, its HP the
  disguise's; ``feed`` returns the disguise's species for the consumer (hits made under its name);
* items: ``damage_obs._Items``; abilities: ``damage_obs._Abilities``; Illusion suspects:
  ``damage_obs._Illusion`` -- each fed every line first, as before.

``feed(fields)`` takes one protocol line split at "|" (``["", "switch", "p1a: X", ...]``)."""

from __future__ import annotations

from alpha_poke.analysis.roles import to_id


class Track:
    def __init__(self, pct: bool = False):
        from alpha_poke.agents.damage_obs import _Abilities, _Illusion, _Items

        self.pct = pct  # every HP in percent (a replay's), else ours exact
        self.active: dict[str, str] = {}  # "p1a" -> species id
        self.hp: dict[tuple[str, str], int] = {}  # (side, species) -> HP
        self.tera: dict[tuple[str, str], str] = {}
        self.items = _Items()
        self.abilities = _Abilities()
        self.illusion = _Illusion()
        self.forme: dict[tuple[str, str], str] = {}  # (side, species) -> its forme now
        self.transformed: set[str] = set()  # slots whose active is transformed
        # (side, nickname) -> the species it first came in as
        self.came_as: dict[tuple[str, str], str] = {}

    def feed(self, f: list[str]) -> str | None:
        """One line into the state. Returns, for a ``replace``, the species the slot showed
        before (the disguise; None if none), else None."""
        from alpha_poke.agents.damage_obs import _hp, _species

        if len(f) < 2:
            return None
        tag = f[1]
        self.items.feed(f, self.active)
        self.abilities.feed(f, self.active)
        self.illusion.feed(f)
        if tag in ("switch", "drag") and len(f) > 4:
            slot = f[2][:3]
            shown = _species(f[3])
            sp = self.came_as.setdefault((slot[:2], f[2].split(": ", 1)[-1]), shown)
            self.active[slot] = sp
            self.abilities.entered((slot[:2], sp))
            self.hp[(slot[:2], sp)] = _hp(f[4], self.pct)
            self.forme[(slot[:2], sp)] = shown
            self.transformed.discard(slot)
        elif tag == "replace" and len(f) > 3:
            slot = f[2][:3]
            fake = self.active.get(slot)
            real = self.came_as.setdefault((slot[:2], f[2].split(": ", 1)[-1]), _species(f[3]))
            if fake is not None and (slot[:2], fake) in self.hp:
                self.hp[(slot[:2], real)] = self.hp[(slot[:2], fake)]
            self.active[slot] = real
            self.forme.setdefault((slot[:2], real), real)
            return fake
        elif tag in ("-formechange", "detailschange") and len(f) > 3 and self.active.get(f[2][:3]):
            self.forme[(f[2][:2], self.active[f[2][:3]])] = _species(f[3])
        elif tag == "-transform":
            self.transformed.add(f[2][:3])
        elif tag in ("-damage", "-heal", "-sethp") and len(f) > 3:
            # (-sethp too: a Pain Split's HP -- the next hit's HP before was the old one)
            sp = self.active.get(f[2][:3])
            if sp is not None:
                self.hp[(f[2][:2], sp)] = _hp(f[3], self.pct)
        elif tag == "-terastallize" and len(f) > 3:
            slot = f[2][:3]
            if self.active.get(slot):
                self.tera[(slot[:2], self.active[slot])] = to_id(f[3])
        return None

    def finish(self) -> None:
        """The end of the log: an item swap still open settles (``_Items``' end-of-swap)."""
        self.items.feed([""], self.active)

    def key(self, side: str, team_key: str, species: str) -> str:
        """The key of a poke-env mon (its team key "p2: Nickname", its species now) in this
        state: the species it first came in as -- poke-env renames a mon on a forme change
        (Mimikyu-Busted, Ogerpon's tera forme), the log's key does not."""
        return self.came_as.get((side, team_key.split(": ", 1)[-1]), to_id(species))

    def ability(self, side: str, species: str) -> str | None:
        """A mon's ability now as the log shows it: changed this stint, or its base one once
        named; None: not shown."""
        key = (side, species)
        if key in self.abilities.now:
            return self.abilities.now[key]
        return self.abilities.original.get(key)
