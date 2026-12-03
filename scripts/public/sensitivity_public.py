"""The registered sensitivity analyses of a test-pool comparison from the released files alone:
scripts/paper/sensitivity.py's computation, with each pair's weight, 1500+ indicator and anonymous
component id read from data/eval/paper/sensitivity/fair_test_pairs.json instead of the candidate table (which
holds player names and ratings and is not released).

  uv run python scripts/public/sensitivity_public.py C1
  uv run python scripts/public/sensitivity_public.py C6 --compare    # against data/eval/paper/sensitivity/C6.json
  uv run python scripts/public/sensitivity_public.py C10 --compare   # C10 is the run E4-leaf (and -r2)
  uv run python scripts/public/sensitivity_public.py C4-300 --compare  # C4 on all 300 pairs (v2's reading)
  uv run python scripts/public/sensitivity_public.py E18 --runs scripts/paper/post_runs.json \
      --out data/eval/paper/post --compare   # a run of the queue after the paper queue

C4 alone is its registered v1 reading, the first 150 pairs (data/eval/paper/checked/C4.jsonl); its
clustered interval uses the components of those 150 pairs' own graph (the pair file's
``component_150``), as sensitivity.py builds them from the scored pairs.

The output has sensitivity.py's fields: the primary (unweighted) estimate, the weighted one with
Kish's effective sample size, the 1500+ subset, the clustered bootstrap and the outcome counts.
Part of the public release (not of the code the experiments ran).
"""

import argparse
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "paper"))

import harvest as hv  # noqa: E402
import sensitivity as sv  # noqa: E402
from paper_results import paired  # noqa: E402

from alpha_poke.eval.arena import read_log  # noqa: E402

PAIRS = ROOT / "data" / "eval" / "paper" / "sensitivity" / "fair_test_pairs.json"
SAVED = ROOT / "data" / "eval" / "paper" / "sensitivity"


# the paper's names that are not run ids: (the run, the log read instead of harvest's, if any)
ALIASES = {"C10": ("E4-leaf", None),
           "C4-300": ("C4", hv.OUT / "checked" / "C4-300.jsonl")}  # fmt: skip
V1_PAIRS = 150


def relabel(comp: list[int]) -> list[int]:
    """Component ids by first appearance in the pairs' order (sensitivity.components' labels)."""
    ids = {c: k for k, c in enumerate(dict.fromkeys(comp))}
    return [ids[c] for c in comp]


def analyse(name: str, runs_file: Path = hv.RUNS, out: Path = hv.OUT) -> dict:
    """``runs_file`` / ``out``: another queue's run file and --out, as harvest.py takes them."""
    state = json.loads((out / "queue_state.json").read_text(encoding="utf-8"))["runs"]
    runs = json.loads(Path(runs_file).read_text(encoding="utf-8"))["runs"]
    run, log = ALIASES.get(name, (hv.canonical(name), None))
    reps, status = hv.complete(run, runs, state)
    if not reps or not all(s == "done" for s in status.values()):
        raise SystemExit(f"{run}: not registered or not complete")
    table = {r["pair"]: r for r in json.loads(PAIRS.read_text(encoding="utf-8"))}
    logs = [log] if log else [hv.log_of(r, out) for r in reps]
    scores = sv.pooled_scores([sv.pair_scores(read_log(str(x))) for x in logs])
    keys = sorted(scores)
    s = np.array([scores[k] for k in keys])
    w = np.array([table[k]["weight"] for k in keys], dtype=float)
    hi_rated = np.array([table[k]["rated_1500"] for k in keys])
    # (the components of the scored pairs' graph, labelled as sensitivity.py labels them: the first
    # 150 pairs' own graph for a reading on those pairs alone, C4's v1)
    field = "component_150" if keys and keys[-1] < V1_PAIRS else "component"
    comp = np.array(relabel([table[k][field] for k in keys]))
    base = paired(list(s))
    wt = sv.weighted(s, w)
    inside = base["interval"][0] <= wt["score"] <= base["interval"][1]
    return {
        "run": run, "pairs": len(s), "primary": base,
        "weighted": wt | {"assigned_games": int(w.sum() - len(w)),
                          "reading": "inside the unweighted interval" if inside
                          else "outside the unweighted interval: both in the main text"},
        "rated_1500": paired(list(s[hi_rated])) | {"of": int(hi_rated.sum())},
        "clustered": {"components": int(len(set(comp))),
                      "bootstrap95": sv.cluster_interval(s, comp)},
        "replicates": reps,
        "outcomes": ({"2-0": int((s == 1).sum()), "1-1": int((s == 0.5).sum()),
                      "0-2": int((s == 0).sum())} if len(reps) == 1 else
                     {"all won": int((s == 1).sum()), "all lost": int((s == 0).sum()),
                      "mixed": int(((s > 0) & (s < 1)).sum())}),
    }  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("run")
    ap.add_argument("--compare", action="store_true", help="against the released sensitivity file")
    ap.add_argument("--runs", type=Path, default=hv.RUNS, help="the run file (as harvest.py's)")
    ap.add_argument("--out", type=Path, default=hv.OUT, help="that queue's --out (as harvest.py's)")
    a = ap.parse_args()
    res = analyse(a.run, a.runs, a.out)
    print(json.dumps(res, indent=1))
    if a.compare:
        name = a.run if a.run in ALIASES else hv.canonical(a.run)
        saved = json.loads((SAVED / f"{name}.json").read_text(encoding="utf-8"))
        same = {k: res[k] == saved[k] for k in res if k in saved}  # (older files: fewer fields)
        print(json.dumps({"same as the released file": same}))
        return 0 if all(same.values()) else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
