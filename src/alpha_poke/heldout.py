"""The paper's test games, kept out of every training and rebuild reader (2026-11-13, #64).

The clean test pools (``fair_test``, later ``fair_confirm``: doc/evaluation.md) draw their games
from the official ladder after every learned component's cutoff, from a crawl shard that sits in
the training sources (analysis.games_lite.SOURCES: data/raw/replays_crawl/gen9ou/*.parquet). So
the readers that train or rebuild a component on replays drop:

- every game of a pool whose meta.json says ``"heldout": true`` (the pool's own ids), and
- every game uploaded at or after ``SINCE`` (the test window: the pools are drawn from it while
  the paper's experiments run, and a game not drawn yet may be drawn by a later pool).

Readers: scripts/build_training_data.py (the network), scripts/train_set_model.py extract (the
set model), analysis.tables.build (the belief's replay tables), analysis.games_lite.build (the
lite table: self-play's team source, synergy, team selection). Self-play's own exclusion of every
fair pool's games is selfplay.fair.games (unchanged).

``ALPHA_HELDOUT_WINDOW=0`` lets a reader take the window's games (the pools' own ids stay out):
for after the paper, deliberately -- a reader that does so says it."""

import json
import os
from collections.abc import Callable
from pathlib import Path

from alpha_poke import paths

# 2026-11-14 00:00 UTC: the first upload time of fair_test's games (doc/evaluation.md)
SINCE = 1794614400


def pool_games(pools: Path | None = None) -> set[str]:
    """The game ids of every held-out pool (meta.json ``"heldout": true``)."""
    out: set[str] = set()
    for f in paths.pool_metas(pools):
        meta = json.loads(f.read_text(encoding="utf-8"))
        if meta.get("heldout"):
            out |= set(meta.get("games", []))
    return out


def window_on() -> bool:
    return os.environ.get("ALPHA_HELDOUT_WINDOW", "1") != "0"


def predicate(pools: Path | None = None) -> Callable[[str, int | float | None], bool]:
    """``held(game_id, uploadtime) -> bool``: whether a reader must drop the game."""
    ids = pool_games(pools)
    since = SINCE if window_on() else None

    def held(game_id: str, uploadtime) -> bool:
        if game_id in ids:
            return True
        return since is not None and uploadtime is not None and int(uploadtime) >= since

    return held


def describe(pools: Path | None = None) -> str:
    """One line for a reader's log: what it leaves out."""
    n = len(pool_games(pools))
    win = f"uploaded >= {SINCE}" if window_on() else "window OFF (ALPHA_HELDOUT_WINDOW=0)"
    return f"held out (alpha_poke.heldout): {n} test-pool games, and every game {win}"
