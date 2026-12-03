"""Singles team preview (issue #43): both leads as one joint switch in poke-engine (our patch,
generate_instructions_for_singles_team_preview) against Showdown's battle start -- the same
teams, the same leads, Showdown's state at the preview (no active yet) into the engine with its
team preview on, the leads' instructions applied, compared with Showdown's state after the leads
(their switch-in abilities and items: Intimidate, Defiant, weather and terrain setters in speed
order, Booster Energy, Dauntless Shield, Air Balloon)."""

import shutil

import poke_engine as pe
import pytest

from alpha_poke import enginecheck as ec

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None or not (ec.SIM / "index.js").exists(),
    reason="needs node and the built Showdown checkout (vendor/pokemon-showdown/dist/sim)",
)

P1 = """Ninetales @ Heat Rock
Ability: Drought
Tera Type: Fire
EVs: 252 SpA / 4 SpD / 252 Spe
Timid Nature
- Flamethrower
- Solar Beam
- Will-O-Wisp
- Healing Wish

Landorus-Therian @ Rocky Helmet
Ability: Intimidate
Tera Type: Water
EVs: 252 HP / 252 Def / 4 Spe
Impish Nature
- Earthquake
- Stealth Rock
- U-turn
- Taunt

Iron Valiant @ Booster Energy
Ability: Quark Drive
Tera Type: Fairy
EVs: 252 SpA / 4 SpD / 252 Spe
Timid Nature
- Moonblast
- Shadow Ball
- Calm Mind
- Encore

Zamazenta @ Leftovers
Ability: Dauntless Shield
Tera Type: Fire
EVs: 252 HP / 80 Def / 176 Spe
Jolly Nature
- Body Press
- Iron Defense
- Crunch
- Substitute

Rillaboom @ Choice Band
Ability: Grassy Surge
Tera Type: Grass
EVs: 252 Atk / 4 SpD / 252 Spe
Adamant Nature
- Grassy Glide
- Wood Hammer
- Knock Off
- U-turn

Garchomp @ Air Balloon
Ability: Rough Skin
Tera Type: Steel
EVs: 252 Atk / 4 SpD / 252 Spe
Jolly Nature
- Earthquake
- Scale Shot
- Swords Dance
- Stealth Rock"""

P2 = """Tyranitar @ Smooth Rock
Ability: Sand Stream
Tera Type: Rock
EVs: 252 HP / 252 Atk / 4 SpD
Adamant Nature
- Stone Edge
- Knock Off
- Earthquake
- Stealth Rock

Gyarados @ Leftovers
Ability: Intimidate
Tera Type: Ground
EVs: 252 HP / 4 Atk / 252 Spe
Jolly Nature
- Waterfall
- Dragon Dance
- Earthquake
- Taunt

Indeedee-F @ Psychic Seed
Ability: Psychic Surge
Tera Type: Fairy
EVs: 252 HP / 252 Def / 4 SpD
Bold Nature
- Psychic
- Follow Me
- Calm Mind
- Draining Kiss

Roaring Moon @ Booster Energy
Ability: Protosynthesis
Tera Type: Flying
EVs: 252 Atk / 4 SpD / 252 Spe
Jolly Nature
- Dragon Dance
- Knock Off
- Acrobatics
- Earthquake

Gholdengo @ Air Balloon
Ability: Good as Gold
Tera Type: Fairy
EVs: 252 HP / 4 SpA / 252 Spe
Timid Nature
- Make It Rain
- Shadow Ball
- Nasty Plot
- Recover

Kingambit @ Leftovers
Ability: Defiant
Tera Type: Flying
EVs: 252 HP / 252 Atk / 4 SpD
Adamant Nature
- Kowtow Cleave
- Sucker Punch
- Iron Head
- Swords Dance"""

NAMES1 = ["ninetales", "landorustherian", "ironvaliant", "zamazenta", "rillaboom", "garchomp"]
NAMES2 = ["tyranitar", "gyarados", "indeedeef", "roaringmoon", "gholdengo", "kingambit"]


def leads(i: int, j: int):
    """(Showdown's state after the leads, the engine's outcomes of them from the preview)."""
    st = ec.run_showdown(P1, P2, [], preview=(f"team {i + 1}", f"team {j + 1}"))
    preview, after = st[0], st[1]
    assert preview["sides"][0]["active"] == -1  # (no active at the preview)
    # (a placeholder active, not the lead: the engine's parser takes no switch to its active;
    # the transition itself does not depend on it -- the search's root offers all six)
    preview["sides"][0]["active"] = (i + 1) % 6
    preview["sides"][1]["active"] = (j + 1) % 6
    parts = ec.engine_state(preview).to_string().split("/")
    parts[5] = "true"  # (the engine's team preview)
    before = pe.State.from_string("/".join(parts))
    return after, ec.engine_outcomes(before, NAMES1[i], NAMES2[j])


@pytest.mark.parametrize(
    ("i", "j", "what"),
    [
        (1, 5, "Intimidate into Defiant (Kingambit's attack -1 then +2)"),
        (0, 0, "Drought and Sand Stream: the slower's weather stays"),
        (2, 3, "Booster Energy on both leads (Quark Drive, Protosynthesis)"),
        (3, 1, "Dauntless Shield's Defense, Gyarados' Intimidate"),
        (4, 2, "Grassy Surge and Psychic Surge: the slower's terrain stays"),
        (5, 4, "Air Balloons"),
    ],
)
def test_the_leads_enter_as_in_showdown(i, j, what):
    after, outs = leads(i, j)
    best = ec.closest(after, outs, (6, 6), hp=True, full=True, complete=True)
    assert best["diff"] == {}, what
    # the engine left its team preview with the leads
    assert not any(o[1].to_string().split("/")[5] == "true" for o in outs)


def test_the_leads_are_the_chosen_ones():
    after, outs = leads(3, 2)
    assert after["sides"][0]["active"] == 3 and after["sides"][1]["active"] == 2
    assert all(
        (int(o[1].side_one.active_index), int(o[1].side_two.active_index)) == (3, 2) for o in outs
    )
