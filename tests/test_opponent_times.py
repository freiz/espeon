"""scripts/paper/opponent_times.py: the released extract of an outside agent's decision seconds
gives paper_results.py's statistic from its lane logs -- on synthetic logs only."""

import gzip
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "paper"))

import opponent_times as ot  # noqa: E402

SPEC = importlib.util.spec_from_file_location(
    "paper_results", ROOT / "scripts/paper/paper_results.py"
)
pr = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pr)

LOG = (
    "100.000 INFO Searching for a move using MCTS...\n"
    "107.500 INFO Choice: move earthquake\n"
    "108.000 INFO Choice: a second choice line without a search is not a decision\n"
    "110.000 INFO Searching for a move using MCTS...\n"
    "124.000 INFO Choice: switch gholdengo\n"
    "INFO an untimestamped line: the reading stops here\n"
    "130.000 INFO Searching for a move using MCTS...\n"
    "131.000 INFO Choice: move protect\n"
)


def test_the_extract_gives_the_logs_statistic(tmp_path, monkeypatch):
    run = tmp_path / "data" / "eval" / "paper" / "C1" / "external" / "stamp"
    run.mkdir(parents=True)
    logs = []
    for lane, text in enumerate((LOG, LOG.replace("124.000", "112.250"))):
        f = run / f"opponent_lane{lane}.log"
        f.write_text(text, encoding="utf-8")
        logs.append(str(f))
    assert ot.log_seconds(Path(logs[0])) == [7.5, 14.0]
    extract = tmp_path / "opponent_decisions.json.gz"
    data = {ot.key_of(x): ot.log_seconds(Path(x)) for x in logs}
    extract.write_bytes(gzip.compress(json.dumps(data).encode("utf-8")))
    monkeypatch.setattr(ot, "EXTRACT", extract)
    monkeypatch.setattr(ot, "_CACHE", None)
    # the rows name the logs by their absolute path in another checkout: the key is the same
    elsewhere = [x.replace(str(tmp_path), "/elsewhere/repo") for x in logs]
    assert ot.key_of(elsewhere[0]) == "C1/external/stamp/opponent_lane0.log"
    assert ot.released_decisions(pr, elsewhere) == pr.opponent_decisions(logs)
    assert pr.opponent_decisions(logs)["decisions"] == 4
    assert ot.released_seconds("/elsewhere/repo/data/eval/paper/C2/external/x.log") == []
