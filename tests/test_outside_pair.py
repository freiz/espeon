"""E14's runner (eval.outside_pair, protocol v8): two outside agents scored from a logging server's
battle logs. The server's log format is Showdown's (room-battle.ts logBattle: p1, p2, winner,
turns, p1team / p2team as JSON sets, roomid)."""

import json
import os
import time

from alpha_poke.eval.arena import TURN_CAP, Match, _score
from alpha_poke.eval.outside_pair import row_of, server_battles, team_species


def _set(species: str) -> dict:
    return {"name": species, "species": species, "item": "", "ability": "", "moves": ["Tackle"]}


def _log(root, room: int, p1: str, p2: str, winner: str, turns: int, team1, team2, mtime=None):
    d = root / "logs" / "2026-11" / "gen9ou" / "2026-11-19"
    d.mkdir(parents=True, exist_ok=True)
    f = d / f"gen9ou-{room}.log.json"
    f.write_text(json.dumps({"p1": p1, "p2": p2, "winner": winner, "turns": turns,
                             "p1team": [_set(s) for s in team1], "p2team": [_set(s) for s in team2],
                             "roomid": f"battle-gen9ou-{room}"}), encoding="utf-8")  # fmt: skip
    if mtime is not None:
        os.utime(f, (mtime, mtime))
    return f


def test_server_battles_keeps_the_two_players_games_in_room_order(tmp_path):
    now = time.time()
    _log(tmp_path, 12, "oa1l0", "ob1l0", "oa1l0", 30, ["Garchomp"], ["Gholdengo"])
    _log(tmp_path, 9, "OB1L0", "oa1l0", "ob1l0", 25, ["Gholdengo"], ["Garchomp"])
    _log(tmp_path, 10, "oa1l0", "someoneelse", "oa1l0", 20, ["Garchomp"], ["Kingambit"])
    _log(tmp_path, 8, "oa1l0", "ob1l0", "oa1l0", 20, ["Garchomp"], ["Gholdengo"], mtime=now - 3600)
    (tmp_path / "logs" / "2026-11" / "gen9ou" / "2026-11-19" / "gen9ou-13.log.json").write_text("{")
    got = server_battles(tmp_path, ("oa1l0", "ob1l0"), now - 60)
    # (another player's game, a file before the run's start and a half-written file are left out)
    assert [d["roomid"] for d in got] == ["battle-gen9ou-9", "battle-gen9ou-12"]


def test_a_row_scores_side_a_whichever_seat_it_had(tmp_path):
    m = Match(pair=0, game=1, team_a="pair000_b", team_b="pair000_a", a_challenges=False)
    expected = {"pair000_a": ["garchomp"], "pair000_b": ["gholdengo"]}
    d = {"p1": "ob1l0", "p2": "oa1l0", "winner": "oa1l0", "turns": 31, "roomid": "battle-gen9ou-5",
         "p1team": [_set("Garchomp")], "p2team": [_set("Gholdengo")]}  # fmt: skip
    r = row_of(m, d, "oa1l0", ("metamon(Kakuna)", "foulplay(1000ms x4)"), expected)
    assert (r["a_won"], r["team_ok"], r["end"], r["a_p1"], r["turns"]) == (
        True,
        True,
        "natural",
        False,
        31,
    )
    assert _score(r) == 1.0
    d["winner"] = "ob1l0"
    assert _score(row_of(m, d, "oa1l0", ("a", "b"), expected)) == 0.0
    d["winner"] = ""  # (a tie)
    assert _score(row_of(m, d, "oa1l0", ("a", "b"), expected)) == 0.5


def test_the_turn_cap_is_a_draw_and_a_wrong_team_is_infrastructure():
    m = Match(pair=3, game=0, team_a="pair003_a", team_b="pair003_b", a_challenges=True)
    expected = {"pair003_a": ["garchomp"], "pair003_b": ["gholdengo"]}
    d = {"p1": "oa", "p2": "ob", "winner": "oa", "turns": TURN_CAP, "roomid": "battle-gen9ou-7",
         "p1team": [_set("Garchomp")], "p2team": [_set("Gholdengo")]}  # fmt: skip
    r = row_of(m, d, "oa", ("a", "b"), expected)
    assert (r["capped"], r["end"], _score(r)) == (True, "turn_cap", 0.5)
    d["turns"], d["p2team"] = 20, [_set("Kingambit")]
    r = row_of(m, d, "oa", ("a", "b"), expected)
    assert (r["team_ok"], r["end"], _score(r)) == (False, "infra", None)


def test_team_species_uses_base_species_as_the_arena_does():
    # (a forme reported in battle, e.g. Ogerpon's, compares as its base species)
    assert team_species([_set("Ogerpon-Wellspring"), _set("Garchomp")]) == sorted(
        ["garchomp", team_species([_set("Ogerpon-Wellspring")])[0]]
    )
    assert team_species([]) == []
