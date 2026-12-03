"""Archetype tags of the seed teams (#59, the user 2026-11-12): style + features
(teams.archetypes with the shipped style model) + burn (>= 1.5 burn sources) -- the same tags as
the card opponents' (selection.team_tags).

  python scripts/team_selection/tags.py [--dir teams/selection/2026-11] [--out <dir>]
  -> <dir>/seed_tags.json
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import add_dir, seeds  # noqa: E402

from alpha_poke.teams.selection import team_tags  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    add_dir(ap)
    ap.add_argument("--out", type=Path, help="where to write (default: --dir)")
    a = ap.parse_args()
    out = {
        t["file"]: team_tags(t["export"])
        for t in sorted(seeds(a.dir)["teams"], key=lambda t: t["file"])
    }
    p = (a.out or a.dir) / "seed_tags.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=1), encoding="utf-8")
    print(len(out), "seeds tagged")


if __name__ == "__main__":
    main()
