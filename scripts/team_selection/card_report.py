"""A card-type report from the record's games (#59): per team the weighted score (each card
opponent at its natural weight) +- 1.96 SE, by stratum (stall / burn / other) and by tag (score /
games), with the seed's source, its unanswered threats and members; sorted by score.

  python scripts/team_selection/card_report.py screen1,screen2 [--teams-of screen2]
      the screens combined (2026-11: screen 2's 31 teams over 160 games each)
  python scripts/team_selection/card_report.py card6
      any card-type stages (their games pooled per team)
"""

import argparse
import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import add_dir, card, games, score, seeds, variants  # noqa: E402

from alpha_poke.teams import selection as S  # noqa: E402

TAGS = [
    "hyper offense",
    "bulky offense",
    "balance",
    "hazard stack",
    "sun",
    "rain",
    "volt-turn",
    "screens",
]


def report(d: Path, stages: list[str], teams_of: str | None = None) -> list[str]:
    opp = card(d)["opponents"]
    info = {t["file"]: t for t in seeds(d)["teams"]}
    info |= {
        r["id"]: {"source": "variant", "team": "", "metrics": {"detail": {}}} for r in variants(d)
    }
    res = collections.defaultdict(list)
    for r in games(d, set(stages)):
        res[r["team"]].append((score(r), opp[r["opp"]], r["turns"]))
    keep = {r["team"] for r in games(d, {teams_of})} if teams_of else set(res)
    out = []
    for t in keep:
        xs = res[t]
        ov, se = S.weighted_score([(s, o["weight"]) for s, o, _ in xs])

        def f(sel, xs=xs):
            v = [s for s, o, _ in xs if sel(o)]
            return f"{sum(v) / len(v):.0%}/{len(v)}" if v else "-"

        i = info.get(t, {"source": "?", "team": "", "metrics": {"detail": {}}})
        out.append((ov, se, t, len(xs), f(lambda o: o["stratum"] == "stall"), f(lambda o: o["stratum"] == "burn"),
                    [f(lambda o, g=g: g in o["tags"]) for g in TAGS], i["source"], i["team"],
                    i["metrics"]["detail"].get("unanswered") or []))  # fmt: skip
    out.sort(key=lambda x: -x[0])
    lines = [f"{'#':>2} {'team':<10} {'source':<11} {'n':>4} {'overall':>12} {'stall':>8} {'burn':>7} | "
             + " ".join(f"{g[:8]:>8}" for g in TAGS) + "  unanswered | members"]  # fmt: skip
    for k, (ov, se, t, n, st, bu, tg, src, team, un) in enumerate(out, 1):
        lines.append(f"{k:>2} {t:<10} {src[:11]:<11} {n:>4} {ov:5.1%}+-{1.96 * se:4.1%} {st:>8} {bu:>7} | "
                     + " ".join(f"{x:>8}" for x in tg) + f"  {','.join(un) or '-':<10} | {team}")  # fmt: skip
    return lines


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("stages", help="comma-separated stages")
    ap.add_argument("--teams-of", help="only the teams that played this stage")
    add_dir(ap)
    a = ap.parse_args()
    print("\n".join(report(a.dir, a.stages.split(","), a.teams_of)))


if __name__ == "__main__":
    main()
