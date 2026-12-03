"""The round robin's pool (#59): every pair of the given teams, 20 team pairs each, the sides
alternated; played twice with the teams exchanged (eval_pairs.py's default) -> 40 games a
pairing. The 2026-11 run: the card's top 10 after family deduplication.

  python scripts/team_selection/rr_pairs.py team_007_1,team_026,team_011,team_018,team_024_2,team_012,team_001,team_042,team_033,team_040
  then: PYTHONHASHSEED=0 scripts/eval/eval_pairs.py g_ma g_mb --pool data/derived/teams/pools/rr_final ...;
        export.py games; rr_report.py

-> data/derived/teams/pools/<name>/ (meta rows: a, b).
"""

import argparse
import itertools
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import POOLS, add_dir, team_texts, write_pairs  # noqa: E402


def build(d: Path, teams: list[str], reps: int = 20) -> tuple[list, dict]:
    text = team_texts(d)
    pairs, rows = [], []
    for rep in range(reps):
        for a, b in itertools.combinations(teams, 2):
            x, y = (a, b) if rep % 2 == 0 else (b, a)
            pairs.append((text[x], text[y]))
            rows.append({"a": x, "b": y})
    return pairs, {"kind": "round_robin", "teams": teams, "pairs": len(rows), "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("teams", help="comma-separated team ids")
    ap.add_argument("--name", default="rr_final")
    ap.add_argument("--reps", type=int, default=20)
    ap.add_argument(
        "--out", type=Path, help="the pool's directory (default data/derived/teams/pools/<name>)"
    )
    add_dir(ap)
    a = ap.parse_args()
    teams = a.teams.split(",")
    pairs, meta = build(a.dir, teams, a.reps)
    print(
        write_pairs(a.out or POOLS / a.name, pairs, meta),
        len(teams),
        "teams,",
        len(pairs),
        "pairs,",
        2 * len(pairs),
        "games",
    )


if __name__ == "__main__":
    main()
