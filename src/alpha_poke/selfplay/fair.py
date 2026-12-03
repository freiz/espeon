"""The fair evaluation teams (2026-10-30): for comparing two networks' strength on the ladder --
promotion's test (scripts/selfplay.py eval) and A/B runs (scripts/eval/eval_pairs.py). Under
data/derived/teams/pools (git-ignored).

  teambank10k  the team bank promotion draws from (``bank_build`` / ``bank_pool``): 10,000 sides
               of real games, each test pairing its own 2,000 of them anew -- the same month,
               ratings within 200, every team once (Showdown's ladder pairs by rating only, not
               by team: a real game's two teams are such a draw); no fixed small set
  fair<N>      fixed pairs, each the two teams of one real game (``build``): the reference for
               comparing generations on identical teams (fair1000)

The games: after the training data's cutoff, both players rated at least ``min_rating``, none a
source of self-play's teams or of an earlier test's pool; the bank's from the test half of the
games (``test_half``: by id). A side's set: what its game revealed, the rest drawn from Smogon's
usage weighted by 1 - the part's reveal rate (selfplay.teams.marginal_set / reveal_rates) -- not
the search's belief, so the opponents are not what the networks expect them to be. The bank's
sides weighted by min(1, cap / the games its player played with that composition): a team many
players use stays common (the metagame), one player's grind with one team does not dominate.
On 600 fair1000 pairs r2-gen0a3 scored 52.8% +- 2.5% against v6arch-pp-v75, 55.9% +- 3.2% on the
per-attempt pool drawn like self-play's teams.

Self-play never draws its teams from these games (selfplay.py sample_pairs: ``games``)."""

import collections
import glob
import json
import random
import zlib
from pathlib import Path

from alpha_poke import paths

# the released network's (v6arch-pp-v75) training cutoff: its --val-cutoff, the later games held out
TRAINING_CUTOFF = 1776921722


BANK = "teambank10k"
DAY = 86400


def games(pools: Path = paths.POOLS) -> set[str]:
    """The game ids of every fair pool and team bank (self-play must not draw teams from them),
    the archived ones included."""
    out: set[str] = set()
    for f in paths.pool_metas(pools):
        meta = json.loads(f.read_text(encoding="utf-8"))
        if meta.get("kind") in ("fair", "fairbank", "mirror"):
            out |= set(meta.get("games", []))
    return out


def test_half(game_id: str) -> bool:
    """The half of the games a team bank draws from (fixed by the id: new games split alike)."""
    return zlib.crc32(game_id.encode()) % 2 == 0


def used_games() -> set[str]:
    """Game ids self-play drew teams from, and earlier tests' per-attempt pools."""
    out = set()
    for f in glob.glob(str(paths.DATA / "selfplay" / "gen*" / "teams.jsonl")):
        with open(f, encoding="utf-8") as fh:
            out |= {json.loads(line).get("game") for line in fh}
    for f in glob.glob(str(paths.DATA / "selfplay" / "gen*" / "eval_pool_*" / "meta.json")):
        out |= set(json.loads(Path(f).read_text(encoding="utf-8")).get("games", []))
    out.discard(None)
    return out


def size(pool: Path) -> int:
    """How many pairs a pool holds."""
    return len(list(Path(pool).glob("pair*_a.txt")))


def sampler(since: int, min_rating: int, exclude: set, rate_games: int, seed: int, log=print):
    """(a TeamSampler of the eligible games filling sets from reveal-corrected usage, the mons the
    reveal rates were estimated on)."""
    import logging

    from alpha_poke.agents.belief_state import BeliefModel
    from alpha_poke.analysis.games_lite import logs
    from alpha_poke.replay.parser import parse_replay
    from alpha_poke.selfplay.teams import TeamSampler, reveal_rates

    # (2026-11-14, #91) the build's own warnings off while it runs, the level restored after:
    # left disabled, it silenced every later warning in the process (tests included)
    prev = logging.root.manager.disable
    logging.disable(logging.WARNING)
    try:
        ts = TeamSampler(BeliefModel.load(), since=since, catalog_frac=0.0, seed=seed, fill="marginal",
                         min_rating=min_rating, exclude=exclude)  # fmt: skip
        log(f"{len(ts.games)} eligible games ({len(exclude)} excluded ids)")
        rows = ts.games.sample(min(rate_games, len(ts.games)), random_state=seed).to_dict("records")
        records = []
        for row in logs(rows).values():
            rep = parse_replay(row)
            if not rep.warnings:
                records += [m for s in ("p1", "p2") for m in rep.teams[s] if not m.phantom]
        ts.rates = reveal_rates(records, ts.stats)
        log(f"reveal rates from {len(records)} mons: {ts.rates['default']}")
        return ts, records
    finally:
        logging.disable(prev)


def build(name: str, pairs: int, since: int = TRAINING_CUTOFF, min_rating: int = 1500,
          rate_games: int = 10000, seed: int = 9300, extend: str = "", pools: Path = paths.POOLS,
          log=print) -> str:  # fmt: skip
    """Write the fair pool ``pools/<name>`` of ``pairs`` pairs and return its path. ``extend``:
    another fair pool whose pairs come first, unchanged (its results stay comparable); the rest
    new games, none of its."""
    from alpha_poke.selfplay.pools import write_pool

    if (Path(pools) / name).exists():  # (a pool is fixed: never rewritten in place)
        raise FileExistsError(f"{Path(pools) / name} exists")
    base_texts, base_meta = [], {"games": [], "ratings": []}
    if extend:
        src = Path(pools) / extend
        base_meta = json.loads((src / "meta.json").read_text(encoding="utf-8"))
        for k in range(size(src)):
            base_texts += [(src / f"pair{k:03d}_{x}.txt").read_text(encoding="utf-8") for x in "ab"]
    need = pairs - len(base_texts) // 2
    exclude = used_games() | set(base_meta["games"])
    ts, records = sampler(since, min_rating, exclude, rate_games, seed, log)
    new = ts.sample(need) if need > 0 else []
    texts = base_texts + [t for p in new for t in (p.p1.text, p.p2.text)]
    show = lambda kind, keys: {k: round(ts.rates[kind].get(k, -1), 3) for k in keys}  # noqa: E731
    meta = {
        "kind": "fair", "seed": seed, "since": since, "min_rating": min_rating, "extends": extend or None,
        "fill": "revealed parts kept, the rest Smogon usage x (1 - reveal rate); never-brought mons: usage",
        "rate_mons": len(records), "rates_default": ts.rates["default"],
        "rates_sample": show("item", ["leftovers", "heavydutyboots", "lifeorb", "choicescarf", "rockyhelmet",
                                      "boosterenergy", "assaultvest"]),
        "fill_counts": dict(ts.fill_counts), "excluded_ids": len(exclude),
        "games": base_meta["games"] + [p.game for p in new],
        "ratings": base_meta["ratings"] + [list(p.ratings) for p in new],
    }  # fmt: skip
    path = write_pool(Path(pools) / name, texts, meta)
    log(f"{path}: {len(texts) // 2} pairs; {random.Random(seed).choice(texts)[:200]}")
    return path


def bank_build(name: str = BANK, n: int = 10000, cap: float = 10.0, since: int = TRAINING_CUTOFF,
               min_rating: int = 1500, rate_games: int = 10000, seed: int = 9400,
               pools: Path = paths.POOLS, log=print) -> str:  # fmt: skip
    """Write the team bank ``pools/<name>`` (teams.jsonl: game, side, player, team, time, rating,
    text; meta.json) of ``n`` validated sides of the test half's games, drawn without replacement
    by min(1, ``cap`` / the games their player played with that composition)."""
    import numpy as np
    import pandas as pd

    from alpha_poke.analysis.games_lite import logs
    from alpha_poke.replay.parser import parse_replay
    from alpha_poke.selfplay.teams import poke_env_clash
    from alpha_poke.teams.validate import check

    out = Path(pools) / name
    if out.exists():  # (a bank is fixed: never rewritten in place)
        raise FileExistsError(f"{out} exists")
    exclude = used_games() | games(pools)
    ts, records = sampler(since, min_rating, exclude, rate_games, seed, log)
    g = ts.games[ts.games.id.map(test_half)]
    sides = pd.concat([
        pd.DataFrame({"game": g.id, "side": s, "player": g[s], "team": g[f"team{s[1]}"],
                      "time": g.time, "rating": g[f"r{s[1]}"], "shard": g.shard, "row": g.row})
        for s in ("p1", "p2")
    ], ignore_index=True)  # fmt: skip
    n_pc = sides.groupby(["player", "team"])["game"].transform("size").to_numpy(float)
    w = np.minimum(1.0, cap / n_pc)
    rng = np.random.default_rng(seed)
    order = rng.choice(
        len(sides), size=min(len(sides), int(n * 1.2) + 50), replace=False, p=w / w.sum()
    )
    chosen = sides.iloc[order].to_dict("records")
    log(f"{len(sides)} sides in the test half, {len(chosen)} drawn")
    kept, stats = [], collections.Counter()
    for i in range(0, len(chosen), 500):
        if len(kept) >= n:
            break
        batch = chosen[i : i + 500]
        full = logs([{"id": c["game"], "shard": c["shard"], "row": c["row"]} for c in batch])
        texts, keys = [], []
        for c in batch:
            rep = parse_replay(full[c["game"]])
            recs = [m for m in rep.teams[c["side"]] if not m.phantom]
            if rep.warnings or len(recs) != 6:
                stats["skipped"] += 1
                continue
            text = ts._try_complete(recs)
            if text:
                texts.append(text)
                keys.append(c)
        for c, x in zip(keys, check(texts), strict=True):
            if x["n"] == 6 and not x["problems"] and not poke_env_clash(x["text"]):
                kept.append({k: c[k] for k in ("game", "side", "player", "team", "time", "rating")}
                            | {"time": int(c["time"]), "rating": int(c["rating"]), "text": x["text"]})  # fmt: skip
            else:
                stats["invalid"] += 1
                ts._learn_bans(x["problems"])
        log(f"{len(kept)} teams kept ({dict(stats)})")
    kept = kept[:n]
    out.mkdir(parents=True)
    with open(out / "teams.jsonl", "w", encoding="utf-8") as f:
        for t in kept:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    meta = {"kind": "fairbank", "teams": len(kept), "cap": cap, "seed": seed, "since": since,
            "min_rating": min_rating, "half": "zlib.crc32(id) % 2 == 0", "rate_mons": len(records),
            "rates_default": ts.rates["default"], "fill_counts": dict(ts.fill_counts),
            "stats": dict(stats), "games": sorted({t["game"] for t in kept})}  # fmt: skip
    (out / "meta.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
    log(f"{out}: {len(kept)} teams")
    return str(out)


def bank_pairs(teams: list[dict], n: int, seed: int, window_days: int = 31,
               max_gap: int = 200) -> list[tuple[dict, dict]]:  # fmt: skip
    """``n`` pairs of a bank's teams (at most): every team once, the two of a pair from the same
    ``window_days`` window with ratings at most ``max_gap`` apart (as the ladder pairs players),
    in a random order of its own for ``seed``."""
    rng = random.Random(seed)
    order = list(range(len(teams)))
    rng.shuffle(order)
    window = [t["time"] // (window_days * DAY) for t in teams]
    by_window: dict[int, list[int]] = collections.defaultdict(list)
    for i in order:
        by_window[window[i]].append(i)
    used: set[int] = set()
    out = []
    for i in order:
        if len(out) >= n:
            break
        if i in used:
            continue
        cands = [j for j in by_window[window[i]]
                 if j != i and j not in used and abs(teams[i]["rating"] - teams[j]["rating"]) <= max_gap]  # fmt: skip
        if not cands:
            continue
        j = rng.choice(cands)
        used |= {i, j}
        out.append((teams[i], teams[j]))
    return out


def bank_pool(bank: Path, out: Path, n: int, seed: int) -> str:
    """A test's pairs drawn from the team bank ``bank`` (``bank_pairs``), written as a pool at
    ``out`` (kept if present: a resumed test plays the same pairs)."""
    from alpha_poke.selfplay.pools import write_pool

    if Path(out).exists() and size(out) > 0:
        return str(out)
    with open(Path(bank) / "teams.jsonl", encoding="utf-8") as f:
        teams = [json.loads(line) for line in f]
    pairs = bank_pairs(teams, n, seed)
    texts = [t for a, b in pairs for t in (a["text"], b["text"])]
    meta = {"kind": "bankdraw", "bank": str(bank), "seed": seed,
            "games": [[a["game"], b["game"]] for a, b in pairs],
            "ratings": [[a["rating"], b["rating"]] for a, b in pairs]}  # fmt: skip
    return write_pool(Path(out), texts, meta)


# The ladder mirror pool (P1, doc/evaluation.md "Which pool answers which question"): our ladder
# teams against the teams we meet on the ladder.
MIRROR_HOLDOUT = 3  # one game in three (by id) goes to the held-out pool, for the final check


def mirror_holdout(game_id: str) -> bool:
    """Whether a game's side belongs to the held-out mirror pool (fixed by the id)."""
    return zlib.crc32(game_id.encode()) % MIRROR_HOLDOUT == 0


def cap_by_player(rows: list[dict], cap: int) -> list[dict]:
    """``rows`` (time order) with at most ``cap`` per ``player``: a repeat opponent (one player
    met 21 times in an evening) stays common but does not dominate the pool."""
    seen: collections.Counter = collections.Counter()
    out = []
    for r in sorted(rows, key=lambda r: r["time"]):
        if seen[r["player"]] < cap:
            seen[r["player"]] += 1
            out.append(r)
    return out


def mirror_pairs(
    ours: list[str], opponents: list[dict], n: int, seed: int
) -> list[tuple[int, dict]]:
    """``n`` pairs (our team's index, an opponent side): the opponents in a random order of
    ``seed``, our teams in turn, so each is used alike."""
    rng = random.Random(seed)
    opp = list(opponents)
    rng.shuffle(opp)
    return [(k % len(ours), o) for k, o in enumerate(opp[:n])]


def ladder_sides(ladder: Path, cap: int) -> list[dict]:
    """Our ladder games' opponent sides: game, player (only for the cap), rating, time, replay."""
    rows = []
    for f in sorted(Path(ladder).glob("*/games.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r.get("invalid") == "invalid":
                continue
            gid = r["battle"].removeprefix("battle-")
            pages = sorted(f.parent.glob(f"replays/*{gid.split('-')[-1]}*.html"))
            if pages:
                rows.append({"game": gid, "player": r["opponent"], "time": int(r["time"]),
                             "rating": int(r.get("opponent_rating") or 0), "page": str(pages[0])})  # fmt: skip
    return cap_by_player(rows, cap)


def crawl_table(dest: Path) -> Path:
    """The games table (games_lite's columns) of the crawled replays alone (data/raw/replays_crawl),
    the recent games the shared table lacks; the shared table is not touched."""
    import pyarrow as pa
    import pyarrow.parquet as pq

    from alpha_poke.analysis import games_lite

    rows = []
    for f in sorted(glob.glob(str(paths.REPLAYS_CRAWL / "gen9ou" / "*.parquet"))):
        rows += games_lite._shard(f)
    Path(dest).parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(pa.Table.from_pylist(rows), dest)
    return Path(dest)


def mirror_build(name: str, pairs: int, holdout_pairs: int, ours: str = "ladder_robust",
                 since: int = 1792022400, min_rating: int = 1500, ladder_cap: int = 5,
                 crawl_cap: float = 3.0, rate_games: int = 10000, seed: int = 9500,
                 pools: Path = paths.POOLS, log=print) -> tuple[str, str]:  # fmt: skip
    """The ladder mirror pools ``pools/<name>`` and ``pools/<name>_holdout``: each pair our
    ladder team (``ours``, in turn) against an opponent side -- every opponent of our own ladder
    games (at most ``ladder_cap`` games a player), then crawled games' sides rated at least
    ``min_rating`` since ``since`` (2026-10-15 by default), drawn by min(1, ``crawl_cap`` / the
    games their player played with that composition). Hidden parts filled as the fair pools'
    (revealed kept, the rest usage x (1 - reveal rate)). A game's side is in the held-out pool
    when ``mirror_holdout`` (one in three)."""
    import numpy as np
    import pandas as pd

    from alpha_poke.analysis.games_lite import logs
    from alpha_poke.coach import replays
    from alpha_poke.replay.parser import parse_replay
    from alpha_poke.selfplay import teams as teams_mod
    from alpha_poke.selfplay.pools import write_pool
    from alpha_poke.selfplay.teams import poke_env_clash
    from alpha_poke.teams.validate import check

    out_main, out_hold = Path(pools) / name, Path(pools) / f"{name}_holdout"
    for d in (out_main, out_hold):
        if d.exists():  # (a pool is fixed: never rewritten in place)
            raise FileExistsError(f"{d} exists")
    src = paths.pool(ours)
    our_texts = [p.read_text(encoding="utf-8") for p in sorted(src.glob("team_*.txt"))]
    assert our_texts, f"no team_*.txt in {src}"
    teams_mod.GAMES = str(crawl_table(paths.TEAM_DATA / "crawl_games_lite.parquet"))
    # (our own ladder games, crawled too, never give a crawled side: one would be our own team;
    # mirror_nov was built before this guard -- none of them drawn)
    ours_games = {r["game"] for r in ladder_sides(paths.DATA / "ladder", cap=10**9)}
    exclude = used_games() | games(pools) | ours_games
    ts, records = sampler(since, 0, exclude, rate_games, seed, log)
    stats: collections.Counter = collections.Counter()

    def validated(cands: list[dict], texts: list[str]) -> list[dict]:
        kept = []
        for c, x in zip(cands, check(texts), strict=True):
            if x["n"] == 6 and not x["problems"] and not poke_env_clash(x["text"]):
                kept.append(c | {"text": x["text"]})
            else:
                stats["invalid"] += 1
                ts._learn_bans(x["problems"])
        return kept

    # our ladder games' opponents
    lad, texts = [], []
    for r in ladder_sides(paths.DATA / "ladder", ladder_cap):
        row = replays.load(r["page"])
        rep = parse_replay(row)
        recs = [m for m in rep.teams[replays.side_of(row, r["player"])] if not m.phantom]
        text = ts._try_complete(recs) if len(recs) == 6 else ""
        if not text:
            stats["ladder_skipped"] += 1
            continue
        lad.append({"game": r["game"], "rating": r["rating"], "source": "ladder"})
        texts.append(text)
    lad = validated(lad, texts)
    log(f"{len(lad)} ladder opponents ({dict(stats)})")
    # crawled sides of the same band
    g = ts.games
    sides = pd.concat([
        pd.DataFrame({"game": g.id, "side": s, "player": g[s], "team": g[f"team{s[1]}"],
                      "rating": g[f"r{s[1]}"], "shard": g.shard, "row": g.row})
        for s in ("p1", "p2")
    ], ignore_index=True)  # fmt: skip
    sides = sides[sides.rating >= min_rating].reset_index(drop=True)
    n_pc = sides.groupby(["player", "team"])["game"].transform("size").to_numpy(float)
    w = np.minimum(1.0, crawl_cap / n_pc)
    rng = np.random.default_rng(seed)
    order = rng.choice(len(sides), size=len(sides), replace=False, p=w / w.sum())
    need = {True: holdout_pairs - sum(mirror_holdout(x["game"]) for x in lad),
            False: pairs - sum(not mirror_holdout(x["game"]) for x in lad)}  # fmt: skip
    log(
        f"{len(sides)} crawled sides >= {min_rating}; to draw: main {need[False]}, held out {need[True]}"
    )
    crawl: dict[bool, list[dict]] = {True: [], False: []}
    for i in range(0, len(order), 500):
        if all(len(crawl[h]) >= need[h] for h in (True, False)):
            break
        batch = [c for c in sides.iloc[order[i : i + 500]].to_dict("records")
                 if len(crawl[mirror_holdout(c["game"])]) < need[mirror_holdout(c["game"])]]  # fmt: skip
        full = logs([{"id": c["game"], "shard": c["shard"], "row": c["row"]} for c in batch])
        cands, texts = [], []
        for c in batch:
            rep = parse_replay(full[c["game"]])
            recs = [m for m in rep.teams[c["side"]] if not m.phantom]
            text = ts._try_complete(recs) if not rep.warnings and len(recs) == 6 else ""
            if text:
                cands.append({"game": c["game"], "rating": int(c["rating"]), "source": "crawl"})
                texts.append(text)
            else:
                stats["crawl_skipped"] += 1
        for c in validated(cands, texts):
            h = mirror_holdout(c["game"])
            if len(crawl[h]) < need[h]:
                crawl[h].append(c)
        log(f"crawled kept: main {len(crawl[False])}, held out {len(crawl[True])} ({dict(stats)})")
    out = []
    for h, d, n, s in ((False, out_main, pairs, seed), (True, out_hold, holdout_pairs, seed + 1)):
        opp = [x for x in lad if mirror_holdout(x["game"]) == h] + crawl[h]
        chosen = mirror_pairs(our_texts, opp, n, s)
        texts = [t for k, o in chosen for t in (our_texts[k], o["text"])]
        meta = {
            "kind": "mirror", "held_out": h, "ours": str(src), "seed": s, "since": since,
            "min_rating": min_rating, "ladder_cap": ladder_cap, "crawl_cap": crawl_cap,
            "fill": "revealed parts kept, the rest Smogon usage x (1 - reveal rate); never-brought mons: usage",
            "rate_mons": len(records), "rates_default": ts.rates["default"], "stats": dict(stats),
            "sources": dict(collections.Counter(o["source"] for _, o in chosen)),
            "our_team": [k for k, _ in chosen], "games": [o["game"] for _, o in chosen],
            "source": [o["source"] for _, o in chosen], "ratings": [o["rating"] for _, o in chosen],
        }  # fmt: skip
        out.append(write_pool(d, texts, meta))
        log(f"{d}: {len(chosen)} pairs, {meta['sources']}")
    return out[0], out[1]


# The paper's clean test pools (2026-11-13, #64; doc/evaluation.md "The clean test pool for the
# paper"): ``fair_test`` -- official-ladder games uploaded from 2026-11-14 00:00 UTC
# (heldout.SINCE), both sides rated >= 1500, drawn from one fresh crawl shard alone, our own
# account's games out, a (player, team composition) at most once and a player in at most 3 pairs,
# 300 pairs, seed 9300 -- and later ``fair_confirm`` (``after="fair_test"``: games after
# fair_test's window, disjoint), by the same code. Each source team instance (a side of one real
# game) is used once; different players may still bring identical teams. Built in a hidden
# staging directory, validated (``validate_clean``: validation.json), frozen (MANIFEST.sha256 of
# every file) and only then renamed into place. Their games stay out of every training and
# rebuild reader (alpha_poke.heldout: meta.json ``"heldout": true``).
OFFICIAL = "gen9ou-"  # official-server Gen 9 OU battle ids (other servers' ids carry a prefix)
MANIFEST = "MANIFEST.sha256"


def sha256(path: Path) -> str:
    import hashlib

    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def account_id() -> str:
    """Our ladder account as a Showdown id (PS_BOT_USERNAME, the environment or .env; "" if
    unset). A secret of the repository's privacy rule: compared, never printed or written."""
    import os

    from alpha_poke.analysis.roles import to_id
    from alpha_poke.servers import load_env

    me = os.environ.get("PS_BOT_USERNAME") or load_env().get("PS_BOT_USERNAME")
    return to_id(me) if me else ""


def own_ladder_games(ladder: Path | None = None) -> set[str]:
    """The battle ids of our own ladder games (data/ladder/*/games.jsonl)."""
    out = set()
    for f in sorted(Path(ladder or paths.DATA / "ladder").glob("*/games.jsonl")):
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.add(json.loads(line)["battle"].removeprefix("battle-"))
    return out


def latest_crawl_shard() -> str:
    """The newest crawl shard's file name (hf-crawl-<date>.parquet)."""
    names = sorted(
        Path(f).name for f in glob.glob(str(paths.REPLAYS_CRAWL / "gen9ou" / "*.parquet"))
    )
    if not names:
        raise FileNotFoundError(f"no crawl shard in {paths.REPLAYS_CRAWL / 'gen9ou'}")
    return names[-1]


def eligible(g, since: int, until: int | None, min_rating: int, exclude_ids: set,
             exclude_players: set) -> tuple:  # fmt: skip
    """(the games of the lite table ``g`` a clean pool may draw, {reason: games left out}): an
    official-server id, a winner (a finished game), uploaded in [since, until), both players
    rated >= min_rating, not in ``exclude_ids`` (self-play's and earlier pools' games, our
    ladder games), neither player in ``exclude_players`` (our account). Counts only, no names."""
    out: dict[str, int] = {"shard_games": len(g)}
    for reason, keep in (
        ("not_official", lambda d: d.id.str.startswith(OFFICIAL)),
        ("no_winner", lambda d: d.winner > 0),
        ("outside_window", lambda d: (d.time >= since) & ((d.time < until) if until else True)),
        ("rated_below", lambda d: (d.r1 >= min_rating) & (d.r2 >= min_rating)),
        ("excluded_ids", lambda d: ~d.id.isin(exclude_ids)),
        ("own_account", lambda d: ~(d.p1.isin(exclude_players) | d.p2.isin(exclude_players))),
    ):
        n = len(g)
        g = g[keep(g)]
        out[reason] = n - len(g)
    out["eligible"] = len(g)
    return g.reset_index(drop=True), out


def cap_repeats(g, seed: int, player_cap: int = 3) -> tuple:
    """(the games of ``g`` in the draw's order that keep the repeats rule, {reason: skipped}):
    the games by id in a random order of ``seed``, each kept unless one of its sides' (player,
    team composition) was kept already ("composition") or one of its players is in
    ``player_cap`` kept games ("player_cap")."""
    import numpy as np

    g = g.sort_values("id").reset_index(drop=True)
    order = np.random.default_rng(seed).permutation(len(g))
    seen: set = set()
    per_player: collections.Counter = collections.Counter()
    keep, skipped = [], {"composition": 0, "player_cap": 0}
    for i in order:
        r = g.iloc[int(i)]
        sides = ((r.p1, r.team1), (r.p2, r.team2))
        if any(s in seen for s in sides) or r.p1 == r.p2:
            skipped["composition"] += 1
        elif any(per_player[p] >= player_cap for p in (r.p1, r.p2)):
            skipped["player_cap"] += 1
        else:
            seen.update(sides)
            per_player.update((r.p1, r.p2))
            keep.append(int(i))
    return g.iloc[keep].reset_index(drop=True), skipped


def draw_pairs(rows: list[dict], pairs: int, make, batch: int = 50) -> tuple[list, dict]:
    """(the first ``pairs`` games of ``rows`` (the draw's order) that give two valid teams, as
    (row, text a, text b), {reason: games skipped}). ``make(rows)``: per row (text a, text b) or
    a skip reason."""
    chosen, skips = [], collections.Counter()
    for i in range(0, len(rows), batch):
        if len(chosen) >= pairs:
            break
        part = rows[i : i + batch]
        for r, x in zip(part, make(part), strict=True):
            if len(chosen) >= pairs:
                break
            if isinstance(x, str):
                skips[x] += 1
            else:
                chosen.append((r, x[0], x[1]))
    return chosen, dict(skips)


def _make_teams(ts, stats: collections.Counter):
    """``draw_pairs``'s ``make`` for a fair TeamSampler: both sides' revealed parts kept, the rest
    filled (``ts.fill``), each side validated (completed again up to ``ts.retries`` times)."""
    from alpha_poke.analysis.games_lite import logs
    from alpha_poke.replay.parser import parse_replay
    from alpha_poke.selfplay.teams import poke_env_clash
    from alpha_poke.teams.validate import check

    def make(rows: list[dict]) -> list:
        full = logs(rows)
        out: list = [None] * len(rows)
        todo = []
        for i, r in enumerate(rows):
            rep = parse_replay(full[r["id"]])
            teams = {s: [m for m in rep.teams[s] if not m.phantom] for s in ("p1", "p2")}
            if rep.warnings or any(len(t) != 6 for t in teams.values()):
                out[i] = "unparsed"
                continue
            todo += [(i, s, recs) for s, recs in teams.items()]
        sides = {}
        for _ in range(ts.retries):
            if not todo:
                break
            left = []
            res = check([ts._try_complete(recs) for _, _, recs in todo])
            for (i, s, recs), x in zip(todo, res, strict=True):
                if x["n"] == 6 and not x["problems"]:
                    sides[(i, s)] = x["text"]
                else:
                    stats["invalid_completions"] += 1
                    ts._learn_bans(x["problems"])
                    left.append((i, s, recs))
            todo = left
        for i in range(len(rows)):
            if out[i] is not None:
                continue
            a, b = sides.get((i, "p1")), sides.get((i, "p2"))
            if a is None or b is None:
                out[i] = "invalid"
            elif poke_env_clash(a) or poke_env_clash(b):
                out[i] = "poke_env_clash"
            else:
                out[i] = (a, b)
        return out

    return make


def _code_version() -> dict:
    import subprocess

    def git(*args):
        r = subprocess.run(["git", *args], cwd=paths.ROOT, capture_output=True, text=True)
        return r.stdout.strip() if r.returncode == 0 else ""

    return {"commit": git("rev-parse", "HEAD"),
            "dirty": bool(git("status", "--porcelain", "--untracked-files=no"))}  # fmt: skip


def clean_candidates(shard: str = "", since: int | None = None, until: int | None = None,
                     after: str = "", min_rating: int = 1500, player_cap: int = 3,
                     exclude_account: bool = True, seed: int = 9300,
                     pools: Path = paths.POOLS) -> tuple:  # fmt: skip
    """(the eligible games of a clean pool, those kept by the repeats rule in the draw's order,
    a record of how they were chosen): the readiness check and the build's first step.
    ``shard``: the crawl shard's file name (default the newest); ``after``: a clean pool whose
    window comes first (``since`` then after its last eligible game)."""
    import pandas as pd

    from alpha_poke import heldout
    from alpha_poke.analysis import games_lite

    since = heldout.SINCE if since is None else since
    if after:
        prev = json.loads((Path(pools) / after / "meta.json").read_text(encoding="utf-8"))
        since = max(since, int(prev["window"]["eligible_last"]) + 1)
    shard = shard or latest_crawl_shard()
    path = paths.REPLAYS_CRAWL / "gen9ou" / shard
    cols = [
        "id",
        "time",
        "p1",
        "p2",
        "r1",
        "r2",
        "team1",
        "team2",
        "winner",
        "turns",
        "shard",
        "row",
    ]
    g = pd.DataFrame(games_lite._shard(str(path)), columns=cols)
    players = set()
    if exclude_account:
        me = account_id()
        if not me:
            raise RuntimeError("exclude_account: PS_BOT_USERNAME is not set (environment / .env)")
        players.add(me)
    exclude = used_games() | games(pools) | own_ladder_games()
    el, counts = eligible(g, since, until, min_rating, exclude, players)
    capped, skipped = cap_repeats(el, seed, player_cap)
    record = {
        "shard": {"name": shard, "sha256": sha256(path), "games": len(g),
                  "time_range": [int(g.time.min()), int(g.time.max())] if len(g) else None},
        "window": {"since": since, "until": until, "after": after or None,
                   "eligible_first": int(el.time.min()) if len(el) else None,
                   "eligible_last": int(el.time.max()) if len(el) else None},
        "rule": {"official_prefix": OFFICIAL, "min_rating": min_rating, "player_cap": player_cap,
                 "composition_once": True, "exclude_account": exclude_account, "seed": seed},
        "excluded_ids": len(exclude), "eligibility": counts,
        "repeats_skipped": skipped, "eligible_after_repeats": len(capped),
    }  # fmt: skip
    return el, capped, record


def clean_build(name: str, pairs: int = 300, shard: str = "", since: int | None = None,
                until: int | None = None, after: str = "", min_rating: int = 1500,
                player_cap: int = 3, exclude_account: bool = True, seed: int = 9300,
                rate_games: int = 10000, pools: Path = paths.POOLS, log=print) -> str:  # fmt: skip
    """Write the clean pool ``pools/<name>`` (fair_test, fair_confirm) and return its path:
    ``clean_candidates``' games in their order, the first ``pairs`` whose two sides complete and
    validate; the sets' hidden parts from Smogon usage x (1 - reveal rate) (``fill="marginal"``,
    the rates estimated on the eligible games); meta.json the manifest (beside it games.parquet,
    the eligible games, and rates.json, the reveal-rate tables); validated, then frozen."""
    import shutil
    import time

    from alpha_poke.data.smogon_stats import DEFAULT_DIR
    from alpha_poke.selfplay import teams as teams_mod
    from alpha_poke.selfplay.pools import write_pool

    out = Path(pools) / name
    if out.exists():  # (a pool is fixed: never rewritten in place)
        raise FileExistsError(f"{out} exists")
    el, capped, record = clean_candidates(shard, since, until, after, min_rating, player_cap,
                                          exclude_account, seed, pools)  # fmt: skip
    log(f"{record['eligibility']['eligible']} eligible games, {len(capped)} after the repeats "
        f"rule ({record['repeats_skipped']}); {record['excluded_ids']} excluded ids")  # fmt: skip
    if len(capped) < pairs:
        raise RuntimeError(f"{len(capped)} games after the repeats rule < {pairs} pairs")
    stage = Path(pools) / f".{name}.building"  # (hidden from games(): not a pool yet)
    shutil.rmtree(stage, ignore_errors=True)
    stage.mkdir(parents=True)
    el.to_parquet(stage / "games.parquet", index=False)
    teams_mod.GAMES = str(stage / "games.parquet")
    ts, records = sampler(None, 0, set(), rate_games, seed, log)
    assert len(ts.games) == len(el)
    stats: collections.Counter = collections.Counter()
    chosen, skips = draw_pairs(capped.to_dict("records"), pairs, _make_teams(ts, stats))
    if len(chosen) < pairs:
        raise RuntimeError(f"only {len(chosen)} valid pairs of {pairs} ({skips})")
    months = sorted(p.name for p in Path(DEFAULT_DIR).iterdir() if p.is_dir())
    stats_file = Path(DEFAULT_DIR) / months[-1] / "chaos" / "gen9ou-1500.json"
    (stage / "rates.json").write_text(
        json.dumps(ts.rates, indent=1, sort_keys=True), encoding="utf-8"
    )
    times = [int(r["time"]) for r, _, _ in chosen]
    meta = {
        "kind": "fair", "heldout": True, "name": name, "seed": seed, "since": record["window"]["since"],
        "min_rating": min_rating,
        "fill": "revealed parts kept, the rest Smogon usage x (1 - reveal rate); never-brought mons: usage",
        "draw": "eligible games by id, in a random order of the seed; kept by the repeats rule; the "
                "first whose two sides complete and validate (each source team instance used once)",
        **{k: record[k] for k in ("rule", "shard", "window", "excluded_ids", "eligibility",
                                  "repeats_skipped", "eligible_after_repeats")},
        "games_time_range": [min(times), max(times)],
        "draw_skips": skips, "invalid_completions": stats["invalid_completions"],
        "stats": {"month": months[-1], "file": str(stats_file.relative_to(DEFAULT_DIR)),
                  "sha256": sha256(stats_file)},
        "rates": {"file": "rates.json", "sha256": sha256(stage / "rates.json"),
                  "mons": len(records), "default": ts.rates["default"]},
        "games_table": {"file": "games.parquet", "sha256": sha256(stage / "games.parquet")},
        "fill_counts": dict(ts.fill_counts), "code": _code_version(),
        "built": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "games": [r["id"] for r, _, _ in chosen],
        "ratings": [[int(r["r1"]), int(r["r2"])] for r, _, _ in chosen],
    }  # fmt: skip
    write_pool(stage, [t for _, a, b in chosen for t in (a, b)], meta)
    report = validate_clean(stage, pools)
    (stage / "validation.json").write_text(json.dumps(report, indent=1), encoding="utf-8")
    if not report["ok"]:
        raise RuntimeError(f"validation failed, the pool kept unpublished in {stage}: "
                           f"{[k for k, v in report['checks'].items() if not v['ok']]}")  # fmt: skip
    freeze(stage)
    stage.rename(out)
    log(f"{out}: {pairs} pairs, games {meta['games_time_range']}, validated and frozen")
    return str(out)


def freeze(pool: Path) -> None:
    """Write MANIFEST.sha256: every file of the pool with its sha256 (``sha256sum -c`` checks)."""
    lines = [f"{sha256(f)}  {f.name}" for f in sorted(Path(pool).iterdir())
             if f.is_file() and f.name != MANIFEST]  # fmt: skip
    (Path(pool) / MANIFEST).write_text("\n".join(lines) + "\n", encoding="utf-8")


def manifest_ok(pool: Path) -> bool:
    """Whether every file of a frozen pool still has its MANIFEST.sha256 hash (none added)."""
    m = Path(pool) / MANIFEST
    if not m.exists():
        return False
    want = dict(
        reversed(line.split("  ", 1)) for line in m.read_text(encoding="utf-8").splitlines()
    )
    have = {f.name for f in Path(pool).iterdir() if f.is_file() and f.name != MANIFEST}
    return have == set(want) and all(sha256(Path(pool) / n) == h for n, h in want.items())


def validate_clean(pool: Path, pools: Path = paths.POOLS) -> dict:
    """The checks of a clean pool against its own manifest (meta.json): {"ok", "checks": {name:
    {"ok", "detail"}}} -- counts and hashes only, no ids or names."""
    import time

    import pandas as pd

    from alpha_poke import heldout
    from alpha_poke.data.smogon_stats import DEFAULT_DIR

    pool = Path(pool)
    meta = json.loads((pool / "meta.json").read_text(encoding="utf-8"))
    rule, win = meta["rule"], meta["window"]
    ids = meta["games"]
    checks: dict[str, dict] = {}

    def put(name, ok, detail=None):
        checks[name] = {"ok": bool(ok), "detail": detail}

    n_files = size(pool)
    put("pairs", n_files == meta["pairs"] == len(ids), {"files": n_files, "meta": meta["pairs"]})
    put("each_source_team_instance_once", len(set(ids)) == len(ids),
        {"games": len(ids), "distinct": len(set(ids))})  # fmt: skip
    table_ok = sha256(pool / "games.parquet") == meta["games_table"]["sha256"]
    put("games_table_hash", table_ok)
    g = pd.read_parquet(pool / "games.parquet").set_index("id")
    missing = [x for x in ids if x not in g.index]
    put("games_in_table", not missing, {"missing": len(missing)})
    p = g.loc[[x for x in ids if x in g.index]]
    until = win.get("until")
    in_window = (p.time >= win["since"]) & ((p.time < until) if until else True)
    put("inside_window", bool(in_window.all()), {"outside": int((~in_window).sum())})
    put("official_ids", all(x.startswith(rule["official_prefix"]) for x in ids))
    rated = (p.r1 >= rule["min_rating"]) & (p.r2 >= rule["min_rating"])
    put("ratings", bool(rated.all()), {"below": int((~rated).sum())})
    sides = list(zip(p.p1, p.team1, strict=True)) + list(zip(p.p2, p.team2, strict=True))
    put("composition_once", len(set(sides)) == len(sides),
        {"sides": len(sides), "distinct": len(set(sides))})  # fmt: skip
    per_player = collections.Counter(list(p.p1) + list(p.p2))
    top = max(per_player.values()) if per_player else 0
    put("player_cap", top <= rule["player_cap"], {"max_pairs_per_player": top})
    me = account_id() if rule["exclude_account"] else ""
    own = bool(me) and bool(((g.p1 == me) | (g.p2 == me)).any())
    put("no_own_account", (not rule["exclude_account"] or bool(me)) and not own,
        {"account_known": bool(me)})  # fmt: skip
    put("no_own_ladder_game", not set(ids) & own_ladder_games())
    # every other pool's games, archived ones too (a staging directory is not a pool)
    others: set[str] = set()
    for f in paths.pool_metas(pools):
        if f.parent.resolve() != pool.resolve():
            m = json.loads(f.read_text(encoding="utf-8"))
            if m.get("kind") in ("fair", "fairbank", "mirror"):
                others |= set(m.get("games", []))
    put("disjoint_from_other_pools", not set(ids) & others, {"other_pool_games": len(others)})
    if win.get("after"):
        prev = json.loads((Path(pools) / win["after"] / "meta.json").read_text(encoding="utf-8"))
        put("after_previous_pool", bool((p.time > prev["window"]["eligible_last"]).all()))
    stats_file = Path(DEFAULT_DIR) / meta["stats"]["file"]
    put("stats_file", stats_file.exists() and sha256(stats_file) == meta["stats"]["sha256"],
        {"month": meta["stats"]["month"]})  # fmt: skip
    put("rates_file", sha256(pool / "rates.json") == meta["rates"]["sha256"])
    shard = paths.REPLAYS_CRAWL / "gen9ou" / meta["shard"]["name"]
    put("shard_unchanged", shard.exists() and sha256(shard) == meta["shard"]["sha256"])
    put("held_out", meta.get("heldout") is True and min(p.time, default=0) >= heldout.SINCE,
        {"heldout_since": heldout.SINCE})  # fmt: skip
    when = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return {"ok": all(c["ok"] for c in checks.values()), "checks": checks, "validated": when}


def public_export(pool: Path) -> dict:
    """A clean pool's public record: per pair a stable substitute id (``<pool>-<k>``), its team
    files and their hashes, the pool's rule and window by day -- what scoring and checking a
    result needs, with no real battle id, player name or rating."""
    import datetime as dt

    pool = Path(pool)
    meta = json.loads((pool / "meta.json").read_text(encoding="utf-8"))

    def day(t):
        return dt.datetime.fromtimestamp(t, dt.UTC).strftime("%Y-%m-%d") if t else None

    pairs = []
    for k in range(size(pool)):
        files = [f"pair{k:03d}_{x}.txt" for x in "ab"]
        pairs.append({"pair": k, "id": f"{pool.name}-{k:03d}", "files": files,
                      "sha256": [sha256(pool / f) for f in files]})  # fmt: skip
    rule = {k: v for k, v in meta["rule"].items() if k != "official_prefix"}
    return {
        "pool": pool.name, "pairs": pairs, "rule": rule, "fill": meta["fill"],
        "window": {"since": day(meta["window"]["since"]), "until": day(meta["window"].get("until")),
                   "games_first_day": day(meta["games_time_range"][0]),
                   "games_last_day": day(meta["games_time_range"][1])},
        "stats_month": meta["stats"]["month"], "rates_sha256": meta["rates"]["sha256"],
    }  # fmt: skip
