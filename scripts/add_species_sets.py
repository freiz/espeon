"""Set archetypes for species the belief has none of, from newer replays (2026-11-11, #41's rest:
Roaring Moon, unbanned to OU after the belief's replay tables, had no archetypes -- its moves and
items in the worlds were the species-blind fallback's).

Only species missing from ``BeliefModel.sets`` with enough appearances (``analysis.sets.
mine_sets``' threshold, 150 brought) get one, fitted as every other species' was
(``analysis.sets.fit_species`` on ``analysis.tables.replay_rows``' rows); the rest of the belief
is unchanged. Each belief pickle under data/derived/belief (the play one and the held-out ones) is
updated in place after a backup (``<name>.bak-<date>``).

  uv run python scripts/add_species_sets.py [--replays data/raw/replays_crawl/gen9ou/*.parquet]
                                            [--min 150] [--dry-run]
"""

from __future__ import annotations

import argparse
import datetime
import glob
import pickle
import shutil
import sys
from pathlib import Path

import pandas as pd

from alpha_poke import paths
from alpha_poke.analysis.sets import fit_species
from alpha_poke.analysis.tables import replay_rows


def mons_table(files: list[str]) -> pd.DataFrame:
    rows = []
    for f in files:
        df = pd.read_parquet(f, columns=["id", "log", "uploadtime", "rating", "formatid"])
        for r in df.itertuples(index=False):
            try:
                _, ms = replay_rows(
                    {"id": r.id, "log": r.log, "uploadtime": r.uploadtime, "formatid": r.formatid},
                    {"rating": r.rating},
                )
            except Exception as e:  # noqa: BLE001  (a replay the parser cannot read: skipped)
                print(f"  skipped {r.id}: {type(e).__name__}: {str(e)[:80]}", file=sys.stderr)
                continue
            rows.extend(ms)
    return pd.DataFrame(rows)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replays", default=str(paths.RAW / "replays_crawl" / "gen9ou" / "*.parquet"))
    ap.add_argument("--min", type=int, default=150, help="brought appearances to fit a species")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    pickles = sorted(Path(paths.BELIEF).glob("belief_model*.pkl"))
    models = {p: pickle.loads(p.read_bytes()) for p in pickles}
    have = set.intersection(*(set(m.sets) for m in models.values()))
    m = mons_table(sorted(glob.glob(a.replays)))
    brought = m[m.brought]
    counts = brought.species.value_counts()
    missing = [sp for sp in counts[counts >= a.min].index if sp not in have]
    print(f"{len(m)} mon rows; species missing from the belief with >= {a.min} brought: "
          f"{[(sp, int(counts[sp])) for sp in missing]}")  # fmt: skip
    new = {}
    for sp in missing:
        res = fit_species(brought[brought.species == sp], sp)
        if res is None:
            print(f"  {sp}: no fit")
            continue
        new[sp] = res
        top = sorted(zip(res.vocab["move"], (res.params["pi"] @ res.params["move"]).tolist(),
                         strict=False), key=lambda x: -x[1])[:8]  # fmt: skip
        print(f"  {sp}: n={res.n} k={res.k}; moves {[(n, round(p, 2)) for n, p in top]}")
    if a.dry_run or not new:
        return 0
    stamp = datetime.date.today().isoformat()
    for p, model in models.items():
        shutil.copy2(p, p.with_name(f"{p.name}.bak-{stamp}"))
        for sp, res in new.items():
            model.sets.setdefault(sp, res)
        p.write_bytes(pickle.dumps(model))
        print(f"updated {p} (backup {p.name}.bak-{stamp})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
