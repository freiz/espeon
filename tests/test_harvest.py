"""scripts/paper/harvest.py: completion, the pooled two-pool command, the replicate gate -- on
synthetic logs only."""

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "paper"))

import harvest as hv  # noqa: E402


def _log(path: Path, wins: list[int]) -> str:
    rows = [{"pair": k // 2, "game": k % 2, "a_won": w, "end": "natural", "turns": 20,
             "battle": f"b{path.stem}{k}"} for k, w in enumerate(wins)]  # fmt: skip
    path.write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    return str(path)


def test_dropped_replicates_leave_the_completion_check():
    runs = [{"id": "C6"}, {"id": "C6-r2"}, {"id": "C6-r3"}, {"id": "C6-r4", "dropped": "cut"}]
    state = {r: {"status": "done"} for r in ("C6", "C6-r2", "C6-r3")}
    reps, status = hv.complete("C6", runs, state)
    assert reps == ["C6", "C6-r2", "C6-r3"] and all(s == "done" for s in status.values())


def test_two_pools_are_pooled_as_two_groups(tmp_path):
    a = [_log(tmp_path / f"a{i}.jsonl", [1, 1, 1, 1]) for i in range(2)]  # first pool: all wins
    b = [_log(tmp_path / f"b{i}.jsonl", [0, 0, 0, 0]) for i in range(2)]  # second pool: all losses
    cmd = hv.score_command(a, b)
    assert cmd.count("--group") == 2
    out = json.loads(subprocess.run(cmd + ["--json"], capture_output=True, text=True,
                                    check=True).stdout)  # fmt: skip
    assert set(out["groups"]) == {"fair_test", "fair_confirm"}
    assert out["result"]["score"] == 0.5 and out["result"]["pairs"] == 4


def test_the_gate_needs_every_replay():
    ok = {
        "replicate_check": {"exact": {"games": 400, "identical_to_another": 1, "without_replay": 0}}
    }
    assert hv.replicate_gate(ok, 2) is None and hv.replicate_gate({}, 1) is None
    assert "no replay" in hv.replicate_gate({"replicate_check": {}}, 2)
    gap = {
        "replicate_check": {
            "exact": {"games": 390, "identical_to_another": 0, "without_replay": 10}
        }
    }
    assert "coverage" in hv.replicate_gate(gap, 2)
    dup = {
        "replicate_check": {"exact": {"games": 400, "identical_to_another": 3, "without_replay": 0}}
    }
    assert "identical" in hv.replicate_gate(dup, 4)
    # registered without replays (C10): the coarse check, at 1% of games
    coarse = {"replicate_check": {"games": 1200, "sharing_a_signature": 10, "exact": {"games": 0}}}
    assert hv.replicate_gate(coarse, 2, replays_kept=False) is None
    assert "no replay" in hv.replicate_gate(coarse, 2)
    coarse["replicate_check"]["sharing_a_signature"] = 13
    assert "coarse" in hv.replicate_gate(coarse, 2, replays_kept=False)


def test_a_checked_log_is_linked_to_its_runs_replays(tmp_path):
    run = tmp_path / "C6" / "20261122-000000_x.replays"
    run.mkdir(parents=True)
    checked = tmp_path / "checked"
    checked.mkdir()
    log = checked / "C6.jsonl"
    log.write_text("", encoding="utf-8")
    hv.link_replays(str(log))
    assert (checked / "C6.replays").resolve() == run.resolve()


def test_the_recorded_check_stands_in_only_without_replays(tmp_path):
    logs = [_log(tmp_path / f"C6{s}.jsonl", [1, 0, 1, 1]) for s in ("", "-r2")]
    rec = [
        {
            "comparison": "C6",
            "replicates": ["C6", "C6-r2"],
            "scored": 8,
            "games": 8,
            "identical_to_another": 0,
            "without_replay": 0,
            "share": 0.0,
            "within_limit": True,
        }
    ]
    (tmp_path / "replicate_check.json").write_text(json.dumps(rec), encoding="utf-8")
    res = {
        "replicate_check": {
            "games": 8,
            "sharing_a_signature": 0,
            "exact": {"games": 0, "identical_to_another": 0, "without_replay": 0},
        }
    }
    got = hv.recorded_check("C6", ["C6", "C6-r2"], logs, res, tmp_path)
    assert got["games"] == 8 and hv.replicate_gate({"replicate_check": {"exact": got}}, 2) is None
    # another comparison's replicates, or another count of scored games: not used
    assert hv.recorded_check("C6", ["C6", "C6-r3"], logs, res, tmp_path) is None
    res["replicate_check"]["games"] = 6
    assert hv.recorded_check("C6", ["C6", "C6-r2"], logs, res, tmp_path) is None
    res["replicate_check"]["games"] = 8
    # a log with its replays: the check is read from them, never from the record
    (tmp_path / "C6-r2.replays").mkdir()
    assert hv.recorded_check("C6", ["C6", "C6-r2"], logs, res, tmp_path) is None


def test_a_post_queue_run_finds_its_check_in_the_paper_queues_checked(tmp_path, monkeypatch):
    """E17's manual check is data/eval/paper/checked/E17.jsonl, its run directory post/E17: a queue
    whose --out lies under the paper queue's reads the paper queue's checked/ (r8 M3); a queue
    outside it (the second pool's, paper_confirm) does not."""
    paper = tmp_path / "paper"
    monkeypatch.setattr(hv, "OUT", paper)
    (paper / "checked").mkdir(parents=True)
    (paper / "post" / "E17").mkdir(parents=True)
    _log(paper / "post" / "E17" / "20261128_run.jsonl", [1, 0])
    checked = Path(_log(paper / "checked" / "E17.jsonl", [1, 1]))
    assert hv.log_of("E17", paper / "post") == checked
    confirm = tmp_path / "paper_confirm"
    (confirm / "E17").mkdir(parents=True)
    own = Path(_log(confirm / "E17" / "20261128_run.jsonl", [0, 0]))
    assert hv.log_of("E17", confirm) == own
