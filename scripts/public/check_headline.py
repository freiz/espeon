"""Recompute the paper's headline test-pool numbers from the released logs, with the released
scripts, and compare them with the values the paper prints (section 6, appendices F and G, to the
printed digit).

  uv run python scripts/public/check_headline.py

Each number is computed by the command a reader would run, shown in the output:
- the comparisons: scripts/paper/harvest.py <run> --json (the registered completion rule and the
  pair-level paired estimate, replicates pooled; for a replicated comparison its exact-replicate
  check is read from data/eval/paper/replicate_check.json, recorded from the games' replays,
  which are not released); E17 and E18, run after the paper queue, with
  --runs scripts/paper/post_runs.json --out data/eval/paper/post;
- C6 also pooled directly: scripts/paper/paper_results.py --group fair_test <its 4 logs>;
- the weighted sensitivity analyses: scripts/public/sensitivity_public.py <run>;
- Holm's correction over C1-C11: scripts/paper/holm.py --json (all rejected; the two largest
  adjusted p);
- Foul Play's own decision times (median, 90th percentile): harvest.py's and paper_results.py's
  "opponent_decisions", from data/eval/paper/opponent_decisions.json.gz (the per-decision seconds
  extracted from Foul Play's timestamped lane logs, which are not released).
Exit 1 if any number differs. Part of the public release.
"""

import decimal
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PAPER = ROOT / "data" / "eval" / "paper"

# (what the paper prints: percent, interval) -> how to compute it
HEADLINE = [
    ("C1, Espeon vs Foul Play", "74.5% [71.3, 77.7]", "harvest", "C1"),
    ("C2, Espeon vs Kakuna", "85.8% [83.2, 88.5]", "harvest", "C2"),
    ("C3", "79.2 [76.1, 82.2]", "harvest", "C3"),
    ("C4, 150 pairs", "69.3 [64.5, 74.2]", "harvest", "C4"),
    ("C6, shared tree vs 32 trees, 4 replicates", "72.8% [71.0, 74.7]", "harvest", "C6"),
    ("C6, the same pooled directly", "72.8% [71.0, 74.7]", "pooled", "C6"),
    ("C9, EI-2 vs SL, 4 replicates", "55.2 [53.2, 57.1]", "harvest", "C9"),
    ("C6 weighted", "70.7% [68.4, 73.0]", "weighted", "C6"),
    ("C11 weighted", "60.7% [55.8, 65.2]", "weighted", "C11"),
    # (the queue after the paper queue: scripts/paper/post_runs.json, data/eval/paper/post)
    ("E17, the policy alone vs Foul Play", "49.9% [46.2, 53.6]", "harvest-post", "E17"),
    ("E18, shared tree vs 32 trees at equal time", "51.9% [48.3, 55.5]", "harvest-post", "E18"),
    ("E18 weighted", "49.5% [43.5, 55.6]", "weighted-post", "E18"),
]
# the post queue's run file and --out, as harvest.py and sensitivity_public.py take them
POST = ["--runs", "scripts/paper/post_runs.json", "--out", "data/eval/paper/post"]


# (what the paper prints, how to compute it): the Holm decisions and the largest adjusted p
HOLM = [
    ("Holm over C1-C11: rejected at 5%", "11 of 11", "rejected"),
    ("Holm: the largest adjusted p (C9)", "C9 2.3e-07", "largest"),
    ("Holm: the next (C4, its first 150 pairs)", "C4 1.9e-14", "second"),
]
# Foul Play's own decision seconds (median / 90th percentile)
OPPONENT = [
    ("C1, Foul Play at 1 s", "2.4 s (2.46 s)", "harvest", "C1", 1, 2),
    ("C4, Foul Play at 7 s, 150 pairs", "16.6 s (17.0 s)", "harvest", "C4", 1, 1),
    ("C4, Foul Play at 7 s, 300 pairs", "16.6 s (17.1 s)", "log", "checked/C4-300.jsonl", 1, 1),
]


def pct(x: float) -> set[str]:
    """A share (the scripts print 4 digits) in percent to one decimal: both roundings of a value
    whose last digit is 5 (half up, 0.5515: 55.2; the float's, 0.7615: 76.1), since the paper's
    numbers were printed by both."""
    d = decimal.Decimal(repr(x)) * 100
    return {str(d.quantize(decimal.Decimal("0.1"), decimal.ROUND_HALF_UP)), f"{100 * x:.1f}"}


def matches(printed: str, values: list[float]) -> tuple[bool, str]:
    """Whether the printed "s% [lo, hi]" is the values to the printed digit; the recomputed text."""
    nums = re.findall(r"-?\d+\.\d", printed)
    cands = [pct(v) for v in values]
    ok = len(nums) == len(cands) and all(n in c for n, c in zip(nums, cands, strict=True))
    shown = [n if n in c else min(c) for n, c in zip(nums, cands, strict=False)]
    sign = "%" if "%" in printed else ""
    return ok, f"{shown[0]}{sign} [{shown[1]}, {shown[2]}]" if len(shown) == 3 else str(values)


def run(cmd: list[str]) -> dict:
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, check=True)
    out = p.stdout.strip()
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return json.loads(out.splitlines()[-1])


def compute(kind: str, run_name: str) -> tuple[list[str], float, list[float]]:
    py = [sys.executable]
    post = POST if kind.endswith("-post") else []
    kind = kind.removesuffix("-post")
    if kind == "harvest":
        cmd = [*py, "scripts/paper/harvest.py", run_name, *post, "--json"]
        r = run(cmd)["result"]
        return cmd, r["score"], r["interval"]
    if kind == "pooled":
        logs = sorted(
            str(p.relative_to(ROOT))
            for d in sorted(PAPER.glob(f"{run_name}*"))
            if d.name == run_name or d.name.startswith(f"{run_name}-r")
            for p in d.glob("*.jsonl")
            if not p.name.endswith(".players.jsonl")
        )
        cmd = [*py, "scripts/paper/paper_results.py", "--pairs", "300", "--group", "fair_test",
               *logs, "--json"]  # fmt: skip
        r = run(cmd)["result"]
        return cmd, r["score"], r["interval"]
    cmd = [*py, "scripts/public/sensitivity_public.py", run_name, *post]
    r = run(cmd)["weighted"]
    return cmd, r["score"], r["bootstrap95"]


def holm() -> tuple[list[str], dict]:
    cmd = [sys.executable, "scripts/paper/holm.py", "--json"]
    rows = run(cmd)
    done = sorted((r["holm_p"], c) for c, r in rows.items() if r.get("holm_p") is not None)
    got = {"rejected": f"{sum(bool(r.get('rejected')) for r in rows.values())} of {len(rows)}",
           "largest": f"{done[-1][1]} {done[-1][0]:.1e}" if done else "-",
           "second": f"{done[-2][1]} {done[-2][0]:.1e}" if len(done) > 1 else "-"}  # fmt: skip
    return cmd, got


def opponent(kind: str, name: str, med: int, p90: int) -> tuple[list[str], str]:
    if kind == "harvest":
        cmd = [sys.executable, "scripts/paper/harvest.py", name, "--json"]
    else:
        cmd = [
            sys.executable,
            "scripts/paper/paper_results.py",
            f"data/eval/paper/{name}",
            "--json",
        ]
    s = run(cmd).get("opponent_decisions", {}).get("seconds") or {}
    if not s:
        return cmd, "no decision times"
    return cmd, f"{s['median']:.{med}f} s ({s['p90']:.{p90}f} s)"


def show(ok: bool, label: str, printed: str, got: str, cmd: list[str]) -> None:
    shown = " ".join(c if c != sys.executable else "python" for c in cmd)
    if len(shown) > 110:
        shown = shown[:107] + "..."
    print(f"{'ok  ' if ok else 'DIFF'} {label}: paper {printed}, recomputed {got}\n     {shown}")


def main() -> int:
    bad = 0
    n = len(HEADLINE) + len(HOLM) + len(OPPONENT)
    for label, printed, kind, name in HEADLINE:
        cmd, score, (lo, hi) = compute(kind, name)
        ok, got = matches(printed, [score, lo, hi])
        bad += not ok
        show(ok, label, printed, got, cmd)
    cmd, got = holm()
    for label, printed, key in HOLM:
        ok = got[key] == printed
        bad += not ok
        show(ok, label, printed, got[key], cmd)
    for label, printed, kind, name, med, p90 in OPPONENT:
        cmd, got = opponent(kind, name, med, p90)
        ok = got == printed
        bad += not ok
        show(ok, label, printed, got, cmd)
    print(f"headline numbers: {n - bad} of {n} match")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
