"""The belief fused with the set library (issue #56: agents/set_library, engine_state._fused_set),
on a belief with ``library`` -- off by default until its search A/B. Off, the worlds are exactly
the belief's before the library (pinned); on, a world never takes a library set that contradicts
what the battle established, its item and moves come from one set, and the item's marginal is
the fused one."""

import hashlib
import logging
import os
import random
import subprocess
import sys

import pytest
from poke_env.battle import Battle, Pokemon

NAMES = ("Kyurem", "Slowking-Galar", "Great Tusk", "Kingambit", "Iron Valiant", "Dragapult")

# sha256 of _digest()'s draws (PYTHONHASHSEED=0, the fixture belief), computed with the code
# before the library (5e9dec3f): the switch off must keep them bit for bit. (2026-11-29, the
# fixture's games replaced by our evaluation games: recomputed with 5e9dec3f's src/ on the new
# fixture data; the same procedure gives the former pin d30c27a4... on the former data)
PINNED = "106432b673e5ab7764ebde6db9a070509dabdad3867e6c49bf74c9ea52520004"


def _mon(species: str, *moves: str, item: str | None = None) -> Pokemon:
    mon = Pokemon(species=species, gen=9)
    for m in moves:
        mon._add_move(m)
    if item is not None:
        mon.item = item
    return mon


def _battle() -> Battle:
    """Our Garchomp against their Gholdengo (Make It Rain shown) with five more in the preview."""
    b = Battle("battle-gen9ou-56", "us", logging.getLogger("t"), gen=9)
    b.player_role = "p1"
    moves = ("earthquake", "swordsdance", "stealthrock", "scaleshot")
    side = [{"ident": "p1: Garchomp", "details": "Garchomp, L100", "condition": "357/357",
             "active": True, "moves": list(moves), "baseAbility": "roughskin",
             "item": "rockyhelmet", "ability": "roughskin",
             "stats": {"atk": 296, "def": 289, "spa": 176, "spd": 207, "spe": 303},
             "teraType": "Steel", "terastallized": ""}]  # fmt: skip
    req = [{"move": m, "id": m, "pp": 8, "maxpp": 8, "disabled": False} for m in moves]
    b.parse_request(
        {"active": [{"moves": req}], "side": {"name": "us", "id": "p1", "pokemon": side}, "rqid": 1}
    )
    lines = ["|poke|p2|Gholdengo|", "|poke|p2|Great Tusk, L100|", "|poke|p2|Kingambit|",
             "|poke|p2|Dragapult|", "|poke|p2|Slowking-Galar|", "|poke|p2|Kyurem|",
             "|switch|p1a: Garchomp|Garchomp|357/357", "|switch|p2a: Gholdengo|Gholdengo|100/100",
             "|turn|1", "|move|p2a: Gholdengo|Make It Rain|p1a: Garchomp",
             "|-damage|p1a: Garchomp|250/357", "|move|p1a: Garchomp|Earthquake|p2a: Gholdengo",
             "|-damage|p2a: Gholdengo|40/100", "|turn|2"]  # fmt: skip
    for line in lines:
        b.parse_message(line.split("|"))
    return b


def _cases():
    from alpha_poke.agents.damage import Spread
    from alpha_poke.agents.damage_obs import OTHER
    from alpha_poke.agents.engine_state import KnownSet

    timid = Spread("timid", (0, 0, 0, 252, 4, 252))
    jolly = Spread("jolly", (0, 252, 0, 0, 4, 252))
    dmg = [("choicespecs", "infiltrator", timid, 0.5), ("lifeorb", "infiltrator", timid, 0.3),
           ("choiceband", "clearbody", jolly, 0.1), (OTHER, "infiltrator", timid, 0.1)]  # fmt: skip
    return [
        (_mon("dragapult"), {}),
        (_mon("dragapult", "dracometeor", "shadowball"), {}),
        (_mon("dragapult", "dracometeor"), {"dmg_post": dmg}),
        (_mon("greattusk", "headlongrush", "icespinner", "rapidspin"), {}),
        (_mon("slowkinggalar", "sludgebomb"), {}),
        (_mon("kingambit", item="leftovers"), {}),
        (_mon("kyurem"), {"known": KnownSet(moves=["icebeam"], item="choicespecs")}),
        (_mon("ironvaliant", "moonblast"), {"known": KnownSet(moves=[], no_choice=True)}),
        (_mon("greattusk"), {"no_items": ("heavydutyboots",), "speed_obs": []}),
        (_mon("kingambit", "suckerpunch"), {"inferred_item": "covertcloak"}),
        (_mon("ogerponwellspring"), {}),
    ]


def _digest() -> str:
    """Fixed-seed draws with the switch off: sample_set's over cases that reach its paths (known
    parts, F1's candidates, ruled-out / inferred items, the move order) and build_state's worlds."""
    from alpha_poke.agents.belief_state import BeliefModel
    from alpha_poke.agents.engine_state import build_state, sample_set

    belief = BeliefModel.load()
    h = hashlib.sha256()
    for mon, kw in _cases():
        for j in range(200):
            s = sample_set(belief, mon, NAMES, random.Random(j), 1.0, **kw)
            h.update(repr((s.moves, s.item, s.ability, s.tera, s.stats, s.nature, s.evs,
                           s.forme)).encode())  # fmt: skip
    b = _battle()
    names = tuple(belief.display(m.species) for m in b.teampreview_opponent_team)
    for j in range(16):
        h.update(
            build_state(b, belief, names, random.Random(j), move_beta=1.0).to_string().encode()
        )
    return h.hexdigest()


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


def test_switch_off_worlds_are_the_belief_before_the_library():
    env = {k: v for k, v in os.environ.items() if not k.startswith("ALPHA_BELIEF")}
    out = subprocess.run([sys.executable, __file__], env={**env, "PYTHONHASHSEED": "0"},
                         capture_output=True, text=True, check=True, timeout=600)  # fmt: skip
    assert out.stdout.strip().splitlines()[-1] == PINNED


def _draws(belief, mon, n=400, **kw) -> list:
    from alpha_poke.agents.engine_state import sample_set

    return [sample_set(belief, mon, NAMES, random.Random(j), 1.0, **kw) for j in range(n)]


def _key(s) -> tuple:
    return (s.moves, s.item, s.ability, s.tera, s.stats, s.nature, s.evs, s.forme)


def test_switch_off_never_reads_the_library(belief, monkeypatch):
    """Off: no library call at all; on with no set that fits: the belief's own draws."""
    from alpha_poke.agents import set_library

    off = [[_key(s) for s in _draws(belief, mon, 50, **kw)] for mon, kw in _cases()]

    def boom(*a, **kw):
        raise AssertionError("the library read with the switch off")

    with monkeypatch.context() as m:
        m.setattr(set_library, "pool", boom)
        assert off == [[_key(s) for s in _draws(belief, mon, 50, **kw)] for mon, kw in _cases()]
    try:
        set_library.use({})
        belief.library = True
        assert off == [[_key(s) for s in _draws(belief, mon, 50, **kw)] for mon, kw in _cases()]
    finally:
        belief.library = False
        set_library.use(None)


# Dragapult's library in the tests: Spore and Splash are no Dragapult move (the belief never
# draws them), so a world with one has its moves from that set
SPECS = ("dracometeor", "shadowball", "spore", "uturn")
SCARF = ("dracometeor", "shadowball", "splash", "uturn")
LIBRARY = {
    "dragapult": [
        ("choicespecs", "infiltrator", "fairy", SPECS),
        ("choicespecs", "infiltrator", "fairy", SPECS),
        ("choicescarf", "clearbody", "ghost", SCARF),
        ("heavydutyboots", "infiltrator", "dragon", ("dracometeor", "hex", "uturn", "willowisp")),
    ]
}


@pytest.fixture
def on(belief):
    from alpha_poke.agents import set_library
    from alpha_poke.agents.set_library import LibSet

    set_library.use({sid: [LibSet(tuple(sorted(mv)), it, ab, te) for it, ab, te, mv in v]
                     for sid, v in LIBRARY.items()})  # fmt: skip
    belief.library = True
    yield belief
    belief.library = False
    set_library.use(None)


def test_pool_leaves_out_what_the_battle_contradicts():
    from alpha_poke.agents import set_library
    from alpha_poke.agents.set_library import LibSet

    a = LibSet(SPECS, "choicespecs", "infiltrator", "fairy")
    b = LibSet(tuple(sorted(SCARF)), "choicescarf", "clearbody", "")
    set_library.use({"dragapult": [a, b]})
    try:
        assert set_library.pool("dragapult", ["spore"], None, None, None) == (a,)
        assert set_library.pool("dragapult", [], "choicescarf", None, None) == (b,)
        assert set_library.pool("dragapult", [], None, None, None, ("choicespecs",)) == (b,)
        assert set_library.pool("dragapult", [], None, "clearbody", None) == (b,)
        assert set_library.pool("dragapult", [], None, None, "ghost") == (b,)  # (b: none named)
        assert set_library.pool("dragapult", ["hex"], None, None, None) == ()
    finally:
        set_library.use(None)


def test_a_world_takes_its_library_parts_from_one_set(on):
    """Three moves shown, three sets fit (two Specs, one Scarf): the fourth move is a library
    set's in N / (N + 0.5) of the worlds, the item in N / (N + 6) -- the same set's, one uniform
    deciding both (the rest of the item: the belief's given that set's moves)."""
    from alpha_poke.agents import set_library

    draws = _draws(on, _mon("dragapult", "dracometeor", "shadowball", "uturn"), 2000)
    lam_m = set_library.weight(3, set_library.ALPHA_MOVES[3])
    lam_i = set_library.weight(3, set_library.ALPHA_ITEM)
    spore = [s for s in draws if "spore" in s.moves]
    splash = [s for s in draws if "splash" in s.moves]
    assert abs((len(spore) + len(splash)) / len(draws) - lam_m) < 0.03
    # (with the set's moves, its item at least lambda_i / lambda_m of the time)
    for group, item in ((spore, "choicespecs"), (splash, "choicescarf")):
        assert sum(s.item == item for s in group) / len(group) > 0.9 * lam_i / lam_m
    specs = sum(s.item == "choicespecs" for s in draws) / len(draws)
    assert specs > 0.9 * lam_i * 2 / 3


def test_a_world_keeps_the_revealed_and_ruled_out(on):
    from alpha_poke.agents.engine_state import KnownSet, _status

    shown = ("dracometeor", "shadowball", "uturn")
    # the item revealed: that item's sets alone
    draws = _draws(on, _mon("dragapult", *shown, item="choicescarf"), 200)
    assert all(s.item == "choicescarf" and "spore" not in s.moves for s in draws)
    assert sum("splash" in s.moves for s in draws) > 100
    # an item the log rules out: never, nor its sets' moves
    draws = _draws(on, _mon("dragapult", *shown), 200, no_items=("choicespecs",))
    assert not any(s.item == "choicespecs" or "spore" in s.moves for s in draws)
    # an inferred item (issue #48): as revealed
    draws = _draws(on, _mon("dragapult", *shown), 200, inferred_item="choicespecs")
    assert all(s.item == "choicespecs" and "splash" not in s.moves for s in draws)
    # no Choice item (two moves in one stint): no Choice set
    draws = _draws(on, _mon("dragapult", *shown), 200, known=KnownSet(moves=[], no_choice=True))
    assert not any(s.item.startswith("choice") or "spore" in s.moves or "splash" in s.moves
                   for s in draws)  # fmt: skip
    # the ability shown: the sets with another one never
    mon = _mon("dragapult", *shown)
    mon.ability = "infiltrator"
    assert not any("splash" in s.moves for s in _draws(on, mon, 200))
    # a status move shown: no Assault Vest (its sets neither)
    draws = _draws(on, _mon("dragapult", "willowisp"), 200)
    assert not any(s.item == "assaultvest" for s in draws)
    assert all(not any(map(_status, s.moves)) for s in draws if s.item == "assaultvest")


def test_damage_evidence_has_the_last_word(on):
    """F1 explains the hits by a Life Orb only: every world holds one, F1's ability with it; no
    world takes a set's item and moves together then (the sets hold Choice items). Both items
    explaining the hits alike: the fused prior decides -- the library's Choice Specs far more
    often than the belief alone draws it, its set's moves with it."""
    from alpha_poke.agents.damage import Spread

    timid = Spread("timid", (0, 0, 0, 252, 4, 252))
    dmg = [("lifeorb", "infiltrator", timid, 1.0), ("choicespecs", "infiltrator", timid, 0.0),
           ("choicescarf", "clearbody", timid, 0.0)]  # fmt: skip
    mon = _mon("dragapult", "dracometeor", "shadowball", "uturn")
    draws = _draws(on, mon, 200, dmg_post=dmg)
    assert all(s.item == "lifeorb" and s.ability == "infiltrator" for s in draws)
    dmg = [("choicespecs", "infiltrator", timid, 0.5), ("lifeorb", "infiltrator", timid, 0.5)]
    draws = _draws(on, mon, 400, dmg_post=dmg)
    specs = [s for s in draws if s.item == "choicespecs"]
    on.library = False
    off = sum(s.item == "choicespecs" for s in _draws(on, mon, 400, dmg_post=dmg))
    on.library = True
    assert len(specs) > off + 40
    assert sum("spore" in s.moves for s in specs) > 0.6 * len(specs)


def test_a_repeat_opponents_past_set_stays_and_the_library_fills_the_rest(on):
    """Issue #45 x #56: a past game's set (engine_state.history_known's KnownSet: its moves,
    item, tera type) is kept whole in every world; the library fills only what that game did not
    show, from its sets that fit it. A past set no library set fits: the belief's draws, as with
    the switch off."""
    from alpha_poke.agents import set_library
    from alpha_poke.agents.engine_state import KnownSet

    past = KnownSet(moves=["dracometeor", "shadowball"], item="choicescarf", tera="ghost")
    draws = _draws(on, _mon("dragapult"), 1000, known=past)
    assert all({"dracometeor", "shadowball"} <= set(s.moves) for s in draws)
    assert all(s.item == "choicescarf" and s.tera == "ghost" for s in draws)
    # (the Scarf set's moves -- Splash, no belief move -- in lambda_moves of the worlds: one set
    # fits, the past game's two moves as revealed)
    lam = set_library.weight(1, set_library.alpha_moves(2))
    assert abs(sum("splash" in s.moves for s in draws) / len(draws) - lam) < 0.04
    assert not any("spore" in s.moves for s in draws)  # (the Specs sets': not this item)
    odd = KnownSet(moves=["hex", "dracometeor"], item="choicescarf")
    keys = [_key(s) for s in _draws(on, _mon("dragapult"), 100, known=odd)]
    on.library = False
    assert keys == [_key(s) for s in _draws(on, _mon("dragapult"), 100, known=odd)]
    on.library = True


def test_the_variants_min_k_and_lambda_max(on, monkeypatch):
    """MIN_K: fewer moves revealed -> the belief's draws, as with the switch off; LAMBDA_MAX caps
    a slot's library share."""
    from alpha_poke.agents import set_library

    shown = ("dracometeor", "shadowball", "uturn")
    monkeypatch.setattr(set_library, "MIN_K", 4)
    keys = [_key(s) for s in _draws(on, _mon("dragapult", *shown), 100)]
    on.library = False
    assert keys == [_key(s) for s in _draws(on, _mon("dragapult", *shown), 100)]
    on.library = True
    monkeypatch.setattr(set_library, "MIN_K", 0)
    monkeypatch.setattr(set_library, "LAMBDA_MAX", 0.2)
    draws = _draws(on, _mon("dragapult", *shown), 2000)
    lib = sum("spore" in s.moves or "splash" in s.moves for s in draws) / len(draws)
    assert abs(lib - 0.2) < 0.03


if __name__ == "__main__":
    print(_digest())
