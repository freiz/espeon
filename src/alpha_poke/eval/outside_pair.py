"""Two outside agents against each other on a local server (E14, protocol v8, 2026-11-19).

E14 plays Kakuna (side A, C2's settings) against Foul Play (side B, C1's) on the paired schedule
of eval.external: within a pair the teams are exchanged and the challenger alternates; each lane
plays its games one at a time, one seat per pair of processes (an agent's role, challenger or
acceptor, is fixed for its process's life, as in eval.external).

Neither side is our bot, so nothing on our side sees the battle. The result comes from the
server: a dedicated Showdown copy (scripts/start_showdown.sh with SHOWDOWN_LOGGED=1: the same
commit, ``logchallenges`` on) saves every finished battle as
``logs/<month>/<format>/<day>/<room>.log.json`` with both players, the winner, the turns and both
teams. A game's row takes those, and the team check compares both teams' species with the
schedule's. Nothing is read from either agent's output.

Scoring follows eval.arena: a game at or past the turn cap is a draw (neither agent stops there);
a game whose teams differ from the schedule's, or that did not finish (a process exited, or no
battle finished within the game timeout), is an infrastructure failure, replayed by --resume up
to the arena's limit. An agent's crash counts as infrastructure here: the server's log cannot
tell it from the harness's (registry 2026-11-19 14:30).
"""

import json
import logging
import os
import subprocess
import threading
import time
from dataclasses import asdict, replace
from pathlib import Path

from alpha_poke.eval.arena import (
    GAME_TIMEOUT,
    TURN_CAP,
    _base,
    _species,
    make_schedule,
    pair_schedule,
    read_log,
    run_meta,
    summarize,
    unplayed,
    write_meta,
)
from alpha_poke.eval.external import _log_command, _opponent_cmd, _pump, lane_plan
from alpha_poke.teams import DEFAULT_POOL, load_team_files

ROOT = Path(__file__).resolve().parents[3]
LOGGED_SHOWDOWN = ROOT / "vendor" / "pokemon-showdown-logged"
POLL_S = 5.0


def _to_id(name: str) -> str:
    return "".join(c for c in (name or "").lower() if c.isalnum())


def server_battles(root: Path, names: tuple[str, str], since: float) -> list[dict]:
    """The finished battles between the two named players in a logging server's battle logs
    (files written since ``since``, a Unix time), in the order the server created their rooms."""
    want = {_to_id(n) for n in names}
    out = []
    for f in root.glob("logs/*/*/*/*.log.json"):
        try:
            if f.stat().st_mtime < since:
                continue
            d = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):  # (a file being written: read on the next poll)
            continue
        if {_to_id(d.get("p1", "")), _to_id(d.get("p2", ""))} == want:
            out.append(d)

    def room_no(d: dict) -> int:
        tail = str(d.get("roomid", "")).rsplit("-", 1)[-1]
        return int(tail) if tail.isdigit() else 0

    return sorted(out, key=room_no)


def team_species(team: list[dict]) -> list[str]:
    """A battle log's team (Showdown's JSON sets): its base species, sorted (as arena._species)."""
    return sorted(_base(p.get("species") or p.get("name") or "") for p in team or [])


def row_of(m, d: dict, name_a: str, labels: tuple[str, str], expected: dict) -> dict:
    """One game's row (eval.arena's fields) from the server's battle log ``d``; A is ``name_a``."""
    a_p1 = _to_id(d.get("p1", "")) == _to_id(name_a)
    team_a, team_b = (
        (d.get("p1team"), d.get("p2team")) if a_p1 else (d.get("p2team"), d.get("p1team"))
    )
    team_ok = (
        team_species(team_a) == expected[m.team_a] and team_species(team_b) == expected[m.team_b]
    )
    turns = int(d.get("turns") or 0)
    winner = _to_id(d.get("winner") or "")
    capped = turns >= TURN_CAP
    end = "infra" if not team_ok else ("turn_cap" if capped else "natural")
    return asdict(m) | {
        "bot_a": labels[0],
        "bot_b": labels[1],
        "battle": d.get("roomid"),
        "a_won": None if not winner else winner == _to_id(name_a),
        "turns": turns,
        "capped": capped,
        "team_ok": team_ok,
        "a_p1": a_p1,
        "fallbacks_a": 0,
        "fallbacks_b": 0,
        "end": end,
        "result_source": "server battle log",
    }


def _start(cmd, cwd, env, log_file):
    proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    pump = threading.Thread(target=_pump, args=(proc.stdout, log_file), daemon=True)
    pump.start()
    return proc, pump


def _stop(proc, pump) -> None:
    if proc.poll() is None:
        proc.terminate()
    try:
        proc.wait(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
    pump.join(timeout=5)


def _lane(opp_a, opp_b, matches, port, pool_dir, lane, log_path, run_dir, root, timeout, lock):
    """One lane's matches, a seat's run at a time: the acceptor's process starts first, then the
    challenger's; the server's logs are polled until the run's battles are all there, a process
    exits, or no battle finishes within ``timeout``. The games found are written in schedule
    order; a game not finished is an infrastructure row and the lane restarts with new players
    (fresh names) for the rest, as eval.external's lanes do."""
    expected = {k: _species(v) for k, v in load_team_files(pool_dir).items()}
    k, restarts = 0, 0
    while k < len(matches):
        tag = f"{os.getpid() % 10000}l{lane}" + (f"r{restarts}" if restarts else "")
        name_a, name_b = f"oa{tag}", f"ob{tag}"
        a_challenges = matches[k].a_challenges
        stop = k
        while stop < len(matches) and matches[stop].a_challenges == a_challenges:
            stop += 1
        left = matches[k:stop]
        # (_opponent_cmd builds a process that plays each match's team_b against a player whose
        # flag says whether that player challenges; A plays team_a, so its copy of the matches
        # carries team_a as team_b)
        cmd_b, cwd_b, env_b, label_b = _opponent_cmd(opp_b, port, name_b, name_a, a_challenges, left,
                                                     pool_dir, run_dir, f"{lane}b", restarts)  # fmt: skip
        mirror = [replace(m, team_b=m.team_a) for m in left]
        cmd_a, cwd_a, env_a, label_a = _opponent_cmd(opp_a, port, name_a, name_b, not a_challenges,
                                                     mirror, pool_dir, run_dir, f"{lane}a", restarts)  # fmt: skip
        suffix = f"_r{restarts}" if restarts else ""
        logs = {s: open(run_dir / f"agent_{s}_lane{lane}{suffix}.log", "w", encoding="utf-8")
                for s in "ab"}  # fmt: skip
        with lock:
            _log_command(log_path, f"{lane}a", restarts, cmd_a)
            _log_command(log_path, f"{lane}b", restarts, cmd_b)
        first, second = (("b", cmd_b, cwd_b, env_b, opp_b), ("a", cmd_a, cwd_a, env_a, opp_a))
        if not a_challenges:  # (A accepts: A's process starts first)
            first, second = second, first
        t0 = time.time()
        procs = {}
        failed = None
        try:
            procs[first[0]] = _start(first[1], first[2], first[3], logs[first[0]])
            time.sleep(first[4].get("login_wait", 6))
            procs[second[0]] = _start(second[1], second[2], second[3], logs[second[0]])
            last, seen = time.time(), 0
            while True:
                time.sleep(POLL_S)
                done = server_battles(root, (name_a, name_b), t0 - 5)
                if len(done) > seen:
                    last, seen = time.time(), len(done)
                if len(done) >= len(left):
                    break
                dead = [s for s, (p, _) in procs.items() if p.poll() is not None]
                if dead:
                    time.sleep(10)  # (a battle that ended with the exit: its log written)
                    done = server_battles(root, (name_a, name_b), t0 - 5)
                    failed = f"agent {', '.join(dead)}'s process exited"
                    break
                if time.time() - last > timeout:
                    failed = f"no finished battle in {timeout:.0f}s"
                    break
        finally:
            for p, pump in procs.values():
                _stop(p, pump)
            for f in logs.values():
                f.close()
        rows = [row_of(m, d, name_a, (label_a, label_b), expected)
                for m, d in zip(left, done[: len(left)], strict=False)]  # fmt: skip
        if len(rows) < len(left):
            m = left[len(rows)]
            rows.append(asdict(m) | {"bot_a": label_a, "bot_b": label_b, "battle": None,
                                     "a_won": None, "turns": None, "capped": False,
                                     "team_ok": False, "fallbacks_a": 0, "fallbacks_b": 0,
                                     "end": "infra", "failed": failed or "unfinished"})  # fmt: skip
            logging.getLogger(__name__).warning(
                "lane %s, pair %d game %d: %s; the lane restarts", lane, m.pair, m.game, failed
            )
        stamp = {"t_seat_start": round(t0, 1), "t_seat_end": round(time.time(), 1),
                 "agent_logs": [str(run_dir / f"agent_{s}_lane{lane}{suffix}.log") for s in "ab"]}  # fmt: skip
        with lock, open(log_path, "a", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r | stamp) + "\n")
        k += len(rows)
        restarts += 1


def run_outside_pair(opp_a: dict, opp_b: dict, n_pairs: int, pool_dir: str = str(DEFAULT_POOL),
                     port: int = 8010, lanes: int = 2, seed: int = 0, log_dir: str = "data/eval",
                     pairs: bool = False, resume: str = "", root: Path = LOGGED_SHOWDOWN,
                     timeout: float = GAME_TIMEOUT) -> dict:  # fmt: skip
    """Paired run of outside agent ``opp_a`` (side A) against ``opp_b`` on the logging server at
    ``port`` (its checkout ``root``); ``opp_*`` as eval.external's ``opp``."""
    if not (root / "config" / "config.js").exists():
        raise SystemExit(
            f"{root}: no logging server (scripts/start_showdown.sh with SHOWDOWN_LOGGED=1)"
        )
    if pairs:
        schedule = pair_schedule(pool_dir, n_pairs)
    else:
        schedule = make_schedule(sorted(load_team_files(pool_dir)), n_pairs, seed)
    left = unplayed(schedule, read_log(resume)) if resume else schedule
    lane_matches = [ms for ms in lane_plan(left, lanes) if ms]

    def tag(o: dict) -> str:
        return (f"foulplay{o['search_ms']}x{o['parallelism']}" if o["kind"] == "foulplay"
                else f"metamon_{o['agent']}")  # fmt: skip

    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}_{tag(opp_a)}_vs_{tag(opp_b)}"
    run_dir = Path(log_dir) / "external" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    log_path = resume or str(Path(log_dir) / f"{run_id}.jsonl")
    write_meta(log_path, run_meta(tag(opp_a), tag(opp_b), opp_a=opp_a, opp_b=opp_b,
                                  n_pairs=n_pairs, pool=pool_dir, port=port,
                                  lanes=len(lane_matches), seed=seed, pairs=pairs, resume=resume,
                                  run_dir=str(run_dir), server=str(root)), bool(resume))  # fmt: skip
    lock = threading.Lock()
    t0 = time.time()
    threads = [threading.Thread(target=_lane, args=(opp_a, opp_b, ms, port, pool_dir, i, log_path,
                                                    run_dir, root, timeout, lock))
               for i, ms in enumerate(lane_matches)]  # fmt: skip
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    rows = [json.loads(x) for x in Path(log_path).read_text(encoding="utf-8").splitlines() if x]
    return summarize(rows) | {"log": log_path, "seconds": round(time.time() - t0, 1),
                              "agent_logs": str(run_dir)}  # fmt: skip
