"""A repeat opponent's past sets in the worlds (issue #45, engine_state.history_known): off or
without that species' history the worlds are exactly the belief's; with it, the player's set in
a share of the worlds, never a set this game has contradicted."""

import collections
import logging
import random

import pytest
from poke_env.battle import Battle, Pokemon

from alpha_poke.agents.engine_state import build_state, history_known

NAMES = ("Kingdra", "Gholdengo")
SPECS = {"moves": ["Draco Meteor"], "item": "Choice Specs", "ability": None, "tera": None}


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


def battle() -> Battle:
    b = Battle("battle-gen9ou-1", "us", logging.getLogger("t"), gen=9)
    b.player_role = "p1"
    side = [{"ident": "p1: Garchomp", "details": "Garchomp, L100", "condition": "400/400",
             "active": True, "moves": ["earthquake"], "baseAbility": "roughskin",
             "item": "leftovers", "ability": "roughskin",
             "stats": {"atk": 200, "def": 200, "spa": 200, "spd": 200, "spe": 200},
             "teraType": "Normal", "terastallized": ""}]  # fmt: skip
    req = [{"move": "earthquake", "id": "earthquake", "pp": 8, "maxpp": 8, "disabled": False}]
    b.parse_request(
        {"active": [{"moves": req}], "side": {"name": "us", "id": "p1", "pokemon": side}, "rqid": 1}
    )
    for line in ["|poke|p2|Kingdra, M|", "|poke|p2|Gholdengo|",
                 "|switch|p1a: Garchomp|Garchomp|400/400", "|switch|p2a: Kingdra|Kingdra, M|100/100",
                 "|turn|1"]:  # fmt: skip
        b.parse_message(line.split("|"))
    return b


def test_no_history_leaves_the_worlds_exactly_the_beliefs(belief):
    """Off (None), empty, or a history of other species only: the same worlds, draw for draw."""
    plain = build_state(battle(), belief, NAMES, random.Random(3)).to_string()
    for h in (None, {}, {"pelipper": [(1.0, SPECS)]}):
        kw = {} if h is None else {"history": h}
        assert build_state(battle(), belief, NAMES, random.Random(3), **kw).to_string() == plain


def test_a_repeat_opponents_set_fills_a_share_of_the_worlds():
    """Three past games with Choice Specs Draco Meteor: about W / (W + 2) = 60% of the worlds
    take it (the rest the belief's); one game: about a third."""
    mon = Pokemon(species="kingdra", gen=9)
    rng = random.Random(0)
    got = [history_known(mon, NAMES, {"kingdra": [(1.0, SPECS)] * 3}, rng) for _ in range(2000)]
    share = sum(k is not None for k in got) / len(got)
    assert 0.55 < share < 0.65
    k = next(k for k in got if k is not None)
    assert k.item == "choicespecs" and k.moves == ["dracometeor"]
    one = [history_known(mon, NAMES, {"kingdra": [(1.0, SPECS)]}, rng) for _ in range(2000)]
    assert 0.28 < sum(k is not None for k in one) / 2000 < 0.39
    # (many games: still at most HISTORY_MAX, the belief keeps a share)
    many = [history_known(mon, NAMES, {"kingdra": [(1.0, SPECS)] * 50}, rng) for _ in range(2000)]
    assert sum(k is not None for k in many) / 2000 < 0.88


def test_a_set_this_game_contradicts_is_never_used():
    """The mon showed another item, or moves that with the past set's make more than four: that
    set is out; a set consistent with what it showed is used (weighted by its games)."""
    rng = random.Random(1)
    lefties = Pokemon(species="kingdra", gen=9)
    lefties.item = "leftovers"
    h = {"kingdra": [(1.0, SPECS)] * 5}
    assert all(history_known(lefties, NAMES, h, rng) is None for _ in range(300))
    four = Pokemon(species="kingdra", gen=9)
    for m in ("hydropump", "icebeam", "flipturn", "raindance"):
        four._add_move(m)
    assert all(history_known(four, NAMES, h, rng) is None for _ in range(300))
    other = {"moves": ["Hydro Pump", "Ice Beam"], "item": "Life Orb", "ability": None, "tera": None}
    mixed = {"kingdra": [(1.0, SPECS)] * 3 + [(3.0, other)]}
    items = collections.Counter(
        k.item for k in (history_known(lefties, NAMES, mixed, rng) for _ in range(500)) if k
    )
    assert set(items) == set()  # (Leftovers shown: both past sets contradict it)
    plain = Pokemon(species="kingdra", gen=9)
    items = collections.Counter(
        k.item for k in (history_known(plain, NAMES, mixed, rng) for _ in range(2000)) if k
    )
    assert 0.35 < items["choicespecs"] / sum(items.values()) < 0.65


def test_a_set_goes_with_its_teammates():
    """The user, 2026-11-09: one mon, two roles in two teams. With this game's teammates those
    of team x, x's set is drawn far more often than y's; in a team unlike both, the history is
    trusted less (fewer worlds take a past set)."""
    mon = Pokemon(species="kingdra", gen=9)
    x = ["Kingdra", "Pelipper", "Raging Bolt", "Iron Treads", "Kingambit", "Zamazenta-*"]
    y = ["Kingdra", "Torkoal", "Venusaur", "Great Tusk", "Gholdengo", "Dragonite"]
    rain = {"moves": ["Draco Meteor"], "item": "Choice Specs", "ability": None, "tera": None}
    sun = {
        "moves": ["Dragon Dance", "Waterfall"],
        "item": "Lum Berry",
        "ability": None,
        "tera": None,
    }
    h = {"kingdra": [(1.0, {**rain, "team": x}), (1.0, {**sun, "team": y})]}
    rng = random.Random(2)
    got = [history_known(mon, tuple(x), h, rng) for _ in range(3000)]
    items = collections.Counter(k.item for k in got if k)
    assert items["choicespecs"] > 3 * items["lumberry"]
    other = ("Kingdra", "Gliscor", "Toxapex", "Corviknight", "Clodsire", "Clefable")
    used_x = sum(k is not None for k in got) / len(got)
    used_other = sum(history_known(mon, other, h, rng) is not None for _ in range(3000)) / 3000
    # (weights 1 + 0.25 against 0.25 + 0.25: shares 1.25 / 3.25 and 0.5 / 2.5)
    assert abs(used_x - 0.385) < 0.03 and abs(used_other - 0.2) < 0.03
