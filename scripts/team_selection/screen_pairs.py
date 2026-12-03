"""The screens' pools (#59): candidate teams x a fixed stratified subset of the card's opponents
(the same for every team: paired), interleaved opponent-major so a partial run covers every team
alike; one game per cell, our bot on both sides.

  round 1: every seed x 60 opponents (stall 12, burn 5, other 43; random.Random(0))
  round 2: screen 1's survivors (score >= 57.5%, or one of the then-current six) x 100 more
           opponents, none of round 1's (stall 20, burn 8, other 72; random.Random(1))

  python scripts/team_selection/screen_pairs.py 1 [--name screen1] [--skip team_000,...]
  python scripts/team_selection/screen_pairs.py 2 [--name screen2]
  then: PYTHONHASHSEED=0 scripts/eval/eval_pairs.py g_ma g_mb --pool data/derived/teams/pools/<name>
        --fixed-sides --once ...; export.py games; card_report.py screen1,screen2

-> data/derived/teams/pools/<name>/ (pair_a the candidate, pair_b the opponent; meta rows: team,
opponent index, its tags, stratum and natural weight).
"""

import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import CARD_POOL, POOLS, add_dir, card, games, score, seeds, write_pairs  # noqa: E402

from alpha_poke.teams import selection as S  # noqa: E402

ROUNDS = {1: {"n": (12, 5, 43), "seed": 0}, 2: {"n": (20, 8, 72), "seed": 1}}


def pick_opponents(
    opps: list[dict], n: tuple[int, int, int], rng: random.Random, exclude=()
) -> list[int]:
    out = []
    for st, k in zip(("stall", "burn", "other"), n, strict=True):
        js = [j for j, o in enumerate(opps) if o["stratum"] == st and j not in exclude]
        rng.shuffle(js)
        out += js[:k]
    rng.shuffle(out)
    return out


def build(d: Path, rnd: int, n=None, seed=None, skip=()) -> tuple[list, dict]:
    cm = card(d)
    opps = cm["opponents"]
    texts = {t["file"]: t["export"] for t in seeds(d)["teams"]}
    rng = random.Random(ROUNDS[rnd]["seed"] if seed is None else seed)
    meta = {"kind": "card_pairs", "teams_from": f"{d.name}/seeds.json", "card": CARD_POOL}
    if rnd == 1:
        teams = [t for t in sorted(texts) if t not in skip]
        used = set()
    else:
        w = [o["weight"] for o in opps]
        xs = {}
        for r in games(d, {"screen1"}):
            xs.setdefault(r["team"], []).append((score(r), w[r["opp"]]))
        ov = {t: S.weighted_score(v)[0] for t, v in xs.items()}
        current = {t["file"] for t in seeds(d)["teams"] if t["source"] == "current"}
        teams = S.screen1_keep(ov, current)
        used = {r["opp"] for r in games(d, {"screen1"})}
        meta["round1_overall"] = ov
        print(len(teams), "teams:", teams)
    js = pick_opponents(opps, n or ROUNDS[rnd]["n"], rng, used)
    pairs, rows = [], []
    for j in js:
        for t in teams:
            pairs.append((texts[t], opps[j]["export"]))
            o = opps[j]
            rows.append(
                {
                    "team": t,
                    "opp": j,
                    "tags": o["tags"],
                    "stratum": o["stratum"],
                    "weight": o["weight"],
                }
            )
    meta |= {"opps": js, "pairs": len(rows), "rows": rows}
    return pairs, meta


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("round", type=int, choices=[1, 2])
    ap.add_argument("--name", help="the pool's name (default screen<round>)")
    ap.add_argument("--n-stall", type=int)
    ap.add_argument("--n-burn", type=int)
    ap.add_argument("--n-other", type=int)
    ap.add_argument(
        "--seed", type=int, help="the opponents' random seed (default: round 1: 0, round 2: 1)"
    )
    ap.add_argument("--skip", default="", help="round 1: seeds left out")
    ap.add_argument(
        "--out", type=Path, help="the pool's directory (default data/derived/teams/pools/<name>)"
    )
    add_dir(ap)
    a = ap.parse_args()
    n = None
    if a.n_stall is not None or a.n_burn is not None or a.n_other is not None:
        d = ROUNDS[a.round]["n"]
        n = (a.n_stall if a.n_stall is not None else d[0], a.n_burn if a.n_burn is not None else d[1],
             a.n_other if a.n_other is not None else d[2])  # fmt: skip
    pairs, meta = build(a.dir, a.round, n, a.seed, set(a.skip.split(",")) - {""})
    out = write_pairs(a.out or POOLS / (a.name or f"screen{a.round}"), pairs, meta)
    print(out, len(meta["opps"]), "opponents,", len(pairs), "pairs")


if __name__ == "__main__":
    main()
