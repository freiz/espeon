"""The full card's remaining games (#59): every card team (stages.json's "card") x all card
opponents, minus the cells already played at the same settings (the screens, the variant tests,
card6: the record's games before the card); interleaved (random.Random(11)).

  python scripts/team_selection/card_final_pairs.py [--name card_final]
  then: PYTHONHASHSEED=0 scripts/eval/eval_pairs.py g_ma g_mb --pool data/derived/teams/pools/card_final
        --fixed-sides --once ...; export.py games; rank_card.py

-> data/derived/teams/pools/<name>/ (meta rows: team, opponent, tags, stratum, weight, rating).
"""

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import POOLS, add_dir, card, games, read_json, team_texts, write_pairs  # noqa: E402

LATER = {"card_final", "rr_final"}  # (stages played after this one: not counted as played before)


def build(d: Path, name: str = "card_final") -> tuple[list, dict]:
    stg = read_json(d / "stages.json")
    teams = [t for t, v in stg.items() if "card" in v]
    text = team_texts(d)
    played = {(r["team"], r["opp"]) for r in games(d) if r["stage"] not in LATER | {name}}
    opps = card(d)["opponents"]
    cells = [(t, j) for t in teams for j in range(len(opps)) if (t, j) not in played]
    random.Random(11).shuffle(cells)
    pairs, rows = [], []
    for t, j in cells:
        o = opps[j]
        pairs.append((text[t], o["export"]))
        rows.append(
            {
                "team": t,
                "opp": j,
                "tags": o["tags"],
                "stratum": o["stratum"],
                "weight": o["weight"],
                "rating": o["rating"],
            }
        )
    reused = len(played & {(t, j) for t in teams for j in range(len(opps))})
    print(len(teams), "teams;", reused, "cells reused;", len(rows), "to play")
    return pairs, {"kind": "card_pairs", "pairs": len(rows), "rows": rows, "teams": teams}


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("--name", default="card_final")
    ap.add_argument(
        "--out", type=Path, help="the pool's directory (default data/derived/teams/pools/<name>)"
    )
    add_dir(ap)
    a = ap.parse_args()
    pairs, meta = build(a.dir, a.name)
    print(write_pairs(a.out or POOLS / a.name, pairs, meta))


if __name__ == "__main__":
    main()
