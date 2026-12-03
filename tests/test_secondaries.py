"""Issue #48: a sure secondary that does not come is Covert Cloak (or Shield Dust) evidence.

Dual: Showdown's own battle (Salt Cure / Psychic Noise into a Corviknight with Covert Cloak and
with Leftovers) gives the log, the reader (agents/secondaries) reads it; then the belief takes
the item as revealed, and a mon that might hold Shield Dust instead is left alone."""

import logging
import random
import shutil

import pytest
from poke_env.battle import Battle

from alpha_poke import enginecheck as ec
from alpha_poke.agents.secondaries import _Reader, blocked_secondaries

needs_showdown = pytest.mark.skipif(
    shutil.which("node") is None or not (ec.SIM / "index.js").exists(),
    reason="needs node and the built Showdown checkout (vendor/pokemon-showdown/dist/sim)",
)

GARG = """Garganacl @ Leftovers
Ability: Purifying Salt
EVs: 252 HP / 4 Atk / 252 SpD
Careful Nature
- Salt Cure
- Protect
- Recover
- Stealth Rock"""

HATT = """Hatterene @ Leftovers
Ability: Magic Bounce
EVs: 252 HP / 252 SpA / 4 SpD
Quiet Nature
- Psychic Noise
- Draining Kiss
- Calm Mind
- Mystical Fire"""


def corv(item: str) -> str:
    return f"""Corviknight @ {item}
Ability: Pressure
EVs: 252 HP / 168 Def / 88 SpD
Impish Nature
- Roost
- Defog
- U-turn
- Body Press"""


def player_view(states, view: str = "p1") -> list[list[str]]:
    """The log as player ``view`` sees it: each split line once (both copies read as two
    switch-ins -- an Illusion suspect cleared by the second; 2026-11-09, #50's tests)."""
    lines = [ln for st in states for ln in ec.player_log(st.get("log", []), view)]
    return [ln.split("|") for ln in lines if ln.startswith("|")]


def showdown_log(attacker: str, item: str, move: str = "move 1") -> list[list[str]]:
    return player_view(ec.run_showdown(attacker, corv(item), [(move, "move 1"), (move, "move 2")]))


def read(lines) -> set:
    r = _Reader()
    for p in lines:
        r.feed(p)
    r.feed(["", "turn", "99"])  # (closes a hit pending at the end)
    return set(r.evidence)


@needs_showdown
@pytest.mark.parametrize(("attacker", "effect"), [(GARG, "Salt Cure"), (HATT, "move: Heal Block")])
def test_showdown_drops_a_sure_secondary_on_a_cloak_only(attacker, effect):
    cloak = showdown_log(attacker, "Covert Cloak")
    lefties = showdown_log(attacker, "Leftovers")
    started = lambda log: any(p[1] == "-start" and p[3] == effect for p in log if len(p) > 3)  # noqa: E731
    assert not started(cloak) and started(lefties)
    assert read(cloak) == {("p2", "corviknight")}
    assert read(lefties) == set()


def test_no_evidence_without_a_clean_hit():
    """A Substitute's hit, a miss, a knockout, the effect already on, a -block: no evidence."""
    base = [["", "switch", "p1a: Garganacl", "Garganacl, M", "100/100"],
            ["", "switch", "p2a: Bird", "Corviknight, M", "100/100"], ["", "turn", "1"]]  # fmt: skip
    hit = [["", "move", "p1a: Garganacl", "Salt Cure", "p2a: Bird"]]
    assert read(base + hit + [["", "-damage", "p2a: Bird", "88/100"]]) == {("p2", "corviknight")}
    sub = hit + [["", "-activate", "p2a: Bird", "move: Substitute", "[damage]"]]
    assert read(base + sub) == set()
    miss = [["", "move", "p1a: Garganacl", "Salt Cure", "p2a: Bird", "[miss]"], ["", "-miss", "p1a: Garganacl", "p2a: Bird"]]  # fmt: skip
    assert read(base + miss) == set()
    ko = hit + [["", "-damage", "p2a: Bird", "0 fnt"], ["", "faint", "p2a: Bird"]]
    assert read(base + ko) == set()
    salted = [["", "-start", "p2a: Bird", "Salt Cure"]]
    assert read(base + salted + hit + [["", "-damage", "p2a: Bird", "70/100"]]) == set()
    applied = hit + [
        ["", "-damage", "p2a: Bird", "88/100"],
        ["", "-start", "p2a: Bird", "Salt Cure"],
    ]
    assert read(base + applied) == set()
    # (a switch ends the effect: salted again later is no evidence either way until then)
    again = salted + [["", "switch", "p2a: Bird", "Corviknight, M", "70/100"]] + hit
    assert read(base + again + [["", "-damage", "p2a: Bird", "60/100"]]) == {("p2", "corviknight")}


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


def ladder_battle(lines: list[str]) -> Battle:
    b = Battle("battle-gen9ou-1", "us", logging.getLogger("t"), gen=9)
    b.player_role = "p1"
    side = [{"ident": "p1: Garganacl", "details": "Garganacl, L100", "condition": "400/400",
             "active": True, "moves": ["saltcure"], "baseAbility": "purifyingsalt",
             "item": "leftovers", "ability": "purifyingsalt",
             "stats": {"atk": 200, "def": 300, "spa": 100, "spd": 300, "spe": 100},
             "teraType": "Water", "terastallized": ""}]  # fmt: skip
    req = [{"move": "saltcure", "id": "saltcure", "pp": 24, "maxpp": 24, "disabled": False}]
    b.parse_request(
        {"active": [{"moves": req}], "side": {"name": "us", "id": "p1", "pokemon": side}, "rqid": 1}
    )
    for ln in ["|poke|p2|Corviknight, M|", "|switch|p1a: Garganacl|Garganacl|400/400",
               "|switch|p2a: Bird|Corviknight, M|100/100", "|turn|1", *lines]:  # fmt: skip
        b.parse_message(ln.split("|"))
    return b


def test_the_belief_takes_the_cloak_as_revealed(belief):
    """The ladder game's case (gen9ou-<id>): after Salt Cure hit without its effect, every
    world's Corviknight holds Covert Cloak; before, the belief's usual mix (mostly Rocky Helmet /
    Leftovers)."""
    from alpha_poke.agents.engine_state import build_state

    def items(lines):
        b = ladder_battle(lines)
        assert set(blocked_secondaries(b)) == ({("p2", "corviknight")} if lines else set())
        out = []
        for s in range(30):
            st = build_state(b, belief, ("Corviknight",), random.Random(s)).to_string()
            mon = [x for x in st.split("/")[1].split("=") if x.lower().startswith("corviknight")][0]
            out.append(mon.split(",")[10].lower() if len(mon.split(",")) > 10 else mon)
        return out

    before = items([])
    after = items(["|move|p1a: Garganacl|Salt Cure|p2a: Bird", "|-damage|p2a: Bird|88/100",
                   "|upkeep", "|turn|2"])  # fmt: skip
    assert sum("covertcloak" in x for x in after) == 30
    assert sum("covertcloak" in x for x in before) < 10


GARDEVOIR = """Gardevoir @ Choice Specs
Ability: Trace
EVs: 252 SpA / 4 SpD / 252 Spe
Timid Nature
- Psychic Noise
- Moonblast
- Mystical Fire
- Focus Blast"""

BRAVIARY_H = """Braviary-Hisui @ Assault Vest
Ability: Sheer Force
EVs: 252 HP / 252 SpA / 4 SpD
Modest Nature
- Psychic Noise
- Esper Wing
- Heat Wave
- U-turn"""


def raw_log(p1: str, p2: str, turns) -> list[list[str]]:
    return player_view(ec.run_showdown(p1, p2, turns))


@needs_showdown
def test_sheer_force_on_either_side_or_traced_is_no_evidence():
    """The 2026-11-09 review's case: Gardevoir Traces Braviary-Hisui's Sheer Force, both use
    Psychic Noise -- no Heal Block either way (Sheer Force deleted it), no item to infer: not the
    traced ability (the attacker's at the hit), not the opponent's possible one (unknown base)."""
    log = raw_log(GARDEVOIR, BRAVIARY_H, [("move 1", "move 1"), ("move 1", "move 1")])
    assert any(p[1] == "-ability" and p[3] == "Sheer Force" for p in log if len(p) > 3)  # (traced)
    assert not any(p[1] == "-start" and "Heal Block" in p[3] for p in log if len(p) > 3)
    r = _Reader()
    # (as engine_state's: Braviary-Hisui's ability unknown to us but Sheer Force possible)
    r.may_sheer_force = lambda side, species: species == "braviaryhisui"
    for p in log:
        r.feed(p)
    r.feed(["", "turn", "99"])
    assert set(r.evidence) == set()


@needs_showdown
def test_a_traced_ability_that_is_not_sheer_force_still_counts():
    """Gardevoir Traces Corviknight's Pressure: its Psychic Noise into the Covert Cloak is evidence
    again (the ability at the hit is known: not Sheer Force)."""
    log = raw_log(GARDEVOIR, corv("Covert Cloak"), [("move 1", "move 1"), ("move 1", "move 2")])
    assert not any(p[1] == "-start" and "Heal Block" in p[3] for p in log if len(p) > 3)
    assert read(log) == {("p2", "corviknight")}


GARDEVOIR_SWAP = """Gardevoir @ Leftovers
Ability: Synchronize
EVs: 252 HP / 252 SpA / 4 SpD
Modest Nature
- Skill Swap
- Psychic Noise
- Moonblast
- Calm Mind"""

GARDEVOIR_TRACE = """Gardevoir @ Leftovers
Ability: Trace
EVs: 252 HP / 252 SpA / 4 SpD
Modest Nature
- Moonblast
- Psychic Noise
- Calm Mind
- Protect"""

RIBOMBEE_HATTERENE = """Ribombee @ Focus Sash
Ability: Shield Dust
EVs: 252 SpA / 4 SpD / 252 Spe
Timid Nature
- Moonblast
- Sticky Web
- Stun Spore
- U-turn

Hatterene @ Leftovers
Ability: Magic Bounce
EVs: 252 HP / 252 SpA / 4 SpD
Quiet Nature
- Psychic Noise
- Draining Kiss
- Calm Mind
- Mystical Fire"""

GARGANACL_ONLY = GARG

ZOROARK_CORV = """Zoroark @ Covert Cloak
Ability: Illusion
EVs: 252 HP / 252 Def / 4 SpD
Bold Nature
- Nasty Plot
- Protect
- Sludge Bomb
- Flamethrower

Corviknight @ Rocky Helmet
Ability: Pressure
EVs: 252 HP / 168 Def / 88 SpD
Impish Nature
- Roost
- Defog
- U-turn
- Body Press"""


def reader_on(log, may=lambda side, species: False) -> dict:
    r = _Reader()
    r.may_sheer_force = may
    for p in log:
        r.feed(p)
    r.feed(["", "turn", "99"])
    return r.evidence


@needs_showdown
def test_a_skill_swapped_sheer_force_is_no_evidence():
    """The second review, 1: Skill Swap's protocol is -activate ... Skill Swap A B [of], not an
    -ability. Gardevoir swaps for Braviary-Hisui's Sheer Force, then its Psychic Noise into the
    Assault Vest: no Heal Block (Sheer Force) and no evidence."""
    log = raw_log(GARDEVOIR_SWAP, BRAVIARY_H, [("move 1", "move 4"), ("move 2", "move 4")])
    assert any(p[1] == "-activate" and "Skill Swap" in p[3] for p in log if len(p) > 3)
    assert not any(p[1] == "-start" and "Heal Block" in p[3] for p in log if len(p) > 3)
    assert ("p2", "braviaryhisui") not in reader_on(log)


@needs_showdown
def test_a_traced_shield_dust_on_the_target_is_no_evidence():
    """The second review, 2: Gardevoir Traces Ribombee's Shield Dust; Ribombee switches to
    Hatterene, whose Psychic Noise does nothing on the Gardevoir -- Shield Dust's doing (its
    ability at the hit), not an item."""
    log = raw_log(
        GARDEVOIR_TRACE, RIBOMBEE_HATTERENE, [("move 3", "switch 2"), ("move 3", "move 1")]
    )
    assert any(p[1] == "-ability" and p[3] == "Shield Dust" for p in log if len(p) > 3)
    assert not any(p[1] == "-start" and "Heal Block" in p[3] for p in log if len(p) > 3)
    assert ("p1", "gardevoir") not in reader_on(log)


@needs_showdown
def test_an_illusion_broken_by_the_hit_gives_the_evidence_to_the_mon_really_there():
    """The second review, 3: a Covert Cloak Zoroark disguised as the Rocky Helmet Corviknight is
    hit by Salt Cure; the replace after the hit shows it -- the evidence is the Zoroark's, not
    the Corviknight's."""
    log = raw_log(GARGANACL_ONLY, ZOROARK_CORV, [("move 1", "move 2"), ("move 1", "move 1")])
    assert any(p[1] == "replace" for p in log)
    assert set(reader_on(log)) == {("p2", "zoroark")}


DITTO = """Ditto @ Heavy-Duty Boots
Ability: Imposter
EVs: 252 HP / 252 Def / 4 SpD
Relaxed Nature
- Transform"""


@needs_showdown
def test_a_transformed_target_with_a_copied_shield_dust_is_no_evidence():
    """The third 2026-11-09 review: a Boots Ditto transforms (Imposter) into the Shield Dust
    Ribombee; Hatterene comes in and its Psychic Noise does nothing -- Shield Dust's doing. The
    transformed target gives no item evidence (before: Covert Cloak, through Ditto's Limber)."""
    log = raw_log(DITTO, RIBOMBEE_HATTERENE, [("move 1", "switch 2"), ("move 1", "move 1")])
    assert any(p[1] == "-transform" for p in log)
    assert not any(p[1] == "-start" and "Heal Block" in p[3] for p in log if len(p) > 3)
    assert ("p1", "ditto") not in reader_on(log)
