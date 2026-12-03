"""Dual tests (Showdown vs our engine) for two mechanics the 2026-11-11 ladder losses leaned on
(issue #60's pilot, the agents' diagnoses):

- Body Press at +6 Defense (a +6 Iron Defense / Substitute Zamazenta swept from 5 mons to 2;
  our teammates switched into its Body Press one after another): the damage, Showdown's
  getDamage vs the engine's.
- First Impression (+2, only on the user's first turn out) against Thunderclap (+1, only if the
  target is about to attack): a fresh Tera Bug Lokix OHKO'd our Raging Bolt.
"""

import poke_engine as pe

from alpha_poke import enginecheck as ec
from test_dual_engine import _full_hinted, _keys  # noqa: E402

ZAMAZENTA = """Zamazenta @ Leftovers
Ability: Dauntless Shield
Tera Type: Fire
EVs: 252 HP / 252 Def / 4 Spe
Impish Nature
- Body Press
- Iron Defense
- Crunch
- Substitute"""

BLISSEY = """Blissey @ Heavy-Duty Boots
Ability: Natural Cure
Tera Type: Fairy
EVs: 252 HP / 252 Def / 4 SpD
Bold Nature
- Soft-Boiled
- Calm Mind
- Seismic Toss
- Thunder Wave"""

IRON_TREADS = """Iron Treads @ Leftovers
Ability: Quark Drive
Tera Type: Ghost
EVs: 252 HP / 4 Atk / 252 Spe
Jolly Nature
- Stealth Rock
- Earthquake
- Knock Off
- Rapid Spin"""


def _engine_max(state: dict, ours: str, theirs: str, side: str) -> int:
    """The engine's max damage (no crit) of ``ours`` on the other active, from Showdown's state."""
    st = ec.engine_state(state)
    one, two = pe.calculate_damage(st, ours, theirs, True)
    rolls = one if side == "p1" else two
    return int(max(rolls[:1])) if rolls else 0


def test_body_press_at_plus_six_defense():
    """Iron Defense three times (+1 from Dauntless Shield: +6), then Body Press into Iron Treads
    (super effective): Showdown's max damage vs the engine's, at +0 and at +6."""
    turns = [("move irondefense", "move stealthrock")] * 3 + [
        ("move bodypress", "move stealthrock")
    ]
    states = ec.run_showdown(ZAMAZENTA, IRON_TREADS, turns, damage_probe=True, force_random=False)
    assert any("|-boost|p1a: Zamazenta|def|" in ln for st in states for ln in st["log"])
    for k in (0, 3):  # (+1 on entry, then +6 before the Body Press)
        sd = states[k]["damage"]["p1"].get("bodypress")
        eng = _engine_max(states[k], "bodypress", "stealthrock", "p1")
        assert sd is not None and eng == sd, (k, sd, eng)
        print(f"Body Press max damage after turn {k}: Showdown {sd}, engine {eng}")
    # (Iron Treads, their only mon, falls to it: the game ends -- the turn's HP is compared on
    # a target that survives, a Corviknight resisting Fighting)
    corv = """Corviknight @ Leftovers
Ability: Pressure
Tera Type: Dragon
EVs: 252 HP / 168 Def / 88 SpD
Impish Nature
- Roost
- Defog
- U-turn
- Iron Defense"""
    turns = [("move irondefense", "move irondefense")] * 3 + [("move bodypress", "move roost")]
    states = ec.run_showdown(ZAMAZENTA, corv, turns, damage_probe=True, force_random=False)
    sd = states[3]["damage"]["p1"].get("bodypress")
    assert sd == _engine_max(states[3], "bodypress", "roost", "p1"), sd
    assert _keys(_full_hinted(states, 3, "bodypress", "roost"), "hp") == {}


LOKIX = """Lokix @ Choice Band
Ability: Tinted Lens
Tera Type: Bug
EVs: 252 Atk / 4 SpD / 252 Spe
Adamant Nature
- First Impression
- Sucker Punch
- U-turn
- Knock Off"""

RAGING_BOLT = """Raging Bolt @ Heavy-Duty Boots
Ability: Protosynthesis
Tera Type: Fairy
EVs: 252 HP / 252 SpA / 4 SpD
Modest Nature
- Thunderclap
- Volt Switch
- Dragon Pulse
- Calm Mind"""


def test_first_impression_on_the_first_turn_beats_thunderclap():
    """Leads: Lokix's First Impression (+2) moves before Thunderclap (+1); Thunderclap then fails
    (its target has moved). Both engines agree on the HP."""
    # (no forced rolls: Showdown rolls accuracy even at 100%, and a forced failure is a miss)
    states = ec.run_showdown(LOKIX, RAGING_BOLT, [("move firstimpression", "move thunderclap")])
    log = states[1]["log"]
    fi = next(i for i, ln in enumerate(log) if "|move|p1a: Lokix|First Impression" in ln)
    tc = [i for i, ln in enumerate(log) if "|move|p2a: Raging Bolt|Thunderclap" in ln]
    assert not tc or tc[0] > fi
    assert _keys(_full_hinted(states, 0, "firstimpression", "thunderclap"), "hp") == {}


def test_first_impression_fails_after_the_first_turn():
    """The second turn out: First Impression fails (Showdown's onTry: activeMoveActions > 1)."""
    turns = [("move knockoff", "move calmmind"), ("move firstimpression", "move calmmind")]
    states = ec.run_showdown(LOKIX.replace("Choice Band", "Leftovers"), RAGING_BOLT, turns)
    assert any("|-fail|p1a: Lokix" in ln or "|-fail|" in ln for ln in states[2]["log"])
    assert _keys(_full_hinted(states, 1, "firstimpression", "calmmind"), "hp") == {}


def test_first_impression_works_on_a_switch_in_s_first_turn():
    """Lokix switches in mid-game (the ladder's case: a fresh Lokix), then First Impression on its
    first turn out works, before Thunderclap."""
    team = IRON_TREADS + "\n\n" + LOKIX
    turns = [("switch 2", "move calmmind"), ("move firstimpression", "move thunderclap")]
    states = ec.run_showdown(team, RAGING_BOLT, turns)
    assert any("|move|p1a: Lokix|First Impression" in ln for ln in states[2]["log"])
    assert not any("|-fail|p1a: Lokix" in ln for ln in states[2]["log"])
    assert _keys(_full_hinted(states, 1, "firstimpression", "thunderclap"), "hp") == {}
