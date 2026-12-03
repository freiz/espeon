"""The registered sensitivity analyses of a finished test-pool comparison (descriptive; the
confirmatory result stays harvest.py's unweighted one):

  weighted     each eligible game skipped by the repeats rule is assigned to the kept game that
               blocked it (the kept game holding the same (player, composition)); a pair's weight
               is 1 + its assigned games; the weighted score, a pair bootstrap interval and Kish's
               effective sample size (registry 2026-11-15 09:10)
  1500+        the pairs with both players rated 1500 or more (registry 2026-11-21, the floor)
  clustered    a bootstrap over the connected components of the pairs-share-a-player graph,
               10,000 resamples, seed 0 (registry 2026-11-22 15:50)
  outcomes     how many pairs A won 2-0, split 1-1 or lost 0-2 (replicated: all games won, all
               lost, or mixed)

A replicated comparison's pair score is the mean over its replicates, as harvest.py pools it.

Only for complete comparisons: it refuses a run harvest.py does not call complete. No player name
is printed.

  python scripts/paper/sensitivity.py C1 [--json]
  python scripts/paper/sensitivity.py E18 --runs scripts/paper/post_runs.json --out data/eval/paper/post
"""

import argparse
import collections
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts" / "paper"))

import harvest as hv  # noqa: E402
from paper_results import paired  # noqa: E402

from alpha_poke.eval.arena import _score, final_rows, read_log  # noqa: E402

POOL = ROOT / "data" / "derived" / "teams" / "pools" / "fair_test"
RESAMPLES = 10_000


def pool_games(pool: Path = POOL) -> tuple[pd.DataFrame, list[str]]:
    meta = json.loads((pool / "meta.json").read_text(encoding="utf-8"))
    return pd.read_parquet(pool / "games.parquet"), list(meta["games"])


def blocked_counts(g: pd.DataFrame, seed: int, player_cap: int = 3) -> collections.Counter:
    """{kept game id: the eligible games it blocked}: the draw of fair.cap_repeats replayed, each
    game skipped for a (player, composition) already kept assigned to the kept game holding it;
    when both of its sides are held, to the holder that came first in the draw's order (the
    registry: "the first such kept game in the draw's order"). Games skipped for the player cap
    alone, or for one player on both sides, block no kept game and are not assigned."""
    g = g.sort_values("id").reset_index(drop=True)
    order = np.random.default_rng(seed).permutation(len(g))
    holder: dict = {}  # (side -> (draw rank, kept game id))
    per_player: collections.Counter = collections.Counter()
    blocked: collections.Counter = collections.Counter()
    for rank, i in enumerate(order):
        r = g.iloc[int(i)]
        sides = ((r.p1, r.team1), (r.p2, r.team2))
        held = sorted(holder[s] for s in sides if s in holder)
        if held or r.p1 == r.p2:
            if held:
                blocked[held[0][1]] += 1
        elif any(per_player[p] >= player_cap for p in (r.p1, r.p2)):
            pass
        else:
            for s in sides:
                holder[s] = (rank, r.id)
            per_player.update((r.p1, r.p2))
    return blocked


def components(players: list[tuple[str, str]]) -> list[int]:
    """Each pair's connected component in the graph of pairs that share a player."""
    parent = list(range(len(players)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first: dict = {}
    for i, ps in enumerate(players):
        for p in ps:
            if p in first:
                parent[find(i)] = find(first[p])
            else:
                first[p] = i
    roots = [find(i) for i in range(len(players))]
    ids = {r: k for k, r in enumerate(dict.fromkeys(roots))}
    return [ids[r] for r in roots]


def cluster_interval(scores: np.ndarray, comp: np.ndarray, seed: int = 0) -> list[float]:
    rng = np.random.default_rng(seed)
    groups = [np.flatnonzero(comp == c) for c in np.unique(comp)]
    sums = np.array([scores[ix].sum() for ix in groups])
    sizes = np.array([len(ix) for ix in groups])
    draw = rng.integers(0, len(groups), size=(RESAMPLES, len(groups)))
    means = sums[draw].sum(axis=1) / sizes[draw].sum(axis=1)
    lo, hi = np.quantile(means, [0.025, 0.975])
    return [round(float(lo), 4), round(float(hi), 4)]


def weighted(scores: np.ndarray, w: np.ndarray, seed: int = 0) -> dict:
    rng = np.random.default_rng(seed)
    draw = rng.integers(0, len(scores), size=(RESAMPLES, len(scores)))
    means = (scores[draw] * w[draw]).sum(axis=1) / w[draw].sum(axis=1)
    lo, hi = np.quantile(means, [0.025, 0.975])
    return {"score": round(float((scores * w).sum() / w.sum()), 4),
            "bootstrap95": [round(float(lo), 4), round(float(hi), 4)],
            "kish_n": round(float(w.sum() ** 2 / (w**2).sum()), 1)}  # fmt: skip


def pair_scores(rows: list[dict]) -> dict[int, float]:
    by: dict[int, dict] = collections.defaultdict(dict)
    for r in final_rows(rows):
        by[r["pair"]][r["game"]] = r
    out = {}
    for k, g in by.items():
        s = [_score(r) for r in g.values()]
        if len(s) == 2 and None not in s:
            out[k] = sum(s) / 2
    return out


def pooled_scores(per_rep: list[dict[int, float]]) -> dict[int, float]:
    """A pair's score over replicates as harvest.py pools them (paper_results.py): the mean over
    the replicates in which it was scored; one replicate passes through unchanged."""
    keys = sorted(set().union(*per_rep)) if per_rep else []
    return {k: sum(xs) / len(xs) for k in keys if (xs := [r[k] for r in per_rep if k in r])}


V1_PAIRS = 150  # (C4 as registered for v1: its first 150 pairs)


def pair_table(pool: Path = POOL) -> list[dict]:
    """Per pair of the pool: its weight, whether both players are rated 1500 or more, and an
    anonymous component id (pairs that share a player share it; for the first 150 pairs also their
    id in the graph of those pairs alone, ``component_150``) -- the release's file, enough to
    recompute the weighted, 1500+ and clustered estimates from the public game scores."""
    g, ids = pool_games(pool)
    seed = json.loads((pool / "meta.json").read_text(encoding="utf-8"))["seed"]
    by_id = g.set_index("id")
    blocked = blocked_counts(g, seed)
    players = [(by_id.at[i, "p1"], by_id.at[i, "p2"]) for i in ids]
    comp = components(players)
    # (C4's registered v1 reading has the first 150 pairs only: their graph has more components
    # than the whole pool's restricted to them, since pairs linked only through a later pair split)
    comp_v1 = components(players[:V1_PAIRS])
    return [{"pair": k, "weight": 1 + blocked.get(i, 0),
             "rated_1500": bool(min(by_id.at[i, "r1"], by_id.at[i, "r2"]) >= 1500),
             "component": comp[k]} | ({"component_150": comp_v1[k]} if k < V1_PAIRS else {})
            for k, i in enumerate(ids)]  # fmt: skip


def analyse(run: str, runs_file: Path = hv.RUNS, out: Path = hv.OUT) -> dict:
    """``runs_file`` / ``out``: another queue's run file and --out, as harvest.py takes them (E18:
    scripts/paper/post_runs.json, data/eval/paper/post)."""
    state = json.loads((out / "queue_state.json").read_text(encoding="utf-8"))["runs"]
    runs = json.loads(Path(runs_file).read_text(encoding="utf-8"))["runs"]
    run = hv.canonical(run)
    reps, status = hv.complete(run, runs, state)
    if not reps or not all(s == "done" for s in status.values()):
        raise SystemExit(f"{run}: not registered or not complete; no sensitivity analysis")
    if hv.confirm_logs(reps):
        raise SystemExit(f"{run}: played on the second pool too; its sensitivity is not built yet")
    scores = pooled_scores([pair_scores(read_log(str(hv.log_of(r, out)))) for r in reps])
    g, ids = pool_games()
    seed = json.loads((POOL / "meta.json").read_text(encoding="utf-8"))["seed"]
    by_id = g.set_index("id")
    keys = sorted(scores)
    s = np.array([scores[k] for k in keys])
    src = [ids[k] for k in keys]
    players = [(by_id.at[i, "p1"], by_id.at[i, "p2"]) for i in src]
    hi_rated = np.array([min(by_id.at[i, "r1"], by_id.at[i, "r2"]) >= 1500 for i in src])
    blocked = blocked_counts(g, seed)
    w = np.array([1 + blocked.get(i, 0) for i in src], dtype=float)
    comp = np.array(components(players))
    base = paired(list(s))
    wt = weighted(s, w)
    inside = base["interval"][0] <= wt["score"] <= base["interval"][1]
    return {
        "run": run, "pairs": len(s), "primary": base,
        "weighted": wt | {"assigned_games": int(w.sum() - len(w)),
                          "reading": "inside the unweighted interval" if inside
                          else "outside the unweighted interval: both in the main text"},
        "rated_1500": paired(list(s[hi_rated])) | {"of": int(hi_rated.sum())},
        "clustered": {"components": int(len(set(comp))), "bootstrap95": cluster_interval(s, comp)},
        "replicates": reps,
        "outcomes": ({"2-0": int((s == 1).sum()), "1-1": int((s == 0.5).sum()),
                      "0-2": int((s == 0).sum())} if len(reps) == 1 else
                     {"all won": int((s == 1).sum()), "all lost": int((s == 0).sum()),
                      "mixed": int(((s > 0) & (s < 1)).sum())}),
    }  # fmt: skip


def main() -> int:
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("run", nargs="?")
    a.add_argument("--json", action="store_true")
    a.add_argument("--pairs-out", default="", help="write the per-pair table for the release")
    a.add_argument("--runs", type=Path, default=hv.RUNS, help="the run file (as harvest.py's)")
    a.add_argument("--out", type=Path, default=hv.OUT, help="that queue's --out (as harvest.py's)")
    args = a.parse_args()
    if args.pairs_out:
        Path(args.pairs_out).write_text(json.dumps(pair_table(), indent=0), encoding="utf-8")
        if not args.run:
            return 0
    print(json.dumps(analyse(args.run, args.runs, args.out), indent=None if args.json else 1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
