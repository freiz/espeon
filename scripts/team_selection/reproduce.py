"""Recompute the 2026-11 selection's results from its record alone (teams/selection/2026-11:
games.csv.gz, card_opponents.json.gz, seeds.json, variants.jsonl) with the current code and
compare them with the files written at the time:

  stages.json      the screens' cuts, the variant tests' verdicts, the card's entrants
  results.json     the variant tests (paired differences)
  rank_card.json   the score card: every number per team and mode (overall, SE, worst tag,
                   score(0), score(0.15), vetoes, raw and shrunk tag scores), families, overlaps;
                   the "tags" labels separately (they follow the current archetype tagger)
  rr_final.md      the round robin's table and Bradley-Terry Elo

  python scripts/team_selection/reproduce.py [--dir teams/selection/2026-11]
Exit status 1 on any numeric difference.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import rank_card  # noqa: E402
import rr_report  # noqa: E402
import stages  # noqa: E402
import vtest_report  # noqa: E402
from common import add_dir, read_json  # noqa: E402

VTESTS = [
    "team_019",
    "team_023",
    "team_024",
    "team_025",
    "team_026",
    "team_028",
    "team_029",
    "team_036",
]


def check(name: str, ok: bool, detail: str = "") -> bool:
    print(f"{'OK  ' if ok else 'DIFF'} {name}{': ' + detail if detail else ''}")
    return ok


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    add_dir(ap)
    a = ap.parse_args()
    d = a.dir
    good = True
    good &= check("stages.json", stages.compute(d) == read_json(d / "stages.json"))
    res = vtest_report.report_pilot(d)
    for s in VTESTS:
        res |= vtest_report.report_seed(d, s, f"vtest_{s}")
    good &= check("results.json", res == read_json(d / "results.json"), f"{len(res)} variants")
    new, old = rank_card.compute(d), read_json(d / "rank_card.json")
    for k in ("mix", "1700", "families", "overlap4"):
        good &= check(f"rank_card.json {k}", new[k] == old[k])
    labels = [
        f"{t}: {old['tags'][t]} -> {new['tags'][t]}"
        for t in new["tags"]
        if new["tags"][t] != old["tags"][t]
    ]
    check("rank_card.json tags (labels only)", not labels, "; ".join(labels))
    m = new["mix"]["teams"]
    print("     rank by score_eps15:", ", ".join(sorted(m, key=lambda t: -m[t]["score_eps15"])[:6]))
    good &= check(
        "rr_final.md",
        rr_report.render(rr_report.compute(d)) == (d / "rr_final.md").read_text(encoding="utf-8"),
    )
    if (d / "rr_final.json").exists():
        good &= check(
            "rr_final.json",
            json.loads(json.dumps(rr_report.compute(d))) == read_json(d / "rr_final.json"),
        )
    sys.exit(0 if good else 1)


if __name__ == "__main__":
    main()
