"""Paired evaluation against Foul Play running as a separate process (local server only).

Each *lane* = one Foul Play process + one of our bots, playing a fixed sequence of matches:
  * our side switches team with ``update_team`` before every match;
  * Foul Play gets a ``--team-list`` file with its teams in the same order (it loads the next
    team before every battle), so the paired schedule (teams exchanged within a pair) holds;
  * who challenges follows the schedule (``Match.a_challenges``: within a pair the challenger
    alternates; 2026-11-14, the harness review: before, the lane's parity decided, the same for
    both games of a pair and re-dealt by a resume). The opponent process's role (accept or
    challenge) is fixed for its life, so ``lane_plan`` gives each lane the games of one seat where
    the lanes allow, and a lane that must play both seats restarts its opponent at the switch.
Foul Play runs with FP_OFFLINE=1 (it can never download anything) against ws://localhost.
Per-game rows go to the usual arena JSONL; Foul Play's own logs are kept per lane, each line
prefixed with the wall-clock time it was read (2026-11-14: its decision times, paper_results).
"""

import asyncio
import json
import logging
import multiprocessing as mp
import os
import shutil
import subprocess
import threading
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
from pathlib import Path

from alpha_poke.eval.arena import (
    GAME_TIMEOUT,
    TURN_CAP,
    _base,
    _species,
    decisions_of,
    log_players,
    make_schedule,
    pair_schedule,
    read_log,
    run_meta,
    summarize,
    unplayed,
    write_meta,
    yield_to_ladder,
)
from alpha_poke.teams import DEFAULT_POOL, load_team_files

ROOT = Path(__file__).resolve().parents[3]
FP = ROOT / "external" / "foul-play"
FP_TEAMS = FP / "fp" / "teams" / "teams" / "alphapoke"


def _install_teams(pool_dir: str) -> dict[str, str]:
    """Copy the pool's Showdown-export files where Foul Play can load them."""
    dst = FP_TEAMS / Path(pool_dir).name
    dst.mkdir(parents=True, exist_ok=True)
    names = {}
    for f in sorted(Path(pool_dir).glob("*.txt")):
        shutil.copy(f, dst / f.stem)
        names[f.stem] = f"alphapoke/{Path(pool_dir).name}/{f.stem}"
    return names


def _opponent_cmd(opp, port, opp_name, our_name, we_challenge, matches, pool_dir, run_dir, lane,
                  restart: int = 0):  # fmt: skip
    """(command, cwd, env, label) of the opponent process for one lane.
    opp = {"kind": "foulplay", "search_ms", "parallelism"} or {"kind": "metamon", "agent", ...}."""
    if opp["kind"] == "metamon":
        return _metamon_cmd(opp, port, opp_name, our_name, we_challenge, matches, pool_dir, run_dir,
                            lane, restart)  # fmt: skip
    assert opp["kind"] == "foulplay", opp
    fp_names = _install_teams(pool_dir)
    list_file = FP_TEAMS / "lists" / f"{run_dir.name}_lane{lane}_r{restart}.txt"
    list_file.parent.mkdir(parents=True, exist_ok=True)
    list_file.write_text("\n".join(fp_names[m.team_b] for m in matches) + "\n")
    cmd = [
        str(FP / ".venv" / "bin" / "python"), "run.py",
        "--websocket-uri", f"ws://localhost:{port}/showdown/websocket",
        "--ps-username", opp_name, "--pokemon-format", "gen9ou",
        "--team-list", str(list_file.relative_to(FP / "fp" / "teams" / "teams")),
        "--run-count", str(len(matches)),
        "--search-time-ms", str(opp["search_ms"]),
        "--search-parallelism", str(opp["parallelism"]),
        "--save-replay", "never", "--log-level", "INFO",
    ]  # fmt: skip
    cmd += (
        ["--bot-mode", "accept_challenge"]
        if we_challenge
        else ["--bot-mode", "challenge_user", "--user-to-challenge", our_name]
    )
    label = f"foulplay({opp['search_ms']}ms x{opp['parallelism']})"
    return cmd, FP, dict(os.environ, FP_OFFLINE="1"), label


# Metamon (https://github.com/UT-Austin-RPL/metamon): a separate checkout with its own venv, run
# through its local_scripts/evaluate_seq.py (teams taken in file order; the attention: --attention)
METAMON = Path(os.environ.get("METAMON_DIR", str(Path.home() / "Source" / "metamon")))


def _metamon_cmd(opp, port, opp_name, our_name, we_challenge, matches, pool_dir, run_dir, lane,
                 restart: int = 0):  # fmt: skip
    """The Metamon process of one lane: its teams for this lane's matches written in match order
    (000.gen9ou_team, ...) as a team set of its cache, which evaluate_seq.py takes in that order.
    opp = {"kind": "metamon", "agent" (e.g. Kakuna), "temperature" (None: its default),
    "gpu" (True: CUDA), "preview" (True: its team-preview model picks the lead)}."""
    cache = METAMON / "cache"
    set_name = f"alphapoke_{run_dir.name}_lane{lane}_r{restart}"
    team_dir = cache / "teams" / set_name / "gen9ou"
    team_dir.mkdir(parents=True, exist_ok=True)
    texts = {f.stem: f.read_text(encoding="utf-8") for f in Path(pool_dir).glob("*.txt")}
    for i, m in enumerate(matches):
        (team_dir / f"{i:03d}.gen9ou_team").write_text(texts[m.team_b], encoding="utf-8")
    cmd = [
        str(METAMON / ".venv" / "bin" / "python"), "local_scripts/evaluate_seq.py",
        "--eval_type", "challenge", "--role", "acceptor" if we_challenge else "challenger",
        "--agent", opp["agent"], "--username", opp_name, "--opponent_username", our_name,
        "--gens", "9", "--formats", "ou", "--team_set", set_name,
        "--total_battles", str(len(matches)),
    ]  # fmt: skip
    if opp.get("temperature") is not None:
        cmd += ["--temperature", str(opp["temperature"])]
    # its lead by its team-preview model (the checkpoint shipped with Metamon; argmax, as its README;
    # Kakuna's default battle backend "metamon" is the one the model needs)
    if opp.get("preview", True):
        cmd += ["--team_preview_checkpoint", "metamon/backend/team_preview/gen9ou_high_elo_v4/best_model.pt",
                "--team_preview_use_argmax"]  # fmt: skip
    env = dict(os.environ, METAMON_CACHE_DIR=str(cache), METAMON_SHOWDOWN_PORT=str(port),
               HF_HUB_OFFLINE="1", CUDA_VISIBLE_DEVICES="0" if opp.get("gpu", True) else "")  # fmt: skip
    # (2026-11-13, the user: flash_attn in Metamon's venv) "flash": its evaluate_seq.py requires the
    # real flash_attn on the GPU and never applies the pure-PyTorch stand-in; "standin" (or unset:
    # as before) applies the stand-in only when flash_attn is missing
    if opp.get("attention") == "flash":
        env["METAMON_ATTENTION"] = "flash"
    else:
        env.pop("METAMON_ATTENTION", None)
    return cmd, METAMON, env, f"metamon({opp['agent']})"


class OpponentDied(RuntimeError):
    pass


# an opponent process's exit read as its harness / connection failing (infrastructure), not the
# agent's own decision code (its log's last lines)
HARNESS_ERRORS = ("websocket", "connectionclosed", "connection refused", "connectionreset",
                  "login", "challenge", "timeouterror", "oserror", "killed", "out of memory",
                  "cuda error")  # fmt: skip


def external_end(battle, failed: str | None, died: bool, our_errors: int, tail: str) -> dict:
    """A game's end (eval.arena.ENDS) against an outside agent: no failure -> by the battle; the
    opponent process exited in a started game -> its agent failure ("b") unless its log's tail
    shows a harness failure (HARNESS_ERRORS: infrastructure); no finished game in time -> our
    agent failure if one of our decisions raised, a wall-clock cap if the game had started, else
    infrastructure. ``failure_log``: the opponent log's tail, for the classification's check."""
    from alpha_poke.eval.arena import game_end

    # (2026-11-14, the harness review) the opponent process exited after the game had ended (the
    # exit seen before our side's coroutine returned): the game's own result stands
    if failed and died and battle is not None and getattr(battle, "finished", False):
        failed = None
    if not failed:
        out = game_end(battle, True, False, [our_errors, 0])
        return {k: v for k, v in out.items() if k != "errors_b"}
    started = battle is not None and battle.turn > 0
    out: dict = {"errors_a": our_errors}
    if died:
        harness = any(h in tail.lower() for h in HARNESS_ERRORS)
        out["failure_log"] = tail[-1500:]
        if started and not harness:
            return out | {"end": "agent", "agent_failure": "b"}
        return out | {"end": "infra"}
    if our_errors and battle is not None:
        return out | {"end": "agent", "agent_failure": "a"}
    if started:
        return out | {"end": "turn_cap" if battle.turn >= TURN_CAP else "wall_cap"}
    return out | {"end": "infra"}


def _tail(path: Path, lines: int = 25) -> str:
    try:
        return "\n".join(path.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])
    except OSError:
        return ""


def _pump(stream, out) -> None:
    """Copy an opponent process's output to its log, each line prefixed with the time it was read
    (seconds since the epoch): the decision times of an agent that logs none (Foul Play)."""
    try:
        for raw in iter(stream.readline, b""):
            out.write(f"{time.time():.3f} {raw.decode('utf-8', errors='replace')}")
            out.flush()
    except (ValueError, OSError):  # (the log closed at the lane's end)
        pass


def lane_plan(matches: list, lanes: int) -> list[list]:
    """The matches dealt to ``lanes`` lanes, each game in the seat the schedule gives it
    (``a_challenges``): with two or more lanes and both seats present, the lanes are split between
    the seats in proportion to their games (at least one each) and each seat's games dealt over
    its lanes in schedule order; one lane plays the seats one after the other (one restart). The
    seat never depends on the lane count or on a resume."""
    seats = [[m for m in matches if m.a_challenges], [m for m in matches if not m.a_challenges]]
    seats = [g for g in seats if g]
    lanes = max(1, min(lanes, len(matches)))
    if lanes == 1 or len(seats) == 1:
        if lanes == 1:
            return [[m for g in seats for m in g]] if seats else [[]]
        return [seats[0][i::lanes] for i in range(lanes)]
    n0 = min(lanes - 1, max(1, round(lanes * len(seats[0]) / len(matches))))
    return [seats[0][i::n0] for i in range(n0)] + [
        seats[1][i :: lanes - n0] for i in range(lanes - n0)
    ]


def _log_command(log_path: str, lane: int, restart: int, cmd: list) -> None:
    """The opponent process's command line of a lane (its settings) in ``<log>.players.jsonl``."""
    path = str(log_path).removesuffix(".jsonl") + ".players.jsonl"
    with open(path, "a", encoding="utf-8") as f:
        f.write(
            json.dumps({"lane": f"{lane}r{restart}", "opponent_cmd": [str(c) for c in cmd]}) + "\n"
        )


async def _lane(bot, matches, port, pool_dir, lane, log_path, opp, extras, run_dir):
    """One lane's matches. A game that does not end within GAME_TIMEOUT, or whose opponent
    process exits, is recorded as failed (``a_won`` None, ``failed``); the lane then starts over
    with new players (fresh accounts: the old ones may still hold the unfinished battle or an
    unanswered challenge) and a new opponent process for the matches left (2026-10-09: Foul Play
    crashed on Magic Room / a division by zero in the middle of games, and two lanes waited for
    challenges that never came: the evaluation hung for good)."""
    from alpha_poke.eval.bots import make_bot

    teams = load_team_files(pool_dir)
    expected = {k: _species(v) for k, v in teams.items()}
    first = next(iter(teams.values()))
    rows: list = []
    restarts = 0
    k = 0  # the next match
    while k < len(matches):
        tag = f"{os.getpid() % 10000}l{lane}" + (f"r{restarts}" if restarts else "")
        our_name, opp_name = f"ab{tag}", f"{'mm' if opp['kind'] == 'metamon' else 'fp'}{tag}"
        # (2026-11-14) the run of matches in one seat: the opponent's role is fixed per process
        we_challenge = matches[k].a_challenges
        stop = k
        while stop < len(matches) and matches[stop].a_challenges == we_challenge:
            stop += 1
        left = matches[k:stop]
        cmd, cwd, env, label = _opponent_cmd(opp, port, opp_name, our_name, we_challenge, left,
                                             pool_dir, run_dir, lane, restarts)  # fmt: skip
        suffix = f"_r{restarts}" if restarts else ""
        fp_log = open(run_dir / f"opponent_lane{lane}{suffix}.log", "w", encoding="utf-8")
        me = make_bot(bot, our_name, port, first, **extras)
        log_players(log_path, f"{lane}r{restarts}", {"a": (bot, me), "b": (label, None)})
        _log_command(log_path, lane, restarts, cmd)
        if not we_challenge:  # we must be logged in before the opponent starts challenging us
            await asyncio.sleep(3)
        proc = subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                env=env)  # fmt: skip
        pump = threading.Thread(target=_pump, args=(proc.stdout, fp_log), daemon=True)
        pump.start()

        async def watch(proc=proc):
            while proc.poll() is None:
                await asyncio.sleep(5)
            raise OpponentDied(f"opponent of lane {lane} exited ({proc.returncode})")

        try:
            # opponent login + data loading (Metamon loads its model first: ~10-30 s)
            await asyncio.sleep(opp.get("login_wait", 6))
            for m in left:
                await yield_to_ladder(f"lane {lane}, pair {m.pair} game {m.game}")
                me.update_team(teams[m.team_a])
                before = set(me.battles)
                fb0 = (getattr(me, "fallbacks", 0), getattr(me, "search_fallbacks", 0))
                err0 = getattr(me, "decision_errors", 0)
                if we_challenge:
                    play = me.send_challenges(opp_name, n_challenges=1)
                else:
                    play = me.accept_challenges(opp_name, n_challenges=1)
                t_start = time.time()
                task, watcher = asyncio.ensure_future(play), asyncio.ensure_future(watch())
                done, _ = await asyncio.wait({task, watcher}, timeout=GAME_TIMEOUT,
                                             return_when=asyncio.FIRST_COMPLETED)  # fmt: skip
                failed = None
                died = watcher in done and task not in done
                if task not in done:
                    failed = (str(watcher.exception()) if watcher in done
                              else f"no finished game after {GAME_TIMEOUT:.0f}s")  # fmt: skip
                    task.cancel()
                watcher.cancel()
                if died:  # (the log's last lines read before the tail is taken)
                    pump.join(timeout=5)
                new = [me.battles[t] for t in me.battles if t not in before]
                started = new[0] if new else None
                # (2026-11-13, the paper's failure classes: eval.arena.ENDS) a game cut short keeps
                # its battle when it had started: a wall-clock cap is a protocol draw, an agent's
                # failure its loss; the rest (no game, an opponent harness failure) infrastructure
                end = external_end(started, failed, died, getattr(me, "decision_errors", 0) - err0,
                                   _tail(run_dir / f"opponent_lane{lane}{suffix}.log") if died else "")  # fmt: skip
                if failed and died and started is not None and getattr(started, "finished", False):
                    # (the game had ended before the opponent exited: its result stands, as
                    # external_end scores it; the lane still restarts its opponent)
                    failed = None
                battle = (
                    started
                    if (not failed or end["end"] in ("wall_cap", "agent", "turn_cap"))
                    else None
                )
                plan = getattr(me, "plans", {}).get(battle.battle_tag) if battle else None
                if plan is not None and plan.exec_state is not None:
                    plan.exec_state.observe(battle)
                team_ok = bool(
                    battle
                    and sorted(_base(p.species) for p in battle.team.values()) == expected[m.team_a]
                    and sorted(_base(p.species) for p in battle.teampreview_opponent_team)
                    == expected[m.team_b]
                )
                row = (
                    asdict(m)
                    | {
                        "a_challenges": we_challenge,
                        "bot_a": bot,
                        "bot_b": label,
                        "battle": battle.battle_tag if battle else None,
                        "a_won": None if battle is None else battle.won,
                        "turns": battle.turn if battle else None,
                        # our bot ends a game at the turn cap (agents.search_player): a draw
                        "capped": bool(battle and battle.turn >= TURN_CAP),
                        "team_ok": team_ok,
                        "lead_a": plan.lead if plan else None,
                        "plan_a": plan.to_log() if plan else None,
                        "plan_b": None,
                        "fallbacks_a": getattr(me, "fallbacks", 0) - fb0[0],  # this game only
                        "search_fallbacks_a": getattr(me, "search_fallbacks", 0) - fb0[1],
                        "fallbacks_b": 0,
                    }
                    | ({"failed": failed} if failed else {})
                    | end
                    # (the teams not the schedule's: not the paired design -- infrastructure)
                    | ({"end": "infra"} if battle is not None and not team_ok else {})
                    | decisions_of(battle, me, None)
                    # (the game's wall clock and the opponent's log: the manual check of a
                    # cut-short game -- paper_results)
                    | {
                        "t_start": round(t_start, 1),
                        "t_end": round(time.time(), 1),
                        "opponent_log": str(run_dir / f"opponent_lane{lane}{suffix}.log"),
                    }
                )
                rows.append(row)
                with open(log_path, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row) + "\n")
                k += 1
                if failed or died:
                    log = logging.getLogger(__name__)
                    log.warning("lane %d, pair %d game %d: %s; the lane restarts", lane, m.pair,
                                m.game, failed or "the opponent exited after the game")  # fmt: skip
                    restarts += 1
                    break
            else:  # (the seat's run done: the next run, if any, starts a new opponent process)
                restarts += 1
        finally:
            if proc.poll() is None:
                proc.terminate()
            try:
                proc.wait(timeout=15)
            except subprocess.TimeoutExpired:
                proc.kill()
            pump.join(timeout=5)
            fp_log.close()
            if hasattr(me, "close"):
                me.close()
    return rows


def _worker(args):
    import logging

    logging.basicConfig(level=logging.WARNING)
    bot, lanes, port, pool_dir, log_path, opp, extras, run_dir, lane0 = args

    async def run():
        return await asyncio.gather(
            *[
                _lane(bot, ms, port, pool_dir, lane0 + i, log_path, opp, extras, run_dir)
                for i, ms in enumerate(lanes)
            ]
        )

    return [r for lane in asyncio.run(run()) for r in lane]


def run_external(
    bot: str,
    opp: dict,
    n_pairs: int,
    pool_dir: str = str(DEFAULT_POOL),
    ports: tuple[int, ...] = (8000,),
    lanes: int = 2,
    seed: int = 0,
    trace: bool = False,
    replays: bool = False,
    log_dir: str = "data/eval",
    heldout: bool = False,
    pairs: bool = False,
    resume: str = "",
) -> dict:
    """Paired run of our ``bot`` against an opponent process (see ``_opponent_cmd``).
    ``heldout``: our belief model without the pool's teams (as arena --heldout).
    ``resume``: the log of an interrupted run of the same schedule: its finished games are kept,
    its failed ones dropped (kept in <log>.bak), the rest is played and appended to it."""
    if pairs:  # a pool of fixed real-game pairs (eval.arena.pair_schedule): the same every run
        schedule = pair_schedule(pool_dir, n_pairs)
    else:
        schedule = make_schedule(sorted(load_team_files(pool_dir)), n_pairs, seed)
    left = schedule
    if resume:
        # (2026-11-13, the paper: the log keeps every attempt; the games done are kept, an
        # infrastructure failure replayed up to MAX_RETRIES times -- eval.arena.unplayed; before,
        # the failed rows were dropped from the log, a .bak kept)
        left = unplayed(schedule, read_log(resume))
    # (2026-11-14) each game in its scheduled seat (lane_plan); an empty lane would still start an
    # opponent process, so there are never more lanes than games
    lane_matches = [ms for ms in lane_plan(left, lanes) if ms]
    lanes = len(lane_matches)
    tag = (f"foulplay{opp['search_ms']}x{opp['parallelism']}" if opp["kind"] == "foulplay"
           else f"metamon_{opp['agent']}")  # fmt: skip
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}_{bot}_vs_{tag}" + ("_heldout" if heldout else "")
    run_dir = Path(log_dir) / "external" / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    log_path = resume or str(Path(log_dir) / f"{run_id}.jsonl")
    write_meta(log_path, run_meta(bot, "external", opp=opp, n_pairs=n_pairs, pool=pool_dir,
                                  ports=list(ports), lanes=lanes, seed=seed, pairs=pairs,
                                  resume=resume, run_dir=str(run_dir)), bool(resume))  # fmt: skip
    extras = {}
    if heldout:
        extras["heldout_pool"] = pool_dir
    if trace:
        extras["trace_dir"] = str(Path(log_dir) / "traces" / run_id)
    if replays:
        extras["replay_dir"] = str(Path(log_dir) / "replays" / run_id)
    # one process per lane (the opponent is CPU-bound; our bot is cheap)
    jobs = [
        (bot, [lane_matches[i]], ports[i % len(ports)], pool_dir, log_path, opp, extras, run_dir, i)
        for i in range(lanes)
    ]
    t0 = time.time()
    # non-daemonic workers: a search bot starts its own MCTS process pool
    with ProcessPoolExecutor(lanes, mp_context=mp.get_context("spawn")) as pool:
        rows = [r for part in pool.map(_worker, jobs) for r in part]
    if resume:  # the whole run: the games kept from the interrupted one too
        rows = [
            json.loads(line)
            for line in Path(log_path).read_text(encoding="utf-8").splitlines()
            if line
        ]
    return summarize(rows) | {
        "log": log_path,
        "seconds": round(time.time() - t0, 1),
        "opponent_logs": str(run_dir),
    }


def run_vs_foulplay(bot: str, n_pairs: int, pool_dir=str(DEFAULT_POOL), ports=(8000,), lanes=2,
                    search_ms=1000, parallelism=4, seed=0, trace=False, replays=False,
                    log_dir="data/eval", heldout=False, pairs=False,
                    resume="") -> dict:  # fmt: skip
    opp = {"kind": "foulplay", "search_ms": search_ms, "parallelism": parallelism}
    return run_external(bot, opp, n_pairs, pool_dir, ports, lanes, seed, trace, replays, log_dir,
                        heldout, pairs, resume)  # fmt: skip


def run_vs_metamon(bot: str, n_pairs: int, pool_dir=str(DEFAULT_POOL), ports=(8000,), lanes=1,
                   agent="Kakuna", temperature=None, gpu=True, seed=0, trace=False, replays=False,
                   log_dir="data/eval", heldout=False, pairs=False, resume="",
                   attention: str | None = None) -> dict:  # fmt: skip
    """Paired run against a Metamon agent (2026-11-12, #55): the same schedule and lanes as Foul
    Play's; Metamon plays the teams we assign (evaluate_seq.py), on our local server."""
    opp = {
        "kind": "metamon",
        "agent": agent,
        "temperature": temperature,
        "gpu": gpu,
        "login_wait": 45,
        "attention": attention,
    }
    return run_external(bot, opp, n_pairs, pool_dir, ports, lanes, seed, trace, replays, log_dir,
                        heldout, pairs, resume)  # fmt: skip
