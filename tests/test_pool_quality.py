"""scripts/paper/pool_quality.py: the replay-against-team-file check finds a planted defect and
does not flag what the protocol shows ambiguously."""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location(
    "pool_quality", ROOT / "scripts" / "paper" / "pool_quality.py"
)
pq = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pq)

LOG = """|player|p1|a|1|1500
|player|p2|b|2|1500
|poke|p1|Great Tusk, L50|
|poke|p1|Kingambit, F|
|poke|p1|Urshifu-*, M|
|poke|p1|Dragonite, M|
|poke|p1|Gholdengo|
|poke|p1|Ting-Lu|
|poke|p2|Tinkaton, F|
|poke|p2|Pecharunt|
|poke|p2|Iron Treads|
|poke|p2|Alomomola, F|
|poke|p2|Corviknight, M|
|poke|p2|Ogerpon, F|
|start
|switch|p1a: Tusky|Great Tusk|100/100
|switch|p2a: Tink|Tinkaton, F|100/100
|turn|1
|move|p1a: Tusky|Headlong Rush|p2a: Tink
|-damage|p1a: Tusky|90/100|[from] item: Life Orb
|move|p2a: Tink|Gigaton Hammer|p1a: Tusky
|-terastallize|p1a: Tusky|Ground
|turn|2
|switch|p1a: Fish|Urshifu-Rapid-Strike, M|100/100
|move|p2a: Tink|Knock Off|p1a: Fish
|-enditem|p1a: Fish|Choice Band|[from] move: Knock Off|[of] p2a: Tink
|-ability|p2a: Tink|Pickpocket
|-damage|p2a: Tink|80/100|[from] item: Sticky Barb
"""

P1 = """Great Tusk @ Life Orb
Ability: Protosynthesis
Tera Type: Ground
- Headlong Rush
- Rapid Spin

Kingambit @ Leftovers
Ability: Defiant
- Sucker Punch

Urshifu-Rapid-Strike @ Choice Band
Ability: Unseen Fist
- Surging Strikes

Dragonite @ Heavy-Duty Boots
Ability: Multiscale
- Extreme Speed

Gholdengo @ Air Balloon
Ability: Good as Gold
- Make It Rain

Ting-Lu @ Leftovers
Ability: Vessel of Ruin
- Ruination
"""

P2 = """Tinkaton @ Air Balloon
Ability: Pickpocket
Tera Type: Water
- Gigaton Hammer
- Knock Off

Pecharunt @ Rocky Helmet
Ability: Poison Puppeteer
- Recover

Iron Treads @ Leftovers
Ability: Quark Drive
- Rapid Spin

Alomomola @ Rocky Helmet
Ability: Regenerator
- Wish

Corviknight @ Leftovers
Ability: Pressure
- Roost

Ogerpon @ Heavy-Duty Boots
Ability: Defiant
- Ivy Cudgel
"""


def _check(p1=P1, p2=P2):
    return pq.check_pair(LOG, {"p1": pq.parse_team(p1), "p2": pq.parse_team(p2)})


def test_a_consistent_pair_has_no_defect_and_notes_the_sticky_barb():
    r = _check()
    assert r["defects"] == []
    assert [(n["check"], n["value"]) for n in r["notes"]] == [("item", "stickybarb")]
    assert r["revealed"]["p1"] == {"moves": 1, "items": 2, "abilities": 0, "tera": 1}


def test_each_planted_defect_is_found():
    cases = {
        "move": P1.replace("- Headlong Rush", "- Earthquake"),
        "item": P1.replace("Great Tusk @ Life Orb", "Great Tusk @ Booster Energy"),
        "tera": P1.replace("Tera Type: Ground", "Tera Type: Steel"),
        "species": P1.replace("Ting-Lu @ Leftovers", "Chien-Pao @ Leftovers"),
        "sent_species": P1.replace("Urshifu-Rapid-Strike @", "Urshifu @"),
    }
    for check, p1 in cases.items():
        found = {d["check"] for d in _check(p1=p1)["defects"]}
        assert check in found, (check, found)
    found = {
        d["check"]
        for d in _check(p2=P2.replace("Ability: Pickpocket", "Ability: Mold Breaker"))["defects"]
    }
    assert "ability" in found
