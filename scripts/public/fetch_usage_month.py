"""Download one month of Smogon's usage statistics (default: 2026-10, gen9ou, the month the
registered runs read) into data/raw/smogon/<month>/, and check the file the test pool was filled
from against the hash in the pool's manifest.

  uv run python scripts/public/fetch_usage_month.py                 # 2026-10
  uv run python scripts/public/fetch_usage_month.py --month 2026-11

The agents read the newest month under data/raw/smogon/, so keep only 2026-10 there to play as the
registered runs did. Part of the public release (scripts/fetch_smogon_stats.py fetches the newest
months instead).
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from alpha_poke.data.smogon_stats import DEFAULT_DIR, SmogonStatsClient

ROOT = Path(__file__).resolve().parents[2]
POOL_META = ROOT / "data" / "derived" / "teams" / "pools" / "fair_test" / "meta.json"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--month", default="2026-10")
    ap.add_argument("--format", default="gen9ou")
    ap.add_argument("--interval", type=float, default=2.0, help="seconds between requests")
    a = ap.parse_args()
    c = SmogonStatsClient(min_interval=a.interval)
    files = c.fetch_month(a.month, a.format)
    print(f"{a.month}: {len(files)} files in {Path(DEFAULT_DIR) / a.month}")
    stats = json.loads(POOL_META.read_text(encoding="utf-8"))["stats"]
    if stats["month"] == a.month:
        f = Path(DEFAULT_DIR) / stats["file"]
        got = hashlib.sha256(f.read_bytes()).hexdigest() if f.exists() else None
        ok = got == stats["sha256"]
        print(f"{stats['file']}: {'matches' if ok else 'DIFFERS from'} the test pool's manifest")
        return 0 if ok else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
