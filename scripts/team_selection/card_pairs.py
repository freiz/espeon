"""A full score card's pool (#59): each team of a pool directory (team_*.txt) x every card
opponent, team-major. The 2026-11 run used it for the then-current six (card6: the previous pool,
now teams/pools/ladder_robust_20261109; their names map to the seeds' by selection.CARD6_NAMES).

  python scripts/team_selection/card_pairs.py teams/pools/ladder_robust_20261109 card6
  then: PYTHONHASHSEED=0 scripts/eval/eval_pairs.py g_ma g_mb --pool data/derived/teams/pools/card6
        --fixed-sides --once ...

-> data/derived/teams/pools/<name>/ (meta rows: team, opponent, tags, stratum, weight).
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import CARD_POOL, POOLS, add_dir, card, write_pairs  # noqa: E402


def build(d: Path, src: Path) -> tuple[list, dict]:
    opps = card(d)["opponents"]
    teams = sorted(src.glob("team_*.txt")) or sorted(src.glob("*.txt"))
    pairs, rows = [], []
    for t in teams:
        text = t.read_text(encoding="utf-8")
        for j, o in enumerate(opps):
            pairs.append((text, o["export"]))
            rows.append(
                {
                    "team": t.stem,
                    "opp": j,
                    "tags": o["tags"],
                    "stratum": o["stratum"],
                    "weight": o["weight"],
                }
            )
    return pairs, {
        "kind": "card_pairs",
        "teams_from": str(src),
        "card": CARD_POOL,
        "pairs": len(rows),
        "rows": rows,
    }


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("teams", type=Path, help="a directory of team_*.txt")
    ap.add_argument("name")
    ap.add_argument(
        "--out", type=Path, help="the pool's directory (default data/derived/teams/pools/<name>)"
    )
    add_dir(ap)
    a = ap.parse_args()
    pairs, meta = build(a.dir, a.teams)
    print(write_pairs(a.out or POOLS / a.name, pairs, meta), len(pairs))


if __name__ == "__main__":
    main()
