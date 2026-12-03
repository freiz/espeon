"""Protosynthesis / Quark Drive evidence on a spread (issues #4, #41): the stat they boost is the
holder's highest at the activation.

Showdown (data/abilities.ts, protosynthesis / quarkdrive ``onUpdate``): ``this.effectState.
bestStat = pokemon.getBestStat(false, true); this.add('-start', pokemon, 'protosynthesis' +
bestStat)`` -- once, at the activation (Booster Energy, sun, Electric Terrain). sim/pokemon.ts
``getBestStat``: over atk, def, spa, spd, spe in that order, the first strictly highest
``getStat(stat, unboosted=false, unmodified=true)``: the stored stat with the stat stages
(``floor(stat × 1 .. 4)``, ``floor(stat / ...)`` below 0), no item / ability modifier; under Wonder
Room the stage of the other defensive stat. So "atk" means Attack ≥ every other stat then, "spe"
Speed > every other: a Booster Energy Roaring Moon that boosts its Attack is no Jolly 252 / 252
Speed one (2026-11-08, the ladder game of #41).

Read here: each ``-start|<mon>|protosynthesis<stat>`` / ``quarkdrive<stat>`` with the holder's
stat stages since its switch-in (``-boost`` / ``-unboost`` / ``-setboost``, cleared by ``-clear*``).
No evidence where the stored stats or stages are not what the log shows: a transformed mon, an
Illusion suspect, Wonder Room, Power Trick, Power / Guard Split, Speed Swap, a swapped / copied /
inverted stage. Identity is the shared field state's (``logtrack.Track``)."""

from __future__ import annotations

STATS = ("atk", "def", "spa", "spd", "spe")
_TABLE = (1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0)


def best_stat(stats: dict, boosts: dict) -> str:
    """Showdown's ``getBestStat(false, true)`` on ``stats`` (atk .. spe) and stages."""
    best, top = "atk", 0
    for s in STATS:
        b = max(-6, min(6, boosts.get(s, 0)))
        v = int(stats[s] * _TABLE[b]) if b >= 0 else int(stats[s] / _TABLE[-b])
        if v > top:
            best, top = s, v
    return best


def fits(stats: dict, evidence) -> bool:
    """Whether a stat line (atk .. spe) gives every recorded activation's boosted stat."""
    return all(best_stat(stats, b) == s for s, b in evidence or ())


class _Reader:
    def __init__(self) -> None:
        from alpha_poke.agents.logtrack import Track

        self.n = 0
        self.track = Track()
        self.wonder_room = False
        self.stages: dict[str, dict] = {}  # slot -> its active's stages since the switch-in
        self.doubt: set[str] = set()  # slots whose stored stats / stages the log does not give
        self.evidence: dict[tuple[str, str], list] = {}  # (side, key) -> [(stat, stages)]

    def _slot(self, f: list[str], i: int = 2) -> str:
        return f[i][:3] if len(f) > i and f[i][:2] in ("p1", "p2") else ""

    def feed(self, f: list[str]) -> None:
        if len(f) < 2:
            return
        tag = f[1]
        self.track.feed(f)
        slot = self._slot(f)
        if tag in ("switch", "drag", "replace") and slot:
            self.stages[slot] = {}
            self.doubt.discard(slot)
        elif tag in ("-fieldstart", "-fieldend") and len(f) > 2 and "Wonder Room" in f[2]:
            self.wonder_room = tag == "-fieldstart"
        elif tag in ("-boost", "-unboost", "-setboost") and slot and len(f) > 4:
            st = self.stages.setdefault(slot, {})
            try:
                n = int(f[4])
            except ValueError:
                self.doubt.add(slot)
                return
            if tag == "-setboost":
                st[f[3]] = n
            else:
                st[f[3]] = st.get(f[3], 0) + (n if tag == "-boost" else -n)
        elif tag == "-clearallboost":
            self.stages = {k: {} for k in self.stages}
        elif tag == "-clearboost" and slot:
            self.stages[slot] = {}
        elif tag in ("-clearnegativeboost", "-clearpositiveboost") and slot:
            neg = tag == "-clearnegativeboost"
            self.stages[slot] = {k: v for k, v in self.stages.get(slot, {}).items()
                                 if (v > 0 if neg else v < 0)}  # fmt: skip
        elif tag in ("-swapboost", "-copyboost", "-invertboost"):
            for i in (2, 3):
                if self._slot(f, i):
                    self.doubt.add(self._slot(f, i))
            for x in f[3:]:
                if x.startswith("[of] ") and x[5:7] in ("p1", "p2"):
                    self.doubt.add(x[5:8])
        elif tag == "-start" and slot and len(f) > 3 and "Power Trick" in f[3]:
            self.doubt.add(slot)
        elif tag == "-activate" and len(f) > 3 and any(
                m in f[3] for m in ("Power Split", "Guard Split", "Speed Swap")):  # fmt: skip
            self.doubt.add(slot)
            for x in f[4:]:
                if x.startswith("[of] ") and x[5:7] in ("p1", "p2"):
                    self.doubt.add(x[5:8])
        if tag == "-start" and slot and len(f) > 3:
            eff = f[3].replace(" ", "").lower()
            for name in ("protosynthesis", "quarkdrive"):
                stat = eff[len(name) :] if eff.startswith(name) else ""
                if stat in STATS:
                    self._activation(slot, stat)

    def _activation(self, slot: str, stat: str) -> None:
        tr = self.track
        key = tr.active.get(slot)
        if (key is None or self.wonder_room or slot in self.doubt or slot in tr.transformed
                or tr.illusion.ambiguous.get(slot)):  # fmt: skip
            return
        self.evidence.setdefault((slot[:2], key), []).append(
            (stat, dict(self.stages.get(slot, {})))
        )


def paradox_evidence(battle) -> dict[tuple[str, str], list]:
    """{(side, species key): [(boosted stat, the stages then)]} from the battle's log so far; the
    reader kept on the battle (``battle._alpha_paradox``: its ``track`` maps poke-env's mons to
    the keys), read incrementally."""
    data = battle._replay_data
    r = getattr(battle, "_alpha_paradox", None)
    if r is None or r.n > len(data):
        r = _Reader()
    battle._alpha_paradox = r
    for m in data[r.n :]:
        r.feed(m)
    r.n = len(data)
    return {k: list(v) for k, v in r.evidence.items()}
