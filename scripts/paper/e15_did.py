"""E15's registered reading: (E15-kakuna - C2) - (E15-foulplay - C1), E15 on the pairs kept in both
halves (the species exclusion), precision from four independent estimates (registry 2026-11-14); the
pairing within each pool and a bootstrap are printed beside it (descriptive).

  uv run python scripts/paper/e15_did.py
"""

import json
import math
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import harvest as hv  # noqa: E402
from paper_results import paired  # noqa: E402
from sensitivity import pair_scores, read_log  # noqa: E402

EXCLUDE = hv.OUT / "fp_species_forum2025.json"
RUNS = ("E15-kakuna", "E15-foulplay", "C1", "C2")


def main() -> int:
    ex = set(json.loads(EXCLUDE.read_text(encoding="utf-8"))["pairs"])
    s = {r: pair_scores(read_log(str(hv.log_of(r)))) for r in RUNS}
    for r in ("E15-kakuna", "E15-foulplay"):
        s[r] = {k: v for k, v in s[r].items() if k not in ex}
    est = {r: paired(list(v.values())) for r, v in s.items()}
    for r, e in est.items():
        print(f"{r}: {e['pairs']} pairs, {e['score']:.4f} +- {e['ci95']:.4f}")
    se = [e["ci95"] / 1.96 for e in est.values()]
    did = (est["E15-kakuna"]["score"] - est["C2"]["score"]) - (
        est["E15-foulplay"]["score"] - est["C1"]["score"]
    )
    hw = 1.96 * math.sqrt(sum(v * v for v in se))
    print(
        f"DiD (registered, independent): {did:+.4f} +- {hw:.4f} [{did - hw:+.4f}, {did + hw:+.4f}]"
    )
    kf = sorted(set(s["E15-kakuna"]) & set(s["E15-foulplay"]))
    kt = sorted(set(s["C1"]) & set(s["C2"]))
    a = np.array([s["E15-kakuna"][k] - s["E15-foulplay"][k] for k in kf])
    b = np.array([s["C2"][k] - s["C1"][k] for k in kt])
    d_forum, d_test = paired(list(a)), paired(list(b))
    hw2 = math.hypot(d_forum["ci95"], d_test["ci95"])
    print(
        f"forum: Kakuna half - Foul Play half {d_forum['score']:+.4f} +- {d_forum['ci95']:.4f} ({len(kf)} pairs)"
    )
    print(f"fair_test: C2 - C1 {d_test['score']:+.4f} +- {d_test['ci95']:.4f} ({len(kt)} pairs)")
    print(
        f"DiD (paired within pools, descriptive): {d_forum['score'] - d_test['score']:+.4f} +- {hw2:.4f}"
    )
    rng = np.random.default_rng(0)
    boots = a[rng.integers(0, len(a), (10000, len(a)))].mean(1) - b[
        rng.integers(0, len(b), (10000, len(b)))
    ].mean(1)
    print("DiD paired bootstrap 95%:", np.round(np.quantile(boots, [0.025, 0.975]), 4))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
