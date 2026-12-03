"""Build a fair evaluation pool (alpha_poke.selfplay.fair): real games' team pairs, the revealed
parts kept, the rest from usage corrected for what would have shown.

  uv run python scripts/paper/fair_pool.py --pairs 1000                    # fair1000
  uv run python scripts/paper/fair_pool.py --pairs 2000 --extend fair1000   # fair2000: fair1000 first
  uv run python scripts/paper/fair_pool.py --bank 10000                     # teambank10k (promotion's)
  uv run python scripts/paper/fair_pool.py --mirror mirror_nov --pairs 600 --holdout-pairs 300
      # P1, the ladder mirror: our ladder teams vs the ladder's opponents (+ mirror_nov_holdout)

The paper's clean pools (fair.clean_build; doc/evaluation.md): one crawl shard alone, games
uploaded from --since, our account's games out, the repeats rule, validated and frozen:
  uv run python scripts/paper/fair_pool.py --crawl-only --shard hf-crawl-20261114.parquet \
      --since 1794614400 --exclude-account --player-cap 3 --pairs 300 --name fair_test
  uv run python scripts/paper/fair_pool.py --crawl-only --shard <a later shard> --after fair_test \
      --exclude-account --player-cap 3 --pairs 300 --name fair_confirm
  ... --check            # only count the eligible games (after the repeats rule) as JSON
  uv run python scripts/paper/fair_pool.py --validate fair_test   # re-check a built pool + its manifest
"""

import argparse
import json
import sys

from alpha_poke.selfplay import fair

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", type=int, default=1000)
    ap.add_argument("--name", default="", help="default fair<pairs>")
    ap.add_argument("--extend", default="", help="a fair pool whose pairs come first")
    ap.add_argument("--since", type=int, default=fair.TRAINING_CUTOFF)
    ap.add_argument("--min-rating", type=int, default=1500)
    ap.add_argument("--rate-games", type=int, default=10000)
    ap.add_argument("--seed", type=int, default=9300)
    ap.add_argument("--bank", type=int, default=0, help="a team bank of this many teams instead")
    ap.add_argument(
        "--cap", type=float, default=10.0, help="the bank: a player's composition's games"
    )
    ap.add_argument("--mirror", default="", help="the ladder mirror pool of this name instead")
    ap.add_argument("--holdout-pairs", type=int, default=300, help="the mirror's held-out pool")
    ap.add_argument("--ours", default="ladder_robust", help="the mirror: our ladder teams")
    ap.add_argument("--crawl-only", action="store_true", help="a clean pool from one crawl shard")
    ap.add_argument("--shard", default="", help="clean: the crawl shard (default the newest)")
    ap.add_argument("--after", default="", help="clean: games after this clean pool's window")
    ap.add_argument("--until", type=int, default=None, help="clean: uploaded before this")
    ap.add_argument("--exclude-account", action="store_true", help="clean: our account's out")
    ap.add_argument("--player-cap", type=int, default=3, help="clean: a player's pairs at most")
    ap.add_argument("--check", action="store_true", help="clean: count the eligible games only")
    ap.add_argument("--validate", default="", help="re-validate this built clean pool")
    a = ap.parse_args()
    if a.validate:
        pool = fair.paths.POOLS / a.validate
        report = fair.validate_clean(pool) | {"manifest_ok": fair.manifest_ok(pool)}
        print(json.dumps(report, indent=1))
        raise SystemExit(0 if report["ok"] and report["manifest_ok"] else 1)
    if a.crawl_only:
        since = None if a.since == fair.TRAINING_CUTOFF else a.since  # (default: heldout.SINCE)
        if a.check:
            _, capped, record = fair.clean_candidates(a.shard, since, a.until, a.after,
                                                      a.min_rating, a.player_cap,
                                                      a.exclude_account, a.seed)  # fmt: skip
            json.dump(record, sys.stdout, indent=1)
            print()
            raise SystemExit(0)
        if not a.name:
            raise SystemExit("--crawl-only needs --name")
        fair.clean_build(a.name, a.pairs, a.shard, since, a.until, a.after, a.min_rating,
                         a.player_cap, a.exclude_account, a.seed, a.rate_games)  # fmt: skip
        raise SystemExit(0)
    if a.mirror:
        since = a.since if a.since != fair.TRAINING_CUTOFF else 1792022400  # (2026-10-15)
        fair.mirror_build(a.mirror, a.pairs, a.holdout_pairs, a.ours, since,
                          a.min_rating, rate_games=a.rate_games, seed=a.seed + 200)  # fmt: skip
        raise SystemExit(0)
    if a.bank:
        fair.bank_build(a.name or fair.BANK, a.bank, a.cap, a.since, a.min_rating, a.rate_games,
                        a.seed + 100)  # fmt: skip
        raise SystemExit(0)
    fair.build(a.name or f"fair{a.pairs}", a.pairs, a.since, a.min_rating, a.rate_games, a.seed,
               a.extend)  # fmt: skip
