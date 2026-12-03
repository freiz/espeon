"""The variant tests' pools (#59): a seed's variants and the seed itself on the same card
opponents (one game per cell, interleaved: a partial run covers every team) -- a target group
per variant and a general group of 60 (the screens' stratified mix).

  python scripts/team_selection/vtest_pairs.py <seed> [--all]
      the pipeline's test (pools/vtest_<seed>): per accepted variant (--all: the critic's rejected
      ones too) its target group "target:<id>" -- card opponents with its target_tag (or of that
      stratum) or one of its target_species, not in the seed's screens nor the general group, up
      to 60 -- and the general group (random.Random(5): stall 12, burn 5, other 43). The target
      picks and the cells' order: random.Random(crc32(seed) % 1000). (The 2026-11 run seeded it
      with hash(seed) % 1000 under a random PYTHONHASHSEED: its picks and order cannot be redone;
      the games played are in the record. Targets of <= 60 opponents and the general group are
      the same.)
  python scripts/team_selection/vtest_pairs.py --pilot [--name vtest1]
      the pilot (2026-11-12): four seeds' valid variants, targets fixed by hand (team_021: stall,
      team_018: hazard stack, team_001: sun, team_007: Kyurem), groups "target" / "general".
  then: PYTHONHASHSEED=0 scripts/eval/eval_pairs.py g_ma g_mb --pool data/derived/teams/pools/<name>
        --fixed-sides --once ...; export.py games; vtest_report.py <seed> (or --pilot)

-> data/derived/teams/pools/<name>/ (meta rows: team, seed, group, opponent, tags, stratum, weight).
"""

import argparse
import random
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import POOLS, add_dir, card, games, seeds, variants, write_pairs  # noqa: E402

PILOT_TARGETS = {"team_021": lambda o, sp: o["stratum"] == "stall", "team_018": lambda o, sp: "hazard stack" in o["tags"],
                 "team_001": lambda o, sp: "sun" in o["tags"], "team_007": lambda o, sp: "Kyurem" in sp}  # fmt: skip


def _row(tid, seed, group, j, o) -> dict:
    return {
        "team": tid,
        "seed": seed,
        "group": group,
        "opp": j,
        "tags": o["tags"],
        "stratum": o["stratum"],
        "weight": o["weight"],
    }


def build_seed(d: Path, seed: str, every: bool = False) -> tuple[list, dict]:
    from alpha_poke.selfplay.teams import species_names

    opp = card(d)["opponents"]
    species = {j: {s.lower() for s in species_names(o["export"])} for j, o in enumerate(opp)}
    seen = {r["opp"] for r in games(d, {"screen1", "screen2"}) if r["team"] == seed}
    rng = random.Random(zlib.crc32(seed.encode()) % 1000)

    def pick(js, n):
        js = sorted(js)
        rng.shuffle(js)
        return js[:n]

    g = random.Random(5)
    general = []
    for st, n in (("stall", 12), ("burn", 5), ("other", 43)):
        js = [j for j, o in enumerate(opp) if o["stratum"] == st]
        g.shuffle(js)
        general += js[:n]
    vs = [r for r in variants(d) if r["seed"] == seed and r["valid"] and (r["accepted"] or every)]
    if not vs:
        raise SystemExit(f"{seed}: no variant to test")
    seed_text = next(t["export"] for t in seeds(d)["teams"] if t["file"] == seed)
    teams = [(seed, seed_text)] + [(r["id"], r["team"]) for r in vs]
    groups = {"general": general}
    for r in vs:
        tag = (r.get("target_tag") or "").strip().lower()
        sp = {s.lower() for s in r.get("target_species") or []}
        hits = [j for j, o in enumerate(opp) if j not in seen and j not in general and
                ((tag and (tag in [t.lower() for t in o["tags"]] or tag == o["stratum"])) or (sp and sp & species[j]))]  # fmt: skip
        if hits:
            groups[f"target:{r['id']}"] = pick(hits, 60)
    cells = [(tid, grp, j, text) for grp, js in groups.items() for j in js for tid, text in teams]
    rng.shuffle(cells)
    pairs = [(text, opp[j]["export"]) for _, _, j, text in cells]
    rows = [_row(tid, seed, grp, j, opp[j]) for tid, grp, j, _ in cells]
    print({k: len(v) for k, v in groups.items()})
    return pairs, {"kind": "card_pairs", "pairs": len(rows), "rows": rows}


def build_pilot(d: Path) -> tuple[list, dict]:
    from alpha_poke.selfplay.teams import species_names

    opp = card(d)["opponents"]
    reg = variants(d)
    texts = {t["file"]: t["export"] for t in seeds(d)["teams"]}
    rng = random.Random(5)

    def pick(js, n):
        js = list(js)
        rng.shuffle(js)
        return js[:n]

    general = (pick([j for j, o in enumerate(opp) if o["stratum"] == "stall"], 12) + pick([j for j, o in enumerate(opp) if o["stratum"] == "burn"], 5)
               + pick([j for j, o in enumerate(opp) if o["stratum"] == "other"], 43))  # fmt: skip
    cells = []
    for seed, test in PILOT_TARGETS.items():
        tgt = pick(
            [
                j
                for j, o in enumerate(opp)
                if test(o, species_names(o["export"])) and j not in general
            ],
            60,
        )
        teams = [(seed, texts[seed])] + [
            (r["id"], r["team"]) for r in reg if r["seed"] == seed and r["valid"]
        ]
        for group, js in (("target", tgt), ("general", general)):
            for j in js:
                for tid, text in teams:
                    cells.append((tid, seed, group, j, text))
        print(seed, "target", len(tgt), "teams", [t for t, _ in teams])
    rng.shuffle(cells)
    pairs = [(text, opp[j]["export"]) for _, _, _, j, text in cells]
    rows = [_row(tid, seed, group, j, opp[j]) for tid, seed, group, j, _ in cells]
    return pairs, {"kind": "card_pairs", "pairs": len(rows), "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("seed", nargs="?")
    ap.add_argument("--all", action="store_true", help="the critic's rejected variants too")
    ap.add_argument("--pilot", action="store_true")
    ap.add_argument("--name", help="the pool's name (default vtest_<seed>; --pilot: vtest1)")
    ap.add_argument(
        "--out", type=Path, help="the pool's directory (default data/derived/teams/pools/<name>)"
    )
    add_dir(ap)
    a = ap.parse_args()
    if not a.pilot and not a.seed:
        ap.error("a seed or --pilot")
    pairs, meta = build_pilot(a.dir) if a.pilot else build_seed(a.dir, a.seed, a.all)
    name = a.name or ("vtest1" if a.pilot else f"vtest_{a.seed}")
    print(write_pairs(a.out or POOLS / name, pairs, meta), len(pairs))


if __name__ == "__main__":
    main()
