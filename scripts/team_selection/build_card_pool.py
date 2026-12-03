"""Team selection (#59, 2026-11-12): the score card's opponent pool -- ~400 recent real teams
(crawled sides since 2026-10-15, rated >= 1500, completed as the fair pools), tagged with
teams.archetypes (style + features) and burn (>= 2 burn sources); stall oversampled to 80 (~20%),
burn (non-stall) to 30, the rest in natural proportions. Each opponent's weight brings its stratum
back to its natural share (estimated on every side drawn). -> data/derived/teams/pools/card_nov/
(opp_NNN.txt, meta.json: with the games' ids, local); export.py card -> the record's
card_opponents.json.gz (no ids).

  python scripts/team_selection/build_card_pool.py
(needs the crawl: data/derived/teams/crawl_games_lite.parquet and its replays; our ladder games are
left out)
"""

import collections
import json

import numpy as np
import pandas as pd

from alpha_poke import paths
from alpha_poke.analysis.games_lite import logs
from alpha_poke.replay.parser import parse_replay
from alpha_poke.selfplay import fair
from alpha_poke.selfplay import teams as teams_mod
from alpha_poke.selfplay.teams import poke_env_clash
from alpha_poke.teams.selection import stratum, team_tags
from alpha_poke.teams.validate import check

N_STALL, N_BURN, N_OTHER, SINCE, MIN_R, SEED = 80, 30, 290, 1792022400, 1500, 9900
OUT = paths.POOLS / "card_nov"


def tag(text):
    """[style, *features] (burn among the features: >= 1.5 burn sources)."""
    t = team_tags(text)
    return [t["style"], *t["features"]]


if __name__ == "__main__":
    import argparse

    argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    ).parse_args()
    if OUT.exists():
        raise SystemExit(f"{OUT} exists")
    teams_mod.GAMES = str(paths.TEAM_DATA / "crawl_games_lite.parquet")
    ours = {r["game"] for r in fair.ladder_sides(paths.DATA / "ladder", cap=10**9)}
    ts, records = fair.sampler(SINCE, 0, fair.used_games() | ours, 10000, SEED)
    g = ts.games
    sides = pd.concat(
        [
            pd.DataFrame(
                {
                    "game": g.id,
                    "side": s,
                    "player": g[s],
                    "team": g[f"team{s[1]}"],
                    "rating": g[f"r{s[1]}"],
                    "shard": g.shard,
                    "row": g.row,
                }
            )
            for s in ("p1", "p2")
        ],
        ignore_index=True,
    )
    sides = sides[sides.rating >= MIN_R].reset_index(drop=True)
    n_pc = sides.groupby(["player", "team"])["game"].transform("size").to_numpy(float)
    w = np.minimum(1.0, 3.0 / n_pc)
    order = np.random.default_rng(SEED).choice(
        len(sides), size=len(sides), replace=False, p=w / w.sum()
    )
    need = {"stall": N_STALL, "burn": N_BURN, "other": N_OTHER}
    kept = {k: [] for k in need}
    seen = collections.Counter()
    stats = collections.Counter()
    games = set()
    for i in range(0, len(order), 400):
        if all(len(kept[k]) >= need[k] for k in need):
            break
        batch = sides.iloc[order[i : i + 400]].to_dict("records")
        full = logs([{"id": c["game"], "shard": c["shard"], "row": c["row"]} for c in batch])
        cands, texts = [], []
        for c in batch:
            rep = parse_replay(full[c["game"]])
            recs = [x for x in rep.teams[c["side"]] if not x.phantom]
            t = ts._try_complete(recs) if not rep.warnings and len(recs) == 6 else ""
            if t:
                cands.append(c)
                texts.append(t)
        for c, x in zip(cands, check(texts), strict=False):
            if x["n"] != 6 or x["problems"] or poke_env_clash(x["text"]):
                stats["invalid"] += 1
                ts._learn_bans(x["problems"])
                continue
            tg = tag(x["text"])
            s = stratum(tg)
            seen[s] += 1
            if len(kept[s]) < need[s] and c["game"] not in games:
                games.add(c["game"])
                kept[s].append(
                    {"game": c["game"], "rating": int(c["rating"]), "tags": tg, "text": x["text"]}
                )
        print({k: len(v) for k, v in kept.items()}, "seen", dict(seen), dict(stats), flush=True)
    total = sum(seen.values())
    natural = {k: seen[k] / total for k in need}
    opps = [o | {"stratum": k} for k in ("stall", "burn", "other") for o in kept[k]]
    n = len(opps)
    for o in opps:  # (each stratum back to its natural share)
        o["weight"] = natural[o["stratum"]] / (len(kept[o["stratum"]]) / n)
    OUT.mkdir(parents=True)
    for i, o in enumerate(opps):
        (OUT / f"opp_{i:03d}.txt").write_text(o.pop("text"))
    meta = {
        "kind": "card",
        "since": SINCE,
        "min_rating": MIN_R,
        "seed": SEED,
        "natural": natural,
        "seen": dict(seen),
        "stats": dict(stats),
        "opponents": opps,
        "games": [o["game"] for o in opps],
        "note": "score card opponents (#59): stall / burn oversampled, weight = natural share / pool share",
    }
    (OUT / "meta.json").write_text(json.dumps(meta, indent=1))
    tags = collections.Counter(t for o in opps for t in o["tags"])
    print(OUT, n, "natural", {k: round(v, 3) for k, v in natural.items()}, dict(tags.most_common()))
