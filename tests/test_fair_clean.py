"""The paper's clean test pools (selfplay.fair.clean_*, #64; doc/evaluation.md): one crawl shard
alone, the window, our account's games out, the repeats rule (a (player, team composition) once,
a player in at most 3 pairs; each source team instance used once), a validated and frozen pool,
its games held out of every training reader (alpha_poke.heldout), a public export without ids or
names -- on a made-up shard of short logs (no real battle ids or names)."""

import collections
import json
import random
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from alpha_poke import heldout, paths
from alpha_poke.selfplay import fair

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

SINCE = heldout.SINCE
SPECIES = ["Great Tusk", "Kingambit", "Gholdengo", "Dragapult", "Corviknight", "Garganacl",
           "Ting-Lu", "Toxapex", "Iron Valiant", "Landorus-Therian", "Clefable", "Heatran",
           "Weavile", "Cinderace", "Primarina", "Volcarona", "Skarmory", "Raging Bolt"]  # fmt: skip


def team(k: int) -> list[str]:
    return [SPECIES[(3 * k + i) % len(SPECIES)] for i in range(6)]


def log(p1, r1, t1, p2, r2, t2) -> str:
    lines = [f"|player|p1|{p1}|1|{r1}", f"|player|p2|{p2}|2|{r2}", "|gen|9", "|tier|[Gen 9] OU"]
    lines += [f"|poke|p1|{s}|" for s in team(t1)] + [f"|poke|p2|{s}|" for s in team(t2)]
    a, b = team(t1)[0], team(t2)[0]
    lines += ["|start", f"|switch|p1a: {a}|{a}|100/100", f"|switch|p2a: {b}|{b}|100/100",
              "|turn|1", f"|win|{p1}"]  # fmt: skip
    return "\n".join(lines) + "\n"


# (id, time, p1, r1, team1, p2, r2, team2)
GAMES = [
    ("gen9ou-101", SINCE + 10, "Alice", 1600, 0, "Bob", 1650, 1),
    ("gen9ou-102", SINCE + 20, "Alice", 1610, 0, "Carl", 1700, 2),  # (Alice's team again)
    ("gen9ou-103", SINCE + 30, "OurBot", 1600, 3, "Dan", 1600, 4),  # (our account)
    ("gen9ou-104", SINCE - 10, "Erin", 1600, 3, "Fay", 1600, 4),  # (before the window)
    ("gen9ou-105", SINCE + 40, "Gus", 1400, 3, "Hal", 1600, 4),  # (rated below)
    ("smogtours-gen9ou-106", SINCE + 50, "Ivy", 1600, 3, "Jo", 1600, 4),  # (not official)
    ("gen9ou-107", SINCE + 60, "Kim", 1600, 5, "Lee", 1620, 6),
    ("gen9ou-108", SINCE + 70, "Mo", 1700, 0, "Ned", 1500, 2),
    ("gen9ou-109", SINCE + 80, "Ola", 1550, 1, "Pat", 1580, 2),
] + [  # (Zed, four teams: one game over the player cap)
    (f"gen9ou-11{k}", SINCE + 90 + k, "Zed", 1800, k, f"Opp{k}", 1750, k + 1) for k in range(4)
]
SHARD = "hf-crawl-29990101.parquet"


def write_shard() -> Path:
    import import_crawled_replays as icr

    rows = [{"id": g, "format": "[Gen 9] OU", "players": [p1, p2], "log": log(p1, r1, t1, p2, r2, t2),
             "uploadtime": t, "formatid": "gen9ou", "rating": str(min(r1, r2))}
            for g, t, p1, r1, t1, p2, r2, t2 in GAMES]  # fmt: skip
    out = paths.REPLAYS_CRAWL / "gen9ou" / SHARD
    icr.write(rows, out)
    return out


def lite(rows: list[dict]) -> pd.DataFrame:
    base = {"time": SINCE, "r1": 1600, "r2": 1600, "winner": 1, "team1": "t", "team2": "u"}
    return pd.DataFrame([base | r for r in rows])


def test_eligibility_counts_each_reason():
    g = lite([{"id": "gen9ou-1", "p1": "a", "p2": "b"},
              {"id": "other-gen9ou-2", "p1": "a", "p2": "b"},
              {"id": "gen9ou-3", "p1": "a", "p2": "b", "winner": 0},
              {"id": "gen9ou-4", "p1": "a", "p2": "b", "time": SINCE - 1},
              {"id": "gen9ou-5", "p1": "a", "p2": "b", "r2": 1499},
              {"id": "gen9ou-6", "p1": "a", "p2": "b"},
              {"id": "gen9ou-7", "p1": "me", "p2": "b"},
              {"id": "gen9ou-8", "p1": "a", "p2": "b", "time": SINCE + 100}])  # fmt: skip
    el, n = fair.eligible(g, SINCE, SINCE + 100, 1500, {"gen9ou-6"}, {"me"})
    assert list(el.id) == ["gen9ou-1"]
    assert n == {"shard_games": 8, "not_official": 1, "no_winner": 1, "outside_window": 2,
                 "rated_below": 1, "excluded_ids": 1, "own_account": 1, "eligible": 1}  # fmt: skip


def test_the_repeats_rule():
    """A (player, composition) at most once, a player in at most ``player_cap`` games; the draw's
    order fixed by the seed (not by the table's order)."""
    rows = [{"id": f"gen9ou-{k}", "p1": "grinder", "team1": "same", "p2": f"o{k}", "team2": f"x{k}"}
            for k in range(5)]  # fmt: skip
    rows += [{"id": f"gen9ou-1{k}", "p1": "many", "team1": f"t{k}", "p2": f"q{k}", "team2": f"y{k}"}
             for k in range(5)]  # fmt: skip
    rows += [{"id": "gen9ou-99", "p1": "solo", "team1": "s", "p2": "duo", "team2": "d"}]
    g = lite(rows)
    kept, skipped = fair.cap_repeats(g, seed=1, player_cap=3)
    assert (kept.p1 == "grinder").sum() == 1 and (kept.p1 == "many").sum() == 3
    assert skipped == {"composition": 4, "player_cap": 2} and len(kept) == 5
    again, _ = fair.cap_repeats(g.sample(frac=1, random_state=7), seed=1, player_cap=3)
    assert list(again.id) == list(kept.id)
    orders = {tuple(fair.cap_repeats(g, seed=s, player_cap=3)[0].id) for s in range(6)}
    assert len(orders) > 1


def test_draw_pairs_takes_the_first_valid_in_order():
    rows = [{"id": k} for k in range(10)]

    def make(part):
        return ["invalid" if r["id"] % 3 == 0 else (f"a{r['id']}", f"b{r['id']}") for r in part]

    chosen, skips = fair.draw_pairs(rows, 4, make, batch=3)
    assert [r["id"] for r, _, _ in chosen] == [1, 2, 4, 5] and skips == {"invalid": 2}
    short, _ = fair.draw_pairs(rows, 50, make, batch=4)
    assert len(short) == 6


def test_a_tera_ogerpon_keeps_its_base_ability():
    """Embody Aspect shows only after Ogerpon terastallizes; the team lists its base ability."""
    from alpha_poke.selfplay.teams import TeamSampler

    usage = SimpleNamespace(items={"Wellspring Mask": 1.0}, abilities={"Water Absorb": 1.0},
                            move_has={"ivycudgel": 1.0, "hornleech": 0.9, "uturn": 0.8,
                                      "spikes": 0.7, "playrough": 0.5},
                            tera_types={"Water": 1.0}, spreads={"Jolly:0/252/0/0/4/252": 1.0})  # fmt: skip
    ts = object.__new__(TeamSampler)
    ts.stats = SimpleNamespace(species={"Ogerpon-Wellspring": usage})
    ts.rates, ts.rng, ts.banned_moves, ts.spread_temp = {}, random.Random(0), set(), 1.0
    ts.fill_counts = collections.Counter()
    ts.fill = "marginal"
    rec = SimpleNamespace(species="Ogerpon-Wellspring", forms=[], brought=True,
                          item="Wellspring Mask", ability="Embody Aspect (Wellspring)",
                          moves=["Ivy Cudgel"], tera_type="Water")  # fmt: skip
    text = ts.complete([rec])
    assert "Ability: waterabsorb" in text and "embodyaspect" not in text


def test_heldout_predicate(tmp_path, monkeypatch):
    for name, meta in (("fair_test", {"kind": "fair", "heldout": True, "games": ["g1"]}),
                       ("fair_nov", {"kind": "fair", "games": ["g2"]})):  # fmt: skip
        (tmp_path / name).mkdir()
        (tmp_path / name / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    assert heldout.pool_games(tmp_path) == {"g1"}
    held = heldout.predicate(tmp_path)
    assert held("g1", 0) and not held("g2", 0)
    assert held("g3", SINCE) and not held("g3", SINCE - 1)
    monkeypatch.setenv("ALPHA_HELDOUT_WINDOW", "0")
    held = heldout.predicate(tmp_path)
    assert held("g1", 0) and not held("g3", SINCE)


def test_archived_pools_still_count(tmp_path):
    """A pool moved to pools/_archive/ (2026-11-13) keeps its games out: of self-play's teams
    (fair.games), of training (heldout) and of a frozen shard's rewrite; a pool being built
    (hidden) is not a pool; a pool by name is not found in the archive."""
    import import_crawled_replays as icr

    pools = (
        ("fair_nov2000", {"kind": "fair", "games": ["g1"]}),
        ("_archive/mirror_nov", {"kind": "mirror", "games": ["g2"]}),
        ("_archive/fair_test", {"kind": "fair", "heldout": True, "games": ["g3"],
                                "shard": {"name": "s.parquet"}}),
        (".fair_x.building", {"kind": "fair", "heldout": True, "games": ["g4"]}),
    )  # fmt: skip
    for name, meta in pools:
        (tmp_path / name).mkdir(parents=True)
        (tmp_path / name / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    assert fair.games(tmp_path) == {"g1", "g2", "g3"}
    assert heldout.pool_games(tmp_path) == {"g3"}
    assert icr.frozen_shards(tmp_path) == {"s.parquet"}
    assert {p.parent.name for p in paths.pool_metas(tmp_path)} == {"fair_nov2000", "fair_test",
                                                                  "mirror_nov"}  # fmt: skip


def test_training_and_import_readers(tmp_path):
    """build_training_data drops held-out games before sampling; the import reads finished
    replays only and writes its shard by a rename."""
    import gzip

    import build_training_data as btd
    import import_crawled_replays as icr

    rows = [{"id": "gen9ou-1", "format": "x", "players": ["a", "b"], "log": "|turn|1",
             "uploadtime": SINCE - 5, "formatid": "gen9ou", "rating": "1600"},
            {"id": "gen9ou-2", "format": "x", "players": ["a", "b"], "log": "|turn|1",
             "uploadtime": SINCE + 5, "formatid": "gen9ou", "rating": "1600"}]  # fmt: skip
    shard = tmp_path / "s.parquet"
    icr.write(rows, shard)
    assert not list(tmp_path.glob("*.tmp"))
    since = 0
    held = heldout.predicate(tmp_path)
    assert [r["id"] for r in btd.load_games(str(shard), 0, since, 1.0, 0, held)] == ["gen9ou-1"]
    assert len(btd.load_games(str(shard), 0, since, 1.0, 0)) == 2
    src = tmp_path / "raw"
    src.mkdir()
    (src / "gen9ou-1.json.gz").write_bytes(gzip.compress(b"{}"))
    (src / "gen9ou-2.json.tmp").write_bytes(b"half a replay")
    assert [Path(f).name for f in icr.finished(str(src))] == ["gen9ou-1.json.gz"]


def test_a_clean_pool_end_to_end(tmp_path, monkeypatch):
    """fair_test's path on a made-up shard: eligibility, the repeats rule, the build, the
    validation report, the frozen manifest, the held-out ids, the frozen shard, the public
    export; a pool never rebuilt; the validation catches a broken rule."""
    import import_crawled_replays as icr

    monkeypatch.setenv("PS_BOT_USERNAME", "OurBot")
    write_shard()
    pools = tmp_path / "pools"
    pools.mkdir()
    el, capped, rec = fair.clean_candidates(SHARD, SINCE, pools=pools)
    assert rec["eligibility"] == {"shard_games": 13, "not_official": 1, "no_winner": 0,
                                  "outside_window": 1, "rated_below": 1, "excluded_ids": 0,
                                  "own_account": 1, "eligible": 9}  # fmt: skip
    assert rec["repeats_skipped"] == {"composition": 1, "player_cap": 1} and len(capped) == 7
    path = Path(fair.clean_build("fair_t", 5, SHARD, SINCE, pools=pools, log=lambda *a: None))
    meta = json.loads((path / "meta.json").read_text(encoding="utf-8"))
    assert fair.size(path) == 5 == meta["pairs"] and meta["heldout"] is True
    assert set(meta["games"]) <= set(capped.id)
    if not meta["draw_skips"]:  # (the draw's order: the first valid games)
        assert meta["games"] == list(capped.id[:5])
    assert meta["stats"]["month"] and len(meta["stats"]["sha256"]) == 64
    assert json.loads((path / "rates.json").read_text(encoding="utf-8"))["default"]
    report = json.loads((path / "validation.json").read_text(encoding="utf-8"))
    assert report["ok"], report
    assert fair.manifest_ok(path) and fair.validate_clean(path, pools)["ok"]
    for f in path.iterdir():  # (our account written nowhere)
        assert b"ourbot" not in f.read_bytes().lower()
    assert heldout.pool_games(pools) == set(meta["games"])
    assert SHARD in icr.frozen_shards(pools)
    export = json.dumps(fair.public_export(path))
    assert not any(g in export for g in meta["games"])
    assert not any(p in export for _, _, p1, _, _, p2, _, _ in GAMES for p in (p1, p2))
    with pytest.raises(FileExistsError):
        fair.clean_build("fair_t", 5, SHARD, SINCE, pools=pools)
    # a later pool starts after this one's window (its games disjoint)
    _, later, rec2 = fair.clean_candidates(SHARD, SINCE, after="fair_t", pools=pools)
    assert rec2["window"]["since"] > meta["window"]["eligible_last"] and len(later) == 0
    # tampering: the manifest sees it; a broken rule fails the validation
    (path / "pair000_a.txt").write_text("changed", encoding="utf-8")
    assert not fair.manifest_ok(path)
    bad = tmp_path / "other" / "bad"
    shutil.copytree(path, bad)
    meta["rule"]["player_cap"] = 0
    (bad / "meta.json").write_text(json.dumps(meta), encoding="utf-8")
    g = pq.read_table(bad / "games.parquet").to_pandas()
    g.loc[g.id == meta["games"][0], "p1"] = "ourbot"
    pq.write_table(pa.Table.from_pandas(g, preserve_index=False), bad / "games.parquet")
    checks = fair.validate_clean(bad, pools)["checks"]
    assert not checks["games_table_hash"]["ok"] and not checks["no_own_account"]["ok"]
    assert not checks["player_cap"]["ok"] and not checks["disjoint_from_other_pools"]["ok"]


def test_the_sampler_restores_the_logging_level(monkeypatch):
    """#91: the build silenced its own warnings with logging.disable and never restored the level,
    so every later warning in the process was dropped (test_ladder's popup test failed only in the
    full suite). The level is restored on return and on an error."""
    import logging

    import pytest

    from alpha_poke.agents.belief_state import BeliefModel
    from alpha_poke.selfplay import fair, teams

    class Boom:
        def __init__(self, *a, **k):
            raise RuntimeError("boom")

    monkeypatch.setattr(BeliefModel, "load", classmethod(lambda cls, *a, **k: None))
    monkeypatch.setattr(teams, "TeamSampler", Boom)
    before = logging.root.manager.disable
    with pytest.raises(RuntimeError):
        fair.sampler(0, 1500, set(), 10, 0, log=lambda m: None)
    assert logging.root.manager.disable == before
