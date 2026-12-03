"""2026-11-10 (a ladder loss): a damaging hit with no Life Orb recoil after it rules Life Orb out
(agents/recoil); the damage posterior then reaches the strong items (damage_obs.STRONG_ITEMS);
and two moves in one stint rule the Choice items out in play too (engine_state._choice_free).

Dual: Showdown's own battles give the log; the readers and our state construction read it."""

import shutil

import pytest

from alpha_poke import enginecheck as ec
from alpha_poke.agents.recoil import _Reader, decide

needs_showdown = pytest.mark.skipif(
    shutil.which("node") is None or not (ec.SIM / "index.js").exists(),
    reason="needs node and the built Showdown checkout (vendor/pokemon-showdown/dist/sim)",
)


def mon(species, item, ability, moves, evs="252 SpA / 4 SpD / 252 Spe", nature="Timid") -> str:
    return "\n".join([f"{species} @ {item}", f"Ability: {ability}", f"EVs: {evs}",
                      f"{nature} Nature", *[f"- {m}" for m in moves]])  # fmt: skip


BLISSEY = mon("Blissey", "Leftovers", "Natural Cure", ["Soft-Boiled", "Calm Mind", "Protect",
              "Seismic Toss"], "252 HP / 252 Def / 4 SpD", "Bold")  # fmt: skip


def log_of(p1, p2, turns, view="p2") -> list[list[str]]:
    states = ec.run_showdown(p1, p2, turns)
    lines = [ln for st in states for ln in ec.player_log(st.get("log", []), view)]
    return [ln.split("|") for ln in lines if ln.startswith("|")]


def ruled_out(log, may=lambda side, key, ability: False) -> set:
    r = _Reader()
    for p in log:
        r.feed(p)
    r.feed(["", "turn", "99"])
    return {k for k, h in r.clean.items() if decide(h, may)}


def deoxys(item: str) -> str:
    return mon("Deoxys-Speed", item, "Pressure", ["Psycho Boost", "Knock Off", "Taunt", "Spikes"])


@needs_showdown
def test_life_orb_recoil_or_none():
    """Deoxys-Speed's Psycho Boost into Blissey: with Life Orb its recoil shows -- no evidence;
    with Choice Specs none -- Life Orb ruled out."""
    orb = log_of(deoxys("Life Orb"), BLISSEY, [("move 1", "move 2")])
    specs = log_of(deoxys("Choice Specs"), BLISSEY, [("move 1", "move 2")])
    assert any("[from] item: Life Orb" in p for p in orb)
    assert ruled_out(orb) == set()
    assert ruled_out(specs) == {("p1", "deoxysspeed")}


CLEFABLE = mon("Clefable", "Life Orb", "Magic Guard", ["Moonblast", "Soft-Boiled", "Calm Mind",
               "Flamethrower"], "252 HP / 252 SpA / 4 SpD", "Modest")  # fmt: skip
LANDO = mon("Landorus", "Life Orb", "Sheer Force", ["Earth Power", "Sludge Bomb", "Rock Slide",
            "Psychic"], "252 SpA / 4 SpD / 252 Spe", "Timid")  # fmt: skip


@needs_showdown
def test_no_recoil_without_life_orb_meaning_none_is_no_evidence():
    """Magic Guard (Clefable) and Sheer Force on a move with a secondary (Landorus' Earth Power)
    take no recoil with Life Orb: no evidence where they are possible."""
    clef = log_of(CLEFABLE, BLISSEY, [("move 1", "move 2")])
    lando = log_of(LANDO, BLISSEY, [("move 1", "move 2")])
    assert not any("Life Orb" in "|".join(p) and p[1] == "-damage" for p in clef + lando)
    # (each its own: Moonblast has a secondary too -- one shared "may" let either rule cover both)
    assert ruled_out(clef, lambda s, k, a: a == "magicguard") == set()
    assert ruled_out(lando, lambda s, k, a: a == "sheerforce") == set()
    assert ruled_out(lando) == {("p1", "landorus")}  # (no Sheer Force possible: ruled out)
    # (their abilities known otherwise -- an Unaware Clefable, an Intimidate Landorus: ruled out)
    assert ruled_out(clef) == {("p1", "clefable")}


@needs_showdown
def test_an_attacker_that_faints_first_is_no_evidence():
    """A Rocky Helmet's chip faints the attacker before its recoil would come."""
    helmet = mon("Corviknight", "Rocky Helmet", "Pressure", ["Roost", "Body Press", "Defog",
                 "U-turn"], "252 HP / 252 Def / 4 SpD", "Impish")  # fmt: skip
    frail = mon("Shedinja", "Choice Band", "Wonder Guard", ["Shadow Sneak", "X-Scissor",
                "Protect", "Swords Dance"], "252 Atk / 4 SpD / 252 Spe", "Adamant")  # fmt: skip
    log = log_of(frail, helmet, [("move 1", "move 1")])
    assert any(p[1] == "faint" and "Shedinja" in p[2] for p in log if len(p) > 2)
    assert ruled_out(log) == set()


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


@needs_showdown
def test_the_belief_draws_no_life_orb_after_its_absent_recoil(belief):
    """From the other view (p2): Specs Deoxys-Speed hit without recoil -- no world holds Life Orb."""
    from test_damage_fallback import played_states

    one = played_states(deoxys("Choice Specs"), BLISSEY, [("move 1", "move 2")] * 2, belief, "p2")
    items = {str(m.item).lower() for w in one for m in w.side_two.pokemon
             if str(m.id).lower() == "deoxysspeed"}  # fmt: skip
    assert "lifeorb" not in items


GHOLDENGO = mon("Gholdengo", "Leftovers", "Good as Gold", ["Make It Rain", "Shadow Ball",
                "Nasty Plot", "Recover"], "252 HP / 252 SpA / 4 SpD", "Modest")  # fmt: skip
QUIET = mon("Blissey", "Heavy-Duty Boots", "Natural Cure", ["Calm Mind", "Protect", "Soft-Boiled",
            "Seismic Toss"], "252 HP / 252 Def / 4 SpD", "Bold")  # fmt: skip


@needs_showdown
def test_two_moves_in_a_stint_rule_the_choice_items_out_in_play(belief):
    """Gholdengo (Choice Scarf ~24% in the prior) uses two moves in one stint against a Blissey
    that only boosts (its Leftovers never shows): no world holds a Choice item. The control: the
    same move twice -- the prior's Choice items drawn."""
    from test_damage_fallback import built

    choice = {"choicespecs", "choiceband", "choicescarf"}

    def items(turns) -> set:
        b, names, _ = built(GHOLDENGO, QUIET, turns, belief, "p2")
        from alpha_poke.agents.engine_state import build_state

        out = set()
        for s in range(40):
            w = build_state(b, belief, names, __import__("random").Random(s))
            out |= {
                str(m.item).lower() for m in w.side_two.pokemon if str(m.id).lower() == "gholdengo"
            }
        return out

    assert not items([("move 1", "move 1"), ("move 2", "move 1")]) & choice
    assert items([("move 1", "move 1"), ("move 1", "move 1")]) & choice


OGERPON = mon("Ogerpon-Wellspring", "Wellspring Mask", "Water Absorb", ["Ivy Cudgel", "U-turn",
              "Horn Leech", "Spiky Shield"], "252 Atk / 4 SpD / 252 Spe", "Jolly")  # fmt: skip


@needs_showdown
def test_a_choice_specs_ko_reaches_choice_specs(belief):
    """The ladder game's case (gen9ou-<id>): Choice Specs Deoxys-Speed's Psycho Boost KOs a
    full Ogerpon-Wellspring; no recoil -- Life Orb ruled out; none of its usage items explains
    the damage -- the strong items join the candidates (damage_obs.STRONG_ITEMS): Choice Specs."""
    from alpha_poke.agents.damage_obs import damage_posteriors
    from alpha_poke.agents.engine_state import excluded_items
    from test_damage_fallback import built

    # (T1 Spiky Shield blocks it -- the first roll a crit with every seed here; T2 the KO)
    b, names, _ = built(deoxys("Choice Specs"), OGERPON + "\n\n" + BLISSEY,
                        [("move 1", "move 4"), ("move 1", "move 1")], belief, "p2")  # fmt: skip
    assert any(m.fainted for m in b.team.values())  # (the KO)
    theirs = list(b.opponent_team.values())
    post = damage_posteriors(b, belief, theirs, names, excluded=excluded_items(b, "p1"))
    mass: dict = {}
    for it, _ab, _sp, p in post.get("deoxysspeed", []):
        mass[it] = mass.get(it, 0.0) + p
    assert mass.get("lifeorb", 0.0) == 0.0
    assert mass.get("choicespecs", 0.0) > 0.8, mass
