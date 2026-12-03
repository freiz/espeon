"""E3's coverage records (the paper repository's experiments.md, 2026-11-27 "E3's coverage records
defined"): for turn-start decisions drawn from E3-w32's replays, the 32 worlds rebuilt offline with
each belief (the set model, the base belief), compared with the opponent's true team (fair_test's
team file): the unrevealed true moves, the key moves (unrevealed, used later in the game), item and
Tera type -- coverage (in at least one world) and mass (the mean share of worlds); and the root
action of one batched GPU search per belief (most visited), compared between the beliefs.
Descriptive; paired differences with a bootstrap over games. Run alone on the machine.

  uv run python scripts/paper/e3_coverage.py [--limit N] [--no-search]
  uv run python scripts/paper/e3_coverage.py --summarize data/eval/paper/e3_coverage.jsonl

``--summarize`` recomputes the summary from the written rows alone (no replays, no network: the
released rows; the counts of views read and skipped, which the rows do not hold, are taken from
the summary written beside them) and compares it with that summary.
"""

import argparse
import json
import logging
import os
import random
import re
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RUN = ROOT / "data" / "eval" / "paper" / "E3-w32"
POOL = ROOT / "data" / "derived" / "teams" / "pools" / "fair_test"
BELIEFS = {"setmodel": "setmodel", "base": None}
WORLDS = 32


def norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def parse_team(text: str) -> dict[str, dict]:
    """A Showdown export: species id -> {"item", "tera", "moves"} (ids)."""
    team = {}
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [x.strip() for x in block.splitlines() if x.strip()]
        if not lines:
            continue
        head, _, item = lines[0].partition(" @ ")
        m = re.search(r"\(([^()]+)\)\s*$", head.strip())
        species = (
            m.group(1)
            if m and m.group(1) not in ("M", "F")
            else re.sub(r"\s*\([MF]\)\s*$", "", head)
        )
        tera = next((x.split(":", 1)[1] for x in lines if x.startswith("Tera Type:")), "")
        moves = [norm(x[2:]) for x in lines if x.startswith("- ")]
        team[norm(species)] = {"item": norm(item), "tera": norm(tera), "moves": set(moves)}
    return team


def match(species: str, team: dict) -> str | None:
    """The team's key for an engine species id (formes: the longer id holds the other)."""
    s = norm(species)
    if s in team:
        return s
    hits = [k for k in team if k.startswith(s) or s.startswith(k)]
    return hits[0] if len(hits) == 1 else None


def opponent_log(log: str, opp: str, turn: int) -> tuple[dict, dict, dict]:
    """From the log, per opposing species (preview / switch names): moves used before ``turn``,
    moves used from ``turn`` on, and what was revealed before it (item, tera)."""
    nick, before, after, shown = {}, {}, {}, {}
    t = 0
    for line in log.splitlines():
        p = line.split("|")
        if len(p) < 2:
            continue
        if p[1] == "turn":
            t = int(p[2])
        elif p[1] in ("switch", "drag", "replace") and p[2].startswith(opp):
            nick[p[2].split(": ", 1)[1]] = norm(p[3].split(",")[0])
        elif len(p) > 3 and p[2].startswith(opp + "a:"):
            sp = nick.get(p[2].split(": ", 1)[1])
            if sp is None:
                continue
            if p[1] == "move":
                (before if t < turn else after).setdefault(sp, set()).add(norm(p[3]))
            elif t < turn and p[1] in ("-item", "-enditem"):
                shown.setdefault(sp, set()).add("item")
            elif t < turn and p[1] == "-terastallize":
                shown.setdefault(sp, set()).add("tera")
        if t < turn and opp + "a:" in line and "[from] item:" in line:
            sp = nick.get(line.split(opp + "a: ", 1)[1].split("|")[0])
            if sp:
                shown.setdefault(sp, set()).add("item")
    return before, after, shown


def records(worlds: list[str], truth: dict, before: dict, after: dict, shown: dict, pe) -> dict:
    """Coverage and mass of the unrevealed true parts over the opponent's Pokémon in the worlds."""
    per = {}  # truth key -> list of (moves, item, tera) per world
    for w in worlds:
        for mon in pe.State.from_string(w).side_two.pokemon:
            k = match(str(mon.id), truth)
            if k:
                per.setdefault(k, []).append(({norm(str(m.id)) for m in mon.moves}, norm(str(mon.item)),
                                              norm(str(getattr(mon, "tera_type", "")))))  # fmt: skip
    out = {"moves": [], "key": [], "item": [], "tera": [], "unmatched": len(truth) - len(per)}
    for k, ws in per.items():
        tr = truth[k]
        used = before.get(k, set())
        unrevealed = tr["moves"] - used
        key = unrevealed & after.get(k, set())
        for name, items in (("moves", unrevealed), ("key", key)):
            for mv in items:
                share = sum(mv in m for m, _, _ in ws) / len(ws)
                out[name].append(share)
        if "item" not in shown.get(k, set()) and tr["item"]:
            out["item"].append(sum(it == tr["item"] for _, it, _ in ws) / len(ws))
        if "tera" not in shown.get(k, set()) and tr["tera"]:
            out["tera"].append(sum(te == tr["tera"] for _, _, te in ws) / len(ws))
    return {name: ({"n": len(v), "coverage": sum(x > 0 for x in v) / len(v), "mass": sum(v) / len(v)}
                   if v else {"n": 0}) for name, v in out.items() if name != "unmatched"} | {
        "unmatched": out["unmatched"]}  # fmt: skip


def boot(diffs: list[tuple[str, float]], seed: int = 0) -> dict:
    """Mean of paired differences, 95% bootstrap over games."""
    games = {}
    for g, d in diffs:
        games.setdefault(g, []).append(d)
    keys = list(games)
    rng = random.Random(seed)
    means = []
    for _ in range(2000):
        xs = [d for g in (rng.choice(keys) for _ in keys) for d in games[g]]
        means.append(sum(xs) / len(xs))
    means.sort()
    m = sum(d for _, d in diffs) / len(diffs)
    return {
        "mean": round(m, 4),
        "ci95": [round(means[49], 4), round(means[1949], 4)],
        "n": len(diffs),
    }


def summarize(out: list[dict], views: int, skipped, searched: bool) -> dict:
    summary = {"decisions": len(out), "views": views, "skipped": skipped}
    for part in ("moves", "key", "item", "tera"):
        for stat in ("coverage", "mass"):
            pairs = [(r["battle"], r["setmodel"][part][stat] - r["base"][part][stat]) for r in out
                     if r["setmodel"][part].get("n") and r["base"][part].get("n")]  # fmt: skip
            if pairs:
                summary[f"{part}.{stat}"] = {
                    "setmodel": round(statistics.mean(r["setmodel"][part][stat] for r in out if r["setmodel"][part].get("n")), 4),
                    "base": round(statistics.mean(r["base"][part][stat] for r in out if r["base"][part].get("n")), 4),
                    "difference": boot(pairs)}  # fmt: skip
    if searched and out:
        changed = [
            (r["battle"], float(r["setmodel"]["action"] != r["base"]["action"])) for r in out
        ]
        summary["root_action_differs"] = boot(changed)
    return summary


def from_rows(path: Path) -> int:
    """The summary of written rows, against the summary file written with them."""
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x.strip()]
    saved_file = path.with_suffix(".summary.json")
    saved = json.loads(saved_file.read_text(encoding="utf-8")) if saved_file.exists() else {}
    searched = bool(rows) and all("action" in r["setmodel"] for r in rows)
    got = summarize(rows, saved.get("views"), saved.get("skipped"), searched)
    print(json.dumps(got, indent=1))
    if saved:
        same = got == saved
        print(
            f"{'same as' if same else 'DIFFERS from'} {saved_file.name} (views and skipped from it)"
        )
        return 0 if same else 1
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--summarize", type=Path, default=None,
                    help="only summarize these rows (a written .jsonl) and compare")  # fmt: skip
    ap.add_argument("--limit", type=int, default=0, help="views to read (0: all)")
    ap.add_argument("--no-search", action="store_true")
    ap.add_argument("--iterations", type=int, default=1600)
    ap.add_argument("--run-dir", default="data/train/v75/runs/r2-gen1-spall")
    ap.add_argument("--out", default=str(ROOT / "data" / "eval" / "paper" / "e3_coverage.jsonl"))
    a = ap.parse_args()
    if a.summarize:
        return from_rows(a.summarize)
    os.environ["ALPHA_POST_WORLDS"] = str(WORLDS)
    sys.path.insert(0, str(ROOT / "src"))
    logging.disable(logging.WARNING)
    import poke_engine as pe

    from alpha_poke.agents.belief_state import BeliefModel, apply_switches
    from alpha_poke.coach.replays import from_html
    from alpha_poke.train import positions as P

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import replay_map as rm

    log = next(x for x in RUN.glob("*.jsonl") if not x.name.endswith(".players.jsonl"))
    rows = {(r["pair"], r["game"], r.get("attempt", 0)): r
            for r in map(json.loads, log.read_text(encoding="utf-8").splitlines())}  # fmt: skip
    # (battle ids repeat across the run's servers: each replay matched to its row by the teams)
    views = sorted(((f, rows[k]) for k, v in rm.map_replays(log, POOL).items() for f in v.values()),
                   key=lambda x: x[0].name)  # fmt: skip
    beliefs = {b: apply_switches(BeliefModel.load(), sw) for b, sw in BELIEFS.items()}
    batcher = None
    if not a.no_search:
        from alpha_poke.selfplay.batcher import SEARCH_ML, Batcher, parse_ml

        batcher = Batcher(a.run_dir, leaves=8, threads=2, ml=parse_ml(SEARCH_ML))
    if a.limit:
        views = views[: a.limit]
    skipped, out = {"unreadable": 0, "no_decision": 0, "turn_mismatch": 0, "no_team": 0}, []
    with open(a.out, "w", encoding="utf-8") as fh:
        for idx, (f, row) in enumerate(views):
            battle, view = f"{row['battle']}/{row['pair']}.{row['game']}", f.name[0]
            try:
                rep = from_html(f)
            except Exception:  # noqa: BLE001 - a replay the converter cannot read: counted
                skipped["unreadable"] += 1
                continue
            teams = {s: parse_team((POOL / f"{row[f'team_{s}']}.txt").read_text(encoding="utf-8"))
                     for s in "ab"}  # fmt: skip
            prev = {}
            for side in ("p1", "p2"):
                names = {norm(x.split("|")[3].split(",")[0]) for x in rep["log"].splitlines()
                         if x.startswith(f"|poke|{side}|")}  # fmt: skip
                for s in "ab":
                    if names and all(match(n, teams[s]) for n in names):
                        prev[side] = s
            me = next((sd for sd, s in prev.items() if s == view.lower()), None)
            if me is None or len(prev) != 2:
                skipped["no_team"] += 1
                continue
            opp = "p2" if me == "p1" else "p1"
            truth = teams[prev[opp]]
            # (the draw is over both players' decisions, then filtered to ``me``: seeds tried in
            # order until one gives this player's decision; the same seed for both beliefs)
            got = {}
            for k in range(12):
                seed = idx * 100 + k
                got = {}
                for b, bel in beliefs.items():
                    try:
                        ps = P.positions_from_replay(rep, bel, random.Random(seed), per_game=1,
                                                     worlds=WORLDS, side=me)  # fmt: skip
                    except Exception:  # noqa: BLE001
                        ps = []
                    if ps and ps[0].worlds:
                        got[b] = ps[0]
                if got or k == 11:
                    break
            if len(got) < 2:
                skipped["no_decision"] += 1
                continue
            if got["setmodel"].turn != got["base"].turn:
                skipped["turn_mismatch"] += 1
                continue
            turn = got["base"].turn
            before, after, shown = opponent_log(rep["log"], opp, turn)
            rec = {"battle": battle, "view": view, "turn": turn}
            for b, p in got.items():
                rec[b] = records(p.worlds, truth, before, after, shown, pe)
                if batcher is not None:
                    ctx = (list(p.reveal), (p.rating_own, p.rating_opp), p.turn, p.history)
                    r, _ = batcher.submit(
                        p.worlds, [ctx] * len(p.worlds), a.iterations, idx, (0.0, 10.0)
                    ).result()
                    v = r["visits"]
                    rec[b]["action"] = max(range(len(v)), key=v.__getitem__)
            out.append(rec)
            fh.write(json.dumps(rec) + "\n")
    summary = summarize(out, len(views), skipped, batcher is not None)
    print(json.dumps(summary, indent=1))
    Path(a.out).with_suffix(".summary.json").write_text(
        json.dumps(summary, indent=1), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
