"""Issues #4 / #41: the stat Protosynthesis / Quark Drive boosts is the holder's highest at the
activation (Showdown: getBestStat(false, true)) -- evidence on its spread (agents/paradox).

Dual: Showdown's battles give the log and the boosted stat; the reader and the sampler read it.
Controls: the order's ties (atk first), the stages at the activation, the cases with no evidence."""

import random
import shutil

import pytest

from alpha_poke import enginecheck as ec
from alpha_poke.agents.paradox import _Reader, best_stat, fits

needs_showdown = pytest.mark.skipif(
    shutil.which("node") is None or not (ec.SIM / "index.js").exists(),
    reason="needs node and the built Showdown checkout (vendor/pokemon-showdown/dist/sim)",
)


def mon(species, item, ability, moves, evs, nature) -> str:
    return "\n".join([f"{species} @ {item}", f"Ability: {ability}", f"EVs: {evs}",
                      f"{nature} Nature", *[f"- {m}" for m in moves]])  # fmt: skip


MOTH = ["Fiery Dance", "Sludge Wave", "Energy Ball", "Protect"]
BLISSEY = mon("Blissey", "Leftovers", "Natural Cure", ["Soft-Boiled", "Calm Mind", "Protect",
              "Seismic Toss"], "252 HP / 252 Def / 4 SpD", "Bold")  # fmt: skip


def read(lines: list[str]) -> dict:
    r = _Reader()
    for ln in lines:
        r.feed(ln.split("|"))
    return r.evidence


def test_best_stat_is_showdowns():
    """The first strictly highest of atk, def, spa, spd, spe, with the stages (floor)."""
    flat = {"atk": 300, "def": 300, "spa": 299, "spd": 100, "spe": 300}
    assert best_stat(flat, {}) == "atk"  # (a tie: the first in the order)
    assert best_stat(flat, {"spe": 1}) == "spe"  # (450 > 300)
    assert best_stat(flat, {"atk": -1, "def": -1}) == "spe"  # (200, 200: spe the first 300)
    assert best_stat({"atk": 301, "def": 1, "spa": 1, "spd": 1, "spe": 200}, {"spe": 1}) == "atk"
    assert fits(flat, [("atk", {})]) and not fits(flat, [("spe", {})])


@needs_showdown
def test_the_boosted_stat_shown_is_the_evidence():
    """Their Booster Energy Iron Moth: Modest 252 SpA / 252 Spe boosts its Sp. Atk, a Timid one
    with no SpA investment its Speed -- each read, each fitting its own stats only."""
    from poke_env.data import GenData

    from alpha_poke.agents.damage import Spread, calc_stats

    base = GenData.from_gen(9).pokedex["ironmoth"]["baseStats"]
    sets = {
        "spa": ("Modest", "252 SpA / 4 SpD / 252 Spe", Spread("modest", (0, 0, 0, 252, 4, 252))),
        "spe": ("Timid", "252 HP / 4 Def / 252 Spe", Spread("timid", (252, 0, 4, 0, 0, 252))),
    }
    for stat, (nature, evs, spread) in sets.items():
        moth = mon("Iron Moth", "Booster Energy", "Quark Drive", MOTH, evs, nature)
        states = ec.run_showdown(BLISSEY, moth, [("move 2", "move 4")], fmt="gen9ou")
        lines = [ln for st in states for ln in ec.player_log(st.get("log", []), "p1")]
        assert f"|-start|p2a: Iron Moth|quarkdrive{stat}" in lines, stat
        ev = read(lines)
        assert ev == {("p2", "ironmoth"): [(stat, {})]}, ev
        other = sets["spe" if stat == "spa" else "spa"][2]
        assert fits(calc_stats(base, spread), ev[("p2", "ironmoth")])
        assert not fits(calc_stats(base, other), ev[("p2", "ironmoth")])


def test_the_stages_at_the_activation_and_no_evidence_cases():
    """A sun set after a Dragon Dance: the stages then count (+1 Spe); a stage cleared before it
    does not. A transformed mon, Wonder Room, Power Trick, a swapped stage: no evidence."""
    head = ["|switch|p1a: Us|Blissey|100/100", "|switch|p2a: Moon|Roaring Moon|100/100", "|turn|1"]
    dd = ["|move|p2a: Moon|Dragon Dance|p2a: Moon", "|-boost|p2a: Moon|atk|1",
          "|-boost|p2a: Moon|spe|1"]  # fmt: skip
    start = ["|-start|p2a: Moon|protosynthesisspe"]
    assert read(head + dd + start) == {("p2", "roaringmoon"): [("spe", {"atk": 1, "spe": 1})]}
    haze = ["|-clearallboost"]
    assert read(head + dd + haze + start) == {("p2", "roaringmoon"): [("spe", {})]}
    for doubt in (["|-transform|p2a: Moon|p1a: Us"], ["|-fieldstart|move: Wonder Room"],
                  ["|-start|p2a: Moon|Power Trick"],
                  ["|-swapboost|p2a: Moon|p1a: Us|atk, spe|[from] move: Heart Swap"]):  # fmt: skip
        assert read(head + dd + doubt + start) == {}, doubt
    # (a switch-in starts the stages again)
    back = ["|switch|p2a: Moon|Roaring Moon|100/100"]
    assert read(head + dd + back + start) == {("p2", "roaringmoon"): [("spe", {})]}


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


@needs_showdown
def test_the_worlds_draw_spreads_that_give_the_boosted_stat(belief):
    """Their Modest Booster Energy Iron Moth showed quarkdrivespa: every world's Iron Moth boosts
    its Sp. Atk (55% of its usage spreads would boost Speed)."""
    from alpha_poke.agents.engine_state import build_state
    from test_damage_fallback import built

    moth = mon("Iron Moth", "Booster Energy", "Quark Drive", MOTH, "252 SpA / 4 SpD / 252 Spe",
               "Modest")  # fmt: skip
    b, names, _ = built(BLISSEY, moth, [("move 2", "move 4")], belief, "p1")
    best = []
    for s in range(40):
        w = build_state(b, belief, names, random.Random(s))
        m = next(x for x in w.side_two.pokemon if str(x.id).lower() == "ironmoth")
        st = {"atk": m.attack, "def": m.defense, "spa": m.special_attack,
              "spd": m.special_defense, "spe": m.speed}  # fmt: skip
        best.append(best_stat(st, {}))
    assert set(best) == {"spa"}, best
