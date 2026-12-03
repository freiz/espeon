"""The paper's harvester (scripts/paper/paper_results.py; registry "Common rules"): one result per game,
fixed pairs with exclusions not replaced, agent failures lost, fallbacks scored by the result with
whole-pair sensitivity, protocol draws apart, the normal interval and a pair bootstrap."""

import importlib.util
from pathlib import Path

SPEC = importlib.util.spec_from_file_location(
    "paper_results", Path(__file__).resolve().parents[1] / "scripts" / "paper" / "paper_results.py"
)
pr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pr)


def g(pair, game, end="natural", a_won=True, **kw):
    return {"pair": pair, "game": game, "battle": None if end == "infra" else "b", "turns": 30,
            "a_won": a_won, "end": end, "team_ok": True, "fallbacks_a": 0, "fallbacks_b": 0} | kw  # fmt: skip


def test_harvest_rules():
    rows = [
        g(0, 0),
        g(0, 1, a_won=False),  # 0.5
        g(1, 0),
        g(1, 1),  # 1.0, with a fallback of B (scored by the result)
        g(2, 0, end="agent", a_won=None, agent_failure="a"),
        g(2, 1),  # 0.5: A lost one
        g(3, 0, end="infra", a_won=None),
        g(3, 0, end="infra", a_won=None),
        g(3, 0, end="infra", a_won=None),
        g(3, 1),  # retries exhausted: left out
        g(4, 0, end="wall_cap", a_won=None),
        g(4, 1, end="turn_cap", a_won=None),  # 0.5 protocol
        g(5, 0, end="infra", a_won=None),
        g(5, 0, attempt=1),
        g(5, 1),  # replayed: 1.0
    ]
    rows[3]["search_fallbacks_b"] = 2
    rows[0]["dec_a"] = [[0.0, 1.0, 1600], [3.0, 2.0, 1600]]
    h = pr.harvest(rows, planned=list(range(7)))
    assert h["planned_pairs"] == 7 and h["effective_pairs"] == 5
    assert h["excluded_pairs"]["reasons"] == {
        "infrastructure failure (3 attempts)": 1,
        "not played": 1,
    }
    assert h["result"]["score"] == round((0.5 + 1 + 0.5 + 0.5 + 1) / 5, 4)
    assert h["agent_failures"] == {"a": 1, "b": 0} and h["success_rate"]["a"] == 0.9
    assert h["without_agent_failure_pairs"]["pairs"] == 4
    assert h["fallback_games"] == {"a": 0, "b": 1} and h["fallback_decisions"]["b"] == 2
    assert h["without_fallback_pairs"]["pairs"] == 4  # (the whole pair 1 out)
    assert h["protocol_draws"] == {"turn_cap": 1, "wall_cap": 1} and h["natural_draws"] == 0
    assert h["replayed_attempts"] == 3
    lat = h["latency"]["a"]
    assert lat["seconds"]["median"] == 1.5 and lat["turn_interval"]["median"] == 3.0
    r = h["result"]
    assert r["bootstrap95"][0] <= r["score"] <= r["bootstrap95"][1]
    assert abs(r["interval"][0] - (r["score"] - r["ci95"])) < 1e-3
    md = pr.markdown("x", h, {})
    assert "battle-" not in md and "pairs planned / effective | 7 / 5" in md


def test_one_pair_and_hang_flag():
    """One pair: its score without an interval; a wall-clock cap with no decision for 10+ min
    before the end flagged as a likely hang, the side that did not answer the last request."""
    assert pr.paired([0.25]) == {"pairs": 1, "score": 0.25}
    r = g(0, 0, end="wall_cap", a_won=None, t_start=0.0, t_end=7200.0,
          dec_a=[[10.0, 1.0, 1600], [100.0, 1.0, 1600]], dec_b=[[10.0, 1.0, 1600], [100.0, 1.0, 1600], [200.0, 1.0, 1600]])  # fmt: skip
    i = pr.idle(r)
    assert (
        i["likely_hang"] and i["likely_side"] == "a" and i["since_last_decision_s"]["b"] == 6999.0
    )
    assert not pr.idle(r | {"t_end": 500.0})["likely_hang"]
    h = pr.harvest([r, g(0, 1)], planned=[0])
    assert [f["end"] for f in h["failures"]] == ["wall_cap"] and h["failures"][0]["idle"][
        "likely_hang"
    ]
    assert h["without_protocol_draw_pairs"]["pairs"] == 0


def test_pooled_replicates_and_pools():
    # pool t, two replicates; pool c, two replicates; pair 1 of t's second replicate not scored
    def rep(scores, dec=1):
        rows = []
        for k, s in scores.items():
            if s is None:
                rows.append(g(k, 0, end="infra", a_won=None))
                continue
            wins = {1.0: (True, True), 0.5: (True, False), 0.0: (False, False)}[s]
            rows += [
                g(k, i, a_won=w, dec_a=[[0, 1, 1]] * (dec + i), led_a="x")
                for i, w in enumerate(wins)
            ]
        return rows

    t1, t2 = rep({0: 1.0, 1: 0.5}), rep({0: 0.5, 1: None}, dec=5)
    c1, c2 = rep({0: 0.0, 1: 1.0}), rep({0: 0.0, 1: 1.0})  # identical signatures
    out = pr.pooled([("t", [t1, t2]), ("c", [c1, c2])], planned=[0, 1])
    # pair means: t0 0.75, t1 0.5 (one replicate), c0 0.0, c1 1.0
    assert out["result"]["pairs"] == 4
    assert out["result"]["score"] == round((0.75 + 0.5 + 0.0 + 1.0) / 4, 4)
    assert out["groups"]["t"]["pairs"] == 2 and len(out["groups"]["t"]["replicates"]) == 2
    # rho from the pairs scored in every replicate: t0 (1.0, 0.5), c0 (0, 0), c1 (1, 1)
    assert out["rho_pairs"] == 3 and 0 < out["rho"] <= 1
    # c's 8 games each share a signature with the other replicate; t's 6 do not (decision counts)
    assert out["replicate_check"] == {"games": 14, "sharing_a_signature": 8, "share": 0.5714}


def test_seats_failure_classes_and_opponent_decisions(tmp_path):
    """2026-11-14 (the harness review): the seat split, the failure classes per side and the
    outside agent's own decision times from its timestamped log."""
    log = tmp_path / "opponent_lane0.log"
    log.write_text(
        "100.000 INFO Searching for a move using MCTS...\n"
        "107.500 INFO Choice: move earthquake\n"
        "110.000 INFO Searching for a move using MCTS...\n"
        "124.000 INFO Choice: switch gholdengo\n",
        encoding="utf-8",
    )
    ext = {"bot_b": "foulplay(7000ms x4)", "opponent_log": str(log)}
    rows = [
        g(0, 0, a_challenges=True, **ext),
        g(0, 1, a_won=False, a_challenges=False, **ext),
        g(1, 0, end="agent", a_won=None, agent_failure="b", failure_log="ZeroDivisionError",
          a_challenges=False, **ext),
        g(1, 1, a_challenges=True, **ext),
        g(2, 0, end="infra", a_won=None, failure_log="websocket closed", **ext),
    ]  # fmt: skip
    h = pr.harvest(rows, planned=[0, 1])
    assert h["seats"] == {"a_challenged": {"games": 2, "a_score": 1.0},
                          "b_challenged": {"games": 2, "a_score": 0.5}}  # fmt: skip
    fc = h["failure_classes"]
    assert fc["agent_b"] == 1 and fc["agent_b_by_exit"] == 1 and fc["agent_a"] == 0
    assert fc["infra"] == 1 and fc["infra_by_exit"] == 1
    od = h["opponent_decisions"]
    assert od["decisions"] == 2 and od["seconds"]["median"] == 10.75
    md = pr.markdown("x", h, {})
    assert "side B's own decision" in md and "seat: A challenged" in md
    # an untimestamped (older) log: no times
    old = tmp_path / "old.log"
    old.write_text("INFO Searching for a move\nINFO Choice: x\n", encoding="utf-8")
    assert pr.opponent_decisions([str(old)]) == {}


def _replay(d, battle, account_a, account_b, moves, winner="p1"):
    """A kept replay file with a battle log: two accounts, the given move lines, a winner."""
    d.mkdir(parents=True, exist_ok=True)
    acc = {"p1": account_a, "p2": account_b}
    body = "\n".join([f"|j|{account_a}", "|t:|1794600000", f"|player|p1|{account_a}|1|",
                      f"|player|p2|{account_b}|2|", "|gen|9", "|turn|1", *moves,
                      f"|-sidestart|p1: {account_a}|move: Stealth Rock", "|t:|1794600010",
                      f"|win|{acc[winner]}"])  # fmt: skip
    (d / f"A{account_a} - {battle}.html").write_text(
        f'<html><script type="text/plain" class="battle-log-data">\n{body}\n</script></html>',
        encoding="utf-8")  # fmt: skip


def test_battle_logs_compared_without_time_accounts_or_chat(tmp_path):
    """The replicate check (registry 2026-11-14, the review of the whole plan): the same play
    under other accounts and times is the same battle log; other play is not."""
    m = ["|move|p1a: Kingambit|Sucker Punch|p2a: Darkrai"]
    _replay(tmp_path / "r1", "battle-1", "A1l0x0", "B1l0x0", m)
    _replay(tmp_path / "r2", "battle-9", "A7l1x0", "B7l1x0", m)  # (other accounts, ids, times)
    _replay(
        tmp_path / "r3",
        "battle-5",
        "A3l0x0",
        "B3l0x0",
        ["|move|p1a: Kingambit|Kowtow Cleave|p2a: Darkrai"],
    )
    b1 = pr.battle_log(tmp_path / "r1" / "AA1l0x0 - battle-1.html")
    assert b1 == pr.battle_log(tmp_path / "r2" / "AA7l1x0 - battle-9.html")
    assert b1 != pr.battle_log(tmp_path / "r3" / "AA3l0x0 - battle-5.html")
    assert not any("A1l0x0" in x or x.startswith("|t:|") for x in b1) and "|win|p1" in b1
    assert pr.battle_log(tmp_path / "r1" / "AA1l0x0 - battle-404.html") is None
    assert pr.battle_log(None) is None


def test_exact_duplicates_and_pooled(tmp_path):
    m = ["|move|p1a: Kingambit|Sucker Punch|p2a: Darkrai"]
    other = ["|switch|p1a: Gholdengo|Gholdengo|100/100"]
    # pair 0 game 0 identical in both replicates; the rest differ
    _replay(tmp_path / "r1", "b-0-0", "A1", "B1", m)
    _replay(tmp_path / "r1", "b-0-1", "A1", "B1", m, winner="p2")
    _replay(tmp_path / "r2", "c-0-0", "A2", "B2", m)
    _replay(tmp_path / "r2", "c-0-1", "A2", "B2", other, winner="p2")
    r1 = [g(0, 0, battle="b-0-0"), g(0, 1, battle="b-0-1", a_won=False)]
    r2 = [g(0, 0, battle="c-0-0"), g(0, 1, battle="c-0-1", a_won=False)]
    e = pr.exact_duplicates([r1, r2], [tmp_path / "r1", tmp_path / "r2"])
    assert e == {"games": 4, "identical_to_another": 2, "without_replay": 0, "share": 0.5}
    out = pr.pooled([("p", [r1, r2])], [0], [[tmp_path / "r1", tmp_path / "r2"]])
    assert out["replicate_check"]["exact"]["identical_to_another"] == 2
    assert "exact" not in pr.pooled([("p", [r1, r2])], [0])["replicate_check"]


def _team(d, name, species):
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{name}.txt").write_text("\n\n".join(f"{x} @ Leftovers\n- Protect" for x in species),
                                   encoding="utf-8")  # fmt: skip


def test_replays_matched_by_teams_when_battle_ids_repeat(tmp_path):
    """Issue #124: eval_pairs' servers repeat battle ids, so a replay is matched to its game by the
    id and the teams (team a on p1 exactly when A challenges), not by the id alone (which compared
    another game's log)."""
    pool = tmp_path / "pool"
    _team(pool, "t0a", ["Kingambit", "Darkrai"])
    _team(pool, "t0b", ["Gholdengo", "Great Tusk"])
    _team(pool, "t1a", ["Dragapult", "Keldeo"])  # (a forme in the preview: Keldeo-Resolute)
    _team(pool, "t1b", ["Zamazenta", "Ting-Lu"])
    m = ["|move|p1a: Kingambit|Sucker Punch|p2a: Darkrai"]
    other = ["|switch|p1a: Gholdengo|Gholdengo|100/100"]

    def rep(d, token, battle, p1, p2, moves):
        poke = [f"|poke|p1|{x}, L100|" for x in p1] + [f"|poke|p2|{x}, L100|" for x in p2]
        _replay(d, battle, token, "B" + token, poke + moves)

    # replicate 1: pair 0 game 0 and pair 1 game 1 on two servers, both "battle-gen9ou-7"; the
    # file sorted first belongs to pair 1
    r1d, r2d = tmp_path / "r1", tmp_path / "r2"
    rep(r1d, "1s0", "battle-gen9ou-7", ["Kingambit", "Darkrai"], ["Gholdengo", "Great Tusk"], m)
    rep(r1d, "0s1", "battle-gen9ou-7", ["Zamazenta", "Ting-Lu"], ["Dragapult", "Keldeo-Resolute"],
        other)  # fmt: skip
    r1 = [g(0, 0, battle="battle-gen9ou-7", team_a="t0a", team_b="t0b", a_challenges=True),
          g(1, 1, battle="battle-gen9ou-7", team_a="t1a", team_b="t1b", a_challenges=False)]  # fmt: skip
    # replicate 2: the same two games, unique ids, the same play
    rep(r2d, "2s0", "battle-gen9ou-3", ["Kingambit", "Darkrai"], ["Gholdengo", "Great Tusk"], m)
    rep(r2d, "2s0", "battle-gen9ou-4", ["Zamazenta", "Ting-Lu"], ["Dragapult", "Keldeo-Resolute"],
        other)  # fmt: skip
    r2 = [g(0, 0, battle="battle-gen9ou-3", team_a="t0a", team_b="t0b", a_challenges=True),
          g(1, 1, battle="battle-gen9ou-4", team_a="t1a", team_b="t1b", a_challenges=False)]  # fmt: skip
    files = pr.replay_files(r1, r1d, pool)
    assert files[(0, 0, 0)]["A"].name == "A1s0 - battle-gen9ou-7.html"
    assert files[(1, 1, 0)]["A"].name == "A0s1 - battle-gen9ou-7.html"
    e = pr.exact_duplicates([r1, r2], [r1d, r2d], pool)
    assert e == {"games": 4, "identical_to_another": 4, "without_replay": 0, "share": 1.0}
    # without the team files a repeated id is not guessed: those games count as without replay
    e = pr.exact_duplicates([r1, r2], [r1d, r2d])
    assert e["without_replay"] == 2 and e["games"] == 2
    # a preview that fits neither row (the seats swapped) is not matched
    assert (0, 0, 0) not in pr.replay_files(
        [dict(r1[0], a_challenges=False), dict(r1[1], pair=5)], r1d, pool
    )


def test_paired_difference_of_two_runs():
    """C3 - C2 / C4 - C1 (registry 2026-11-14): per-pair differences over the pairs both scored."""
    x = [g(0, 0), g(0, 1), g(1, 0), g(1, 1, a_won=False), g(2, 0), g(2, 1)]
    y = [g(0, 0), g(0, 1, a_won=False), g(1, 0, a_won=False), g(1, 1, a_won=False)]
    d = pr.difference(x, y)
    assert d["pairs"] == 2 and d["difference"] == 0.5  # (pair 0: 1 - 0.5, pair 1: 0.5 - 0)
    assert d["x"]["score"] == 0.75 and d["y"]["score"] == 0.25


def test_pairs_set_apart_by_a_rule_are_reported_separately():
    # pairs 0-3; pair 2 holds a species absent from Foul Play's statistics (registry 2026-11-14)
    rows = [g(0, 0), g(0, 1), g(1, 0), g(1, 1, a_won=False), g(2, 0), g(2, 1),
            g(3, 0, a_won=False), g(3, 1, a_won=False)]  # fmt: skip
    h = pr.harvest_excluding(rows, [0, 1, 2, 3], {"pairs": [2, 9], "reason": "species"})
    assert h["effective_pairs"] == 3 and 2 not in h["pair_scores"]
    assert h["result"]["score"] == (1 + 0.5 + 0) / 3
    sa = h["set_apart"]
    assert sa["pairs"] == [2] and sa["count"] == 1 and sa["result"]["score"] == 1.0
    assert sa["reason"] == "species"
    assert pr.harvest_excluding(rows, [0, 1], {"pairs": []})["set_apart"]["count"] == 0
