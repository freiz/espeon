"""The registered manual check of failure classes, applied at analysis (registry 2026-11-22): the
harness's classifier is a heuristic, the counts reported are after the manual check. The
protocol's code stays frozen (paper_queue's guard), so a reclassification is not written into
the run's log: this writes a checked copy, data/eval/paper/checked/<run>.jsonl, from the log and
scripts/paper/manual_checks.json (tracked), and paper_results.py reads that copy.

  uv run python scripts/paper/manual_checks.py data/eval/paper/C1/<log>.jsonl
  uv run python scripts/paper/paper_results.py data/eval/paper/checked/C1.jsonl

manual_checks.json: {"checks": [{"run": "C1", "pair": 35, "game": 0, "end": "agent",
"agent_failure": "b", "reason": "...", "registry": "<the dated entry>"}]}. Each check changes the
game's last attempt (the one paper_results scores) and keeps the harness's class as
"end_harness"; a check that matches no game is an error.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHECKS = ROOT / "scripts" / "paper" / "manual_checks.json"
OUT = ROOT / "data" / "eval" / "paper" / "checked"


def apply(rows: list[dict], checks: list[dict]) -> tuple[list[dict], int]:
    """The rows with each check applied to its game's last attempt; the number applied."""
    last = {}
    for i, r in enumerate(rows):
        if "game" in r:
            last[(r["pair"], r["game"])] = i
    out = [dict(r) for r in rows]
    for c in checks:
        i = last.get((c["pair"], c["game"]))
        if i is None:
            raise SystemExit(f"no game pair {c['pair']} game {c['game']} in the log")
        r = out[i]
        r["end_harness"] = r.get("end")
        r["end"] = c["end"]
        if c["end"] == "agent":
            r["agent_failure"] = c["agent_failure"]
        r["manual_check"] = c["reason"]
    return out, len(checks)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("log")
    ap.add_argument("--checks", default=str(CHECKS))
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    log = Path(a.log)
    run = log.parent.name
    checks = [c for c in json.loads(Path(a.checks).read_text(encoding="utf-8"))["checks"]
              if c["run"] == run]  # fmt: skip
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]
    out_rows, n = apply(rows, checks)
    out = Path(a.out) if a.out else OUT / f"{run}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("".join(json.dumps(r) + "\n" for r in out_rows), encoding="utf-8")
    for suffix in (".meta.json", ".players.jsonl"):  # (paper_results reads them beside the log)
        src = log.with_name(log.name[: -len(".jsonl")] + suffix)
        if src.exists():
            out.with_name(out.name[: -len(".jsonl")] + suffix).write_bytes(src.read_bytes())
    print(f"{run}: {n} manual check(s) applied -> {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
