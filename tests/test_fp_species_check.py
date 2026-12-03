"""Foul Play's species check (scripts/paper/fp_species_check.py, #68): a pair is set apart only
when a species is absent from the statistics both as itself and as its base species."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "fp_species_check", ROOT / "scripts" / "paper" / "fp_species_check.py"
)
fsc = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fsc)


def _team(*species: str) -> str:
    return "\n\n".join(f"{s} @ Leftovers\nAbility: Pressure\n- Protect" for s in species) + "\n"


def test_formes_count_by_their_base_species_and_rare_species_set_their_pair_apart(tmp_path):
    pool = tmp_path / "pool"
    pool.mkdir()
    (pool / "pair000_a.txt").write_text(_team("Keldeo-Resolute", "Great Tusk"))
    (pool / "pair000_b.txt").write_text(_team("Kingambit", "Gholdengo"))
    (pool / "pair001_a.txt").write_text(_team("Spoink", "Great Tusk"))
    (pool / "pair001_b.txt").write_text(_team("Kingambit", "Gholdengo"))
    stats = tmp_path / "stats.json"
    stats.write_text(
        json.dumps({n: {} for n in ("Keldeo", "Great Tusk", "Kingambit", "Gholdengo")})
    )
    full = tmp_path / "full.json"
    full.write_text(json.dumps({"greattusk": {}, "kingambit": {}}))
    res = fsc.check(pool, stats, full)
    assert res["pairs"] == [1]
    assert res["missing"] == {"spoink": [1]}
    assert res["formes_by_base"] == {"keldeoresolute": [0]}
    assert res["stats_sha256"] == fsc.sha256(stats)
