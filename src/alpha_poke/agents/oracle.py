"""The oracle belief (the paper's C7 / C8, issue #65; off by default): the worlds' opposing sets
replaced by the true ones, which the arena knows for local games (both teams are its own).

The registry's definition (paper repository, experiments.md "The oracle (C7 / C8), defined"):
- ``sets``: every world's opposing sets the true ones -- moves, item, ability, tera type, nature
  and spread. What the battle already shows stays as the state construction built it (a revealed,
  knocked-off or tricked item, a known ability, a used tera type): only the hidden parts change;
- ``moves``: only the moves the true ones; item, ability, tera, spread keep the belief's draw (no
  resampling, even when the combination is unusual);
- the reveal bits are computed as always (``train.positions.reveal_flags``: from the battle's
  revealed parts), so an unrevealed true move still reads as unrevealed;
- a replaced move's PP as the state construction sets any move (``engine_state._their_mon``:
  full, minus the uses seen);
- applied to every ``build_state`` of the player (each decision, the lead search, a revive).

The belief's draws are made as without the oracle (the generator advances the same), then
replaced: the worlds still differ where the battle state differs (an Illusion drawn, ...)."""

from dataclasses import dataclass, replace

from poke_env.data import GenData
from poke_env.teambuilder import Teambuilder

from alpha_poke.analysis.roles import to_id

MODES = ("sets", "moves")
GEN = GenData.from_gen(9)


@dataclass(frozen=True)
class TrueSet:
    species: str  # species id as the team names it (its forme)
    moves: tuple[str, ...]
    item: str
    ability: str
    tera: str  # lower case type
    nature: str  # lower case
    evs: tuple[int, ...]
    ivs: tuple[int, ...]


def check_mode(mode: str | None) -> str | None:
    """None / "" -> None (off); "sets" / "moves" -> itself; anything else an error."""
    if not mode:
        return None
    if mode not in MODES:
        raise ValueError(f"oracle mode {mode!r}: one of {MODES}")
    return mode


def base_species(species: str) -> str:
    sid = to_id(species)
    e = GEN.pokedex.get(sid) or {}
    return to_id(e.get("baseSpecies") or sid)


def true_sets(packed: str) -> dict[str, TrueSet]:
    """A packed team (eval's team files) -> {species id: its set}."""
    out = {}
    for m in Teambuilder.parse_packed_team(packed):
        sp = to_id(m.species or m.nickname)
        evs = tuple(int(x) for x in (m.evs or [0] * 6))
        ivs = tuple(int(x) for x in (m.ivs or [31] * 6))
        out[sp] = TrueSet(
            species=sp,
            moves=tuple(to_id(x) for x in m.moves if x),
            item=to_id(m.item or "") or "none",
            ability=to_id(m.ability or "") or "none",
            tera=(m.tera_type or "").lower(),
            nature=(m.nature or "serious").lower(),
            evs=evs if len(evs) == 6 else (0,) * 6,
            ivs=ivs if len(ivs) == 6 else (31,) * 6,
        )
    return out


def match(mon, sets: dict[str, TrueSet]) -> TrueSet | None:
    """The true set of a battle mon (its species; a hidden forme's preview name by its base)."""
    sp = to_id(mon.species)
    if sp in sets:
        return sets[sp]
    base = base_species(sp)
    found = [s for k, s in sets.items() if base_species(k) == base]
    return found[0] if len(found) == 1 else None


def apply(mode: str, belief, mon, s, sets: dict[str, TrueSet]):
    """The sampled set ``s`` (engine_state.SampledSet) of the opposing ``mon`` with the oracle's
    parts; ``s`` itself when the mon has no true set (not in the team: never for the arena's)."""
    from alpha_poke.agents.engine_state import _MOVES, own_moves

    t = match(mon, sets)
    if t is None:
        return s
    revealed = {m for m in own_moves(mon) if m in _MOVES}
    # the moves: the revealed ones where the belief put them (and its right draws), then the true
    # ones it missed
    keep = [m for m in s.moves if m in t.moves or m in revealed]
    moves = (keep + [m for m in t.moves if m not in keep])[:4] if t.moves else list(s.moves)
    if mode == "moves":
        return replace(s, moves=moves)
    return _true_set(belief, mon, s, t, moves)


def _true_set(belief, mon, s, t: TrueSet, moves: list[str]):
    from alpha_poke.agents.damage import Spread
    from alpha_poke.agents.engine_state import HIDDEN_FORMES, KnownSet, _finish_set
    from alpha_poke.agents.pokeview import own_ability

    # what the battle shows stays (the state construction's): a gone item (None), a revealed or
    # inferred current one, a known ability, the tera type it used
    item = t.item if mon.item == "unknown_item" else s.item
    ability = t.ability if own_ability(mon) is None else s.ability
    tera = s.tera if mon.is_terastallized else (t.tera or s.tera)
    known = KnownSet(moves=[], nature=t.nature, evs=t.evs, ivs=t.ivs)
    out = _finish_set(belief, mon, known, moves, item, ability, tera, Spread(t.nature, t.evs))
    sp = to_id(mon.species)
    hidden = sp in HIDDEN_FORMES and (sp == "greninja" or not mon.revealed)
    if hidden and t.species != sp and t.species in GEN.pokedex:  # (the team's own forme)
        from alpha_poke.agents.damage import calc_stats

        base = GEN.pokedex[t.species]["baseStats"]
        stats = calc_stats(base, Spread(t.nature, t.evs), level=mon.level or 100, ivs=t.ivs)
        out = replace(out, forme=t.species, stats=stats)
    return out
