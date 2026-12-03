"""The variant tests' report (#59): each variant against its seed on the same opponents (one
game per cell, paired), in its target group (unweighted) and the general group (the card's
weights): scores, games, the mean paired difference and its 95% half-width
(selection.paired_stat) -> merged into <dir>/results.json (variant id -> its test), which
registry.py brings into the registry.

  python scripts/team_selection/vtest_report.py <seed>     # stage vtest_<seed> (the pipeline's)
  python scripts/team_selection/vtest_report.py --pilot    # stage vtest1: the pilot's four seeds,
                                                          # groups "target" / "general"
  [--dir teams/selection/2026-11] [--out <dir>] [--stage <name>]
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import add_dir, card, games, score  # noqa: E402

from alpha_poke.teams import selection as S  # noqa: E402

PILOT = "vtest1"


def scores(d: Path, stage: str) -> dict:
    w = [o["weight"] for o in card(d)["opponents"]]
    out = {}
    for r in games(d, {stage}):
        out[(r["team"], r["group"], r["opp"])] = (score(r), w[r["opp"]])
    return out


def report_seed(d: Path, seed: str, stage: str) -> dict[str, dict]:
    """A pipeline test: per variant its own target group "target:<id>" and the general group."""
    sc = scores(d, stage)
    out = {}
    for t in sorted({k[0] for k in sc}):
        if t == seed:
            continue
        out[t] = {"test": stage, "target": S.paired_stat(sc, t, seed, f"target:{t}", False),
                  "seed_target": S.paired_stat(sc, seed, seed, f"target:{t}", False),
                  "general": S.paired_stat(sc, t, seed, "general", True),
                  "seed_general": S.paired_stat(sc, seed, seed, "general", True)}  # fmt: skip
    return out


def report_pilot(d: Path, stage: str = PILOT) -> dict[str, dict]:
    """The pilot: every seed's variants share its "target" and "general" groups."""
    sc = scores(d, stage)
    out = {}
    for t in sorted({k[0] for k in sc}):
        seed = S.family(t)
        if t == seed:
            continue
        line = {}
        for g in ("target", "general"):
            x = S.paired_stat(sc, t, seed, g, g == "general")
            if x is not None:
                line[g] = x
        out[t] = {"test": stage, **line}
    return out


def show(res: dict[str, dict]) -> str:
    def f(x):
        return f"{x['score']:.0%}/{x['n']}" if x else "-"

    def fd(x):
        return f"{x['diff']:+.0%} +-{x['ci95']:.0%}" if x and x.get("diff") is not None else "-"

    out = []
    for t, r in res.items():
        out.append(f"{t:<14} target {f(r.get('target')):>8} (seed {f(r.get('seed_target')):>8}) {fd(r.get('target')):>14} | "
                   f"general {f(r.get('general')):>8} (seed {f(r.get('seed_general')):>8}) {fd(r.get('general')):>14}")  # fmt: skip
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("seed", nargs="?")
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--stage", help="default vtest_<seed> (--pilot: vtest1)")
    add_dir(ap)
    ap.add_argument("--out", type=Path, help="where results.json is (default: --dir)")
    a = ap.parse_args()
    if not a.pilot and not a.seed:
        ap.error("a seed or --pilot")
    res = (
        report_pilot(a.dir, a.stage or PILOT)
        if a.pilot
        else report_seed(a.dir, a.seed, a.stage or f"vtest_{a.seed}")
    )
    if not res:
        raise SystemExit("no games")
    p = (a.out or a.dir) / "results.json"
    allres = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    allres.update(res)
    p.write_text(json.dumps(allres, indent=1), encoding="utf-8")
    print(show(res))


if __name__ == "__main__":
    main()
