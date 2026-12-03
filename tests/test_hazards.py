"""Issue #50: an entry under Stealth Rock is Heavy-Duty Boots evidence -- no damage: Boots;
damage: no Boots.

Dual: Showdown's own battles (a Corviknight with Boots and with Leftovers switching into the
rocks, a Dragonite's belief, a Magic Guard Clefable, Whirlwind's drag, Court Change, Defog, a Zoroark in disguise) give
the log, the reader (agents/hazards) reads it; then our state construction (build_state, from
the other player's view) takes Boots as revealed or never draws it."""

import shutil

import pytest

from alpha_poke import enginecheck as ec
from alpha_poke.agents.hazards import _Reader, decide

needs_showdown = pytest.mark.skipif(
    shutil.which("node") is None or not (ec.SIM / "index.js").exists(),
    reason="needs node and the built Showdown checkout (vendor/pokemon-showdown/dist/sim)",
)

SKARM = """Skarmory @ Leftovers
Ability: Sturdy
EVs: 252 HP / 4 Atk / 252 Def
Impish Nature
- Stealth Rock
- Whirlwind
- Roost
- Body Press"""

BLISSEY = """Blissey @ Leftovers
Ability: Natural Cure
EVs: 252 HP / 252 Def / 4 SpD
Bold Nature
- Soft-Boiled
- Seismic Toss
- Defog
- Protect"""


def corv(item: str) -> str:
    return f"""Corviknight @ {item}
Ability: Pressure
EVs: 252 HP / 168 Def / 88 SpD
Impish Nature
- Roost
- Defog
- U-turn
- Body Press"""


CLEFABLE = """Clefable @ Leftovers
Ability: Magic Guard
EVs: 252 HP / 252 Def / 4 SpD
Bold Nature
- Moonblast
- Soft-Boiled
- Calm Mind
- Protect"""


def raw_log(p1, p2, turns, view: str = "p1", **kw) -> list[list[str]]:
    """The battle's log as player ``view`` sees it (each split line once: a doubled switch-in
    read as two)."""
    states = ec.run_showdown(p1, p2, turns, **kw)
    lines = [ln for st in states for ln in ec.player_log(st.get("log", []), view)]
    return [ln.split("|") for ln in lines if ln.startswith("|")]


def evidence(log, may=lambda side, key, ability: False) -> dict:
    r = _Reader()
    for p in log:
        r.feed(p)
    r.feed(["", "turn", "99"])  # (closes an entry pending at the end)
    return {k: v for k, e in r.entries.items() if (v := decide(e, may)) is not None}


def rocks_damage(log, mon: str) -> bool:
    return any(p[1] == "-damage" and p[2].endswith(mon) and "[from] Stealth Rock" in p
               for p in log if len(p) > 3)  # fmt: skip


ROCKS_THEN_SWITCH = [("move 1", "move 4"), ("move 3", "switch 2")]


@needs_showdown
def test_showdown_skips_the_rocks_for_boots_only():
    boots = raw_log(SKARM, BLISSEY + "\n\n" + corv("Heavy-Duty Boots"), ROCKS_THEN_SWITCH)
    lefties = raw_log(SKARM, BLISSEY + "\n\n" + corv("Leftovers"), ROCKS_THEN_SWITCH)
    assert not rocks_damage(boots, "Corviknight") and rocks_damage(lefties, "Corviknight")
    assert evidence(boots) == {("p2", "corviknight"): True}
    assert evidence(lefties) == {("p2", "corviknight"): False}


@needs_showdown
def test_a_magic_guard_entry_is_no_evidence():
    """Clefable with Leftovers and Magic Guard takes no rock damage: not Boots evidence while
    Magic Guard is possible (its ability not shown); its base ability known otherwise -- Boots."""
    log = raw_log(SKARM, BLISSEY + "\n\n" + CLEFABLE, ROCKS_THEN_SWITCH)
    assert not rocks_damage(log, "Clefable")
    assert evidence(log, lambda side, key, ability: ability == "magicguard") == {}
    # (the decision as the evidence is read: a known Unaware Clefable would be Boots)
    assert evidence(log) == {("p2", "clefable"): True}


@needs_showdown
def test_a_drag_into_the_rocks_counts():
    """Whirlwind drags the Corviknight in: an entry as a switch is."""
    turns = [("move 1", "move 4"), ("move 2", "move 4")]
    boots = raw_log(SKARM, BLISSEY + "\n\n" + corv("Heavy-Duty Boots"), turns)
    lefties = raw_log(SKARM, BLISSEY + "\n\n" + corv("Leftovers"), turns)
    assert any(p[1] == "drag" for p in boots) and any(p[1] == "drag" for p in lefties)
    assert evidence(boots) == {("p2", "corviknight"): True}
    assert evidence(lefties) == {("p2", "corviknight"): False}


@needs_showdown
def test_defog_clears_the_rocks():
    """Blissey Defogs the rocks away: the Corviknight's entry after it is no evidence."""
    turns = [("move 1", "move 4"), ("move 3", "move 3"), ("move 3", "switch 2")]
    log = raw_log(SKARM, BLISSEY + "\n\n" + corv("Leftovers"), turns)
    assert any(p[1] == "-sideend" and "Stealth Rock" in p[3] for p in log if len(p) > 3)
    assert not rocks_damage(log, "Corviknight")
    assert evidence(log) == {}


CINDERACE = """Cinderace @ Heavy-Duty Boots
Ability: Libero
EVs: 252 Atk / 4 SpD / 252 Spe
Jolly Nature
- Court Change
- Pyro Ball
- U-turn
- Protect"""


@needs_showdown
def test_court_change_moves_the_rocks():
    """Cinderace's Court Change sends the rocks to the other side: our Corviknight's entry then
    takes them (no Boots), theirs no longer."""
    turns = [("move 1", "move 4"), ("move 3", "move 1"), ("switch 2", "move 4")]
    log = raw_log(SKARM + "\n\n" + corv("Leftovers"), CINDERACE, turns)
    assert any(p[1] == "-swapsideconditions" for p in log)
    assert rocks_damage(log, "Corviknight")
    assert evidence(log) == {("p1", "corviknight"): False}


ZOROARK = """Zoroark @ Leftovers
Ability: Illusion
EVs: 252 HP / 252 SpA / 4 Spe
Modest Nature
- Nasty Plot
- Protect
- Sludge Bomb
- Flamethrower"""


@needs_showdown
def test_a_zoroark_in_disguise_is_no_evidence():
    """Zoroark comes in disguised as the Corviknight (the last mon) and takes the rocks: not the
    Corviknight's entry -- no evidence on it (it was the Illusion's). In gen9ou: the team preview
    shows the Zoroark (a custom game's log does not -- nothing to doubt there)."""
    team = "\n\n".join([BLISSEY, ZOROARK, corv("Heavy-Duty Boots")])
    log = raw_log(SKARM, team, ROCKS_THEN_SWITCH, fmt="gen9ou")
    assert any(p[1] == "poke" and "Zoroark" in p[3] for p in log if len(p) > 3)
    assert any(p[1] == "switch" and "Corviknight" in p[3] for p in log if len(p) > 3)
    assert rocks_damage(log, "Corviknight")  # (shown as the Corviknight's: the disguise)
    assert ("p2", "corviknight") not in evidence(log)


def test_no_evidence_without_rocks_or_under_magic_room():
    base = [["", "switch", "p1a: Skarmory", "Skarmory, M", "100/100"],
            ["", "switch", "p2a: Blissey", "Blissey, F", "100/100"], ["", "turn", "1"]]  # fmt: skip
    entry = [["", "switch", "p2a: Bird", "Corviknight, M", "100/100"], ["", "turn", "2"]]
    rocks = [["", "-sidestart", "p2: them", "move: Stealth Rock"]]
    assert evidence(base + entry) == {}
    assert evidence(base + rocks + entry) == {("p2", "corviknight"): True}
    room = [["", "-fieldstart", "move: Magic Room", "[of] p1a: Skarmory"]]
    assert evidence(base + rocks + room + entry) == {}
    over = room + [["", "-fieldend", "move: Magic Room"]]
    assert evidence(base + rocks + over + entry) == {("p2", "corviknight"): True}
    # (damaged with Klutz possible: Boots may have been ignored -- no evidence)
    hit = [["", "switch", "p2a: Bird", "Corviknight, M", "100/100"],
           ["", "-damage", "p2a: Bird", "94/100", "[from] Stealth Rock"], ["", "turn", "2"]]  # fmt: skip
    assert evidence(base + rocks + hit) == {("p2", "corviknight"): False}
    assert evidence(base + rocks + hit, lambda s, k, a: a == "klutz") == {}


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


def opp_items(log_states, belief, species: str, n: int = 30) -> list[str]:
    """The item of the opponent's ``species`` in ``n`` worlds of p1's state construction at the
    last state."""
    out = []
    for s in range(n):
        st = ec.built_state(log_states, len(log_states) - 1, "p1", belief, seed=s)
        mon = next(m for m in st.side_two.pokemon if str(m.id).lower() == species)
        out.append(str(mon.item).lower())
    return out


def dnite(item: str) -> str:
    return f"""Dragonite @ {item}
Ability: Multiscale
EVs: 252 HP / 252 Atk / 4 Spe
Adamant Nature
- Roost
- Extreme Speed
- Earthquake
- Dragon Dance"""


@needs_showdown
def test_the_belief_takes_the_rocks_evidence(belief):
    """From p1's view: a Dragonite that took no rock damage holds Boots in every world; one that
    took it never does -- the belief draws Boots for Dragonite often otherwise (~40%; a
    Corviknight's is ~1%: no test). Weakness Policy: an item the log does not name here."""
    turns = ROCKS_THEN_SWITCH + [("move 3", "move 1")]
    boots = ec.run_showdown(SKARM, BLISSEY + "\n\n" + dnite("Heavy-Duty Boots"), turns)
    policy = ec.run_showdown(SKARM, BLISSEY + "\n\n" + dnite("Weakness Policy"), turns)
    assert set(opp_items(boots, belief, "dragonite")) == {"heavydutyboots"}
    got = opp_items(policy, belief, "dragonite", n=60)
    assert "heavydutyboots" not in got and len(set(got)) > 1  # (the item still unknown)
    # (the control: an entry without the rocks -- the belief's own mix, Boots among it)
    plain = ec.run_showdown(SKARM, BLISSEY + "\n\n" + dnite("Weakness Policy"),
                            [("move 3", "switch 2"), ("move 3", "move 1")])  # fmt: skip
    mix = opp_items(plain, belief, "dragonite", n=60)
    assert "heavydutyboots" in mix and len(set(mix)) > 1


SPIKER = """Skarmory @ Leftovers
Ability: Sturdy
EVs: 252 HP / 4 Atk / 252 Def
Impish Nature
- Spikes
- Stealth Rock
- Roost
- Whirlwind"""

SHEDINJA = """Shedinja @ Leftovers
Ability: Wonder Guard
EVs: 252 Atk / 4 SpD / 252 Spe
Adamant Nature
- Shadow Sneak
- Swords Dance
- Protect
- X-Scissor"""


@needs_showdown
@pytest.mark.parametrize("first", ["spikes", "rocks"])
def test_a_faint_before_the_rocks_is_no_evidence(first):
    """The difftest cache's 555 false Boots (2026-11-09, rocks only): a mon knocked out by Spikes
    on its entry never met the rocks (Spikes set first, their damage first) -- read as a clean
    entry. Shedinja (1 HP) without Boots, either order: the hazard that hit it -- no Boots; never
    Boots for the rocks it did not meet."""
    order = [("move 1", "move 4"), ("move 2", "move 4")]
    if first == "rocks":
        order.reverse()
    log = raw_log(SPIKER, BLISSEY + "\n\n" + SHEDINJA, order + [("move 3", "switch 2")])
    assert any(p[1] == "faint" and "Shedinja" in p[2] for p in log if len(p) > 2)
    assert rocks_damage(log, "Shedinja") == (first == "rocks")
    assert evidence(log) == {("p2", "shedinja"): False}


def cinder(item: str) -> str:
    return f"""Cinderace @ {item}
Ability: Blaze
EVs: 252 Atk / 4 SpD / 252 Spe
Jolly Nature
- Protect
- Pyro Ball
- U-turn
- Court Change"""


GHOLDENGO_BALLOON = """Gholdengo @ Air Balloon
Ability: Good as Gold
EVs: 252 HP / 252 SpA / 4 Spe
Modest Nature
- Recover
- Make It Rain
- Shadow Ball
- Nasty Plot"""

SPIKES_THEN_SWITCH = [("move 1", "move 4"), ("move 3", "switch 2")]  # (Spikes alone)


@needs_showdown
def test_spikes_on_a_grounded_mon():
    boots = raw_log(SPIKER, BLISSEY + "\n\n" + cinder("Heavy-Duty Boots"), SPIKES_THEN_SWITCH)
    orb = raw_log(SPIKER, BLISSEY + "\n\n" + cinder("Life Orb"), SPIKES_THEN_SWITCH)
    hurt = lambda log: any("[from] Spikes" in p for p in log)  # noqa: E731
    assert not hurt(boots) and hurt(orb)
    assert evidence(boots) == {("p2", "cinderace"): True}
    assert evidence(orb) == {("p2", "cinderace"): False}


@needs_showdown
def test_spikes_on_an_ungrounded_mon_is_no_evidence():
    """A Flying type (Corviknight, Leftovers) and an Air Balloon holder (shown on its entry) take
    no Spikes damage without Boots: no evidence. Under the rocks too, the balloon's holder takes
    theirs: no Boots."""
    corv_log = raw_log(SPIKER, BLISSEY + "\n\n" + corv("Leftovers"), SPIKES_THEN_SWITCH)
    balloon = raw_log(SPIKER, BLISSEY + "\n\n" + GHOLDENGO_BALLOON, SPIKES_THEN_SWITCH)
    assert not any("[from] Spikes" in p for p in corv_log + balloon)
    assert any(p[1] == "-item" and p[3] == "Air Balloon" for p in balloon if len(p) > 3)
    assert evidence(corv_log) == {} and evidence(balloon) == {}
    both = [("move 1", "move 4"), ("move 2", "move 4"), ("move 3", "switch 2")]
    log = raw_log(SPIKER, BLISSEY + "\n\n" + GHOLDENGO_BALLOON, both)
    assert evidence(log) == {("p2", "gholdengo"): False}


WEBBER = """Ribombee @ Focus Sash
Ability: Shield Dust
EVs: 252 SpA / 4 SpD / 252 Spe
Timid Nature
- Sticky Web
- Moonblast
- Stun Spore
- U-turn"""


def clef(item: str) -> str:
    return CLEFABLE.replace("@ Leftovers", f"@ {item}")


@needs_showdown
def test_sticky_web_is_evidence_through_magic_guard():
    """The web's -activate needs no damage: a Magic Guard Clefable's entry tells its item."""
    turns = [("move 1", "move 4"), ("move 1", "switch 2")]
    boots = raw_log(WEBBER, BLISSEY + "\n\n" + clef("Heavy-Duty Boots"), turns)
    lefties = raw_log(WEBBER, BLISSEY + "\n\n" + clef("Leftovers"), turns)
    webbed = lambda log: any(p[1] == "-activate" and p[3] == "move: Sticky Web"  # noqa: E731
                             for p in log if len(p) > 3)  # fmt: skip
    assert not webbed(boots) and webbed(lefties)
    magic = lambda side, key, ability: ability == "magicguard"  # noqa: E731
    assert evidence(boots, magic) == {("p2", "clefable"): True}
    assert evidence(lefties, magic) == {("p2", "clefable"): False}


TOXAPEX = """Toxapex @ Black Sludge
Ability: Regenerator
EVs: 252 HP / 252 Def / 4 SpD
Bold Nature
- Toxic Spikes
- Recover
- Haze
- Surf"""


@needs_showdown
def test_toxic_spikes_read_one_way():
    """Poisoned on its entry: no Boots. Not poisoned: no evidence (many other reasons)."""
    turns = [("move 1", "move 4"), ("move 2", "switch 2")]
    boots = raw_log(TOXAPEX, BLISSEY + "\n\n" + cinder("Heavy-Duty Boots"), turns)
    orb = raw_log(TOXAPEX, BLISSEY + "\n\n" + cinder("Life Orb"), turns)
    assert any(p[1] == "-status" and p[2].endswith("Cinderace") for p in orb if len(p) > 3)
    assert evidence(boots) == {}
    assert evidence(orb) == {("p2", "cinderace"): False}


def test_grounding_rules():
    """Levitate possible, a tera Flying, Gravity; Spikes' layers and their removal."""
    base = [["", "switch", "p1a: Skarmory", "Skarmory, M", "100/100"],
            ["", "switch", "p2a: Blissey", "Blissey, F", "100/100"], ["", "turn", "1"]]  # fmt: skip
    spikes = [["", "-sidestart", "p2: them", "Spikes"]]
    entry = [["", "switch", "p2a: Ghost", "Gengar, M", "100/100"], ["", "turn", "2"]]
    assert evidence(base + spikes + entry) == {("p2", "gengar"): True}
    assert evidence(base + spikes + entry, lambda s, k, a: a == "levitate") == {}
    gravity = [["", "-fieldstart", "move: Gravity"]]
    assert evidence(base + spikes + gravity + entry, lambda s, k, a: a == "levitate") == {
        ("p2", "gengar"): True
    }
    tera = [["", "switch", "p2a: Ghost", "Gengar, M", "100/100"],
            ["", "-terastallize", "p2a: Ghost", "Flying"], ["", "turn", "2"],
            ["", "switch", "p2a: Blissey", "Blissey, F", "100/100"], ["", "turn", "3"]]  # fmt: skip
    # (a tera Flying: not grounded)
    assert ("p2", "gengar") not in evidence(base + spikes + tera + entry)
    cleared = spikes + spikes + [["", "-sideend", "p2: them", "Spikes", "[from] move: Defog"]]
    assert evidence(base + cleared + entry) == {}
    # (Toxic Spikes alone, gone: absorbed by a grounded Poison type -- nothing on the side)
    absorbed = [["", "-sidestart", "p2: them", "move: Toxic Spikes"],
                ["", "-sideend", "p2: them", "move: Toxic Spikes", "[of] p2a: Ghost"]]  # fmt: skip
    assert evidence(base + absorbed + entry) == {}
