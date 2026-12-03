"""Holm's correction over the confirmatory family C1-C11 (the registry's "Decision hierarchy and
Holm"): each comparison's primary estimate from harvest.py (pooled where pooled; C4 as registered
for v1, its first 150 pairs), a two-sided p from the pair-level normal test (z = (score - 0.5) / se,
se = ci95 / 1.96), Holm's step-down adjusted p; a comparison not yet finished counts as not
rejected.

  uv run python scripts/paper/holm.py [--json]
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from scipy.stats import norm

ROOT = Path(__file__).resolve().parents[2]
FAMILY = {"C1": "C1", "C2": "C2", "C3": "C3", "C4": "C4", "C5": "C5", "C6": "C6", "C7": "C7",
          "C8": "C8", "C9": "C9", "C10": "E4-leaf", "C11": "C11"}  # fmt: skip
ALPHA = 0.05


def holm(p: dict[str, float | None]) -> dict[str, float | None]:
    """Holm's step-down adjusted p-values over the whole family (len(p) tests); an unfinished
    comparison (None) is never rejected and takes the last places."""
    m = len(p)
    done = sorted((k for k, v in p.items() if v is not None), key=lambda k: p[k])
    out: dict[str, float | None] = {k: None for k in p}
    running = 0.0
    for i, k in enumerate(done):
        running = max(running, min(1.0, (m - i) * p[k]))
        out[k] = running
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    rows, p = {}, {}
    for c, run in FAMILY.items():
        out = subprocess.run([sys.executable, str(ROOT / "scripts" / "paper" / "harvest.py"), run, "--json"],
                             capture_output=True, text=True)  # fmt: skip
        try:
            r = json.loads(out.stdout)["result"]
        except (json.JSONDecodeError, KeyError):
            rows[c], p[c] = {"finished": False}, None
            continue
        z = (r["score"] - 0.5) / (r["ci95"] / 1.96)
        p[c] = float(2 * norm.sf(abs(z)))
        rows[c] = {
            "finished": True,
            "pairs": r["pairs"],
            "score": r["score"],
            "z": round(z, 2),
            "p": p[c],
        }
    adj = holm(p)
    for c in rows:
        rows[c]["holm_p"] = adj[c]
        rows[c]["rejected"] = adj[c] is not None and adj[c] < ALPHA
    if a.json:
        print(json.dumps(rows))
        return 0
    for c, r in rows.items():
        if not r["finished"]:
            print(f"{c:4s} not finished: not rejected")
            continue
        print(f"{c:4s} pairs {r['pairs']} score {r['score']:.4f} z {r['z']:7.2f} p {r['p']:.3g} "
              f"Holm {r['holm_p']:.3g} {'rejected' if r['rejected'] else 'not rejected'}")  # fmt: skip
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
