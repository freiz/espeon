"""Where the data lives (2026-10-28; README "Data"). One place for the paths the code reads and
writes; the scripts' defaults come from here.

  teams/                  tracked: the curated team data
    catalog.jsonl           the forum's complete teams (scripts/teams.py build)
    pools/<name>/           the fixed pools (ab600b, forum_curated, replay40, replay40b; wide200:
                            the A/B and Foul Play pairs; ladder_robust: the human-game teams)
  data/                   local (git-ignored)
    raw/                    downloaded, slow to redo
      metamon/ replays_hf/  replay datasets (scripts/fetch_metamon.py)
      replays/              the crawler's replays and index (scripts/crawl_replays.py)
      replays_sample/       a few replays for the parser's tests
      smogon/               usage statistics (scripts/fetch_smogon_stats.py)
      forum/                the forum crawl's cache (scripts/teams.py collect)
    derived/                rebuilt from raw by scripts
      parsed/               replay tables (analysis.tables, analysis.games_lite)
      belief/               the belief / reveal models
      teams/                generated pools (pools/<name>; ended ones in pools/_archive/<name>,
                            listed in pools/_archive/INDEX.md), team-design runs, random-battle teams
    train/ selfplay/        training data and runs; self-play generations (paths recorded in
                            state.json and the model registry: not moved)
    eval/ difftest/ ladder/ logs/ tmp/   run outputs
    archive/                ended experiments' leftovers
"""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

TEAMS = ROOT / "teams"
CATALOG = TEAMS / "catalog.jsonl"
TRACKED_POOLS = TEAMS / "pools"

# ALPHA_DATA moves all of it (the unit tests: a temporary directory built from tests/fixtures)
DATA = Path(os.environ.get("ALPHA_DATA") or ROOT / "data")
RAW = DATA / "raw"
METAMON = RAW / "metamon"
REPLAYS_HF = RAW / "replays_hf"
# our own crawl (scripts/crawl_replays.py, data/raw/replays) as source shards: the games the other
# sources lack (scripts/import_crawled_replays.py)
REPLAYS_CRAWL = RAW / "replays_crawl"
REPLAYS = RAW / "replays"
REPLAYS_SAMPLE = RAW / "replays_sample"
SMOGON = RAW / "smogon"
FORUM = RAW / "forum"

DERIVED = DATA / "derived"
PARSED = DERIVED / "parsed"
BELIEF = DERIVED / "belief"
TEAM_DATA = DERIVED / "teams"
POOLS = TEAM_DATA / "pools"
# ended pools, moved out of the way (never deleted; 2026-11-13): not found by name (``pool``),
# but their games still count wherever pools' games are excluded (``pool_metas``)
ARCHIVE = "_archive"

TRAIN = DATA / "train"
SELFPLAY = DATA / "selfplay"
EVAL = DATA / "eval"
DIFFTEST = DATA / "difftest"


def pool(name: str) -> Path:
    """A pool by name: the tracked one (teams/pools) if there is one, else the generated
    (data/derived/teams/pools)."""
    tracked = TRACKED_POOLS / name
    return tracked if tracked.exists() else POOLS / name


def pool_metas(pools: Path | None = None) -> list[Path]:
    """Every pool's meta.json under ``pools`` (default POOLS), the archived ones
    (``pools/_archive/<name>``) included: a pool's games stay excluded after it is archived.
    Hidden directories (a pool being built: ``.<name>.building``) are not pools."""
    import glob

    root = str(pools or POOLS)
    found = glob.glob(os.path.join(root, "*", "meta.json"))
    found += glob.glob(os.path.join(root, ARCHIVE, "*", "meta.json"))
    return [Path(f) for f in sorted(found)]
