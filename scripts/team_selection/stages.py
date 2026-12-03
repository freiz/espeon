"""Each candidate's path through the selection (#59, the user 2026-11-12: mark every stage) ->
<dir>/stages.json, from the record's games and registry by the rules of
alpha_poke.teams.selection:

  screen1   43 seeds x 60 games: cut below 57.5% (the then-current pool's six go on regardless)
  screen2   31 x 100 more (160): cut if score + 1 SE < the 6th's score
  agents    the builder / critic agents: variants proposed, accepted by the critic's rule or not
  vtest     variants vs their seed (target + general): pass if target > 0 and general not clearly
            worse
  card      the full 400-team card: screen 2's seeds + the variants that passed whose seed did
            (and the user's exceptions below)

  python scripts/team_selection/stages.py [--dir teams/selection/2026-11] [--out <dir>]
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import add_dir, card, games, score, seeds, variants  # noqa: E402

from alpha_poke.teams import selection as S  # noqa: E402

# the user's decisions (2026-11-12): variants of cut seeds kept for the card
EXCEPTIONS = {"team_036_1": "seed cut (67.8%) but the variant tested +12 / +13; kept by the user",
              "team_025_1": "seed cut (67.1%) but the variant tested +24 / +8; kept by the user"}  # fmt: skip


def screen_scores(d: Path, stages) -> dict[str, tuple[float, float]]:
    """team -> (weighted score, SE) over the given screens (the card pool's natural weights)."""
    w = [o["weight"] for o in card(d)["opponents"]]
    xs = {}
    for r in games(d, set(stages)):
        xs.setdefault(r["team"], []).append((score(r), w[r["opp"]]))
    return {t: S.weighted_score(v) for t, v in xs.items()}


def compute(d: Path) -> dict:
    current = {t["file"] for t in seeds(d)["teams"] if t["source"] == "current"}
    s1 = screen_scores(d, ["screen1"])
    kept1 = S.screen1_keep({t: v[0] for t, v in s1.items()}, current)
    both = screen_scores(d, ["screen1", "screen2"])
    played2 = {r["team"] for r in games(d, {"screen2"})}
    assert set(kept1) == played2, "screen 2 was played by other teams than the rule keeps"
    kept2 = S.screen2_keep({t: both[t] for t in kept1})
    reg = variants(d)
    card_in = set(S.card_entrants(kept2, reg, EXCEPTIONS))
    out = {}
    for f in sorted(s1):
        st = {"screen1": "pass" if f in kept1 else "cut"}
        if f in kept1:
            st["screen2"] = "pass" if f in card_in else "cut"
        if f in card_in:
            st["card"] = "in"
        out[f] = st
    for r in reg:
        res = r.get("results") or {}
        t, g = res.get("target") or {}, res.get("general") or {}
        st = {"agents": "accepted" if r["accepted"] else "rejected by the critic"}
        if r["accepted"] and t:
            ok = S.vtest_pass(res)
            st["vtest"] = (
                f"{'pass' if ok else 'fail'} (target {t.get('diff'):+.0%}, general {g.get('diff'):+.0%})"
            )
        if r["id"] in card_in:
            st["card"] = "in" + (f" -- {EXCEPTIONS[r['id']]}" if r["id"] in EXCEPTIONS else "")
        out[r["id"]] = st
    return out


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    add_dir(ap)
    ap.add_argument("--out", type=Path, help="where to write (default: --dir)")
    a = ap.parse_args()
    out = compute(a.dir)
    p = (a.out or a.dir) / "stages.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(len(out), "teams;", sum("card" in v for v in out.values()), "in the full card")


if __name__ == "__main__":
    main()
