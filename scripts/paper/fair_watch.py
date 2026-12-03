"""Wait for a clean test pool's games, then build it once (2026-11-13, #64; doc/evaluation.md).

Every ``--interval`` seconds: import the crawled replays into the pool's own shard
(scripts/import_crawled_replays.py --date <shard date>: only finished replay files, the shard
renamed into place), count the eligible games after the repeats rule (fair.clean_candidates, as
``fair_pool.py --crawl-only --check``), and once there are ``--need`` of them build the pool
(fair.clean_build: validated, frozen) and exit. The last count is kept in
data/derived/teams/<name>.watch.json (counts and hashes only). Run as a user unit:

  systemd-run --user --unit fairtest-watch -p MemoryMax=8G --setenv=PYTHONHASHSEED=0 \\
      --setenv=PATH="$PATH" --working-directory="$PWD" \\
      .venv/bin/python scripts/paper/fair_watch.py --name fair_test --shard-date 20261114 \\
      --since 1794614400 --need 330 --pairs 300 --min-rating 1400
  journalctl --user -u fairtest-watch -f          # progress; cat data/derived/teams/fair_test.watch.json
"""

import argparse
import json
import subprocess
import sys
import time
import traceback
from pathlib import Path

from alpha_poke import paths
from alpha_poke.selfplay import fair

SCRIPTS = Path(__file__).resolve().parents[1]


def log(msg: str) -> None:
    print(time.strftime("[%Y-%m-%d %H:%M:%S UTC] ", time.gmtime()) + msg, flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", default="fair_test")
    ap.add_argument("--shard-date", required=True, help="the shard: hf-crawl-<date>.parquet")
    ap.add_argument("--since", type=int, default=None, help="default alpha_poke.heldout.SINCE")
    ap.add_argument("--after", default="", help="games after this clean pool's window")
    ap.add_argument("--need", type=int, default=330, help="eligible games (after repeats) to build")
    ap.add_argument("--pairs", type=int, default=300)
    ap.add_argument("--player-cap", type=int, default=3)
    ap.add_argument(
        "--min-rating",
        type=int,
        default=1500,
        help="both sides rated at least this (fair_test: 1400, registry 2026-11-21)",
    )
    ap.add_argument("--seed", type=int, default=9300)
    ap.add_argument("--interval", type=float, default=7200)
    ap.add_argument("--once", action="store_true", help="one round, then exit")
    a = ap.parse_args()
    shard = f"hf-crawl-{a.shard_date}.parquet"
    status = paths.TEAM_DATA / f"{a.name}.watch.json"
    while True:
        if (paths.POOLS / a.name).exists():
            log(f"{paths.POOLS / a.name} exists: done")
            return
        log(f"import -> {shard}")
        r = subprocess.run([sys.executable, str(SCRIPTS / "import_crawled_replays.py"),
                            "--date", a.shard_date], capture_output=True, text=True)  # fmt: skip
        log(f"import exit {r.returncode}: {(r.stdout or r.stderr).strip()[-300:]}")
        if r.returncode == 0:
            try:
                _, capped, record = fair.clean_candidates(shard, a.since, None, a.after,
                                                          min_rating=a.min_rating,
                                                          player_cap=a.player_cap,
                                                          exclude_account=True, seed=a.seed)  # fmt: skip
                record |= {"checked": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                           "need": a.need}  # fmt: skip
                status.write_text(json.dumps(record, indent=1), encoding="utf-8")
                log(f"eligible {record['eligibility']['eligible']}, after the repeats rule "
                    f"{len(capped)} (need {a.need}); {record['repeats_skipped']}")  # fmt: skip
                if len(capped) >= a.need:
                    fair.clean_build(a.name, a.pairs, shard, a.since, None, a.after,
                                     min_rating=a.min_rating, player_cap=a.player_cap,
                                     exclude_account=True, seed=a.seed,
                                     log=log)  # fmt: skip
                    log("built: exiting")
                    return
            except Exception:  # noqa: BLE001 - logged; the next round tries again
                log("round failed:\n" + traceback.format_exc()[-2000:])
        if a.once:
            return
        time.sleep(a.interval)


if __name__ == "__main__":
    main()
