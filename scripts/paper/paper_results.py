"""A run's result by the paper's registry (the paper repository's experiments.md, "Common
rules"; 2026-11-13): one result per game (its last attempt), the failure classes, the paired
estimate with its normal 95% interval and a pair bootstrap, Elo "protocol-equivalent", each
agent's success and fallback rates with the sensitivity estimates, protocol draws apart from
natural draws, decision latency and search size, the versions.

  uv run python scripts/paper/paper_results.py <log.jsonl> [--pairs 300] [--json]
  uv run python scripts/paper/paper_results.py --pairs 300 --group fair_test <C6 log> <C6-r2 log> ... \
      --group fair_confirm <log> ...      # replicates and pools combined (2026-11-14): JSON
  uv run python scripts/paper/paper_results.py --pairs 300 --diff <C3 log> <C2 log>
                                          # a paired contrast of two runs on the same pairs

The rules:
- the pairs are fixed in advance (--pairs N: pairs 0..N-1; else the manifest's, else the log's);
  a pair missing a game (an infrastructure failure, retries exhausted or not yet replayed; never
  played) is left out, not replaced: the effective number of pairs and each exclusion's reason;
- an agent failure (no legal decision: an exception, a crash, the server's timer) is that agent's
  loss; each agent's success rate; a sensitivity estimate without the pairs that had one;
- a heuristic fallback that returned a legal action is no failure: the game counts by its result;
  each side's fallback rate, and a sensitivity estimate without every pair in which either game
  had a fallback (whole pairs: the side swap kept);
- the turn cap and the wall-clock cap are protocol draws (0.5), reported apart from natural draws.

Rows logged before 2026-11-13 have no ``end``: eval.arena.end_of infers it (a wall-clock cap then
reads as a natural draw: flagged as "legacy"). The output has counts only: no battle id, no name.
"""

import argparse
import json
import math
import re
import statistics
from pathlib import Path

import numpy as np

from alpha_poke.eval.arena import _score, end_of, final_rows, read_log, score_elo

BOOTSTRAP = 10_000


def sides_fallback(r: dict, side: str) -> int:
    """A game's heuristic fallbacks of one side (the search's and the rule player's)."""
    return int(r.get(f"search_fallbacks_{side}") or 0) + int(r.get(f"fallbacks_{side}") or 0)


def quantile(xs: list[float], q: float) -> float | None:
    if not xs:
        return None
    return float(np.quantile(np.asarray(xs, dtype=float), q))


def paired(scores: list[float], seed: int = 0) -> dict:
    """The paired mean, its normal 95% interval (the arena's ci95_paired), a pair bootstrap's
    percentile interval, Elo protocol-equivalent with the normal interval's ends."""
    n = len(scores)
    if n < 2:  # (one pair: its score, no interval)
        return {"pairs": n} | ({"score": round(scores[0], 4)} if n else {})
    mean = sum(scores) / n
    sd = statistics.stdev(scores)
    ci = 1.96 * sd / math.sqrt(n)
    rng = np.random.default_rng(seed)
    arr = np.asarray(scores, dtype=float)
    boots = arr[rng.integers(0, n, size=(BOOTSTRAP, n))].mean(axis=1)
    lo, hi = np.quantile(boots, [0.025, 0.975])
    return {
        "pairs": n,
        "score": round(mean, 4),
        "ci95": round(ci, 4),
        "interval": [round(mean - ci, 4), round(mean + ci, 4)],
        "bootstrap95": [round(float(lo), 4), round(float(hi), 4)],
        "pair_sd": round(sd, 4),
        "elo": round(score_elo(mean), 1),
        "elo95": [round(score_elo(mean - ci), 1), round(score_elo(mean + ci), 1)],
        "advantage": bool(mean - ci > 0.5),  # (the registry's: the 95% lower bound above 50%)
    }


def latency(rows: list[dict], side: str) -> dict:
    """A side's decision seconds and iterations (median, p90), the lead's seconds, and the
    intervals between its successive decisions (a turn's wall time from its view: the opponent's
    decision time is at most that)."""
    secs, iters, evals, leads, gaps = [], [], [], [], []
    for r in rows:
        dec = r.get(f"dec_{side}") or []
        secs += [d[1] for d in dec]
        iters += [d[2] for d in dec if d[2] is not None]
        evals += [d[3] for d in dec if len(d) > 3 and d[3] is not None]
        gaps += [b[0] - a[0] for a, b in zip(dec, dec[1:], strict=False)]
        if r.get(f"lead_s_{side}") is not None:
            leads.append(r[f"lead_s_{side}"])
    if not secs:
        return {}

    def q(xs):
        return (
            {"median": round(quantile(xs, 0.5), 3), "p90": round(quantile(xs, 0.9), 3)}
            if xs
            else None
        )

    return {"decisions": len(secs), "seconds": q(secs), "iterations": q(iters),
            "network_evals": q(evals), "lead_seconds": q(leads),
            "turn_interval": q(gaps)}  # fmt: skip


FP_START, FP_CHOICE = "Searching for a move", "Choice:"


def _released_seconds(path: str) -> list[float]:
    """(The release's copy.) A lane log's decision seconds from the released extract,
    data/eval/paper/opponent_decisions.json.gz (scripts/paper/opponent_times.py)."""
    import importlib.util  # noqa: PLC0415

    if "_opponent_times" not in globals():
        f = Path(__file__).resolve().parent / "opponent_times.py"
        spec = importlib.util.spec_from_file_location("opponent_times", f)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        globals()["_opponent_times"] = mod
    return globals()["_opponent_times"].released_seconds(path)


def opponent_decisions(logs: list[str]) -> dict:
    """An outside agent's own decision seconds (median, p90) from its timestamped log
    (eval.external._pump, 2026-11-14: each line prefixed with the time it was read): Foul Play's
    "Searching for a move ..." to its "Choice: ..." line. {} for logs without the timestamps (runs
    before 2026-11-14) or without those lines (Metamon)."""
    secs: list[float] = []
    for path in dict.fromkeys(logs):
        if not Path(path).exists():  # (the release's copy: the lane logs are not released)
            secs += _released_seconds(path)
            continue
        try:
            lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        start = None
        for ln in lines:
            t, _, rest = ln.partition(" ")
            try:
                ts = float(t)
            except ValueError:
                break  # (an untimestamped log)
            if FP_START in rest:
                start = ts
            elif FP_CHOICE in rest and start is not None:
                secs.append(ts - start)
                start = None
    if not secs:
        return {}
    return {"decisions": len(secs), "seconds": {"median": round(quantile(secs, 0.5), 3),
                                                "p90": round(quantile(secs, 0.9), 3)}}  # fmt: skip


def seats(rows: list[dict]) -> dict:
    """The games by who challenged (2026-11-14, the harness review): counts and A's mean score
    per seat, descriptive. {} for rows without the field."""
    out = {}
    for name, flag in (("a_challenged", True), ("b_challenged", False)):
        xs = [_score(r) for r in rows if r.get("a_challenges") is flag and _score(r) is not None]
        out[name] = {"games": len(xs), "a_score": round(sum(xs) / len(xs), 4) if xs else None}
    return out if any(v["games"] for v in out.values()) else {}


def failure_classes(rows: list[dict]) -> dict:
    """Every attempt that did not end naturally, by class and side (2026-11-14: the registered
    manual check made visible): agent failures per side; infrastructure failures, and among them
    those the opponent-exit classifier called infrastructure (an exit with a harness error in its
    log's tail: eval.external.HARNESS_ERRORS); protocol draws."""
    out = {"agent_a": 0, "agent_b": 0, "agent_b_by_exit": 0, "infra": 0, "infra_by_exit": 0,
           "turn_cap": 0, "wall_cap": 0}  # fmt: skip
    for r in rows:
        e = end_of(r)
        if e == "agent":
            side = r.get("agent_failure") or "a"
            out[f"agent_{side}"] += 1
            if side == "b" and r.get("failure_log") is not None:
                out["agent_b_by_exit"] += 1
        elif e == "infra":
            out["infra"] += 1
            if r.get("failure_log") is not None:
                out["infra_by_exit"] += 1
        elif e in ("turn_cap", "wall_cap"):
            out[e] += 1
    return out


def outside(rows: list[dict]) -> bool:
    """Side B an outside agent (eval.external's rows: "foulplay(...)" / "metamon(...)"): its
    fallbacks are not observable."""
    return any(str(r.get("bot_b", "")).startswith(("foulplay", "metamon")) for r in rows)


# pools drawn before #78 drew games with replacement (a game in more than one pair)
HISTORICAL = {"fair1000": "1,000 pairs from 992 games", "fair_nov": "800 pairs from 470 games",
              "fair_nov2000": "2,000 pairs from 1,352 games", "fair_nov2000_rest": "fair_nov2000's"}  # fmt: skip


# a cut-short game with no decision for this long before its end: a likely hang (no exception, no
# timer: it ends at the wall-clock cap as a protocol draw -- the manual check decides)
HANG_S = 600


def idle(r: dict) -> dict | None:
    """A game's quiet end: the seconds from each side's last decision (its end) to the game's end;
    flagged when the latest of them is over HANG_S. None without the timestamps (rows before
    2026-11-13 evening)."""
    if r.get("t_end") is None:
        return None
    last = {}
    for s in "ab":
        dec = r.get(f"dec_{s}")
        if dec:
            last[s] = round(r["t_end"] - max(d[0] + d[1] for d in dec), 1)
        elif dec is not None:
            last[s] = round(r["t_end"] - r["t_start"], 1)
    if not last:
        return None
    quiet = min(last.values())  # (since the last decision of either side)
    # (simultaneous turns: the side whose last decision is older did not answer the last request)
    stuck = max(last, key=last.get) if len(last) == 2 and last["a"] != last["b"] else None
    return {
        "since_last_decision_s": last,
        "likely_hang": quiet > HANG_S,
        "likely_side": stuck if quiet > HANG_S else None,
    }


def refs(r: dict, log: str | None) -> dict:
    """Where to look at a game by hand: the run's stdout, the opponent's log, the replays."""
    out = {}
    if r.get("opponent_log"):
        out["opponent_log"] = r["opponent_log"]
    if log:
        d = Path(log).parent
        if (d / "stdout.log").exists():
            out["stdout"] = str(d / "stdout.log")
        for rep in (Path(str(log).removesuffix(".jsonl") + ".replays"), d / "replays"):
            if rep.exists():
                out["replays"] = str(rep)
    return out


def harvest(rows: list[dict], planned: list[int] | None = None, log: str | None = None) -> dict:
    raw = len(rows)
    games = final_rows(rows)
    attempts: dict = {}
    for r in rows:
        k = (r["pair"], r["game"])
        attempts[k] = attempts.get(k, 0) + 1
    by_pair: dict[int, dict[int, dict]] = {}
    for r in games:
        by_pair.setdefault(r["pair"], {})[r["game"]] = r
    pairs = sorted(planned if planned is not None else by_pair)
    n_games = 2 if any(len(g) > 1 for g in by_pair.values()) else 1
    ends = {e: 0 for e in ("natural", "turn_cap", "wall_cap", "infra", "agent")}
    legacy = any("end" not in r for r in games)
    for r in games:
        ends[end_of(r)] += 1
    excluded: dict[int, str] = {}
    scores: dict[int, float] = {}
    for k in pairs:
        g = by_pair.get(k, {})
        if len(g) < n_games:
            excluded[k] = "not played" if not g else "a game not played"
            continue
        bad = [r for r in g.values() if _score(r) is None]
        if bad:
            n_att = max(attempts[(k, r["game"])] for r in bad)
            excluded[k] = f"infrastructure failure ({n_att} attempts)"
            continue
        scores[k] = sum(_score(r) for r in g.values()) / len(g)
    used = [r for k in scores for r in by_pair[k].values()]
    agent = {s: sum(1 for r in used if end_of(r) == "agent" and r.get("agent_failure") == s)
             for s in "ab"}  # fmt: skip
    fb_games = {s: sum(1 for r in used if sides_fallback(r, s)) for s in "ab"}
    no_agent = [v for k, v in scores.items()
                if not any(end_of(r) == "agent" for r in by_pair[k].values())]  # fmt: skip
    no_fb = [v for k, v in scores.items()
             if not any(sides_fallback(r, s) for r in by_pair[k].values() for s in "ab")]  # fmt: skip
    no_protocol = [v for k, v in scores.items()
                   if not any(end_of(r) in ("turn_cap", "wall_cap") for r in by_pair[k].values())]  # fmt: skip
    ext = outside(games)
    # every game that did not end naturally (each attempt), for the manual check of its class:
    # pair, game, attempt, end, the failing side, where to look, a likely hang (idle)
    failures = [{"pair": r["pair"], "game": r["game"], "attempt": r.get("attempt", 0),
                 "end": end_of(r), "side": r.get("agent_failure"),
                 "errors": [r.get("errors_a"), r.get("errors_b")], "turns": r.get("turns"),
                 "detail": (r.get("failed") or "")[:200],
                 "log_tail": (r.get("failure_log") or "")[-600:],
                 "idle": idle(r), "refs": refs(r, log)}
                for r in rows if end_of(r) != "natural"]  # fmt: skip
    natural_draws = sum(1 for r in used if end_of(r) == "natural" and _score(r) == 0.5)
    n_used = len(used)
    reasons: dict[str, int] = {}
    for v in excluded.values():
        reasons[v] = reasons.get(v, 0) + 1
    return {
        "log_rows": raw,
        "games": len(games),
        "replayed_attempts": raw - len(games),
        "planned_pairs": len(pairs),
        "effective_pairs": len(scores),
        "excluded_pairs": {
            "count": len(excluded),
            "reasons": reasons,
            "pairs": sorted(excluded),
        },  # fmt: skip
        "ends": ends,
        "legacy_rows": legacy,
        "result": paired(list(scores.values())),
        "protocol_draws": {
            "turn_cap": sum(1 for r in used if end_of(r) == "turn_cap"),
            "wall_cap": sum(1 for r in used if end_of(r) == "wall_cap"),
        },  # fmt: skip
        "natural_draws": natural_draws,
        "agent_failures": agent,
        "success_rate": {s: round(1 - agent[s] / n_used, 4) if n_used else None for s in "ab"},
        "without_agent_failure_pairs": paired(no_agent),
        "fallback_games": fb_games | ({"b": "not observed"} if ext else {}),
        "fallback_rate": {s: round(fb_games[s] / n_used, 4) if n_used else None for s in "ab"}
        | ({"b": "not observed"} if ext else {}),
        "fallback_decisions": {s: sum(sides_fallback(r, s) for r in used) for s in "ab"}
        | ({"b": "not observed"} if ext else {}),
        "without_fallback_pairs": paired(no_fb),
        "without_protocol_draw_pairs": paired(no_protocol),
        "failures": failures,
        "team_mismatches": sum(1 for r in games if r.get("team_ok") is False),
        "latency": {s: latency(used, s) for s in "ab"},
        "opponent_decisions": opponent_decisions(
            [r["opponent_log"] for r in used if r.get("opponent_log")]
        )
        if ext
        else {},  # fmt: skip
        "seats": seats(used),
        "failure_classes": failure_classes(rows),
        "pair_scores": {k: scores[k] for k in sorted(scores)},
    }


def harvest_excluding(rows: list[dict], planned: list[int] | None, exclude: dict,
                      log: str | None = None) -> dict:  # fmt: skip
    """The primary harvest without the pairs a registered rule sets apart, and those pairs' own
    result beside it (registry 2026-11-14: a pair with a species absent from Foul Play's
    statistics is excluded from the primary estimate and reported separately).
    ``exclude``: {"pairs": [...], "reason": "..."}."""
    if planned is None:
        planned = sorted({r["pair"] for r in rows})
    out_pairs = sorted(set(exclude.get("pairs", [])) & set(planned))
    primary = harvest(rows, [k for k in planned if k not in set(out_pairs)], log)
    apart = harvest(rows, out_pairs, log) if out_pairs else None
    primary["set_apart"] = {
        "reason": exclude.get("reason", ""),
        "pairs": out_pairs,
        "count": len(out_pairs),
        "result": apart["result"] if apart else None,
        "effective_pairs": apart["effective_pairs"] if apart else 0,
    }
    return primary


def signature(r: dict) -> tuple:
    """A game's coarse fingerprint (turns, result, both sides' decision counts, the leads): equal
    for identical games, so the share of replicate games sharing one bounds the share of
    identical games from above (registry 2026-11-14: the replicate check)."""
    return (r.get("turns"), _score(r), len(r.get("dec_a") or []), len(r.get("dec_b") or []),
            r.get("led_a"), r.get("led_b"))  # fmt: skip


# protocol lines that carry no play (time, room, chat, names): left out of a game's battle log
_NOT_PLAY = ("|t:|", "|j|", "|J|", "|l|", "|L|", "|c|", "|c:|", "|raw|", "|inactive|",
             "|inactiveoff|", "|player|", "|title|", "|rated|", "|html|", "|uhtml|", "|n|", "|N|",
             "|-message|", "|timer|", "|chat|")  # fmt: skip


POOLS = Path(__file__).resolve().parents[2] / "data" / "derived" / "teams" / "pools"


def _norm(s: str) -> str:
    return "".join(c for c in s.lower() if c.isalnum())


def team_species(text: str) -> set[str]:
    """A Showdown export's species ids (nicknames: the name in parentheses)."""
    out = set()
    for block in re.split(r"\n\s*\n", text.strip()):
        line = block.strip().splitlines()[0] if block.strip() else ""
        head = re.sub(r"\s*\([MF]\)\s*$", "", line.partition(" @ ")[0].strip())
        m = re.search(r"\(([^()]+)\)\s*$", head)
        out.add(_norm(m.group(1) if m else head))
    return out


def _covers(preview: set[str], team: set[str]) -> bool:
    """Every previewed species in the team (formes: the longer id holds the other, keldeo /
    keldeoresolute)."""
    return bool(preview) and all(
        any(p == t or p.startswith(t) or t.startswith(p) for t in team) for p in preview
    )


def _preview(text: str) -> dict[str, set[str]]:
    """The team preview per Showdown side, from a replay's battle log."""
    out: dict[str, set[str]] = {"p1": set(), "p2": set()}
    for x in text.splitlines():
        x = x.strip()
        if x.startswith("|poke|p1|") or x.startswith("|poke|p2|"):
            f = x.split("|")
            out[f[2]].add(_norm(f[3].split(",")[0]))
    return out


def replay_files(
    rows: list[dict], replays: Path | None, pool: Path | None = None
) -> dict[tuple, dict[str, Path]]:
    """(pair, game, attempt) -> {"A": file, "B": file}: which kept replay is which game (issue
    #124). Battle ids repeat across a run's Showdown servers (eval_pairs with several processes),
    so a file is matched to the row with its battle id whose teams cover its preview, team a on p1
    exactly when A challenges (the challenger is p1). Without the pool's team files a file is
    matched only when its id is unique among the rows. Rows without a unique match are left out."""
    if replays is None or not replays.is_dir():
        return {}
    by_battle: dict[str, list[dict]] = {}
    for r in rows:
        if r.get("battle"):
            by_battle.setdefault(r["battle"], []).append(r)
    teams: dict[str, set[str] | None] = {}

    def species(name: str | None) -> set[str] | None:
        if name not in teams:
            f = pool / f"{name}.txt" if pool is not None and name else None
            teams[name] = (team_species(f.read_text(encoding="utf-8"))
                           if f is not None and f.exists() else None)  # fmt: skip
        return teams[name]

    def fits(r: dict, pv: dict) -> bool:
        a, b = species(r.get("team_a")), species(r.get("team_b"))
        if a is None or b is None:
            return False
        p1, p2 = (a, b) if r.get("a_challenges") else (b, a)
        return _covers(pv["p1"], p1) and _covers(pv["p2"], p2)

    out: dict[tuple, dict[str, Path]] = {}
    for f in sorted(replays.glob("*.html")):
        m = re.search(r" - (.+)\.html$", f.name)
        cands = by_battle.get(m.group(1), []) if m else []
        if pool is not None:
            pv = _preview(f.read_text(encoding="utf-8", errors="replace"))
            cands = [r for r in cands if fits(r, pv)]
        if len(cands) == 1:
            r = cands[0]
            out.setdefault((r["pair"], r["game"], r.get("attempt", 0)), {})[f.name[0]] = f
    return out


def battle_log(f: Path | None) -> tuple | None:
    """A game's battle log from its kept replay (side A's file ``A... - <battle>.html``), the lines
    without time, room, chat or names (registry 2026-11-14, the review of the whole plan: the
    replicate check compares exact battle logs); None if the replay is missing."""
    if f is None or not f.exists():
        return None
    text = f.read_text(encoding="utf-8", errors="replace")
    i = text.find('class="battle-log-data">')
    if i < 0:
        return None
    body = text[i + len('class="battle-log-data">') :]
    body = body[: body.find("</script>")]
    lines = [x.strip() for x in body.splitlines()]
    names = {}  # (the accounts differ between runs and lanes: each name read as its side)
    for x in lines:
        if x.startswith("|player|"):
            p = x.split("|")
            if len(p) > 3 and p[3]:
                names[p[3]] = p[2]
    out = []
    for x in lines:
        if not x.startswith("|") or x == "|" or x.startswith(_NOT_PLAY):
            continue
        for name, side in names.items():  # (|win|, |-sidestart|p1: <name>, ...)
            x = x.replace(name, side)
        out.append(x)
    return tuple(out)


def exact_duplicates(
    reps: list[list[dict]], replays: list[Path | None], pool: Path | None = None
) -> dict:
    """The replicate check on exact battle logs: per (pair, game), the replicates' games whose
    whole battle log (play lines only) equals another replicate's; games without a kept replay
    (or whose replay cannot be told apart from another game's: ``replay_files``) are counted
    apart."""
    logs: dict[tuple, list] = {}
    missing = 0
    for i, rows in enumerate(reps):
        rd = replays[i] if i < len(replays) else None
        files = replay_files(rows, rd, pool)
        for r in final_rows(rows):
            if _score(r) is None:
                continue
            bl = battle_log(files.get((r["pair"], r["game"], r.get("attempt", 0)), {}).get("A"))
            if bl is None:
                missing += 1
                continue
            logs.setdefault((r["pair"], r["game"]), []).append((i, bl))
    games = same = 0
    for v in logs.values():
        games += len(v)
        same += sum(1 for i, b in v if any(j != i and c == b for j, c in v))
    return {"games": games, "identical_to_another": same, "without_replay": missing,
            "share": round(same / games, 4) if games else None}  # fmt: skip


def difference(x: list[dict], y: list[dict], planned: list[int] | None = None) -> dict:
    """A paired contrast of two runs on the same pairs (registry 2026-11-14: C3 - C2, C4 - C1): the
    per-pair difference of A's scores (points), over the pairs scored in both, with its normal 95%
    interval and a pair bootstrap."""
    hx, hy = harvest(x, planned), harvest(y, planned)
    keys = sorted(set(hx["pair_scores"]) & set(hy["pair_scores"]))
    d = [hx["pair_scores"][k] - hy["pair_scores"][k] for k in keys]
    out = {"pairs": len(d), "x": paired([hx["pair_scores"][k] for k in keys]),
           "y": paired([hy["pair_scores"][k] for k in keys])}  # fmt: skip
    if len(d) < 2:
        return out
    mean, sd = sum(d) / len(d), statistics.stdev(d)
    ci = 1.96 * sd / math.sqrt(len(d))
    rng = np.random.default_rng(0)
    arr = np.asarray(d, dtype=float)
    lo, hi = np.quantile(arr[rng.integers(0, len(d), size=(BOOTSTRAP, len(d)))].mean(axis=1),
                         [0.025, 0.975])  # fmt: skip
    return out | {"difference": round(mean, 4), "interval": [round(mean - ci, 4), round(mean + ci, 4)],
                  "bootstrap95": [round(float(lo), 4), round(float(hi), 4)]}  # fmt: skip


def pooled(
    groups: list[tuple[str, list[list[dict]]]],
    planned: list[int] | None = None,
    replays: list[list[Path | None]] | None = None,
) -> dict:
    """Replicates and pools combined (registry 2026-11-14): ``groups`` = [(pool label, [each
    replicate's log rows])]. Each replicate is harvested by the common rules; a pair's score is the
    mean over the replicates in which it was scored (a pair scored in none is left out); the unit
    of inference is the (pool, pair), its interval ``paired``'s (normal and pair bootstrap). The
    between-pair share rho = s_b^2 / (s_b^2 + s_w^2) from the pairs scored in every replicate
    (s_w^2 the mean within-pair variance, s_b^2 = var(pair means) - s_w^2 / k, floored at 0);
    the replicate check: the share of games whose signature equals another replicate's of the
    same pair and game (an upper bound), and, where the replicates' replays are given, the share
    whose exact battle log equals another's (registry 2026-11-14: the rule reads this one)."""
    means: list[float] = []
    per_group: dict[str, dict] = {}
    full: list[list[float]] = []
    same = total = 0
    exact = {"games": 0, "identical_to_another": 0, "without_replay": 0}
    for gi, (label, reps) in enumerate(groups):
        hs = [harvest(rows, planned) for rows in reps]
        keys = sorted(set().union(*(h["pair_scores"] for h in hs))) if hs else []
        gmeans = []
        for k in keys:
            xs = [h["pair_scores"][k] for h in hs if k in h["pair_scores"]]
            gmeans.append(sum(xs) / len(xs))
            if len(xs) == len(hs) and len(hs) > 1:
                full.append(xs)
        means += gmeans
        sigs: dict[tuple, list] = {}
        for i, rows in enumerate(reps):
            for r in final_rows(rows):
                if _score(r) is not None:
                    sigs.setdefault((r["pair"], r["game"]), []).append((i, signature(r)))
        for v in sigs.values():
            total += len(v)
            same += sum(1 for i, s in v if any(j != i and t == s for j, t in v))
        if replays is not None and gi < len(replays):
            # (the group's label names its pool: the team files tell games with one id apart)
            pool = POOLS / label if (POOLS / label).is_dir() else None
            e = exact_duplicates(reps, replays[gi], pool)
            for key in exact:
                exact[key] += e[key]
        per_group[label] = {"replicates": [h["result"] for h in hs],
                            "pairs": len(gmeans), "result": paired(gmeans)}  # fmt: skip
    rho = None
    if len(full) >= 2:
        k = len(full[0])
        sw = sum(statistics.variance(xs) for xs in full) / len(full)
        sb = max(0.0, statistics.variance([sum(xs) / k for xs in full]) - sw / k)
        rho = round(sb / (sb + sw), 4) if sb + sw > 0 else None
    return {"result": paired(means), "groups": per_group, "rho": rho, "rho_pairs": len(full),
            "replicate_check": {"games": total, "sharing_a_signature": same,
                                "share": round(same / total, 4) if total else None}
            | ({"exact": exact | {"share": round(exact["identical_to_another"] / exact["games"], 4)
                                  if exact["games"] else None}} if replays is not None else {})}  # fmt: skip


def sidecars(log: Path) -> dict:
    """The run's meta (settings, commit), versions manifest and resolved player settings."""
    stem = str(log).removesuffix(".jsonl")
    out = {}
    for key, suffix in (("meta", ".meta.json"), ("versions", ".versions.json")):
        p = Path(stem + suffix)
        if p.exists():
            out[key] = json.loads(p.read_text(encoding="utf-8"))
    p = Path(stem + ".players.jsonl")
    if p.exists():
        cfgs = [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        distinct = {json.dumps({k: v for k, v in c.items() if k not in ("time", "pid", "lane")},
                               sort_keys=True) for c in cfgs}  # fmt: skip
        out["players"] = {"lanes": len(cfgs), "distinct": [json.loads(d) for d in distinct]}
    return out


def markdown(name: str, h: dict, side: dict) -> str:
    r = h["result"]
    lines = [f"## {name}", ""]
    if r.get("pairs", 0) >= 2:
        lines.append(
            f"A's score **{r['score']:.1%} ± {r['ci95']:.1%}** (normal 95%: {r['interval'][0]:.1%}"
            f" .. {r['interval'][1]:.1%}; pair bootstrap {r['bootstrap95'][0]:.1%} .. "
            f"{r['bootstrap95'][1]:.1%}), Elo {r['elo']:+.0f} [{r['elo95'][0]:+.0f}, "
            f"{r['elo95'][1]:+.0f}] protocol-equivalent; pair SD {r['pair_sd']:.3f}."
        )
    sa = h.get("set_apart")
    if sa and sa["count"]:
        rr = sa["result"] or {}
        lines.append(
            f"Set apart by a registered rule ({sa['reason']}): {sa['count']} pairs, reported "
            f"separately: score {rr.get('score', float('nan')):.1%} over {sa['effective_pairs']} "
            "effective pairs."
        )
    ex = h["excluded_pairs"]
    lines += [
        "",
        "| item | value |",
        "|---|---|",
        f"| pairs planned / effective | {h['planned_pairs']} / {h['effective_pairs']} |",
        f"| pairs left out (reasons) | {ex['count']} {json.dumps(ex['reasons'])} |",
        f"| games (log rows; replayed attempts) | {h['games']} ({h['log_rows']}; {h['replayed_attempts']}) |",
        f"| ends | {json.dumps(h['ends'])}{' (legacy rows: ends inferred)' if h['legacy_rows'] else ''} |",
        f"| protocol draws: turn cap / wall-clock cap | {h['protocol_draws']['turn_cap']} / {h['protocol_draws']['wall_cap']} |",
        f"| natural draws | {h['natural_draws']} |",
        f"| agent failures A / B (success rate) | {h['agent_failures']['a']} / {h['agent_failures']['b']} "
        f"({h['success_rate']['a']} / {h['success_rate']['b']}) |",
        f"| without agent-failure pairs | {_short(h['without_agent_failure_pairs'])} |",
        f"| fallback games A / B (rate; decisions) | {h['fallback_games']['a']} / {h['fallback_games']['b']} "
        f"({h['fallback_rate']['a']} / {h['fallback_rate']['b']}; {h['fallback_decisions']['a']} / "
        f"{h['fallback_decisions']['b']}) |",
        f"| without fallback pairs | {_short(h['without_fallback_pairs'])} |",
        f"| without protocol-draw pairs | {_short(h['without_protocol_draw_pairs'])} |",
        f"| cut-short games to check by hand (rows: {', '.join(f'{k} {v}' for k, v in _ends(h['failures']).items())}) "
        f"| {len(h['failures'])}; likely hangs (no decision for {HANG_S // 60} min before the end) "
        f"{sum(1 for f in h['failures'] if (f['idle'] or {}).get('likely_hang'))} |",
        f"| team mismatches | {h['team_mismatches']} |",
    ]  # fmt: skip
    for s in "ab":
        lat = h["latency"][s]
        if lat:
            lines.append(
                f"| side {s.upper()} latency s (median / p90); iterations; network evals; lead s; "
                f"turn interval | {_q(lat['seconds'])}; {_q(lat['iterations'])}; "
                f"{_q(lat['network_evals'])}; {_q(lat['lead_seconds'])}; "
                f"{_q(lat['turn_interval'])} ({lat['decisions']} decisions) |"
            )
    od = h.get("opponent_decisions") or {}
    if od:
        lines.append(f"| side B's own decision s (median / p90; its timestamped log) | "
                     f"{_q(od['seconds'])} ({od['decisions']} decisions) |")  # fmt: skip
    if h.get("seats"):
        st = h["seats"]
        lines.append(f"| seat: A challenged / B challenged (games; A's score) | "
                     f"{st['a_challenged']['games']} / {st['b_challenged']['games']} "
                     f"({st['a_challenged']['a_score']} / {st['b_challenged']['a_score']}) |")  # fmt: skip
    if h.get("failure_classes"):
        lines.append(f"| failure classes, every attempt | {json.dumps(h['failure_classes'])} |")
    meta = side.get("meta", {})
    pool = str(
        (meta.get("args") or {}).get("pool")
        or (side.get("versions") or {}).get("pool", {}).get("path")
        or ""
    )
    pname = Path(pool).name if pool else None
    if pname:
        note = (
            f" -- historical, drawn with replacement ({HISTORICAL[pname]}; #78)"
            if pname in HISTORICAL
            else ""
        )
        lines.append(f"| pool | {pname}{note} |")
    if meta:
        lines.append(f"| commit (dirty) | {meta.get('commit')} ({meta.get('dirty')}) |")
    v = side.get("versions")
    if v:
        lines.append(f"| versions | {versions_line(v)} |")
    if h["failures"]:
        lines += ["", "Cut-short games (every attempt; the manual check of their class):", "",
                  "| pair | game | attempt | end | side | turns | idle s (a / b) | likely hang | look at |",
                  "|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for f in h["failures"]:
            i = f["idle"] or {}
            q = i.get("since_last_decision_s") or {}
            lines.append(f"| {f['pair']} | {f['game']} | {f['attempt']} | {f['end']} | {f['side'] or ''} | "
                         f"{f['turns']} | {q.get('a', '-')} / {q.get('b', '-')} | "
                         f"{(i.get('likely_side') or 'yes') if i.get('likely_hang') else ''} | "
                         f"{', '.join(f['refs'].values())} |")  # fmt: skip
    return "\n".join(lines)


def versions_line(v: dict) -> str:
    """The manifest in one line: code, Showdown, engine, outside agent, the frozen files (hash
    prefixes); the whole manifest is in the JSON output."""
    code = v.get("code", {})
    parts = [f"code {str(code.get('commit'))[:8]} ({len(code.get('dirty_files') or [])} files uncommitted)",
             f"Showdown {str(v.get('showdown', {}).get('commit'))[:8]}",
             f"engine {v.get('engine', {}).get('poke_engine_patch')} (patches {str(v.get('engine', {}).get('patches_tree'))[:8]})"]  # fmt: skip
    if "foul_play" in v:
        fp = v["foul_play"]
        parts.append(f"Foul Play {str(fp.get('commit'))[:8]}, stats {fp.get('smogon_stats_month')}")
    if "metamon" in v:
        mm = v["metamon"]
        parts.append(
            f"Metamon {str(mm.get('commit'))[:8]}, preview {str(mm.get('team_preview_sha256'))[:8]}"
        )
    parts.append(", ".join(f"{k.split('/')[-2] if k.count('/') > 1 else k} {str(h)[:8]}"
                           for k, h in (v.get("frozen") or {}).items()))  # fmt: skip
    return "; ".join(parts)


def _ends(failures: list) -> dict:
    out: dict = {}
    for f in failures:
        out[f["end"]] = out.get(f["end"], 0) + 1
    return out


def _short(p: dict) -> str:
    if p.get("pairs", 0) < 2:
        return f"{p.get('pairs', 0)} pairs"
    return f"{p['score']:.1%} ± {p['ci95']:.1%} ({p['pairs']} pairs)"


def _q(x) -> str:
    return "-" if not x else f"{x['median']} / {x['p90']}"


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("log", nargs="?")
    ap.add_argument("--group", nargs="+", action="append", default=[], metavar="LABEL LOG",
                    help="replicates and pools combined (registry 2026-11-14): a pool's label then "
                         "its replicates' logs; repeat per pool")  # fmt: skip
    ap.add_argument(
        "--pairs",
        type=int,
        default=0,
        help="the planned pairs 0..N-1 (0: the manifest's or the log's)",
    )
    ap.add_argument("--diff", nargs=2, metavar=("LOG_X", "LOG_Y"),
                    help="a paired contrast of two runs on the same pairs: X - Y (registry "
                         "2026-11-14: C3 - C2, C4 - C1)")  # fmt: skip
    ap.add_argument("--exclude-pairs", metavar="FILE",
                    help='JSON {"pairs": [...], "reason": "..."}: pairs set apart by a registered '
                         "rule (2026-11-14: species absent from Foul Play's statistics), reported "
                         "separately")  # fmt: skip
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.diff:
        planned = list(range(a.pairs)) if a.pairs else None
        print(json.dumps(difference(read_log(a.diff[0]), read_log(a.diff[1]), planned), indent=1))
        raise SystemExit(0)
    if a.group:
        planned = list(range(a.pairs)) if a.pairs else None
        groups = [(g[0], [read_log(x) for x in g[1:]]) for g in a.group]
        replays = [[Path(str(x).removesuffix(".jsonl") + ".replays") for x in g[1:]]
                   for g in a.group]  # fmt: skip
        print(json.dumps(pooled(groups, planned, replays), indent=1, default=str))
        raise SystemExit(0)
    if not a.log:
        ap.error("a log, or --group")
    log = Path(a.log)
    side = sidecars(log)
    planned = list(range(a.pairs)) if a.pairs else None
    if planned is None and side.get("versions", {}).get("pairs"):
        planned = list(range(int(side["versions"]["pairs"])))
    if a.exclude_pairs:
        exclude = json.loads(Path(a.exclude_pairs).read_text(encoding="utf-8"))
        h = harvest_excluding(read_log(str(log)), planned, exclude, str(log))
    else:
        h = harvest(read_log(str(log)), planned, str(log))
    if a.json:
        print(json.dumps(h | {"sidecars": side}, indent=1, default=str))
    else:
        print(markdown(log.stem.split("_", 1)[-1], h, side))
