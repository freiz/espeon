"""The full score card's ranking (#59, 2026-11-12, the method agreed with the user; the
computations in alpha_poke.teams.selection):

- every card team's 400 cells (one game per card opponent) gathered from all the stages played at
  the same settings (screen1 / screen2 / vtest pools / card6 / card_final), a cell's games
  averaged;
- opponent weights = the mixture of our ladder opponents' rating bands (<1600 55%, 1600-1700 33%,
  >=1700 12%), and within a band its stall share from the high-rated replays (4% / 8% / 15%; burn
  4.5%; the rest in the pool's natural proportions); also ">= 1700 only" as a check;
- per-tag scores shrunk by empirical Bayes toward the team's own overall;
- score(eps) = (1 - eps) x expected + eps x the worst tag among those with >= 5% weight and >= 20
  games; eps = 0.15 (also 0);
- vetoes: a tag with >= 10% weight below 50% (shrunk), one with 5-10% below 40%;
- families: a seed and its variants; teams of different families sharing >= 4 members.

  python scripts/team_selection/rank_card.py [--dir teams/selection/2026-11] [--out <dir>]
  -> <out>/rank_card.json, rank_card.md (default: the record itself)
"""

import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import add_dir, card, games, read_json, score, team_texts, variants  # noqa: E402

from alpha_poke.teams import selection as S  # noqa: E402


def card_teams(d: Path) -> list[str]:
    return [t for t, v in read_json(d / "stages.json").items() if "card" in v]


def cells(d: Path, teams) -> dict[tuple[str, int], float]:
    """(team, opponent) -> the mean score of its games in every card-type stage."""
    got = collections.defaultdict(list)
    for r in games(d):
        if r["stage"] != "rr_final" and r["team"] in teams:
            got[(r["team"], r["opp"])].append(score(r))
    return {k: sum(v) / len(v) for k, v in got.items()}


def compute(d: Path) -> dict:
    from alpha_poke.selfplay.teams import species_names

    teams = card_teams(d)
    opp = card(d)["opponents"]
    sc = cells(d, set(teams))
    reg = {r["id"]: r for r in variants(d)}
    text = team_texts(d)
    seed_tags = read_json(d / "seed_tags.json")
    out = {mode: S.score_card(sc, opp, teams, mode) for mode in ("mix", "1700")}
    out["families"] = {t: S.family(t) for t in teams}
    out["overlap4"] = S.overlaps({t: set(species_names(text[t])) for t in teams})
    out["tags"] = {t: (reg[t]["tags"] if t in reg else seed_tags.get(t)) for t in teams}
    return json.loads(json.dumps(out))  # (tuples as lists, as the file has them)


def render(out: dict) -> str:
    m = out["mix"]["teams"]
    teams = list(m)
    order = sorted(teams, key=lambda t: -m[t]["score_eps15"])
    lines = ["| # | team | overall (mix) | worst tag (shrunk) | score eps 0.15 | rank eps 0 | rank >= 1700 | veto | style |",
             "|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
    r0 = {t: i + 1 for i, t in enumerate(sorted(teams, key=lambda t: -m[t]["score_eps0"]))}
    r17 = {
        t: i + 1
        for i, t in enumerate(sorted(teams, key=lambda t: -out["1700"]["teams"][t]["score_eps15"]))
    }
    for i, t in enumerate(order, 1):
        x, s = m[t], out["tags"][t] or {}
        lines.append(f"| {i} | {t} | {x['overall']:.1%} +- {1.96 * x['se']:.1%} ({x['n']}) | {x['worst_tag']} {x['worst']:.0%} | "
                     f"{x['score_eps15']:.1%} | {r0[t]} | {r17[t]} | {','.join(x['veto']) or '-'} | {s.get('style', '')} |")  # fmt: skip
    lines.append(
        f"\noverlap >= 4 members (different families): {[tuple(x) for x in out['overlap4']]}"
    )
    lines.append(f"tag weights (mix): {out['mix']['share']}")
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
    out = compute(a.dir)
    (out_dir / "rank_card.json").write_text(json.dumps(out, indent=1), encoding="utf-8")
    md = render(out)
    (out_dir / "rank_card.md").write_text(md, encoding="utf-8")
    print(md, end="")


if __name__ == "__main__":
    main()
