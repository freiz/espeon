"""Which kept replay is which game, for a run's log (issue #124): battle ids repeat across a run's
Showdown servers (eval_pairs with several processes: C5-C9, C11, E3-w32, ...), so a replay file
is matched to its log row by the battle id and the teams. The matching is paper_results.py's
``replay_files``; this reads a log and its ``<log>.replays`` directory.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from paper_results import POOLS, replay_files  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

__all__ = ["POOLS", "map_replays"]


def map_replays(log: Path, pool: Path) -> dict[tuple[int, int, int], dict[str, Path]]:
    """(pair, game, attempt) -> {"A": file, "B": file} for a run's log and its kept replays."""
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]
    return replay_files(rows, Path(str(log).removesuffix(".jsonl") + ".replays"), pool)
