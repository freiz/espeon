"""Issue #54 (2026-11-10, a ladder loss, gen9ou-<id>): a later mover's hit is damage
evidence too, while the turn's earlier moves changed only HP. Their Choice Band Garchomp's Outrage
OHKOed our Ogerpon-Wellspring after its Ivy Cudgel; the hit came second, and Ivy Cudgel's
"[anim]" tag read as a called move's -- both skipped, the Band (0.7% in the prior) never seen.

Dual: Showdown's own battles give the logs; damage_obs reads them. Controls: an earlier move that
changes more than HP (a boost, a status, an item), an order-dependent move, a called move."""

import shutil

import pytest

from alpha_poke import enginecheck as ec
from alpha_poke.agents.damage_obs import hits

needs_showdown = pytest.mark.skipif(
    shutil.which("node") is None or not (ec.SIM / "index.js").exists(),
    reason="needs node and the built Showdown checkout (vendor/pokemon-showdown/dist/sim)",
)


def mon(species, item, ability, moves, evs, nature) -> str:
    return "\n".join([f"{species} @ {item}", f"Ability: {ability}", f"EVs: {evs}",
                      f"{nature} Nature", *[f"- {m}" for m in moves]])  # fmt: skip


OGERPON = mon("Ogerpon-Wellspring", "Wellspring Mask", "Water Absorb",
              ["Ivy Cudgel", "U-turn", "Horn Leech", "Spiky Shield"],
              "252 Atk / 4 SpD / 252 Spe", "Jolly")  # fmt: skip
GARCHOMP = mon("Garchomp", "Choice Band", "Rough Skin",
               ["Outrage", "Earthquake", "Stone Edge", "Fire Fang"],
               "252 Atk / 4 SpD / 252 Spe", "Adamant")  # fmt: skip


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


def _log(p1, p2, turns, view="p1", **kw) -> list[str]:
    states = ec.run_showdown(p1, p2, turns, fmt="gen9ou", **kw)
    return [ln for st in states for ln in ec.player_log(st.get("log", []), view)]


@needs_showdown
def test_a_later_movers_hit_and_an_anim_tagged_one_are_read():
    """Ogerpon (faster) Ivy Cudgels Garchomp ("[anim] Ivy Cudgel Water"), Garchomp's Outrage
    hits it after: both hits read, the Outrage with Garchomp's HP after the Ivy Cudgel and its
    Rough Skin chip (Ogerpon's HP after it too)."""
    lines = _log(OGERPON, GARCHOMP, [("move 1", "move 1")], force_random=False)
    assert any("[anim]" in ln for ln in lines if ln.startswith("|move|"))
    got = [(h.move, h.by_us, h.att_hp) for h in hits(lines, "p1")]
    assert [g[:2] for g in got] == [("ivycudgel", True), ("outrage", False)], got
    # (Garchomp's percent after the Ivy Cudgel: below full)
    assert got[1][2] is not None and got[1][2] < 100


@needs_showdown
def test_a_band_outrage_after_a_first_move_reaches_choice_band(belief):
    """The ladder game's case: the Outrage's damage reads Choice Band (0.7% in the prior; the
    strong items join when no usage item explains it)."""
    from alpha_poke.agents.damage_obs import damage_posteriors
    from alpha_poke.agents.engine_state import excluded_items
    from test_damage_fallback import built

    b, names, _ = built(OGERPON, GARCHOMP, [("move 1", "move 1")], belief, "p1",
                        force_random=False)  # fmt: skip
    theirs = list(b.opponent_team.values())
    # (as in play: no Life Orb recoil after the Outrage -- Life Orb ruled out, agents/recoil)
    post = damage_posteriors(b, belief, theirs, names, excluded=excluded_items(b, "p2"))
    mass: dict = {}
    for it, _ab, _sp, p in post.get("garchomp", []):
        mass[it] = mass.get(it, 0.0) + p
    assert mass.get("choiceband", 0.0) > 0.5, mass


GHOLDENGO = mon("Gholdengo", "Leftovers", "Good as Gold",
                ["Make It Rain", "Shadow Ball", "Nasty Plot", "Recover"],
                "252 HP / 4 Def / 252 SpA", "Modest")  # fmt: skip
TYPHLOSION = mon("Typhlosion-Hisui", "Choice Specs", "Frisk",
                 ["Eruption", "Shadow Ball", "Focus Blast", "Overheat"],
                 "4 HP / 252 SpA / 252 Spe", "Modest")  # fmt: skip
DRAGAPULT = mon("Dragapult", "Choice Specs", "Infiltrator",
                ["Shadow Ball", "Draco Meteor", "Flamethrower", "U-turn"],
                "252 SpA / 4 SpD / 252 Spe", "Timid")  # fmt: skip


@needs_showdown
def test_a_later_eruption_reads_its_users_hp_then(belief):
    """Their Choice Specs Typhlosion-Hisui's Eruption after our faster Dragapult's Flamethrower:
    its power its HP then (150 x HP / max). With the HP the base state's (full), a Specs
    Eruption reads far stronger than it was -- the Specs ruled out. Read right, the hit makes the
    Specs the most likely item, and more likely than before it (the prior's share depends on the
    replay data: 39% in the human games, 8% in the tests' fixture of our evaluation games)."""
    from alpha_poke.agents.damage_obs import damage_posteriors
    from test_damage_fallback import built

    b, names, _ = built(DRAGAPULT, TYPHLOSION, [("move 3", "move 1")], belief, "p1",
                        force_random=False)  # fmt: skip
    theirs = list(b.opponent_team.values())
    assert 0 < theirs[0].current_hp_fraction < 0.9  # (the Eruption's user hurt before it)
    post = damage_posteriors(b, belief, theirs, names)
    mass: dict = {}
    for it, _ab, _sp, p in post.get("typhlosionhisui", []):
        mass[it] = mass.get(it, 0.0) + p
    prior = belief.prior.predict("Typhlosion-Hisui", names).item
    before = prior.get("choicespecs", 0.0) / sum(prior.values())
    assert max(mass, key=mass.get) == "choicespecs", mass
    assert mass["choicespecs"] > 2 * before, (mass, before)


BASE = ["|player|p1|us|1|", "|player|p2|them|2|",
        "|switch|p1a: Gambit|Kingambit, M|100/100", "|switch|p2a: Chomp|Garchomp, M|100/100",
        "|turn|1", "|move|p1a: Gambit|Iron Head|p2a: Chomp", "|-damage|p2a: Chomp|62/100"]  # fmt: skip
LATER = ["|move|p2a: Chomp|Earthquake|p1a: Gambit", "|-supereffective|p1a: Gambit",
         "|-damage|p1a: Gambit|20/100", "|turn|2"]  # fmt: skip


def _later(between: list[str], later=LATER) -> list[tuple]:
    return [(h.move, h.att_hp) for h in hits(BASE + between + later, "p1", pct=True)]


def test_only_hp_changes_before_a_later_hit():
    """The earlier move's HP lines (its damage, a Rocky Helmet's chip, a Leftovers-free heal) and
    its messages (a crit, effectiveness) keep the later hit; a boost (Weakness Policy), a status
    (a Flame Body burn), an item gone (Knock Off), a Protect, a faint do not."""
    assert _later([]) == [("ironhead", 100), ("earthquake", 62)]
    assert _later(["|-crit|p2a: Chomp", "|-damage|p1a: Gambit|90/100|[from] item: Rocky Helmet"]
                  ) == [("ironhead", 100), ("earthquake", 62)]  # fmt: skip
    spoil = [
        ["|-enditem|p2a: Chomp|Weakness Policy", "|-boost|p2a: Chomp|atk|2"],
        ["|-status|p1a: Gambit|brn|[from] ability: Flame Body|[of] p2a: Chomp"],
        ["|-enditem|p2a: Chomp|Leftovers|[from] move: Knock Off|[of] p1a: Gambit"],
        ["|-unboost|p2a: Chomp|def|1"],
        ["|-weather|Sandstorm"],
    ]
    for s in spoil:
        assert _later(s) == [("ironhead", 100)], s


def test_order_moves_and_called_moves_are_no_later_evidence():
    """A later Payback / Avalanche reads the order (double power after the target's move); a
    called move ("[from] move: Sleep Talk") is no move of its own. A locked one ("[from]
    lockedmove") and an animation tag ("[anim] ...") are."""
    pay = ["|move|p2a: Chomp|Payback|p1a: Gambit", "|-damage|p1a: Gambit|20/100", "|turn|2"]
    assert _later([], pay) == [("ironhead", 100)]
    called = ["|move|p2a: Chomp|Earthquake|p1a: Gambit|[from] move: Sleep Talk",
              "|-damage|p1a: Gambit|20/100", "|turn|2"]  # fmt: skip
    assert _later([], called) == [("ironhead", 100)]
    locked = ["|move|p2a: Chomp|Outrage|p1a: Gambit|[from] lockedmove",
              "|-damage|p1a: Gambit|20/100", "|turn|2"]  # fmt: skip
    assert _later([], locked) == [("ironhead", 100), ("outrage", 62)]
    anim = ["|move|p2a: Chomp|Tera Blast|p1a: Gambit|[anim] Tera Blast Fire",
            "|-damage|p1a: Gambit|20/100", "|turn|2"]  # fmt: skip
    assert _later([], anim) == [("ironhead", 100), ("terablast", 62)]


MAGNEZONE = mon("Magnezone", "Choice Specs", "Analytic",
                ["Flash Cannon", "Thunderbolt", "Volt Switch", "Body Press"],
                "252 HP / 252 SpA / 4 SpD", "Modest")  # fmt: skip
PULT = mon("Dragapult", "Leftovers", "Clear Body",
           ["Dragon Darts", "U-turn", "Phantom Force", "Sucker Punch"],
           "252 Atk / 4 SpD / 252 Spe", "Jolly")  # fmt: skip


@needs_showdown
def test_a_later_analytic_hit_reads_its_power(belief):
    """2026-11-10, the belief check: their Analytic Magnezone's Flash Cannon after our Dragapult's
    Sucker Punch (power x1.3 moving last; the engine's ``first_move``): its true set -- Choice
    Specs, Analytic -- explains it."""
    from alpha_poke.agents.damage_obs import damage_posteriors
    from test_damage_fallback import built

    b, names, _ = built(PULT, MAGNEZONE, [("move 4", "move 1")], belief, "p1",
                        force_random=False)  # fmt: skip
    lines = [m if isinstance(m, str) else "|".join(m) for m in b._replay_data]
    later = [h for h in hits(lines, "p1", pct=True) if h.move == "flashcannon" and h.later]
    assert later, [h.move for h in hits(lines, "p1", pct=True)]
    theirs = list(b.opponent_team.values())
    post = damage_posteriors(b, belief, theirs, names)
    mass = sum(p for it, ab, _sp, p in post.get("magnezone", []) if (it, ab) == ("choicespecs",
               "analytic"))  # fmt: skip
    assert mass > 0.5, mass


BAX = mon("Baxcalibur", "Heavy-Duty Boots", "Thermal Exchange",
          ["Glaive Rush", "Icicle Crash", "Ice Shard", "Earthquake"],
          "252 Atk / 4 SpD / 252 Spe", "Jolly")  # fmt: skip
GROSS = mon("Metagross", "Leftovers", "Clear Body",
            ["Earthquake", "Bullet Punch", "Heavy Slam", "Stealth Rock"],
            "252 HP / 252 Def / 4 SpD", "Relaxed")  # fmt: skip


@needs_showdown
def test_no_later_hit_on_a_glaive_rush_user_after_its_next_move():
    """2026-11-10, the belief check: Baxcalibur's Glaive Rush (it takes double damage until its
    next move -- removed silently as that move begins), then its Ice Shard first: our later
    Earthquake does normal damage, the turn-start base still doubles it -- no evidence. Glaive
    Rush's own turn shows its "-singlemove" (a later hit then spoiled too). The control: Ice Shard
    both turns -- both Earthquakes read."""
    # (Ice Shard after it: no flinch chance -- force_random=False flinched our Metagross)
    rush = _log(GROSS, BAX, [("move 1", "move 1"), ("move 1", "move 3")], force_random=False)
    moves = [ln.split("|")[3] for ln in rush if ln.startswith("|move|")]
    # (both Earthquakes came: the Glaive Rush user lived -- a bulky, slow Metagross's)
    assert moves == ["Glaive Rush", "Earthquake", "Ice Shard", "Earthquake"], moves
    assert [h.move for h in hits(rush, "p1", pct=True) if h.by_us] == []
    plain = _log(GROSS, BAX, [("move 1", "move 3"), ("move 1", "move 3")], force_random=False)
    assert [h.move for h in hits(plain, "p1", pct=True) if h.by_us] == ["earthquake"] * 2


AZUMARILL = mon("Azumarill", "Sitrus Berry", "Huge Power",
                ["Liquidation", "Aqua Jet", "Play Rough", "Belly Drum"],
                "252 HP / 252 Atk / 4 SpD", "Adamant")  # fmt: skip
GOLDUCK = mon("Golduck", "Leftovers", "Cloud Nine",
              ["Simple Beam", "Surf", "Calm Mind", "Ice Beam"],
              "252 HP / 4 SpA / 252 Spe", "Timid")  # fmt: skip


@needs_showdown
def test_no_later_hit_after_our_ability_changed():
    """2026-11-10 review of #54: their Golduck's Simple Beam makes our Huge Power Azumarill
    Simple first; its later Liquidation's damage is no evidence (the base keeps Huge Power, the
    hit's ability_then is theirs alone). The control: a Surf first -- the Liquidation reads."""
    # (T1 a Surf and a Liquidation: the first damage roll a crit with every seed here; T2 the case)
    beam = _log(AZUMARILL, GOLDUCK, [("move 1", "move 2"), ("move 1", "move 1")],
                force_random=False)  # fmt: skip
    assert any(ln.startswith("|-ability|p1a: Azumarill|Simple") for ln in beam)
    assert sum(ln.startswith("|move|p1a: Azumarill|Liquidation") for ln in beam) == 2
    assert [h.move for h in hits(beam, "p1", pct=True) if h.by_us and h.turn == 2] == []
    surf = _log(AZUMARILL, GOLDUCK, [("move 1", "move 2")] * 2, force_random=False)
    assert [h.move for h in hits(surf, "p1", pct=True) if h.by_us and h.turn == 2] == [
        "liquidation"
    ]


CHARIZARD = mon("Charizard", "Heavy-Duty Boots", "Blaze",
                ["Flamethrower", "Air Slash", "Focus Blast", "Roost"],
                "4 SpD / 252 SpA / 252 Spe", "Timid")  # fmt: skip
BLISSEY = mon("Blissey", "Leftovers", "Natural Cure", ["Soft-Boiled", "Calm Mind", "Protect",
              "Seismic Toss"], "252 HP / 252 Def / 4 SpD", "Bold")  # fmt: skip


@needs_showdown
def test_a_percent_is_a_range_of_hp_for_a_threshold(belief):
    """2026-11-10 reviews of #54: a Blaze Charizard at 99/297 shows 34%; one HP rounded from it
    (101: 35% in fact) is above the third -- no Blaze, the true set's likelihood 0 for a Blaze
    Flamethrower. Nor may the range be the base's max HP scaled to the candidate's (a 360 HP one at
    120 shows 34% too; 297's 99 / 100 scaled: 120 / 121, Blaze at 120 only). Every HP the percent
    shows, each candidate's own: the true set explained, whatever the base's max."""
    import alpha_search
    import poke_engine as pe

    from alpha_poke.agents.damage_obs import Hit, _hps_shown, likelihood, slot_of
    from test_damage_fallback import built

    assert _hps_shown(34, 297) == [99, 100] and _hps_shown(100, 297) == [297]
    assert _hps_shown(99, 297) == [292, 293, 294, 295, 296]  # (296: 99.7%, shown 99 below full)
    assert _hps_shown(34, 360) == [119, 120, 121, 122]
    assert _hps_shown(99, 700)[-1] == 699  # (the 99 below full, a large max: 99.86%)
    b, names, _ = built(BLISSEY, CHARIZARD, [("move 2", "move 4")], belief, "p1")
    base = b._alpha_bases[1]
    st = pe.State.from_string(base)
    os_, ts = slot_of(st, True, "blissey"), slot_of(st, False, "charizard")
    ours = int(base.split("/")[0].split("=")[os_].split(",")[7])
    # (Timid 252 SpA / 252 Spe / 4 SpD: 297 HP; with 252 HP EVs instead of Speed: 360)
    for true, at in (
        (("heavydutyboots", "blaze", [297, 183, 192, 317, 207, 328], "fire", False), 99),
        (("heavydutyboots", "blaze", [360, 183, 192, 317, 207, 236], "fire", False), 120),
    ):

        def rolls_at(hp: int, true=true) -> list[int]:
            return alpha_search.set_damage_rolls(base, False, "flamethrower", os_, ts, [true],
                                                 False, True, [hp])[0]  # fmt: skip

        blaze, plain = rolls_at(at), rolls_at(at + 1)
        assert max(blaze) > max(plain), at  # (the threshold between them)
        hit = Hit(1, False, "flamethrower", "charizard", "blissey", ours, ours - max(blaze),
                  att_hp=34, later=True)  # fmt: skip
        assert likelihood(hit, base, os_, ts, [true])[0] > 0, at
        # (the base's own max HP another: 360 -- its 34% range is no 297 HP candidate's)
        parts = base.split("/")
        segs = parts[1].split("=")
        fl = segs[ts].split(",")
        fl[6], fl[7] = "122", "360"
        segs[ts] = ",".join(fl)
        other = "/".join([parts[0], "=".join(segs), *parts[2:]])
        assert likelihood(hit, other, os_, ts, [true])[0] > 0, ("base 360", at)


@needs_showdown
def test_our_later_analytic_hit_reads_its_power(belief):
    """The other view of the Analytic case: our Magnezone's Flash Cannon after their Dragapult's
    Sucker Punch -- their Dragapult's true set (its defenses) explains our x1.3 hit (a bulky one:
    a KO says only "at least", the case without Analytic not ruled out)."""
    import poke_engine as pe

    from alpha_poke.agents.damage_obs import likelihood, slot_of
    from test_damage_fallback import built

    bulky = PULT.replace("252 Atk / 4 SpD / 252 Spe", "252 HP / 4 Atk / 252 SpD").replace(
        "Jolly", "Calm"
    )
    b, _names, _ = built(bulky, MAGNEZONE, [("move 4", "move 1")], belief, "p2",
                         force_random=False)  # fmt: skip
    lines = [m if isinstance(m, str) else "|".join(m) for m in b._replay_data]
    (h,) = [h for h in hits(lines, "p2") if h.by_us and h.move == "flashcannon"]
    assert h.later and h.after > 0
    base = b._alpha_bases[h.turn]
    st = pe.State.from_string(base)
    os_, ts = slot_of(st, True, "magnezone"), slot_of(st, False, "dragapult")
    # (Calm 252 HP / 4 Atk / 252 SpD: its true stats)
    true = ("leftovers", "clearbody", [380, 249, 186, 236, 273, 320], "dragon", False)
    assert likelihood(h, base, os_, ts, [true])[0] > 0


@needs_showdown
def test_a_first_analytic_hit_is_no_later(belief):
    """The self-check of #54 (2026-11-10): their Analytic Magnezone moving first (faster than our
    Blissey) -- no x1.3; the per-candidate HP path once passed "later" for every hit, the true set
    ruled out (the belief check's Magnezones)."""
    import poke_engine as pe

    from alpha_poke.agents.damage_obs import likelihood, slot_of
    from test_damage_fallback import built

    # (T1 a Thunderbolt: the harness's first damage roll a crit; T2 the case -- Choice Specs: the
    # same move)
    b, _names, _ = built(BLISSEY, MAGNEZONE, [("move 2", "move 2"), ("move 2", "move 2")], belief,
                         "p1", force_random=False)  # fmt: skip
    lines = [m if isinstance(m, str) else "|".join(m) for m in b._replay_data]
    (h,) = [h for h in hits(lines, "p1") if h.move == "thunderbolt" and h.turn == 2]
    assert not h.later and h.att_hp == 100
    base = b._alpha_bases[2]
    st = pe.State.from_string(base)
    os_, ts = slot_of(st, True, "blissey"), slot_of(st, False, "magnezone")
    # (Modest 252 HP / 252 SpA / 4 SpD: its true stats)
    true = ("choicespecs", "analytic", [344, 158, 266, 394, 217, 156], "steel", False)
    assert likelihood(h, base, os_, ts, [true])[0] > 0
