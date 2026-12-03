"""A data directory built from the tests' small fixtures (tests/fixtures/data: a sample of parsed
replays and one month of Smogon's usage statistics), so that the search agents' code path can be
tried without the learned models: the belief is then built from that sample on first use, a toy
stand-in for the released belief priors (which are on request).

  uv run python scripts/public/fixture_data.py data/fixture-data
  ALPHA_DATA=$PWD/data/fixture-data uv run python scripts/eval/eval_pairs.py s_ismcts heuristic \\
      --pool $PWD/data/derived/teams/pools/fair_test --pairs 1 --procs 1 --lanes 2 --ports 8000 \\
      --log-dir data/eval/quickstart

(ALPHA_DATA moves the whole data root, so the pool is given by its full path.) Part of the public
release.
"""

import gzip
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FIXTURE = ROOT / "tests" / "fixtures" / "data"


def main() -> int:
    out = Path(sys.argv[1] if len(sys.argv) > 1 else "data/fixture-data").resolve()
    for src in FIXTURE.rglob("*"):
        if not src.is_file():
            continue
        dst = out / src.relative_to(FIXTURE)
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.suffix == ".gz":
            dst.with_suffix("").write_bytes(gzip.decompress(src.read_bytes()))
        else:
            shutil.copyfile(src, dst)
    print(f"fixture data in {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
