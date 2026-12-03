"""The round robin's report (#59, 2026-11-13): each team's score over all its games, the
head-to-head matrix, Bradley-Terry strengths (selection.bradley_terry) -> rr_final.md and
rr_final.json (scores, strengths, Elo, head to head).

  python scripts/team_selection/rr_report.py [--dir teams/selection/2026-11] [--out <dir>]
"""

import argparse
import json
import math
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import add_dir, games, score  # noqa: E402

from alpha_poke.teams import selection as S  # noqa: E402

STAGE = "rr_final"


def compute(d: Path, stage: str = STAGE) -> dict:
    rows = games(d, {stage})
    # (the teams in the pool's order: its first pairs are the first team against each other)
    teams = list(
        dict.fromkeys(
            t
            for r in sorted(rows, key=lambda r: (r["pair"], r["game"]))
            for t in (r["team"], r["opp"])
        )
    )
    pts, n, h2h = S.round_robin((r["team"], r["opp"], score(r)) for r in rows)
    st = S.bradley_terry(h2h, teams)
    order = sorted(teams, key=lambda t: -st[t])
    return {"stage": stage, "teams": teams, "order": order,
            "score": {t: pts[t] / max(1, n[t]) for t in order}, "games": {t: n[t] for t in order},
            "bt_strength": {t: st[t] for t in order}, "bt_elo": {t: 400 * math.log10(st[t]) for t in order},
            "h2h": {a: {b: h2h[(a, b)] for b in order if b != a and (a, b) in h2h} for a in order}}  # fmt: skip


def render(res: dict) -> str:
    order = res["order"]
    lines = ["| # | team | score | games | BT Elo |", "|---|---|---|---|---|"]
    for i, t in enumerate(order, 1):
        m, k = res["score"][t], res["games"][t]
        lines.append(
            f"| {i} | {t} | {m:.1%} +- {1.96 * math.sqrt(m * (1 - m) / max(1, k)):.1%} | {k} | {res['bt_elo'][t]:+.0f} |"
        )
    lines.append("\nhead to head (row's score vs column):\n\n| | " + " | ".join(t[-6:] for t in order) + " |\n"
                 + "|---" * (len(order) + 1) + "|")  # fmt: skip
    for a in order:
        cells = []
        for b in order:
            x = res["h2h"][a].get(b, [0.0, 0])
            cells.append("-" if a == b else f"{x[0] / max(1, x[1]):.0%}")
        lines.append(f"| {a} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    add_dir(ap)
    ap.add_argument("--out", type=Path, help="where to write (default: --dir)")
    a = ap.parse_args()
    out_dir = a.out or a.dir
    out_dir.mkdir(parents=True, exist_ok=True)
    res = compute(a.dir)
    md = render(res)
    (out_dir / "rr_final.md").write_text(md, encoding="utf-8")
    (out_dir / "rr_final.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(md, end="")


if __name__ == "__main__":
    main()
