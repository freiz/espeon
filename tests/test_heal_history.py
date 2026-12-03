"""Issue #47: the history steps carry the HP each side healed -- by its own move (Recover, Roost,
a drain, Rest) and otherwise (Leftovers, Leech Seed, Wish, ...), each heal the last action's
before it in the log (the end of turn's: the turn's last action's), so a decision never sees a
heal that comes after it (a pivot's switch-in, mid-turn: not the end of turn's Leftovers).

Dual: Showdown's own battles give the log (the spectator's lines, as a replay's); the replay
parser and the history strings (train/positions) read it; the Rust featurizer puts the numbers in
the step inputs' last 4 columns."""

import shutil

import numpy as np
import pytest

from alpha_poke import enginecheck as ec

needs_showdown = pytest.mark.skipif(
    shutil.which("node") is None or not (ec.SIM / "index.js").exists(),
    reason="needs node and the built Showdown checkout (vendor/pokemon-showdown/dist/sim)",
)


def mon(species: str, item: str, ability: str, moves: list[str], evs="252 HP / 252 Def / 4 SpD",
        nature="Impish") -> str:  # fmt: skip
    return "\n".join([f"{species} @ {item}", f"Ability: {ability}", f"EVs: {evs}",
                      f"{nature} Nature", *[f"- {m}" for m in moves]])  # fmt: skip


def replay(p1: str, p2: str, turns) -> object:
    """The battle as a replay: the spectator's lines (HP in percent), parsed."""
    from alpha_poke.replay.parser import parse_replay

    states = ec.run_showdown(p1, p2, turns, fmt="gen9ou")
    lines = [ln for st in states for ln in ec.player_log(st.get("log", []), "spectator")]
    return parse_replay({"id": "gen9ou-47", "log": "\n".join(lines)})


def steps_of(rep):
    from alpha_poke.train.positions import blind_sides, decision_steps

    return decision_steps(rep.actions, blind_sides(rep))


def heals(rep, key, side="p1") -> list[list[int]]:
    """Each history step's heal numbers before ``key`` from ``side``'s view: [own move, own
    other, their move, their other] (zeros without a third part)."""
    from alpha_poke.train.positions import history_string

    out = []
    for s in history_string(steps_of(rep), key, side).split(";"):
        parts = s.split("/")
        out.append([int(x) for x in parts[2].split(",")] if len(parts) > 2 else [0, 0, 0, 0])
    return out


CORV = mon("Corviknight", "Leftovers", "Pressure", ["Roost", "Body Press", "Defog", "U-turn"])
CORV_BARE = mon(
    "Corviknight", "Rocky Helmet", "Pressure", ["Roost", "Body Press", "Defog", "U-turn"]
)
GHOLDENGO = mon("Gholdengo", "Choice Specs", "Good as Gold", ["Make It Rain", "Shadow Ball",
                "Trick", "Focus Blast"], "252 SpA / 4 SpD / 252 Spe", "Modest")  # fmt: skip


@needs_showdown
def test_a_roost_and_leftovers():
    """Turn 1: Gholdengo's Make It Rain hits the Corviknight (Leftovers back at the end of turn:
    other); turn 2: it Roosts (its own move's heal) and Leftovers again."""
    rep = replay(
        GHOLDENGO, CORV, [("move 1", "move 2"), ("move 1", "move 1"), ("move 1", "move 2")]
    )
    h = heals(rep, 3, side="p2")  # (the Corviknight's side's view: own first)
    t1, t2 = h[-2], h[-1]
    assert t1[0] == 0 and t1[1] > 0, h  # (Leftovers: other)
    assert t2[0] > 0 and t2[1] > 0, h  # (Roost: own move; Leftovers: other)
    assert heals(rep, 3, side="p1")[-1][2:] == t2[:2]  # (the other side's view: theirs)


@needs_showdown
def test_drain_and_leech_seed_and_rest():
    """A drain is its move's heal; a Leech Seed's heal (after the seeded one's -damage, [silent])
    is the seeder's other heal even on a turn it moved; Rest's ([silent]) is its move's."""
    ferro = mon("Ferrothorn", "Rocky Helmet", "Iron Barbs", ["Leech Seed", "Giga Drain",
                "Rest", "Protect"], "252 HP / 252 SpD / 4 Def", "Calm")  # fmt: skip
    blissey = mon("Blissey", "Leftovers", "Natural Cure", ["Seismic Toss", "Calm Mind",
                  "Soft-Boiled", "Protect"], "252 HP / 252 Def / 4 SpD", "Bold")  # fmt: skip
    rep = replay(ferro, blissey, [("move 1", "move 1"), ("move 2", "move 1"), ("move 4", "move 2")])
    seed, drain = heals(rep, 3)[-2:]
    assert seed[0] == 0 and seed[1] > 0, (seed, drain)  # (Leech Seed after the Toss: other)
    assert drain[0] > 0, (seed, drain)  # (Giga Drain)
    # (Rest after a Seismic Toss -- the slower Ferrothorn: its move's heal, [silent])
    rest = heals(replay(ferro, blissey, [("move 3", "move 1"), ("move 4", "move 2")]), 2)[-1]
    assert rest[0] > 0 and rest[1] == 0, rest


@needs_showdown
def test_a_pivots_decision_does_not_see_the_end_of_turn():
    """Turn 2: the Corviknight's U-turn hits, its side picks the switch-in (a decision mid-turn),
    then the end of turn's Leftovers on the foe: in the history from the next turn on, not in the
    switch-in's."""
    foe = mon("Ting-Lu", "Leftovers", "Vessel of Ruin", ["Whirlwind", "Spikes", "Ruination",
              "Earthquake"], "252 HP / 4 Atk / 252 SpD", "Careful")  # fmt: skip
    team = (
        CORV_BARE
        + "\n\n"
        + mon(
            "Blissey",
            "Heavy-Duty Boots",
            "Natural Cure",
            ["Soft-Boiled", "Seismic Toss", "Calm Mind", "Protect"],
        )
    )
    rep = replay(team, foe, [("move 2", "move 3"), ("move 4", "move 2"), ("switch 2", ""),
                             ("move 1", "move 2")])  # fmt: skip
    steps = steps_of(rep)
    pivot = next((t, i) for t, ss in steps.items() for i, s in enumerate(ss)
                 if any(getattr(a, "pivot", False) for a in s.values()))  # fmt: skip
    before = heals(rep, pivot)
    after = heals(rep, pivot[0] + 1)
    assert all(x[3] == 0 for x in before[-1:]), before  # (the foe's Leftovers: not yet)
    assert sum(x[3] for x in after) > sum(x[3] for x in before), (before, after)


def test_the_featurizer_reads_the_heal_part():
    import alpha_search

    from alpha_poke.train.model import HIST_DENSE_V4

    d = alpha_search.feature_dims()
    sp, de = alpha_search.featurize_history(
        ["m:CORVIKNIGHT:ROOST::/m:GHOLDENGO:MAKEITRAIN:20:f/50,6,0,0"]
    )
    de = np.frombuffer(de, np.float32).reshape(1, d["hist"], d["hist_dense"])
    assert d["hist_dense"] == HIST_DENSE_V4 + 4
    assert list(de[0, 0, HIST_DENSE_V4:]) == pytest.approx([0.5, 0.06, 0.0, 0.0])


@needs_showdown
def test_revival_blessing_is_no_heal_of_the_active():
    """Revival Blessing's -heal names the benched mon ("p1: Nick", no slot): its HP, not the
    active's (the parser read it as the active's), and no heal in the history."""
    from alpha_poke.replay.parser import parse_replay

    pawmot = mon("Pawmot", "Leftovers", "Natural Cure", ["Revival Blessing", "Double Shock",
                 "Protect", "Nuzzle"], "252 HP / 252 Def / 4 SpD", "Impish")  # fmt: skip
    shedinja = mon("Shedinja", "Leftovers", "Wonder Guard", ["Shadow Sneak", "Protect",
                   "Swords Dance", "X-Scissor"], "252 Atk / 4 SpD / 252 Spe", "Adamant")  # fmt: skip
    foe = mon("Gholdengo", "Leftovers", "Good as Gold", ["Shadow Ball", "Recover", "Nasty Plot",
              "Make It Rain"], "252 HP / 252 SpA / 4 SpD", "Modest")  # fmt: skip
    # (Shadow Ball faints the Shedinja; Pawmot comes in, revives it -- its slot chosen after)
    turns = [("move 1", "move 1"), ("switch 2", ""), ("move 1", "move 3"), ("switch 2", "")]
    states = ec.run_showdown(shedinja + "\n\n" + pawmot, foe, turns, fmt="gen9ou")
    lines = [ln for st in states for ln in ec.player_log(st.get("log", []), "spectator")]
    assert any("Revival Blessing" in ln and ln.startswith("|-heal|p1: ") for ln in lines), lines
    rep = parse_replay({"id": "gen9ou-47b", "log": "\n".join(lines)})
    by = {m.species: m for m in rep.teams["p1"]}
    assert by["Shedinja"].hp == 100 and by["Pawmot"].hp == 100, (by["Shedinja"].hp, by["Pawmot"].hp)
    assert all(x[1] == 0 for x in heals(rep, 3)), heals(rep, 3)
