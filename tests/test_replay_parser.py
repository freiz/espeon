import json
from pathlib import Path

import pytest

from alpha_poke.replay import parse_replay

FIXTURE = Path(__file__).parent / "fixtures" / "gen9ou_sample.json"


@pytest.fixture(scope="module")
def sample():
    return parse_replay(json.loads(FIXTURE.read_text()))


def mon(replay, side, species):
    return next(m for m in replay.teams[side] if m.species == species)


def test_header_and_result(sample):
    # (one of our evaluation games, tests/make_fixture_data.py: local games are unrated -- the
    # ratings' lines are tested on a synthetic log below)
    assert sample.format == "gen9ou" and sample.gen == 9
    assert sample.turns == 18
    assert sample.players == {"p1": "PlayerOne", "p2": "PlayerTwo"}
    assert sample.winner == "p2"
    assert sample.ratings_before == {"p1": None, "p2": None}
    assert sample.ratings_after == {"p1": None, "p2": None}


def test_teams_and_leads(sample):
    assert [len(sample.teams[s]) for s in ("p1", "p2")] == [6, 6]
    assert sample.leads() == {"p1": "Iron Valiant", "p2": "Zamazenta-*"}
    assert not mon(sample, "p2", "Gholdengo").brought
    assert not mon(sample, "p2", "Ogerpon-Wellspring").brought
    assert mon(sample, "p1", "Iron Valiant").lead
    assert mon(sample, "p2", "Zamazenta-*").forms == ["Zamazenta"]


def test_reveals(sample):
    gho = mon(sample, "p1", "Gholdengo")
    assert gho.tera_type == "Ghost" and gho.tera_turn == 8
    assert gho.moves == ["Make It Rain", "Shadow Ball"] and gho.item is None
    gam = mon(sample, "p2", "Kingambit")
    assert gam.item == "Leftovers"  # via [from] item: on -heal
    assert gam.ability == "Supreme Overlord"  # via -activate
    assert gam.moves == ["Swords Dance", "Sucker Punch", "Kowtow Cleave"]
    # via -enditem; Red Card's [of] is the attacker it drags out, not the holder
    assert mon(sample, "p2", "Glimmora").item == "Red Card"
    assert mon(sample, "p1", "Raging Bolt").item is None
    assert mon(sample, "p2", "Glimmora").ability == "Toxic Debris"  # via -activate
    assert mon(sample, "p1", "Iron Valiant").item == "Booster Energy"
    assert mon(sample, "p1", "Iron Valiant").ability == "Quark Drive"  # -activate, [fromitem]
    zam = mon(sample, "p2", "Zamazenta-*")
    assert zam.item == "Life Orb"  # via [from] item: on its own -damage
    assert zam.ability == "Dauntless Shield"  # via -ability


def test_actions_and_field(sample):
    tera = [a for a in sample.actions if a.tera]
    assert len(tera) == 1 and tera[0].mon == "Gholdengo" and tera[0].move == "Make It Rain"
    forced = [a for a in sample.actions if a.kind == "switch" and a.forced]
    assert len(forced) == 8  # 9 faints; the one that ends the game has no replacement
    pivots = [(a.side, a.turn, a.to) for a in sample.actions if a.kind == "switch" and a.pivot]
    assert pivots == [("p1", 5, "Great Tusk")]  # U-turn; Red Card's drag is no switch action
    hazards = [(e["side"], e["detail"]) for e in sample.field_events if e["kind"] == "sidestart"]
    assert ("p1", "Stealth Rock") in hazards and ("p1", "Toxic Spikes") in hazards
    assert sample.hp_by_turn[2]["p2"] == ("Zamazenta-*", 2)
    assert sample.hp_by_turn[11]["p1"] == ("Ogerpon-Wellspring", 76)
    assert not sample.warnings


def test_team_sheet_text(sample):
    text = sample.team_sheet("p1")
    assert "Iron Valiant @ Booster Energy" in text and "Tera Type: Ghost" in text


def test_ratings_from_the_player_and_raw_lines():
    """A rated game's lines (the form Showdown writes them in; made-up numbers): the ratings
    before from ``|player|``, the ones after from the ``|raw|`` lines that follow ``|win|``."""
    r = parse_replay({"id": "synth", "formatid": "gen9ou", "log": "\n".join([
        "|player|p1|PlayerOne|alder|1600",
        "|player|p2|PlayerTwo|burglar|1580",
        "|gametype|singles",
        "|gen|9",
        "|rated|",
        "|poke|p1|Garchomp, M|",
        "|poke|p2|Great Tusk|",
        "|start",
        "|switch|p1a: Garchomp|Garchomp, M|100/100",
        "|switch|p2a: Great Tusk|Great Tusk|100/100",
        "|turn|1",
        "|win|PlayerOne",
        "|raw|PlayerOne's rating: 1600 &rarr; <strong>1619</strong><br />(+19 for winning)",
        "|raw|PlayerTwo's rating: 1580 &rarr; <strong>1561</strong><br />(-19 for losing)",
    ])})  # fmt: skip
    assert r.winner == "p1"
    assert r.ratings_before == {"p1": 1600, "p2": 1580}
    assert r.ratings_after == {"p1": 1619, "p2": 1561}


# ---- synthetic edge cases -------------------------------------------------------------


def synth(*body: str) -> dict:
    head = [
        "|player|p1|A|x|1500",
        "|player|p2|B|x|1500",
        "|gametype|singles",
        "|gen|9",
        "|poke|p1|Garchomp, M|",
        "|poke|p1|Zoroark-Hisui, M|",
        "|poke|p2|Great Tusk|",
        "|poke|p2|Urshifu-*|",
        "|start",
    ]
    return {"id": "synth", "formatid": "gen9ou", "log": "\n".join(head + list(body))}


def test_pivot_and_called_moves():
    r = parse_replay(
        synth(
            "|switch|p1a: G|Garchomp, M|100/100",
            "|switch|p2a: T|Great Tusk|100/100",
            "|turn|1",
            "|move|p1a: G|Metronome|p1a: G",
            "|move|p1a: G|Earthquake|p2a: T|[from]move: Metronome",
            "|move|p2a: T|Rapid Spin|p1a: G",
            "|switch|p2a: U|Urshifu-Rapid-Strike, M|100/100",
            "|turn|2",
        )
    )
    assert mon(r, "p1", "Garchomp").moves == ["Metronome"]
    sw = [a for a in r.actions if a.kind == "switch"][0]
    assert sw.pivot and not sw.forced and sw.to == "Urshifu-*"
    assert mon(r, "p2", "Urshifu-*").forms == ["Urshifu-Rapid-Strike"]


def test_item_holder_uses_of_tag():
    r = parse_replay(
        synth(
            "|switch|p1a: G|Garchomp, M|100/100",
            "|switch|p2a: T|Great Tusk|100/100",
            "|turn|1",
            "|move|p1a: G|Earthquake|p2a: T",
            "|-damage|p1a: G|88/100|[from] item: Rocky Helmet|[of] p2a: T",
        )
    )
    assert mon(r, "p2", "Great Tusk").item == "Rocky Helmet"
    assert mon(r, "p1", "Garchomp").item is None


def test_illusion_phantom_merged_on_replace():
    r = parse_replay(
        synth(
            "|switch|p1a: G|Garchomp, M|100/100",
            "|switch|p2a: T|Great Tusk|100/100",
            "|turn|1",
            "|switch|p1a: Z|Gengar, M|100/100",
            "|move|p1a: Z|Shadow Ball|p2a: T",
            "|replace|p1a: Zoroark|Zoroark-Hisui, M",
        )
    )
    assert [m.species for m in r.teams["p1"]] == ["Garchomp", "Zoroark-Hisui"]
    assert mon(r, "p1", "Zoroark-Hisui").moves == ["Shadow Ball"]
    assert any("Illusion" in w for w in r.warnings)


def test_real_games_parse():
    """The 200 anonymized games of tests/fixtures (our evaluation games, tests/make_fixture_data.py)."""
    import gzip

    path = Path(__file__).parent / "fixtures" / "replays_gen9ou.jsonl.gz"
    rows = [json.loads(x) for x in gzip.decompress(path.read_bytes()).decode().splitlines()]
    full = 0
    for row in rows:
        r = parse_replay(row)
        assert r.players == {"p1": "Player A", "p2": "Player B"}
        assert r.winner in ("p1", "p2", None) and r.teams["p1"] and r.teams["p2"]
        full += len(r.teams["p1"]) == len(r.teams["p2"]) == 6
    assert full >= 0.9 * len(rows)


def test_generic_from_tags_reveal_ability_and_item():
    r = parse_replay(
        synth(
            "|switch|p1a: G|Garchomp, M|100/100",
            "|switch|p2a: T|Great Tusk|100/100",
            "|turn|1",
            "|-immune|p1a: G|[from] ability: Good as Gold",
            "|-status|p2a: T|brn|[from] item: Flame Orb",
            "|-item|p2a: T|Leftovers|[from] ability: Frisk|[of] p1a: G",
        )
    )
    assert mon(r, "p1", "Garchomp").ability == "Good as Gold"
    assert mon(r, "p2", "Great Tusk").item == "Flame Orb"


def test_ability_holder_semantics():
    r = parse_replay(
        synth(
            "|switch|p1a: G|Garchomp, M|100/100",
            "|switch|p2a: T|Great Tusk|100/100",
            "|turn|1",
            # Water Absorb heals the line mon; [of] is the attacker
            "|-heal|p1a: G|100/100|[from] ability: Water Absorb|[of] p2a: T",
            # Pickpocket: the line mon stole the [of] mon's item
            "|-item|p2a: T|Heavy-Duty Boots|[from] ability: Pickpocket|[of] p1a: G",
            "|turn|2",
            "|-activate|p1a: G|move: Skill Swap|Rough Skin|Protosynthesis|[of] p2a: T",
            "|-ability|p1a: G|Protosynthesis",
        )
    )
    g, t = mon(r, "p1", "Garchomp"), mon(r, "p2", "Great Tusk")
    assert g.ability == "Water Absorb"  # first reveal; the swapped one is ignored
    assert t.ability == "Pickpocket"
    assert t.item is None  # the stolen Boots were not Great Tusk's original item


def test_rough_skin_damage_belongs_to_of_mon():
    r = parse_replay(
        synth(
            "|switch|p1a: G|Garchomp, M|100/100",
            "|switch|p2a: T|Great Tusk|100/100",
            "|turn|1",
            "|-damage|p2a: T|90/100|[from] ability: Rough Skin|[of] p1a: G",
        )
    )
    assert mon(r, "p1", "Garchomp").ability == "Rough Skin"
    assert mon(r, "p2", "Great Tusk").ability is None


def test_contact_ability_status_belongs_to_of_mon():
    r = parse_replay(
        synth(
            "|switch|p1a: G|Garchomp, M|100/100",
            "|switch|p2a: T|Great Tusk|100/100",
            "|turn|1",
            "|-status|p2a: T|brn|[from] ability: Flame Body|[of] p1a: G",
            "|-immune|p2a: T|[from] ability: Volt Absorb|[of] p1a: G",
        )
    )
    assert mon(r, "p1", "Garchomp").ability == "Flame Body"
    assert mon(r, "p2", "Great Tusk").ability == "Volt Absorb"


def test_trace_worry_seed_and_skill_swap_reveal_original_abilities():
    r = parse_replay(
        synth(
            "|switch|p1a: G|Garchomp, M|100/100",
            "|switch|p2a: T|Great Tusk|100/100",
            "|turn|1",
            # Trace: Garchomp copies Protosynthesis from Great Tusk
            "|-ability|p1a: G|Protosynthesis|Trace|[from] ability: Trace|[of] p2a: T",
            "|-weather|SunnyDay|[from] ability: Drought|[of] p1a: G",  # ignored (traced)
            "|turn|2",
        )
    )
    assert mon(r, "p1", "Garchomp").ability == "Trace"
    assert mon(r, "p2", "Great Tusk").ability == "Protosynthesis"

    r = parse_replay(
        synth(
            "|switch|p1a: G|Garchomp, M|100/100",
            "|switch|p2a: T|Great Tusk|100/100",
            "|turn|1",
            "|-ability|p2a: T|Insomnia|Protosynthesis|[from] move: Worry Seed",
            "|turn|2",
            "|-activate|p1a: G|move: Skill Swap|Insomnia|Rough Skin|[of] p2a: T",
            "|-heal|p1a: G|100/100|[from] ability: Insomnia",  # acquired: ignored
        )
    )
    assert mon(r, "p2", "Great Tusk").ability == "Protosynthesis"
    assert mon(r, "p1", "Garchomp").ability == "Rough Skin"
