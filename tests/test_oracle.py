"""The oracle belief (issue #65, the paper's C7 / C8; agents.oracle): off, the worlds exactly the
belief's; "sets", the opposing sets the true ones where the battle has not shown them; "moves",
only the moves, the rest the belief's draw; the reveal bits and the PP as for any world."""

import logging
import random

import pytest
from poke_env.battle import Battle
from poke_env.teambuilder import Teambuilder

from alpha_poke.agents.damage import Spread, calc_stats
from alpha_poke.agents.engine_state import GEN, build_state
from alpha_poke.agents.oracle import check_mode, true_sets
from alpha_poke.train.positions import reveal_flags

NAMES = ("Kingdra", "Gholdengo")
TEAM = """Kingdra @ Choice Specs
Ability: Swift Swim
Tera Type: Water
EVs: 4 HP / 252 SpA / 252 Spe
Modest Nature
IVs: 0 Atk
- Draco Meteor
- Hydro Pump
- Flip Turn
- Rain Dance

Gholdengo @ Air Balloon
Ability: Good as Gold
Tera Type: Fairy
EVs: 252 HP / 4 SpA / 252 Spe
Timid Nature
- Make It Rain
- Shadow Ball
- Nasty Plot
- Recover
"""
PACKED = Teambuilder.join_team(Teambuilder.parse_showdown_team(TEAM))


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


def battle(knocked: bool = False) -> Battle:
    """Our Garchomp against Kingdra (Draco Meteor used once) and Gholdengo (preview only)."""
    b = Battle("battle-gen9ou-1", "us", logging.getLogger("t"), gen=9)
    b.player_role = "p1"
    side = [{"ident": "p1: Garchomp", "details": "Garchomp, L100", "condition": "300/400",
             "active": True, "moves": ["earthquake"], "baseAbility": "roughskin",
             "item": "leftovers", "ability": "roughskin",
             "stats": {"atk": 200, "def": 200, "spa": 200, "spd": 200, "spe": 200},
             "teraType": "Normal", "terastallized": ""}]  # fmt: skip
    req = [{"move": "earthquake", "id": "earthquake", "pp": 8, "maxpp": 8, "disabled": False}]
    b.parse_request(
        {"active": [{"moves": req}], "side": {"name": "us", "id": "p1", "pokemon": side}, "rqid": 1}
    )
    lines = ["|poke|p2|Kingdra, M|", "|poke|p2|Gholdengo|",
             "|switch|p1a: Garchomp|Garchomp|400/400", "|switch|p2a: Kingdra|Kingdra, M|100/100",
             "|turn|1", "|move|p2a: Kingdra|Draco Meteor|p1a: Garchomp",
             "|-damage|p1a: Garchomp|300/400", "|turn|2"]  # fmt: skip
    if knocked:
        lines.insert(-1, "|-enditem|p2a: Kingdra|Choice Specs|[from] move: Knock Off")
    for line in lines:
        b.parse_message(line.split("|"))
    return b


def side_two(state) -> dict:
    return {str(p.id).lower(): p for p in state.side_two.pokemon if p.id}


def world(belief, mode=None, knocked=False, seed=3):
    rng = random.Random(seed)
    kw = {} if mode is None else {"oracle": (mode, true_sets(PACKED))}
    st = build_state(battle(knocked), belief, NAMES, rng, move_beta=1.0, **kw)
    return st, rng.random()  # (the generator after: the oracle draws nothing more)


def test_check_mode():
    assert check_mode(None) is None and check_mode("") is None
    assert check_mode("sets") == "sets" and check_mode("moves") == "moves"
    with pytest.raises(ValueError):
        check_mode("items")


def test_off_is_the_beliefs_worlds_bit_for_bit(belief):
    a, after_a = world(belief)
    b, after_b = world(belief)
    assert a.to_string() == b.to_string() and after_a == after_b
    # an oracle draws the belief's world first: the generator advances the same
    _, after_sets = world(belief, "sets")
    _, after_moves = world(belief, "moves")
    assert after_sets == after_a == after_moves


def test_sets_are_the_true_ones(belief):
    for seed in range(4):
        st, _ = world(belief, "sets", seed=seed)
        mons = side_two(st)
        k, g = mons["kingdra"], mons["gholdengo"]
        assert {m.id for m in k.moves} == {"dracometeor", "hydropump", "flipturn", "raindance"}
        assert {m.id for m in g.moves} == {"makeitrain", "shadowball", "nastyplot", "recover"}
        assert (k.item, k.ability, str(k.tera_type).lower()) == (
            "choicespecs",
            "swiftswim",
            "water",
        )
        assert (g.item, g.ability, str(g.tera_type).lower()) == (
            "airballoon",
            "goodasgold",
            "fairy",
        )
        assert str(k.nature).lower() == "modest" and str(g.nature).lower() == "timid"
        want = calc_stats(GEN.pokedex["kingdra"]["baseStats"], Spread("modest", (4, 0, 0, 252, 0, 252)),
                          ivs=(31, 0, 31, 31, 31, 31))  # fmt: skip
        assert (k.special_attack, k.speed, k.attack) == (want["spa"], want["spe"], want["atk"])
        assert k.maxhp == want["hp"]
        # PP: the used move's uses taken, the others full
        pp = {m.id: m.pp for m in k.moves}
        assert pp["dracometeor"] == 7 and pp["hydropump"] == 8 and pp["raindance"] == 8


def test_moves_only_keeps_the_beliefs_other_draws(belief):
    for seed in range(4):
        plain, _ = world(belief, seed=seed)
        st, _ = world(belief, "moves", seed=seed)
        p, k = side_two(plain)["kingdra"], side_two(st)["kingdra"]
        assert {m.id for m in k.moves} == {"dracometeor", "hydropump", "flipturn", "raindance"}
        assert (k.item, k.ability, k.tera_type, k.nature) == (
            p.item,
            p.ability,
            p.tera_type,
            p.nature,
        )
        assert (k.speed, k.special_attack, k.maxhp) == (p.speed, p.special_attack, p.maxhp)
        # the revealed move stays in its slot
        assert [m.id for m in p.moves].index("dracometeor") == [m.id for m in k.moves].index(
            "dracometeor"
        )


def test_what_the_battle_shows_stays(belief):
    """A knocked-off item stays gone (the set's item is the original one)."""
    st, _ = world(belief, "sets", knocked=True)
    assert side_two(st)["kingdra"].item == "none"


def test_reveal_bits_unchanged(belief):
    """The network still sees one revealed move (Draco Meteor) and nothing else of Kingdra's set:
    the true moves fill unrevealed slots, read as unrevealed."""
    b = battle()
    theirs = list(b.opponent_team.values())
    for mode in (None, "sets", "moves"):
        st, _ = world(belief, mode)
        flags = reveal_flags(st, theirs, [])
        k = next(i for i, p in enumerate(st.side_two.pokemon) if str(p.id).lower() == "kingdra")
        bits = flags[6 + k]
        assert bits & 1 and not bits & 0b1110  # (seen; item, ability, tera unrevealed)
        assert bin(bits >> 4).count("1") == 1  # (one move revealed)


def test_player_switch(belief):
    """A search player with the oracle needs the opponent's team (the arena gives it); off it
    passes nothing to build_worlds."""
    from alpha_poke.agents.search_player import SearchPlayer

    p = SearchPlayer.__new__(SearchPlayer)
    assert p._oracle_kw() == {}  # (a player built without __init__: off)
    p.oracle, p._oracle_sets = None, None
    p.set_opponent_team(PACKED)
    assert p._oracle_kw() == {}
    p.oracle = "sets"
    with pytest.raises(RuntimeError):
        p._oracle_kw()
    p.set_opponent_team(PACKED)
    mode, sets = p._oracle_kw()["oracle"]
    assert mode == "sets" and set(sets) == {"kingdra", "gholdengo"}
