"""The registered exact replicate check, recomputed with each replay matched to its game (registry
2026-11-27, "the exact replicate check's replay lookup was wrong"): paper_results.py's battle_log
found a replay by its battle id alone, and ids repeat across a run's Showdown servers. Since the fix
(#124) paper_results.py's own check matches each replay by the id and the teams; this runs it per
comparison over the scored games of every replicate (play lines only, accounts read as sides).

  uv run python scripts/paper/replicate_check.py C5 C6 C7 C8 C9 C11
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harvest as hv  # noqa: E402
from paper_results import POOLS, exact_duplicates  # noqa: E402

from alpha_poke.eval.arena import _score, final_rows  # noqa: E402

LIMIT = 0.005


def run_log(run: str) -> Path:
    """The run's own log (its replays sit beside it), not a checked copy."""
    return next(x for x in (hv.OUT / run).glob("*.jsonl") if not x.name.endswith(".players.jsonl"))


def check(comparison: str) -> dict:
    runs = json.loads(hv.RUNS.read_text(encoding="utf-8"))["runs"]
    reps = hv.replicates(hv.canonical(comparison), runs)
    logs = [run_log(rep) for rep in reps]
    rows = [[json.loads(x) for x in f.read_text(encoding="utf-8").splitlines() if x.strip()]
            for f in logs]  # fmt: skip
    dirs = [Path(str(f).removesuffix(".jsonl") + ".replays") for f in logs]
    e = exact_duplicates(rows, dirs, POOLS / "fair_test")
    scored = sum(1 for rs in rows for r in final_rows(rs) if _score(r) is not None)
    share = e["share"]
    return {"comparison": comparison, "replicates": reps, "scored": scored, "games": e["games"],
            "identical_to_another": e["identical_to_another"],
            "without_replay": e["without_replay"], "share": share,
            "within_limit": share is not None and share <= LIMIT and e["without_replay"] == 0}  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("comparisons", nargs="+")
    a = ap.parse_args()
    out = [check(c) for c in a.comparisons]
    for r in out:
        print(json.dumps(r))
    (hv.OUT / "replicate_check.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
