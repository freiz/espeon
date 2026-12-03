"""The shared field-state reader (issue #49, agents/logtrack): a mon keeps one key through a forme
change -- the species it first came in as, found from poke-env's mon by its nickname -- so its
hits and its item / ability changes are matched after poke-env renamed it (a ladder game's
Mimikyu: its hits were dropped once its Disguise broke)."""

import logging

from poke_env.battle import Battle

from alpha_poke.agents.damage_obs import hits_and_track, item_changes
from alpha_poke.agents.logtrack import Track
from alpha_poke.analysis.roles import to_id

LOG = [
    "|player|p1|us|1|",
    "|player|p2|them|2|",
    "|poke|p1|Garchomp, M|",
    "|poke|p2|Mimikyu, F|",
    "|poke|p2|Corviknight, M|",
    "|switch|p1a: Garchomp|Garchomp, M|100/100",
    "|switch|p2a: Boo|Mimikyu, F|100/100",
    "|turn|1",
    "|move|p1a: Garchomp|Earthquake|p2a: Boo",
    "|-activate|p2a: Boo|ability: Disguise",
    "|detailschange|p2a: Boo|Mimikyu-Busted, F",
    "|-damage|p2a: Boo|88/100",
    "|upkeep",
    "|turn|2",
    "|move|p1a: Garchomp|Earthquake|p2a: Boo",
    "|-damage|p2a: Boo|40/100",
    "|upkeep",
    "|turn|3",
    "|move|p2a: Boo|Trick|p1a: Garchomp",
    "|-activate|p2a: Boo|move: Trick|[of] p1a: Garchomp",
    "|-item|p2a: Boo|Leftovers|[from] move: Trick",
    "|-item|p1a: Garchomp|Choice Scarf|[from] move: Trick",
    "|upkeep",
    "|turn|4",
    "|switch|p2a: Bird|Corviknight, M|100/100",
    "|upkeep",
    "|turn|5",
    "|switch|p2a: Boo|Mimikyu-Busted, F|40/100",
    "|upkeep",
    "|turn|6",
    "|move|p2a: Boo|Trick|p1a: Garchomp",
    "|-activate|p2a: Boo|move: Trick|[of] p1a: Garchomp",
    "|-item|p2a: Boo|Choice Scarf|[from] move: Trick",
    "|-item|p1a: Garchomp|Leftovers|[from] move: Trick",
    "|upkeep",
    "|turn|7",
]


def battle() -> Battle:
    b = Battle("battle-gen9ou-1", "us", logging.getLogger("t"), gen=9)
    b.player_role = "p1"
    for ln in LOG:
        b.parse_message(ln.split("|"))
    return b


def test_a_renamed_mon_keeps_its_key_and_its_hits():
    b = battle()
    mon_key, mon = next((k, m) for k, m in b.opponent_team.items() if k.endswith("Boo"))
    # (poke-env renamed it as it came back in under the forme's name)
    assert to_id(mon.species) == "mimikyubusted"
    hs, track = hits_and_track(LOG, "p1", pct=True)
    assert track.key("p2", mon_key, mon.species) == "mimikyu"
    assert [h.defender for h in hs if h.by_us] == ["mimikyu"]  # (the clean hit after the bust)
    # (by poke-env's species, as before #49's step 3: none of its hits)
    assert not [h for h in hs if h.defender == to_id(mon.species)]


def test_item_changes_keep_one_key_through_a_forme_change():
    """A Trick before and one after it came back in as Mimikyu-Busted: one mon, one key (before
    #49's step 3, the second was filed under "mimikyubusted")."""
    changes = item_changes(LOG)
    assert ("p2", "mimikyu") in changes and ("p2", "mimikyubusted") not in changes


def test_an_unseen_mon_falls_back_to_its_species():
    t = Track()
    assert t.key("p2", "p2: Ghost", "Gholdengo") == "gholdengo"


def speed_battle() -> Battle:
    """Our Garchomp (exact speed from the request) against a Mimikyu whose Disguise breaks on
    turn 1; it moves before us on turns 1 and 2 (Shadow Sneak's priority aside: both moves at 0
    here) and stays in."""
    b = Battle("battle-gen9ou-1", "us", logging.getLogger("t"), gen=9)
    b.player_role = "p1"
    side = [{"ident": "p1: Garchomp", "details": "Garchomp, L100", "condition": "400/400",
             "active": True, "moves": ["earthquake"], "baseAbility": "roughskin",
             "item": "leftovers", "ability": "roughskin",
             "stats": {"atk": 300, "def": 250, "spa": 200, "spd": 220, "spe": 200},
             "teraType": "Ground", "terastallized": ""}]  # fmt: skip
    req = [{"move": "earthquake", "id": "earthquake", "pp": 16, "maxpp": 16, "disabled": False}]
    b.parse_request(
        {"active": [{"moves": req}], "side": {"name": "us", "id": "p1", "pokemon": side}, "rqid": 1}
    )
    for ln in [
        "|poke|p2|Mimikyu, F|",
        "|switch|p1a: Garchomp|Garchomp, M|400/400",
        "|switch|p2a: Boo|Mimikyu, F|100/100",
        "|turn|1",
        "|move|p2a: Boo|Play Rough|p1a: Garchomp",
        "|-damage|p1a: Garchomp|300/400",
        "|move|p1a: Garchomp|Earthquake|p2a: Boo",
        "|-activate|p2a: Boo|ability: Disguise",
        "|detailschange|p2a: Boo|Mimikyu-Busted, F",
        "|-damage|p2a: Boo|88/100",
        "|upkeep",
        "|turn|2",
        "|move|p2a: Boo|Play Rough|p1a: Garchomp",
        "|-damage|p1a: Garchomp|200/400",
        "|move|p1a: Garchomp|Earthquake|p2a: Boo",
        "|-damage|p2a: Boo|40/100",
        "|upkeep",
        "|turn|3",
    ]:
        b.parse_message(ln.split("|"))
    return b


def test_speed_observations_reach_a_mon_renamed_in_the_log():
    """After the Disguise broke, the old speed tracker filed turn 2 under "mimikyubusted" while
    poke-env still calls the mon "mimikyu": the belief saw one of its two observations."""
    from alpha_poke.agents.speed import battle_observations

    b = speed_battle()
    mon = next(iter(b.opponent_team.values()))
    by = battle_observations(b)
    assert sorted(o.turn for o in by.get(to_id(mon.species), [])) == [1, 2]
    assert set(by) == {to_id(mon.species)}
