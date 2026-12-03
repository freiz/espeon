"""The #59 team selection (alpha_poke.teams.selection, scripts/team_selection/): the score
card's weights, the empirical-Bayes shrinkage, score / worst tag / vetoes, the screens' cuts, the
variant tests, the agents' rules, Bradley-Terry -- on hand-made inputs -- and the published
record (teams/selection/2026-11) recomputed with the current code."""

import importlib.util
import math
import shutil
import sys
from pathlib import Path

import pytest

from alpha_poke.teams import selection as S

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts" / "team_selection"
RECORD = ROOT / "teams" / "selection" / "2026-11"


def _script(name: str):
    sys.path.insert(0, str(SCRIPTS))
    spec = importlib.util.spec_from_file_location(f"team_selection_{name}", SCRIPTS / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _opponents():
    """Three opponents of every stratum in every rating band (uneven counts on purpose)."""
    out = []
    for rating, n in ((1520, 3), (1650, 2), (1750, 4)):
        for st in ("stall", "burn", "other"):
            for _ in range(n + (st == "other")):
                out.append({"rating": rating, "stratum": st, "tags": [st]})
    return out


# --- weights ----------------------------------------------------------------------------------


def test_weights_sum_to_one_and_match_the_band_mixture():
    opps = _opponents()
    w = S.card_weights(opps)
    assert math.isclose(sum(w), 1.0)
    z = sum(S.BANDS.values())
    for band in S.BANDS:
        idx = [j for j, o in enumerate(opps) if S.rating_band(o["rating"]) == band]
        assert math.isclose(sum(w[j] for j in idx), S.BANDS[band] / z)
        stall = sum(w[j] for j in idx if opps[j]["stratum"] == "stall")
        burn = sum(w[j] for j in idx if opps[j]["stratum"] == "burn")
        assert math.isclose(stall / (S.BANDS[band] / z), S.STALL_SHARE[band])
        assert math.isclose(burn / (S.BANDS[band] / z), S.BURN_SHARE)
        # equal within a band's stratum
        for st in ("stall", "burn", "other"):
            ws = {round(w[j], 12) for j in idx if opps[j]["stratum"] == st}
            assert len(ws) == 1


def test_weights_1700_only():
    opps = _opponents()
    w = S.card_weights(opps, "1700")
    assert math.isclose(sum(w), 1.0)
    assert all(x == 0 for x, o in zip(w, opps, strict=True) if o["rating"] < 1700)
    hi = [
        x for x, o in zip(w, opps, strict=True) if o["rating"] >= 1700 and o["stratum"] == "stall"
    ]
    assert math.isclose(sum(hi), S.STALL_SHARE[">=1700"])


def test_bands():
    assert [S.rating_band(r) for r in (1599, 1600, 1699, 1700)] == [
        "<1600",
        "1600-1700",
        "1600-1700",
        ">=1700",
    ]


# --- shrinkage --------------------------------------------------------------------------------


def test_shrink_is_the_identity_with_zero_noise():
    devs = [-0.2, 0.05, 0.1, 0.3]
    assert S.shrink(devs, [0.0] * 4) == pytest.approx(devs)


def test_shrink_pulls_toward_the_mean_and_all_the_way_with_pure_noise():
    devs = [-0.2, 0.0, 0.2]
    small = S.shrink(devs, [0.001] * 3)
    assert all(abs(s) < abs(d) for s, d in zip(small, devs, strict=True) if d)
    # noise above the spread: tau^2 = 0, everything at the mean
    assert S.shrink(devs, [1.0] * 3) == pytest.approx([0.0, 0.0, 0.0])
    # more games (less noise) -> less shrinkage
    two = S.shrink([-0.2, 0.2, -0.2, 0.2], [0.01, 0.01, 0.001, 0.001])
    assert abs(two[2]) > abs(two[0])


def test_shrink_tags_pulls_toward_the_teams_overall():
    raw = {
        "a": (0.70, {"stall": (0.40, 20), "sun": (0.80, 20)}),
        "b": (0.60, {"stall": (0.70, 20), "sun": (0.55, 20)}),
        "c": (0.65, {"stall": (0.65, 20)}),
    }
    out = S.shrink_tags(raw)
    for t, (ov, tg) in raw.items():
        for g, (v, _) in tg.items():
            mean = sum(raw[x][1][g][0] - raw[x][0] for x in raw if g in raw[x][1])
            mean /= sum(1 for x in raw if g in raw[x][1])
            # between the raw score and the overall + the tag's mean deviation
            lo, hi = sorted((v, ov + mean))
            assert lo - 1e-12 <= out[t][g] <= hi + 1e-12
    assert set(out["c"]) == {"stall"}


# --- score, worst tag, vetoes -----------------------------------------------------------------


def test_worst_tag_score_and_vetoes_by_hand():
    share = {"balance": 0.5, "stall": 0.07, "sun": 0.12, "webs": 0.03}
    shrunk = {"balance": 0.72, "stall": 0.38, "sun": 0.48, "webs": 0.2}
    games = {"balance": 200, "stall": 19, "sun": 30, "webs": 10}
    # stall has too few games for the worst tag, webs too little weight: sun is the worst
    assert S.worst_tag(shrunk, share, games, 0.7) == ("sun", 0.48)
    assert S.card_score(0.7, 0.48) == pytest.approx(0.85 * 0.7 + 0.15 * 0.48)
    # vetoes: sun (>= 10%, < 50%), stall (5-10%, < 40%); webs (< 5%) never
    assert S.vetoes(shrunk, share) == ["stall", "sun"]
    assert S.vetoes({"stall": 0.41, "sun": 0.5}, share) == []
    assert S.worst_tag({}, share, {}, 0.66) == (None, 0.66)


def test_score_card_on_a_small_card():
    opps = [
        {"rating": 1550, "stratum": "other", "tags": ["balance"]},
        {"rating": 1550, "stratum": "stall", "tags": ["stall"]},
        {"rating": 1750, "stratum": "other", "tags": ["balance", "sun"]},
    ]
    cells = {
        ("x", 0): 1.0,
        ("x", 1): 0.0,
        ("x", 2): 1.0,
        ("y", 0): 0.5,
        ("y", 1): 1.0,
        ("y", 2): 0.0,
    }
    card = S.score_card(cells, opps, ["x", "y"])
    w = S.card_weights(opps)
    assert card["teams"]["x"]["overall"] == pytest.approx(w[0] + w[2], abs=1e-4)
    assert card["teams"]["x"]["n"] == 3
    assert card["teams"]["x"]["tags_raw"]["balance"] == [1.0, 2]
    assert card["share"]["stall"] == round(w[1], 3)


def test_families_and_overlaps():
    assert S.family("team_007_1") == "team_007" == S.family("team_007")
    sp = {
        "team_001": {"a", "b", "c", "d", "e", "f"},
        "team_001_1": {"a", "b", "c", "d", "e", "g"},
        "team_002": {"a", "b", "c", "d", "x", "y"},
        "team_003": {"a", "b", "c", "x", "y", "z"},
    }
    # the same family is not flagged; team_002 shares 4 with both of team_001's
    assert S.overlaps(sp) == [
        ("team_001", "team_002", 4),
        ("team_001_1", "team_002", 4),
        ("team_002", "team_003", 5),
    ]


# --- screens, variant tests, agents -----------------------------------------------------------


def test_screen_cuts():
    assert S.screen1_keep({"a": 0.6, "b": 0.57, "c": 0.575, "d": 0.4}, current={"d"}) == [
        "a",
        "c",
        "d",
    ]
    stats = {f"t{i}": (0.80 - 0.02 * i, 0.03) for i in range(9)}  # the 6th: 0.70
    # kept: score + SE >= 0.70 -> 0.68 + 0.03 yes, 0.66 + 0.03 no
    assert S.screen2_keep(stats) == [f"t{i}" for i in range(7)]


def test_weighted_score():
    ov, se = S.weighted_score([(1.0, 1.0), (0.0, 1.0), (1.0, 2.0)])
    assert ov == pytest.approx(0.75)
    assert se == pytest.approx(math.sqrt((1 / 16 + 1 / 16 + 1 / 4) * 0.75 * 0.25))


def test_paired_stat_and_vtest_pass():
    sc = {}
    for j, (a, b) in enumerate([(1, 0), (1, 1), (0, 0), (1, 0)]):
        sc[("v", "target:v", j)] = (float(a), 1.0)
        sc[("s", "target:v", j)] = (float(b), 1.0)
    x = S.paired_stat(sc, "v", "s", "target:v", False)
    d = [1, 0, 0, 1]
    se = math.sqrt(sum((v - 0.5) ** 2 for v in d) / 3 / 4)
    assert x == {"score": 0.75, "n": 4, "diff": 0.5, "ci95": round(1.96 * se, 3)}
    assert S.paired_stat(sc, "s", "s", "target:v", False)["diff"] is None
    assert S.paired_stat(sc, "v", "s", "general", True) is None
    assert S.vtest_pass({"target": {"diff": 0.1}, "general": {"diff": -0.05, "ci95": 0.1}})
    assert not S.vtest_pass({"target": {"diff": 0.1}, "general": {"diff": -0.15, "ci95": 0.1}})
    assert not S.vtest_pass({"target": {"diff": 0.0}, "general": {"diff": 0.2, "ci95": 0.1}})


def test_card_entrants():
    reg = [
        {"id": "team_001_1", "seed": "team_001", "accepted": True, "results": {"target": {"diff": 0.1}, "general": {"diff": 0, "ci95": 0.1}}},
        {"id": "team_001_2", "seed": "team_001", "accepted": False, "results": {"target": {"diff": 0.3}, "general": {"diff": 0, "ci95": 0.1}}},
        {"id": "team_002_1", "seed": "team_002", "accepted": True, "results": {"target": {"diff": 0.2}, "general": {"diff": 0, "ci95": 0.1}}},
        {"id": "team_003_1", "seed": "team_003", "accepted": True, "results": {"target": {"diff": 0.2}, "general": {"diff": 0, "ci95": 0.1}}},
    ]  # fmt: skip
    assert S.card_entrants(["team_001"], reg, {"team_003_1": "kept"}) == [
        "team_001",
        "team_001_1",
        "team_003_1",
    ]


def test_weakness_rule():
    assert S.is_weakness(0.50, 30, 0.65)
    assert not S.is_weakness(0.51, 30, 0.65)  # 14 points
    assert not S.is_weakness(0.40, 29, 0.65)  # too few games


def test_critic_acceptance_rule():
    ok = {
        "verdict": "accept",
        "addresses_target": True,
        "better_overall": True,
        "plausibility": 3,
        "problems": [{"severity": "medium", "what": "x"}],
    }
    assert S.critic_accepts(ok)
    for change in ({"verdict": "reject"}, {"addresses_target": False}, {"better_overall": False}, {"plausibility": 2},
                   {"plausibility": None}, {"problems": [{"severity": "high", "what": "y"}]}):  # fmt: skip
        assert not S.critic_accepts(ok | change), change
    assert not S.critic_accepts({})


# --- the round robin --------------------------------------------------------------------------


def test_bradley_terry_recovers_known_strengths():
    true = {"a": 4.0, "b": 2.0, "c": 1.0, "d": 0.5}
    g = math.exp(sum(math.log(v) for v in true.values()) / 4)
    true = {k: v / g for k, v in true.items()}
    games = []
    teams = list(true)
    for i, a in enumerate(teams):
        for b in teams[i + 1 :]:
            p = true[a] / (true[a] + true[b])  # (expected results: the fit's fixed point)
            games += [(a, b, p)] * 40
    pts, n, h2h = S.round_robin(games)
    assert n["a"] == 120 and pts["a"] + pts["b"] + pts["c"] + pts["d"] == pytest.approx(240)
    st = S.bradley_terry(h2h, teams, iters=2000)
    for t in teams:
        assert st[t] == pytest.approx(true[t], rel=1e-6)


# --- names and tags ---------------------------------------------------------------------------


def test_team_ids_burn_and_stratum():
    assert S.team_id("vtest1", "team_007.v0") == "team_007_1"
    assert S.team_id("vtest1", "team_021.v1") == "team_021_2"
    assert S.team_id("card6", "team_02") == "team_026"
    assert S.team_id("screen1", "team_026") == "team_026"
    text = "A @ x\n- Will-O-Wisp\n- Roost\n\nB @ y\n- Scald\n\nC @ z\n- Lava Plume\n- Tackle"
    assert S.burn_score(text) == 2.0
    assert (
        S.stratum(["stall", "burn"]) == "stall"
        and S.stratum(["burn"]) == "burn"
        and S.stratum([]) == "other"
    )


# --- the record -------------------------------------------------------------------------------


def test_the_record_reproduces():
    """The published 2026-11 selection recomputed from its own files: the cuts, the variant
    tests, every number of the score card and the round robin."""
    common = _script("common")
    stages, rank_card = _script("stages"), _script("rank_card")
    vtest, rr = _script("vtest_report"), _script("rr_report")
    assert stages.compute(RECORD) == common.read_json(RECORD / "stages.json")
    res = vtest.report_pilot(RECORD)
    for s in (
        "team_019",
        "team_023",
        "team_024",
        "team_025",
        "team_026",
        "team_028",
        "team_029",
        "team_036",
    ):
        res |= vtest.report_seed(RECORD, s, f"vtest_{s}")
    assert res == common.read_json(RECORD / "results.json")
    new, old = rank_card.compute(RECORD), common.read_json(RECORD / "rank_card.json")
    for k in ("mix", "1700", "families", "overlap4"):
        assert new[k] == old[k], k
    m = new["mix"]["teams"]
    assert sorted(m, key=lambda t: -m[t]["score_eps15"])[:4] == [
        "team_007_1",
        "team_026",
        "team_011",
        "team_018",
    ]
    assert rr.render(rr.compute(RECORD)) == (RECORD / "rr_final.md").read_text(encoding="utf-8")
    six = common.read_json(RECORD / "final_six.json")
    assert {t["file"] for t in six["teams"]} <= set(m)


def test_record_has_no_game_ids_or_names():
    import gzip

    for f in RECORD.iterdir():
        text = (
            gzip.decompress(f.read_bytes()).decode()
            if f.suffix == ".gz"
            else f.read_text(encoding="utf-8")
        )
        assert "battle-gen9ou" not in text and "gen9ou-27" not in text, f.name
        assert '"player"' not in text and '"titles"' not in text and "session_id" not in text, (
            f.name
        )


# --- team_query (the agents' tool) ------------------------------------------------------------


def test_team_query_record_commands(capsys):
    q = _script("team_query")
    q.seed("team_007")
    out = capsys.readouterr().out
    assert out.count("@") == 6 and "Kingambit" in out
    q.evidence("team_007")
    out = capsys.readouterr().out
    assert out.startswith("team_007: 160 games") and "vs stratum stall" in out
    q.threats("team_011")
    assert "no answer: none" in capsys.readouterr().out
    q.examples("stall", 1)
    out = capsys.readouterr().out
    assert (
        out.startswith("80 of 400 recent ladder teams tagged 'stall'")
        and "--- opp_000 (stall)" in out
    )
    q.examples("no such tag", 1)
    assert "hazard stack" in capsys.readouterr().out
    q.seed("team_999")
    assert "unknown" in capsys.readouterr().out


def test_team_query_cli_dispatch(capsys, monkeypatch):
    q = _script("team_query")
    monkeypatch.setattr(sys, "argv", ["team_query.py", "examples", "hazard", "stack", "2"])
    q.main()
    out = capsys.readouterr().out
    assert "tagged 'hazard stack'" in out and out.count("--- opp_") == 2
    monkeypatch.setattr(sys, "argv", ["team_query.py"])
    q.main()
    assert "team_query.py usage <species>" in capsys.readouterr().out


def test_team_query_usage_menu_learnset(capsys):
    q = _script("team_query")
    q.learnset("Kingambit")
    assert "kowtowcleave" in capsys.readouterr().out
    q.usage(["Kingambit"])  # (the fixture's Smogon statistics)
    out = capsys.readouterr().out
    assert "Kingambit" in out and "moves:" in out
    q.menu(3)
    assert len(capsys.readouterr().out.strip().splitlines()) == 4


@pytest.mark.skipif(
    shutil.which("node") is None or not (ROOT / "vendor/pokemon-showdown/dist/sim").exists(),
    reason="needs node and Showdown",
)
def test_team_query_validate(capsys, monkeypatch):
    import io

    q = _script("team_query")
    monkeypatch.setattr(
        sys, "stdin", io.StringIO(_script("common").seeds(RECORD)["teams"][7]["export"])
    )
    q.validate()
    assert capsys.readouterr().out.startswith("VALID")
