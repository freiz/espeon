"""Every seed with its source (where a strong player's build came from; no player names or
forum titles), tags, screen result (both screens' games, weighted) and stage -> <dir>/seeds.md.

  python scripts/team_selection/seeds_table.py [--dir teams/selection/2026-11] [--out <dir>]
"""

import argparse
import collections
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import add_dir, card, games, read_json, score, seeds  # noqa: E402

# the then-current pool's teams (teams/pools/ladder_robust_20261109) and where they came from
ORIGIN = {"team_00": "ladder composition (1600+, 146 games / 13 players, win 67%, +14% over ratings; sets from replays)",
          "team_01": "ladder composition (1600+, 63 games / 7 players, win 71%, +22% over ratings; sets from replays)",
          "team_02": "forum RMT (peak 1800), 2025-01", "team_03": "ladder composition (sets from replays, ladder win ~51%)",
          "team_04": "forum RMT (peak 1980), 2025-06; stage 1 #1 by the matchup model",
          "team_05": "forum RMT (peak #47 on the ladder), 2025-12; added 2026-11-09"}  # fmt: skip


def source(t: dict) -> str:
    p, s = t["provenance"], t["source"]
    if s == "forum":
        return f"forum: {'/'.join(p.get('sources', []))}, {p.get('date', '')}"
    if s == "ladder_top":
        return f"ladder composition: {p['games']} games by {p['players']} players, mean rating {p['mean_rating']}, win {p['win']:.0%} (+{p['margin']:.0%} over ratings)"
    if s == "top_player":
        return f"a top player's (max {p['max_rating']}), {p['wins']}/{p['games']} games, last {p['last']}"
    if s == "earlier":
        return f"earlier candidate ({p.get('pool')}), stage-2 score {p.get('stage2')} on {p.get('stage2_date')}"
    if s == "current":
        return f"current {p.get('pool')}: {ORIGIN.get(p.get('pool', '').split('/')[-1], '')}"
    return json.dumps(p)[:120]


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    add_dir(ap)
    ap.add_argument("--out", type=Path, help="where to write (default: --dir)")
    a = ap.parse_args()
    w = [o["weight"] for o in card(a.dir)["opponents"]]
    tags = read_json(a.dir / "seed_tags.json")
    stg = read_json(a.dir / "stages.json") if (a.dir / "stages.json").exists() else {}
    res = collections.defaultdict(list)
    for r in games(a.dir, {"screen1", "screen2"}):
        res[r["team"]].append((score(r), w[r["opp"]]))
    rows = []
    for t in seeds(a.dir)["teams"]:
        xs = res.get(t["file"], [])
        sc = sum(s * x for s, x in xs) / sum(x for _, x in xs) if xs else None
        rows.append(
            (sc or 0, t["file"], t["source"], source(t), t["team"], tags[t["file"]], len(xs))
        )
    rows.sort(key=lambda r: -r[0])
    md = ["# Seed teams (#59, 2026-11-12)\n", "| seed | stage | source | where from | style / features | screen (games) | team |",
          "|---|---|---|---|---|---|---|"]  # fmt: skip
    for sc, f, s, where, team, tg, n in rows:
        st = stg.get(f, {})
        stage = (
            "card"
            if "card" in st
            else ("cut at screen2" if st.get("screen2") == "cut" else "cut at screen1")
        )
        feats = " / " + ", ".join(tg["features"]) if tg["features"] else ""
        md.append(
            f"| {f} | {stage} | {s} | {where} | {tg['style']}{feats} | {sc:.1%} ({n}) | {team.replace('|', ' / ')} |"
        )
    p = (a.out or a.dir) / "seeds.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("\n".join(md) + "\n", encoding="utf-8")
    print("\n".join(md[:13]))
    print(collections.Counter(r[2] for r in rows))


if __name__ == "__main__":
    main()
