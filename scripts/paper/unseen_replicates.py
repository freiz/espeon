"""The all-replicate estimate of C5-C9 against the unseen-replicate estimate, judged by their paired
difference over the same pairs (registry 2026-11-22 16:41 PST, "The unseen-replicate estimate for
C5-C9"; the sensitivity analysis of 2026-11-22 16:10). Descriptive; it changes no reading.

The first replicate of each of C5-C9 was looked at before its comparison was complete. The
unseen-replicate estimate pools the replicates after the first (C5: its second; C6-C9: 2-4); the
all-replicate estimate is the registered one. Both are pooled as paper_results.py pools replicates
(harvest.py's logs, each replicate harvested by the common rules, a pair's score the mean over the
replicates in which it was scored) on the same pool, each pair weighted equally. Their difference
is taken per pair, over the pairs scored in both, all minus unseen, in points, with the normal 95%
interval and a pair bootstrap (paper_results.difference's). Since the all-replicate estimate
contains the unseen replicates, a pair's difference is (first replicate - mean of the others) / k:
the early replicate's influence on the reported estimate. (The second pool is not played: test
pool only.)

  uv run python scripts/paper/unseen_replicates.py            # -> data/eval/paper/unseen_replicates.json
"""

import argparse
import decimal
import json
import math
import statistics
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harvest as hv  # noqa: E402
import paper_results as pr  # noqa: E402

from alpha_poke.eval.arena import read_log  # noqa: E402

COMPARISONS = ["C5", "C6", "C7", "C8", "C9"]
OUT = hv.OUT / "unseen_replicates.json"


def pct(x: float, sign: bool = False) -> str:
    """A 4-digit share in percent to one decimal, half up (as the paper prints 0.7585: 75.9)."""
    d = (decimal.Decimal(repr(x)) * 100).quantize(decimal.Decimal("0.1"), decimal.ROUND_HALF_UP)
    return f"{d:+}" if sign else f"{d}"


def pooled_pairs(logs: list[Path]) -> dict[int, float]:
    """paper_results.pooled's pair scores for one pool: the mean over the replicates in which the
    pair was scored."""
    hs = [pr.harvest(read_log(str(x)), None) for x in logs]
    keys = sorted(set().union(*(h["pair_scores"] for h in hs)))
    return {k: statistics.fmean([h["pair_scores"][k] for h in hs if k in h["pair_scores"]])
            for k in keys}  # fmt: skip


def interval(d: list[float]) -> dict:
    n = len(d)
    mean, sd = statistics.fmean(d), statistics.stdev(d)
    ci = 1.96 * sd / math.sqrt(n)
    rng = np.random.default_rng(0)
    arr = np.asarray(d, dtype=float)
    boots = arr[rng.integers(0, n, size=(pr.BOOTSTRAP, n))].mean(axis=1)
    lo, hi = np.quantile(boots, [0.025, 0.975])
    return {"pairs": n, "difference": round(mean, 4),
            "interval": [round(mean - ci, 4), round(mean + ci, 4)],
            "bootstrap95": [round(float(lo), 4), round(float(hi), 4)],
            "excludes_zero": bool(mean - ci > 0 or mean + ci < 0)}  # fmt: skip


def compare(base: str) -> dict:
    runs = json.loads(hv.RUNS.read_text(encoding="utf-8"))["runs"]
    state = json.loads((hv.OUT / "queue_state.json").read_text(encoding="utf-8"))["runs"]
    reps, status = hv.complete(base, runs, state)
    if len(reps) < 2 or not all(s == "done" for s in status.values()):
        raise SystemExit(f"{base}: not complete ({status})")
    if hv.confirm_logs(reps):
        raise SystemExit(f"{base}: played on the second pool too; not built for two pools")
    logs = [hv.log_of(r) for r in reps]
    every = pooled_pairs(logs)
    unseen = pooled_pairs(logs[1:])
    keys = sorted(set(every) & set(unseen))
    d = [every[k] - unseen[k] for k in keys]
    return {
        "comparison": base,
        "replicates": reps,
        "unseen_replicates": reps[1:],
        "all": pr.paired([every[k] for k in sorted(every)]),
        "unseen": pr.paired([unseen[k] for k in sorted(unseen)]),
        "all_minus_unseen": interval(d),
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("comparisons", nargs="*", default=COMPARISONS)
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    out = [compare(c) for c in a.comparisons]
    for r in out:
        d = r["all_minus_unseen"]
        print(f"{r['comparison']}: all {pct(r['all']['score'])} ({len(r['replicates'])}), "
              f"unseen {pct(r['unseen']['score'])} ({len(r['unseen_replicates'])}); all - unseen "
              f"{pct(d['difference'], True)} points [{pct(d['interval'][0], True)}, "
              f"{pct(d['interval'][1], True)}] (bootstrap [{pct(d['bootstrap95'][0], True)}, "
              f"{pct(d['bootstrap95'][1], True)}]), {d['pairs']} pairs")  # fmt: skip
    if not a.no_write and a.comparisons == COMPARISONS:
        OUT.write_text(json.dumps(out, indent=1) + "\n", encoding="utf-8")
        print(f"-> {OUT.relative_to(hv.ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
