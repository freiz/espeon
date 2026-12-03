"""C6's budget accounting (the paper repository's experiments.md, "Budget accounting for C6"):
decisions sampled from C6's own games, rebuilt offline from their replays (train.positions: the
belief's worlds of the position, both sides' hidden parts drawn as for a spectator's log -- ours
too, an approximation of the game's own worlds), each searched by both schemes on the GPU batched
search: the reference (one tree over the worlds, --iterations) and the determinized one (one tree
per world, iterations // worlds each, as ALPHA_DETERMINIZE_B). Per decision and scheme: the
iterations done, the network evaluations (rows sent to the GPU: selfplay.batcher's net_evals) and
the wall clock (one search at a time, the GPU otherwise idle).

  uv run python scripts/c6_budget.py --replays data/eval/paper/C6/<log>.replays --decisions 200
  uv run python scripts/c6_budget.py --summarize data/eval/paper/c6_budget.jsonl

Writes <out>.jsonl (one line per decision) and prints the summary (medians, means, the ratios).
``--summarize`` recomputes the summary from such rows alone (no replays, no network: the released
rows) and compares it with the summary written beside them.
"""

import argparse
import json
import os
import random
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def summarize(rows: list[dict], scheme: dict) -> dict:
    """The medians, means and the ratios of the totals, per scheme, of the decisions' rows."""
    summary: dict = {}
    for name in ("one_tree", "determinized"):
        summary[name] = {k: {"median": statistics.median(r[name][k] for r in rows),
                             "mean": round(statistics.mean(r[name][k] for r in rows), 3)}
                         for k in ("iterations", "evals", "seconds")}  # fmt: skip
    summary["ratio_determinized_to_one_tree"] = {
        k: round(sum(r["determinized"][k] for r in rows) / max(sum(r["one_tree"][k] for r in rows), 1e-9), 3)
        for k in ("iterations", "evals", "seconds")
    }  # fmt: skip
    summary["decisions"] = len(rows)
    summary["scheme"] = scheme
    return summary


def from_rows(path: Path) -> int:
    """The summary of released rows, against the summary file written with them."""
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    saved_file = path.with_suffix(".summary.json")
    saved = json.loads(saved_file.read_text(encoding="utf-8")) if saved_file.exists() else None
    got = summarize(rows, saved["scheme"] if saved else {})
    print(json.dumps(got, indent=1))
    if saved is not None:
        same = got == saved
        print(f"{'same as' if same else 'DIFFERS from'} {saved_file.name}")
        return 0 if same else 1
    return 0


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--replays", help="a run's replay directory (*.html)")
    ap.add_argument("--summarize", type=Path, default=None,
                    help="only summarize these rows (a written .jsonl) and compare")  # fmt: skip
    ap.add_argument("--decisions", type=int, default=200)
    ap.add_argument("--run", default="data/train/v75/runs/r2-gen1-spall")
    ap.add_argument("--worlds", type=int, default=32)
    ap.add_argument("--iterations", type=int, default=1600)
    ap.add_argument("--belief", default="setmodel", help="the belief's switches (as ALPHA_BELIEF)")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--per-game", type=int, default=1, help="decisions drawn from each game")
    ap.add_argument(
        "--trees",
        type=int,
        default=0,
        help="the determinized scheme's trees (worlds; 0: --worlds -- C6's 32, E5's 8)",
    )
    ap.add_argument("--overshoot", action="store_true",
                    help="the determinized trees as before 2026-11-13 (no exact budget)")  # fmt: skip
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    if a.summarize:
        raise SystemExit(from_rows(a.summarize))
    if not a.replays:
        ap.error("--replays (or --summarize)")
    os.environ["ALPHA_POST_WORLDS"] = str(a.worlds)  # (read when train.positions is imported)
    import logging

    from alpha_poke.agents.belief_state import BeliefModel, apply_switches
    from alpha_poke.coach.replays import from_html
    from alpha_poke.selfplay.batcher import SEARCH_ML, Batcher, parse_ml
    from alpha_poke.train import positions as P

    logging.disable(logging.WARNING)
    belief = apply_switches(BeliefModel.load(), a.belief)
    captured: dict = {}
    inner = P._position

    def grab(*args, **kw):  # (every position's worlds: the main one and the re-sampled ones)
        pos = inner(*args, **kw)
        if pos is not None:
            st, _, more = pos
            captured[st.to_string()] = [st.to_string(), *more]
        return pos

    P._position = grab
    # one view per game (side A's files), games in a seeded order, one decision each
    files = sorted(Path(a.replays).glob("A*.html"))
    rng = random.Random(a.seed)
    rng.shuffle(files)
    cases = []
    for f in files:
        if len(cases) >= a.decisions:
            break
        captured.clear()
        try:
            ps = P.positions_from_replay(
                from_html(f), belief, random.Random(len(cases)), per_game=a.per_game
            )
        except Exception:  # noqa: BLE001 - a replay the converter cannot read: skipped
            continue
        for p in ps:
            worlds = captured.get(p.state)
            if worlds and len(worlds) >= a.worlds:
                ctx = (list(p.reveal), (p.rating_own, p.rating_opp), p.turn, p.history)
                cases.append((worlds[: a.worlds], ctx))
    print(f"{len(cases)} decisions from {len(files)} games, {a.worlds} worlds each", flush=True)
    batcher = Batcher(a.run, leaves=8, threads=2, ml=parse_ml(SEARCH_ML))
    trees = a.trees or a.worlds
    share = max(1, a.iterations // trees)
    exact = not a.overshoot

    def one_tree(worlds, ctx, seed):
        t = time.perf_counter()
        rec, n = batcher.submit(
            worlds, [ctx] * len(worlds), a.iterations, seed, (0.0, 10.0)
        ).result()
        return {"iterations": n, "evals": rec.get("net_evals"), "seconds": time.perf_counter() - t}

    def determinized(worlds, ctx, seed):
        t = time.perf_counter()
        futs = [batcher.submit([w], [ctx], share, seed + i, (0.0, 10.0), exact=exact)
                for i, w in enumerate(worlds[:trees])]  # fmt: skip
        parts = [f.result() for f in futs]
        return {"iterations": sum(n for _, n in parts),
                "evals": sum(r.get("net_evals") or 0 for r, _ in parts),
                "seconds": time.perf_counter() - t}  # fmt: skip

    out = Path(a.out or str(Path(a.replays).with_suffix("")) + "_c6_budget.jsonl")
    rows = []
    with open(out, "w", encoding="utf-8") as fh:
        for i, (worlds, ctx) in enumerate(cases):
            row = {"i": i, "turn": ctx[2], "one_tree": one_tree(worlds, ctx, i),
                   "determinized": determinized(worlds, ctx, i)}  # fmt: skip
            rows.append(row)
            fh.write(json.dumps(row) + "\n")
    summary = summarize(
        rows, {"worlds": a.worlds, "trees": trees, "per_tree": share, "exact": exact}
    )
    print(json.dumps(summary, indent=1))
    out.with_suffix(".summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    main()
