"""Foul Play's species check (registry 2026-11-14 morning, issue #68): every species in a pool's
teams against Foul Play's frozen 2026-10 statistics (its smogon_stats_cache, the chaos stats it
loads for gen9ou). A pair with a species absent from them is set apart: excluded from the primary
estimate of the runs against Foul Play and reported separately (paper_results.py --exclude-pairs,
whose file this writes).

  uv run python scripts/paper/fp_species_check.py --pool data/derived/teams/pools/fair_test

Writes data/eval/paper/fp_species_<pool>.json: {"pool", "meta_sha256", "stats_file",
"stats_sha256", "pairs" (the set-apart pairs), "reason", "missing" (species -> its pairs),
"also_absent_from_full_sets" (information only)}. Names compare as Showdown ids (lower case,
letters and digits), Foul Play's own normalisation of species names; a forme counts as known
when it or its base species is in the statistics (Foul Play keys formes such as Keldeo-Resolute,
Maushold-Four or Sinistcha-Masterpiece by the base species: in FP-lcb's 600 games on fair1000,
which hold such formes, it never failed). "formes_by_base" lists those matched through the base.
"""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from alpha_poke.eval.arena import _base  # noqa: E402
from alpha_poke.teams import load_team_files  # noqa: E402

FP = ROOT / "external" / "foul-play" / "fp" / "data"
STATS = FP / "smogon_stats_cache" / "gen9ou-0.json"
FULL_SETS = FP / "pkmn_sets_cache" / "gen9ou" / "pokemon_full_sets.json"
OUT = ROOT / "data" / "eval" / "paper"


def to_id(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (name or "").lower())


def team_species(packed: str) -> list[str]:
    """A packed team's species ids (the nickname when the species field is empty)."""
    out = []
    for mon in packed.split("]"):
        f = mon.split("|")
        if len(f) > 1:
            out.append(to_id(f[1] or f[0]))
    return out


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check(pool: Path, stats: Path = STATS, full_sets: Path = FULL_SETS) -> dict:
    known = {to_id(k) for k in json.loads(stats.read_text(encoding="utf-8"))}
    full = {to_id(k) for k in json.loads(full_sets.read_text(encoding="utf-8"))}
    teams = load_team_files(str(pool))
    missing: dict[str, set[int]] = {}
    by_base: dict[str, set[int]] = {}
    absent_full: dict[str, set[int]] = {}
    for name, packed in teams.items():
        m = re.match(r"pair(\d+)_[ab]$", name)
        if not m:
            continue
        pair = int(m.group(1))
        for sp in team_species(packed):
            if sp not in known:
                if _base(sp) in known:
                    by_base.setdefault(sp, set()).add(pair)
                else:
                    missing.setdefault(sp, set()).add(pair)
            if sp not in full and _base(sp) not in full:
                absent_full.setdefault(sp, set()).add(pair)
    pairs = sorted({p for ps in missing.values() for p in ps})
    return {
        "pool": str(pool.relative_to(ROOT)) if pool.is_relative_to(ROOT) else str(pool),
        "meta_sha256": sha256(pool / "meta.json") if (pool / "meta.json").exists() else None,
        "stats_file": str(stats.relative_to(ROOT)) if stats.is_relative_to(ROOT) else str(stats),
        "stats_sha256": sha256(stats),
        "pairs": pairs,
        "reason": "a species absent from Foul Play's frozen 2026-10 statistics (registry "
        "2026-11-14 morning, #68)",
        "missing": {k: sorted(v) for k, v in sorted(missing.items())},
        "formes_by_base": {k: sorted(v) for k, v in sorted(by_base.items())},
        "also_absent_from_full_sets": {k: sorted(v) for k, v in sorted(absent_full.items())},
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", required=True)
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    pool = Path(a.pool).resolve()
    res = check(pool)
    out = Path(a.out) if a.out else OUT / f"fp_species_{pool.name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(f"{pool.name}: {len(res['pairs'])} pairs set apart; missing {res['missing']}; "
          f"also absent from the full sets: {len(res['also_absent_from_full_sets'])} species -> {out}")  # fmt: skip
