"""Issue #53: a hit no candidate spread explains -- the posterior was the prior, the evidence lost.

The ladder replay review (2026-11-10, 18 of 1,517 hits): our Specs Darkrai's Dark Pulse did 49%
then 43% to a 252 HP / 252 SpD Calm Ninetales; the usage's 12 spreads (all offensive) gave every
hit a likelihood at the floor, so every world kept a frail Ninetales and saw a KO it did not get.
Now the extreme spreads (damage_obs.FALLBACK_SPREADS) join the candidates when that happens.

Dual: Showdown's gen9ou battle (HP in percent, as on the ladder) gives the log; our state
construction from the attacker's view at every turn records the bases and the hits."""

import logging
import random
import shutil

import pytest
from poke_env.battle import Battle

from alpha_poke import enginecheck as ec

needs_showdown = pytest.mark.skipif(
    shutil.which("node") is None or not (ec.SIM / "index.js").exists(),
    reason="needs node and the built Showdown checkout (vendor/pokemon-showdown/dist/sim)",
)

DARKRAI = """Darkrai @ Choice Specs
Ability: Bad Dreams
EVs: 252 SpA / 4 SpD / 252 Spe
Timid Nature
IVs: 0 Atk
- Dark Pulse
- Ice Beam
- Sludge Bomb
- Trick"""


def ninetales(evs: str, nature: str) -> str:
    return f"""Ninetales @ Heat Rock
Ability: Drought
EVs: {evs}
{nature} Nature
- Protect
- Will-O-Wisp
- Solar Beam
- Fire Blast"""


BULKY = ninetales("252 HP / 4 Def / 252 SpD", "Calm")
USUAL = ninetales("252 SpA / 4 SpD / 252 Spe", "Timid")


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


def played(p2: str, belief):
    """p1's battle after two Dark Pulses into ``p2``'s Ninetales (it uses Will-O-Wisp: no
    damage of its own), a state built at every turn as in play (the bases of the hits)."""
    return built(DARKRAI, p2, [("move 1", "move 2")] * 2, belief, "p1")


def built(p1: str, p2: str, turns, belief, side: str, **kw):
    """``side``'s battle (gen9ou: HP in percent) after ``turns``, a state built at every turn as
    in play: (battle, team names, the last turn's 8 worlds). ``kw``: run_showdown's (a
    force_random=False: no crit, no secondary)."""
    from alpha_poke.agents.engine_state import build_state

    states = ec.run_showdown(p1, p2, turns, fmt="gen9ou", **kw)
    b = Battle("battle-gen9ou-53", side, logging.getLogger("t"), gen=9)
    names: tuple = ()
    worlds = []
    for k, st in enumerate(states):
        for line in ec.player_log(st["log"], side):
            s = line.split("|")
            if len(s) > 1 and s[1] not in ("", "request"):
                try:  # (as ec.built_state: poke-env's unhandled lines -- t:, ...)
                    b.parse_message(s)
                except (NotImplementedError, KeyError, ValueError, AttributeError):
                    pass
        req = st["sides"][0 if side == "p1" else 1]["request_json"]
        if req:
            b.parse_request(req)
        names = tuple(belief.display(m.species) for m in b.teampreview_opponent_team)
        worlds = [build_state(b, belief, names, random.Random(100 * k + s)) for s in range(8)]
    return b, names, worlds


def played_states(p1: str, p2: str, turns, belief, side: str) -> list:
    """The last turn's 8 worlds of ``side``'s battle (``built``)."""
    return built(p1, p2, turns, belief, side)[2]


def spd_mass(post) -> float:
    return sum(p for _, _, sp, p in post if sp.evs[0] == 252 and sp.evs[4] == 252)


@needs_showdown
def test_a_hit_no_usage_spread_explains_reaches_the_extremes(belief):
    from alpha_poke.agents.damage_obs import _candidates, damage_posteriors

    b, names, worlds = played(BULKY, belief)
    theirs = list(b.opponent_team.values())
    post = damage_posteriors(b, belief, theirs, names)["ninetales"]
    assert len(post) > len(_candidates(belief, theirs[0], names)[0])  # (the extremes added)
    assert spd_mass(post) > 0.9
    # (every world's Ninetales: its special defense the bulky spread's -- 328, not 236)
    spd = [next(m.special_defense for m in w.side_two.pokemon if str(m.id).lower() == "ninetales")
           for w in worlds]  # fmt: skip
    assert sum(x >= 320 for x in spd) >= 6, spd


@needs_showdown
def test_hits_the_usage_explains_add_nothing(belief):
    """The control: a usage spread's Ninetales -- the candidates as before, no extreme."""
    from alpha_poke.agents.damage_obs import _candidates, damage_posteriors

    b, names, _ = played(USUAL, belief)
    theirs = list(b.opponent_team.values())
    post = damage_posteriors(b, belief, theirs, names)["ninetales"]
    assert len(post) == len(_candidates(belief, theirs[0], names)[0])
    assert spd_mass(post) < 0.05
