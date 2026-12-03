"""Issue #52: a screen / weather / terrain still up after its 5th end of turn was set with an
extending item (Showdown's ``durationCallback``: 8 turns with Light Clay / the weather's rock /
Terrain Extender as it starts, else 5).

Dual: Showdown's own battles give the log and the truth (each state's remaining turns); our state
construction from the other player's view (build_state, the setter's item unknown) must give the
same remaining turns at every turn, and the extending item for the setter in every world once the
effect outlasted 5 turns -- after it ended too. The controls (no extending item) end at 5 with no
inference. The ladder replay review (2026-11-10): 20 opposing screens in 11 games lasted 8 turns;
every world said "1 turn left" for their last 3."""

import shutil

import pytest

from alpha_poke import enginecheck as ec

needs_showdown = pytest.mark.skipif(
    shutil.which("node") is None or not (ec.SIM / "index.js").exists(),
    reason="needs node and the built Showdown checkout (vendor/pokemon-showdown/dist/sim)",
)

BLISSEY = """Blissey @ Leftovers
Ability: Natural Cure
EVs: 252 HP / 252 Def / 4 SpD
Bold Nature
- Soft-Boiled
- Protect
- Calm Mind
- Toxic"""


def hatterene(item: str) -> str:
    return f"""Hatterene @ {item}
Ability: Magic Bounce
EVs: 252 HP / 252 Def / 4 SpD
Bold Nature
- Light Screen
- Reflect
- Calm Mind
- Draining Kiss"""


def tyranitar(item: str) -> str:
    return f"""Tyranitar @ {item}
Ability: Sand Stream
EVs: 252 HP / 252 SpD / 4 Def
Careful Nature
- Calm Mind
- Protect
- Stealth Rock
- Rest"""


def rillaboom(item: str) -> str:
    return f"""Rillaboom @ {item}
Ability: Grassy Surge
EVs: 252 HP / 252 SpD / 4 Def
Careful Nature
- Bulk Up
- Protect
- Swords Dance
- Substitute"""


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


def view(states, belief, k: int, species: str, seeds: int = 8):
    """(the remaining turns of p1's Light Screen / the weather / the terrain, the items of p1's
    ``species``) in ``seeds`` worlds of p2's state construction at state ``k``."""
    left, items = set(), set()
    for s in range(seeds):
        st = ec.built_state(states, k, "p2", belief, seed=s)
        left.add((st.side_two.side_conditions.light_screen, st.weather_turns_remaining,
                  st.terrain_turns_remaining))  # fmt: skip
        items |= {str(m.item).lower() for m in st.side_two.pokemon if str(m.id).lower() == species}
    return left, items


def truth(state: dict) -> tuple[int, int, int]:
    sc = state["sides"][0].get("conditions") or {}
    f = state["field"]
    return (
        (sc.get("lightscreen") or {}).get("duration", 0),
        f.get("weather_duration", 0) if f.get("weather") else 0,
        f.get("terrain_duration", 0) if f.get("terrain") else 0,
    )


def check(states, belief, species: str, item: str | None) -> None:
    """From the 5th end of turn on (before: the setter's item unknown, the belief's draw -- 8
    turns in the worlds with the item): our remaining turns are Showdown's; with the item, it is
    inferred in every world from then on, after the effect ended too; the control (none): no
    inference, the belief's mix."""
    for k in range(5, len(states)):
        left, items = view(states, belief, k, species)
        assert left == {truth(states[k])}, (k, left, truth(states[k]))
        if item is not None:
            assert items == {item}, (k, items)
        else:
            assert len(items) > 1, (k, items)


@needs_showdown
def test_light_clay_from_a_screen_that_lasts(belief):
    turns = [("move 1", "move 3")] + [("move 3", "move 3")] * 8
    check(ec.run_showdown(hatterene("Light Clay"), BLISSEY, turns), belief, "hatterene",
          "lightclay")  # fmt: skip
    # (the control: 5 turns, no inference -- Weakness Policy: an item the log does not name)
    check(ec.run_showdown(hatterene("Weakness Policy"), BLISSEY, turns), belief, "hatterene", None)


@needs_showdown
def test_a_rock_from_a_weather_that_lasts(belief):
    """Sand Stream's sand (the setter: the [of] of its -weather line) with Smooth Rock."""
    turns = [("move 1", "move 3")] * 9
    check(ec.run_showdown(tyranitar("Smooth Rock"), BLISSEY, turns), belief, "tyranitar",
          "smoothrock")  # fmt: skip
    check(ec.run_showdown(tyranitar("Weakness Policy"), BLISSEY, turns), belief, "tyranitar", None)


@needs_showdown
def test_terrain_extender_from_a_terrain_that_lasts(belief):
    turns = [("move 1", "move 3")] * 9
    check(ec.run_showdown(rillaboom("Terrain Extender"), BLISSEY, turns), belief, "rillaboom",
          "terrainextender")  # fmt: skip
    check(ec.run_showdown(rillaboom("Weakness Policy"), BLISSEY, turns), belief, "rillaboom", None)
