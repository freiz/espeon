"""The outside agents' own decision times, extracted from their timestamped logs for the release.

paper_results.py reads Foul Play's per-decision seconds ("Searching for a move ..." to "Choice: ...")
from each row's ``opponent_log``, the lane's log under ``<run>/external/`` (eval.external._pump
prefixes each line with the time it was read). Those logs are not released: besides the times they
print the sampled sets, the search's candidates and the agent's own running record. This keeps
only what the statistic reads, per log, the decision seconds in the order of the log:

  uv run python scripts/paper/opponent_times.py --write   # -> data/eval/paper/opponent_decisions.json.gz
  uv run python scripts/paper/opponent_times.py --check   # the extract against the logs, per run

The keys are the logs' paths below data/eval/paper/ (as the rows name them, absolute, under this
repository's data/eval/paper/). The release's copy of paper_results.py reads the extract when a
row's log is not on disk (``released_seconds``; scripts/release/export_espeon.py's transform), so
its medians are those printed from the logs; ``--check`` compares the two for every released run
that has outside-agent logs. Logs without the timestamps or without those lines (Metamon) have no
entry, as paper_results.py finds no decision in them.
"""

import argparse
import gzip
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "data" / "eval" / "paper"
EXTRACT = PAPER / "opponent_decisions.json.gz"
MARK = "data/eval/paper/"
FP_START, FP_CHOICE = "Searching for a move", "Choice:"  # (paper_results.py's)


def key_of(path: str) -> str | None:
    """A log's key: its path below data/eval/paper/ (None for a log elsewhere)."""
    p = str(path).replace("\\", "/")
    i = p.rfind(MARK)
    return p[i + len(MARK) :] if i >= 0 else None


def log_seconds(path: Path) -> list[float]:
    """One log's decision seconds, read exactly as paper_results.opponent_decisions reads them: the
    lines in order, stopping at the first line without a timestamp."""
    secs: list[float] = []
    start = None
    for ln in path.read_text(encoding="utf-8", errors="replace").splitlines():
        t, _, rest = ln.partition(" ")
        try:
            ts = float(t)
        except ValueError:
            break
        if FP_START in rest:
            start = ts
        elif FP_CHOICE in rest and start is not None:
            secs.append(ts - start)
            start = None
    return secs


_CACHE: dict | None = None


def released_seconds(path: str) -> list[float]:
    """The extract's seconds of the log ``path`` ([] if the extract or the log's entry is absent)."""
    global _CACHE
    if _CACHE is None:
        _CACHE = (json.loads(gzip.decompress(EXTRACT.read_bytes()).decode("utf-8"))
                  if EXTRACT.exists() else {})  # fmt: skip
    k = key_of(path)
    return [float(x) for x in _CACHE.get(k, [])] if k else []


def referenced_logs() -> list[str]:
    """Every outside-agent log a released run's rows name (run directories and checked copies)."""
    logs: set[str] = set()
    for f in PAPER.rglob("*.jsonl"):
        if f.name.endswith(".players.jsonl") or ".replays" in str(f):
            continue
        for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
            if '"opponent_log"' in line:
                p = json.loads(line).get("opponent_log")
                if p:
                    logs.add(p)
    return sorted(logs)


def write() -> int:
    out: dict[str, list[float]] = {}
    missing = 0
    for p in referenced_logs():
        k = key_of(p)
        if k is None or not Path(p).exists():
            missing += 1
            continue
        secs = log_seconds(Path(p))
        if secs:
            # (repr-exact floats: the medians are then the logs' to the last digit)
            out[k] = secs
    data = json.dumps(out, sort_keys=True, separators=(",", ":")).encode("utf-8")
    EXTRACT.write_bytes(gzip.compress(data, mtime=0))
    n = sum(len(v) for v in out.values())
    print(f"{EXTRACT.relative_to(ROOT)}: {len(out)} logs, {n} decisions; {missing} logs missing")
    return 1 if missing else 0


# the released runs whose rows name outside-agent logs: (label, the log paper_results.py scores)
CHECKS = ["C1", "C2", "C3", "C4", "E2-metamon", "E14", "E15-foulplay", "E15-kakuna", "E11-ref",
          "E11-pol", "E11-sl", "E11-det", "E11-leaf", "checked/C4-300.jsonl", "checked/E17.jsonl"]  # fmt: skip


def released_decisions(pr, logs: list[str]) -> dict:
    """paper_results.opponent_decisions as the release's copy computes it when no log is on disk:
    the same statistic over the extract's seconds."""
    secs = [s for path in dict.fromkeys(logs) for s in released_seconds(path)]
    if not secs:
        return {}
    return {"decisions": len(secs), "seconds": {"median": round(pr.quantile(secs, 0.5), 3),
                                                "p90": round(pr.quantile(secs, 0.9), 3)}}  # fmt: skip


def check() -> int:
    """For each run, paper_results.py's harvest of its scored log (planned pairs as its main reads
    them) twice: as it is, from the logs, and with opponent_decisions over the extract."""
    sys.path.insert(0, str(ROOT / "scripts" / "paper"))
    import harvest as hv  # noqa: PLC0415
    import paper_results as pr  # noqa: PLC0415

    original = pr.opponent_decisions
    bad = 0
    for name in CHECKS:
        log = PAPER / name if name.endswith(".jsonl") else hv.log_of(name)
        side = pr.sidecars(log)
        n = (side.get("versions") or {}).get("pairs")
        planned = list(range(int(n))) if n else None
        rows = pr.read_log(str(log))
        pr.opponent_decisions = original
        got = pr.harvest(rows, planned, str(log))["opponent_decisions"]
        pr.opponent_decisions = lambda logs: released_decisions(pr, logs)
        ext = pr.harvest(rows, planned, str(log))["opponent_decisions"]
        pr.opponent_decisions = original
        bad += got != ext
        print(f"{'ok  ' if got == ext else 'DIFF'} {name}: logs {got}, extract {ext}")
    print(f"opponent decision times: {len(CHECKS) - bad} of {len(CHECKS)} runs identical")
    return 1 if bad else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--write", action="store_true")
    g.add_argument("--check", action="store_true")
    a = ap.parse_args()
    return write() if a.write else check()


if __name__ == "__main__":
    raise SystemExit(main())
