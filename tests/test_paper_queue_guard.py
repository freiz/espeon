"""The paper queue's code guard (scripts/paper/paper_queue.py): paper_runs.json counts as changed only
if it differs in more than its runs' holds (registry 2026-11-14: releasing a hold is the
registry's decision, not a code change)."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "paper_queue", ROOT / "scripts" / "paper" / "paper_queue.py"
)
pq = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pq)


def cfg(**c11):
    run = {
        "id": "C11",
        "pairs": 300,
        "env": {"ALPHA_SEARCH_ITERATIONS": "6400"},
        "hold": "smoke first",
    }
    return json.dumps({"common": {}, "runs": [{"id": "C5", "pairs": 300, "hold": None}, run | c11]})


def test_a_released_hold_is_not_a_change():
    assert pq.without_holds(cfg()) == pq.without_holds(cfg(hold=None))
    assert pq.without_holds(cfg()) == pq.without_holds(cfg(hold="another reason"))


def test_any_other_change_is():
    assert pq.without_holds(cfg()) != pq.without_holds(cfg(pairs=150))
    assert pq.without_holds(cfg()) != pq.without_holds(cfg(env={"ALPHA_SEARCH_ITERATIONS": "1600"}))


# ---- extensions (registry 2026-11-14: C4 in two pre-declared parts) ---------------------------
def test_an_extension_continues_its_base_runs_directory(tmp_path):
    assert pq.run_dir_of({"id": "C4", "pairs": 150}) == pq.OUT / "C4"
    assert pq.run_dir_of({"id": "C4-ext", "pairs": 300, "extends": "C4"}) == pq.OUT / "C4"


def test_an_extension_plays_only_the_added_pairs(tmp_path):
    from alpha_poke.eval.arena import Match, pair_schedule, unplayed  # noqa: F401

    log = tmp_path / "c4.jsonl"
    rows = [{"pair": k, "game": g, "end": "natural", "a_won": True, "battle": "b"}
            for k in range(150) for g in (0, 1)]  # fmt: skip
    log.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    assert pq.left(log, 150) == 0  # the first part is done
    assert pq.left(log, 300) == 300  # the extension: pairs 150-299, two games each
    sched = [Match(pair=k, game=g, team_a="a", team_b="b", a_challenges=g == 0)
             for k in range(300) for g in (0, 1)]  # fmt: skip
    todo = unplayed(sched, rows)
    assert {m.pair for m in todo} == set(range(150, 300))


def test_the_registered_c4_parts():
    runs = {
        r["id"]: r
        for r in json.loads((ROOT / "scripts" / "paper" / "paper_runs.json").read_text())["runs"]
    }
    assert runs["C4"]["pairs"] == 150 and runs["C4-ext"]["pairs"] == 300
    # (C4-ext was held until C4's 150 pairs were read, then released: 2026-11-24)
    assert runs["C4-ext"]["extends"] == "C4" and not runs["C4-ext"].get("hold")
    order = list(runs)
    assert order.index("C4") < order.index("C4-ext") < order.index("E2-metamon")


# ---- a run's own pool (registry 2026-11-14: E15 plays C1 / C2's settings on the forum teams) ---
def test_a_run_uses_its_own_pool_when_it_names_one():
    queue_pool = pq.ROOT / "data/derived/teams/pools/fair_test"
    assert pq.pool_of({"id": "C2", "pairs": 300}, queue_pool) == queue_pool
    own = {"id": "E15-kakuna", "pairs": 300, "pool": "data/derived/teams/pools/forum2025"}
    assert pq.pool_of(own, queue_pool) == pq.ROOT / "data/derived/teams/pools/forum2025"


def test_the_command_carries_the_runs_pool(tmp_path):
    run = {"id": "E15-kakuna", "kind": "metamon", "pairs": 300, "args": ["s_ismcts_ma"],
           "pool": "data/derived/teams/pools/forum2025"}  # fmt: skip
    cmd = pq.command(run, pq.pool_of(run, tmp_path), tmp_path, None)
    assert cmd[cmd.index("--pool") + 1].endswith("data/derived/teams/pools/forum2025")


def test_the_registered_e15_runs():
    runs = {
        r["id"]: r
        for r in json.loads((ROOT / "scripts" / "paper" / "paper_runs.json").read_text())["runs"]
    }
    for e15, base in (("E15-kakuna", "C2"), ("E15-foulplay", "C1")):
        a, b = runs[e15], runs[base]
        assert a["pool"].endswith("pools/forum2025") and a["pairs"] == 300
        assert (a["kind"], a["args"], a["env"]) == (b["kind"], b["args"], b["env"])
