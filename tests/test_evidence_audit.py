"""An audit of the log's item evidence (2026-11-10), each finding a real Showdown battle:

1. a Future Sight landing in the residual phase read as the pending move's hit -- Life Orb ruled
   out (agents/recoil), Covert Cloak inferred (agents/secondaries);
2. Stone Axe's "secondary: {}" (Sheer Force-boosted) read as no secondary -- a Sheer Force
   Kleavor's Life Orb ruled out;
3. an entry that may have been Zoroark's, never revealed: the party order unknown after it, a later
   disguised entry read as sure (damage_obs._Illusion) -- Boots ruled out for the disguise;
4. a first mover's HP from a percent one rounded HP -- a Blaze Charizard's true set ruled out."""

import random
import shutil
import types

import pytest

from alpha_poke import enginecheck as ec

needs_showdown = pytest.mark.skipif(
    shutil.which("node") is None or not (ec.SIM / "index.js").exists(),
    reason="needs node and the built Showdown checkout (vendor/pokemon-showdown/dist/sim)",
)


def mon(species, item, ability, moves, evs="252 HP / 4 Def / 252 SpD", nature="Calm") -> str:
    return "\n".join([f"{species} @ {item}", f"Ability: {ability}", f"EVs: {evs}",
                      f"{nature} Nature", *[f"- {m}" for m in moves]])  # fmt: skip


def log(p1, p2, turns, view="p1", **kw) -> list[str]:
    states = ec.run_showdown(p1, p2, turns, fmt="gen9ou", **kw)
    return [ln for st in states for ln in ec.player_log(st.get("log", []), view)]


def lines_battle(lines: list[str], blank: bool = True):
    """A battle with only the log (the readers' input); ``blank``: the empty "|" lines kept, as
    poke-env keeps them (the tests' ``built`` drops them: both read)."""
    b = types.SimpleNamespace()
    b._replay_data = [ln.split("|") for ln in lines if blank or ln.split("|")[1:2] != [""]]
    return b


SLOWKING = mon("Slowking-Galar", "Heavy-Duty Boots", "Regenerator",
               ["Future Sight", "Sludge Bomb", "Slack Off", "Chilly Reception"])  # fmt: skip
BLISSEY = mon("Blissey", "Heavy-Duty Boots", "Natural Cure",
              ["Protect", "Seismic Toss", "Soft-Boiled", "Calm Mind"])  # fmt: skip


@needs_showdown
def test_a_future_sight_is_no_pending_hit_of_life_orb():
    """Their Life Orb Garchomp's Earthquake into our Protect; their Slowking's Future Sight lands
    on our Blissey at the end of the turn (no "[from]" on its damage): no hit of the Earthquake --
    no evidence."""
    from alpha_poke.agents.recoil import no_life_orb

    chomp = mon("Garchomp", "Life Orb", "Rough Skin",
                ["Earthquake", "Outrage", "Stone Edge", "Swords Dance"],
                "252 Atk / 4 SpD / 252 Spe", "Jolly")  # fmt: skip
    turns = [("move 3", "move 1"), ("move 4", "switch 2"), ("move 1", "move 1")]
    lines = log(BLISSEY, SLOWKING + "\n\n" + chomp, turns, force_random=False)
    assert any(ln.startswith("|-end|p1a: Blissey|move: Future Sight") for ln in lines)
    for blank in (True, False):
        assert no_life_orb(lines_battle(lines, blank), lambda s, k, a: False) == set(), blank


@needs_showdown
def test_a_future_sight_is_no_pending_hit_of_a_sure_secondary():
    """Their Salt Cure into our Protect, our Future Sight on the Garganacl at the end of the turn:
    no hit of the Salt Cure -- no Covert Cloak (ours: Boots)."""
    from alpha_poke.agents.secondaries import blocked_secondaries

    salt = mon("Garganacl", "Leftovers", "Purifying Salt",
               ["Salt Cure", "Recover", "Protect", "Iron Defense"])  # fmt: skip
    turns = [("move 1", "move 3"), ("switch 2", "move 4"), ("move 1", "move 1")]
    lines = log(SLOWKING + "\n\n" + salt, BLISSEY, turns, view="p1", force_random=False)
    assert any(ln.startswith("|-end|p2a: Blissey|move: Future Sight") for ln in lines)
    for blank in (True, False):
        assert blocked_secondaries(lines_battle(lines, blank)) == {}, blank


@needs_showdown
def test_sheer_force_on_a_sheer_force_boosted_move_is_no_life_orb_evidence():
    """Stone Axe's secondary is "{}" (data/moves.ts: Sheer Force-boosted): a Sheer Force Life Orb
    Kleavor takes no recoil -- no evidence where Sheer Force is possible."""
    from alpha_poke.agents.recoil import no_life_orb
    from alpha_poke.agents.speed import abilities

    corv = mon(
        "Corviknight", "Leftovers", "Pressure", ["Roost", "Body Press", "Iron Defense", "U-turn"]
    )
    kleavor = mon("Kleavor", "Life Orb", "Sheer Force",
                  ["Stone Axe", "X-Scissor", "Close Combat", "Swords Dance"],
                  "252 Atk / 4 SpD / 252 Spe", "Jolly")  # fmt: skip
    lines = log(corv, kleavor, [("move 4", "move 1")], force_random=False)
    assert any(ln.startswith("|move|p2a: Kleavor|Stone Axe") for ln in lines)
    assert not any("Life Orb" in ln for ln in lines)
    out = no_life_orb(lines_battle(lines), lambda s, k, a: a in abilities(k))
    assert ("p2", "kleavor") not in out


@needs_showdown
def test_an_unrevealed_suspect_entry_leaves_the_order_unknown():
    """Every p2 mon but Zoroark-Hisui holds Boots; Zoroark comes in disguised and leaves
    unrevealed -- the party order unknown, a later disguised entry must stay suspect: no "no Boots"
    for any Boots holder over random switching (seeds 0 and 1 failed before)."""
    from alpha_poke.agents.hazards import hazard_evidence

    gar = mon("Garganacl", "Leftovers", "Purifying Salt",
              ["Stealth Rock", "Protect", "Recover", "Iron Defense"])  # fmt: skip
    boots = "Heavy-Duty Boots"
    sets = {
        "Garchomp": mon("Garchomp", boots, "Rough Skin",
                        ["Swords Dance", "Protect", "Earthquake", "Stone Edge"]),
        "Zoroark-Hisui": mon("Zoroark-Hisui", "Focus Sash", "Illusion",
                             ["Nasty Plot", "Protect", "Shadow Ball", "Hyper Voice"]),
        "Corviknight": mon("Corviknight", boots, "Pressure",
                           ["Roost", "Protect", "Iron Defense", "Body Press"]),
        "Blissey": mon("Blissey", boots, "Natural Cure",
                       ["Calm Mind", "Protect", "Soft-Boiled", "Seismic Toss"]),
        "Gholdengo": mon("Gholdengo", boots, "Good as Gold",
                         ["Nasty Plot", "Protect", "Recover", "Shadow Ball"]),
        "Dragonite": mon("Dragonite", boots, "Inner Focus",
                         ["Dragon Dance", "Protect", "Roost", "Extreme Speed"]),
    }  # fmt: skip
    wrong = {}
    for seed in (0, 1):
        rng = random.Random(seed)
        order = list(sets)
        rng.shuffle(order)
        lead = rng.randrange(1, 7)
        turns = [("move 1", "move 2")]
        turns += [("move " + rng.choice(["2", "4"]), f"switch {rng.randrange(2, 7)}")
                  for _ in range(14)]  # fmt: skip
        states = ec.run_showdown(gar, "\n\n".join(sets[n] for n in order), turns, fmt="gen9ou",
                                 preview=("team 1", f"team {lead}"))  # fmt: skip
        lines = [ln for st in states for ln in ec.player_log(st["log"], "p1")]
        ev = hazard_evidence(lines_battle(lines), lambda s, k, a: False)
        wrong[seed] = [k for k, v in ev.items() if k[0] == "p2" and v is False]
    assert wrong == {0: [], 1: []}, wrong


@needs_showdown
def test_a_first_movers_percent_is_a_range_of_hp():
    """Their Blaze Charizard at 99/297 (two Seismic Tosses of a level-99 Blissey) shows 34%; the
    base state's HP one rounded from it (101: 35% in fact) -- its Blaze Overheat (a first move)
    ruled its true set out. Every HP the percent shows: explained."""
    import alpha_search
    import poke_engine as pe

    from alpha_poke.agents.belief_state import BeliefModel
    from alpha_poke.agents.damage_obs import hits, likelihood, slot_of
    from test_damage_fallback import built

    zard = mon("Charizard", "Heavy-Duty Boots", "Blaze",
               ["Flamethrower", "Overheat", "Will-O-Wisp", "Roost"],
               "4 SpD / 252 SpA / 252 Spe", "Timid")  # fmt: skip
    bliss = mon("Blissey", "Leftovers", "Natural Cure",
                ["Soft-Boiled", "Calm Mind", "Protect", "Seismic Toss"],
                "252 HP / 252 Def / 4 SpD", "Bold").replace("Ability:", "Level: 99\nAbility:")  # fmt: skip
    turns = [("move 4", "move 3"), ("move 4", "move 3"), ("move 2", "move 2")]
    b, _names, _ = built(bliss, zard, turns, BeliefModel.load(), "p1")
    lines = [m if isinstance(m, str) else "|".join(m) for m in b._replay_data]
    (h,) = [h for h in hits(lines, "p1") if h.move == "overheat" and h.turn == 3]
    assert not h.later and h.att_hp == 34
    base = b._alpha_bases[3]
    st = pe.State.from_string(base)
    os_, ts = slot_of(st, True, "blissey"), slot_of(st, False, "charizard")
    # (Timid 252 SpA / 252 Spe / 4 SpD: 297 HP)
    true = ("heavydutyboots", "blaze", [297, 183, 192, 317, 207, 328], "fire", False)

    def rolls(hp: int) -> list[int]:
        return alpha_search.set_damage_rolls(base, False, "overheat", os_, ts, [true], False,
                                             False, [hp])[0]  # fmt: skip

    dmg = h.before - h.after
    assert dmg in rolls(99) and dmg not in rolls(100)  # (Blaze: the case)
    assert likelihood(h, base, os_, ts, [true])[0] > 0
