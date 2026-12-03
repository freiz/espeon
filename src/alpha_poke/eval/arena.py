"""Paired, logged, reproducible head-to-head evaluation.

Schedule: ``n_pairs`` team pairs (X, Y), X != Y, drawn with a fixed seed. Each pair is played
twice with the teams exchanged -- (A: X, B: Y) and (A: Y, B: X) -- and the challenger alternates,
so team-matchup luck and challenger-role bias cancel within a pair.

Execution: each process runs several *lanes*; a lane is one (A, B) player pair that plays its
matches strictly one at a time after ``update_team`` -- so teams can never be mismatched by
concurrent team requests. Lanes run concurrently (asyncio) and processes in parallel.

Every game is appended to a JSONL log; the summary uses the per-pair mean score for the CI
(paired design), plus the naive binomial CI for reference.
"""

import asyncio
import json
import logging
import math
import multiprocessing as mp
import os
import random
import re
import subprocess
import time
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path

from poke_env.teambuilder import Teambuilder

from alpha_poke.analysis.roles import to_id
from alpha_poke.teams import DEFAULT_POOL, load_team_files


def _base(species: str) -> str:
    """Base species id, so that in-battle forme changes (e.g. Ogerpon's Tera formes, Mimikyu
    busted) are not reported as team mismatches."""
    from poke_env.data import GenData

    sid = to_id(species)
    entry = GenData.from_gen(9).pokedex.get(sid, {})
    return to_id(entry.get("baseSpecies") or entry.get("name") or sid)


def _species(packed: str) -> list[str]:
    return sorted(_base(m.species or m.nickname) for m in Teambuilder.parse_packed_team(packed))


# evaluation games end at this turn as a draw (stalling loops of two searches or two policies
# otherwise run to Showdown's 1000-turn tie): the bot to move forfeits to end the game
# (agents.search_player / selfplay.player), the result is scored 0.5 whoever forfeited
TURN_CAP = int(os.environ.get("ALPHA_TURN_CAP", 300))

# seconds per game: a game that never starts or never ends (2026-10-09: the last games of an
# evaluation hung for 20+ minutes with no search running); a 300-turn game takes ~10 minutes
# (ALPHA_GAME_TIMEOUT: longer searches per move, e.g. 5 s against Foul Play -- 2026-10-27)
GAME_TIMEOUT = float(os.environ.get("ALPHA_GAME_TIMEOUT", 1200))


@dataclass
class Match:
    pair: int
    game: int  # 0 or 1 within the pair
    team_a: str
    team_b: str
    a_challenges: bool
    # (2026-11-13, the paper) the game's attempt: 0, then 1, 2 for an infrastructure failure's
    # replays (resume_status); every attempt is a row of the log
    attempt: int = 0


# A game's end (the row's "end"; the paper's registry, "Failures"): a natural end (a win, a loss or
# a tie by the game), the turn cap or the game's wall-clock cap (protocol draws, 0.5), an
# infrastructure failure (no game, or a team mismatch: replayed by --resume up to MAX_RETRIES
# times, then the pair left out), an agent failure (no legal decision -- an exception or a crash
# of that agent: "agent_failure" "a" / "b" loses the game)
ENDS = ("natural", "turn_cap", "wall_cap", "infra", "agent")
MAX_RETRIES = 2


def pair_schedule(pool_dir: str, n_pairs: int = 0) -> list[Match]:
    """A pool of fixed team pairs (``pair<k>_a.txt`` / ``pair<k>_b.txt``: real-game pairs, e.g.
    sampled like self-play's): each pair played twice with the teams exchanged and the
    challenger alternating; the first ``n_pairs`` (0: all)."""
    ks = sorted({int(m.group(1)) for f in Path(pool_dir).glob("pair*_a.txt")
                 if (m := re.match(r"pair(\d+)_a", f.stem))})  # fmt: skip
    out = []
    for k in ks[:n_pairs] if n_pairs else ks:
        x, y = f"pair{k:03d}_a", f"pair{k:03d}_b"
        out += [Match(k, 0, x, y, k % 2 == 0), Match(k, 1, y, x, k % 2 == 1)]
    return out


def make_schedule(team_names: list[str], n_pairs: int, seed: int = 0) -> list[Match]:
    rng = random.Random(seed)
    out = []
    for p in range(n_pairs):
        x, y = rng.sample(team_names, 2)
        first = p % 2 == 0
        out.append(Match(p, 0, x, y, first))
        out.append(Match(p, 1, y, x, not first))
    return out


# (2026-11-19, protocol v8) how long a lane waits for both players' login before a game
LOGIN_WAIT = float(os.environ.get("ALPHA_LOGIN_WAIT", 120))


def logged_in(player) -> bool:
    """Whether a poke-env player has logged in (a player without a client, a test double: yes)."""
    client = getattr(player, "ps_client", None)
    return client is None or client.logged_in.is_set()


async def wait_logged_in(players, wait: float) -> bool:
    """Wait up to ``wait`` seconds for every player's login (polled: poke-env's login event lives
    on its own event loop)."""
    t0 = time.time()
    while not all(logged_in(p) for p in players):
        if time.time() - t0 > wait:
            return False
        await asyncio.sleep(0.5)
    return True


def _close(players) -> None:
    for me in players:  # search bots with worker processes must stop them
        if hasattr(me, "close"):
            me.close()


# (2026-11-28, E18) seconds a lane waits for the server to end a cut-short battle it forfeited
FORFEIT_WAIT = float(os.environ.get("ALPHA_FORFEIT_WAIT", 60))


def live_battle(*sides):
    """The first (player, battle) of ``sides`` whose battle exists and has not finished (A's view
    first, then B's), else None."""
    for me, battle in sides:
        if battle is not None and not getattr(battle, "finished", False):
            return me, battle
    return None


async def forfeit_on_server(player, battle, wait: float) -> bool:
    """End a battle on the server: ``player`` (one of its two sides) sends ``/forfeit`` in its
    room -- Showdown's RoomBattle.forfeit: that side loses, ``|win|`` to both -- and the battle is
    waited for up to ``wait`` seconds. Only for a game whose row is written already (a protocol
    draw or an infrastructure row: the server's result is not the game's). True once it ended."""
    from poke_env.concurrency import handle_threaded_coroutines

    log = logging.getLogger(__name__)
    client = player.ps_client
    try:  # (the client lives on poke-env's own event loop)
        await asyncio.wait_for(handle_threaded_coroutines(
            client.send_message("/forfeit", battle.battle_tag), client.loop), wait)  # fmt: skip
    except Exception:  # noqa: BLE001 - the lane is renewed whatever the server does
        log.exception("%s: the forfeit could not be sent", battle.battle_tag)
        return False
    t0 = time.time()
    while not battle.finished:
        if time.time() - t0 > wait:
            log.warning("%s: not ended %ds after the forfeit", battle.battle_tag, wait)
            return False
        await asyncio.sleep(0.2)
    return True


async def _lane(bot_a, bot_b, matches, port, pool_dir, heldout, lane_id, log_path, extras):
    """One lane's matches with one pair of players. (2026-11-19, protocol v8) A player whose login
    failed (a handshake timeout under load) never plays: before, every later game of its lane
    timed out after GAME_TIMEOUT (D2-6400-om0: three lanes stuck for good). Now both players must
    be logged in before each game, within LOGIN_WAIT, and a lane whose players are not, or whose
    game timed out without starting, gets new players (fresh names) for the games left. A game
    that started is scored as before. (2026-11-28, E18) A game that timed out while its battle
    lives on the server is forfeited there after its row is written (forfeit_on_server), and the
    lane gets new players too."""
    from alpha_poke.eval.bots import make_bot

    teams = load_team_files(pool_dir)
    first = next(iter(teams.values()))
    restarts = 0

    def new_players():
        tag = f"{os.getpid() % 10000}l{lane_id}" + (f"r{restarts}" if restarts else "")
        a = make_bot(bot_a, f"A{tag}", port, first, heldout_pool=heldout, **extras)
        b = make_bot(bot_b, f"B{tag}", port, first, heldout_pool=heldout, **extras)
        log_players(log_path, f"{lane_id}r{restarts}" if restarts else lane_id,
                    {"a": (bot_a, a), "b": (bot_b, b)})  # fmt: skip
        return a, b

    a, b = new_players()
    expected = {k: _species(v) for k, v in teams.items()}
    rows = []
    for m in matches:
        await yield_to_ladder(f"lane {lane_id}, pair {m.pair} game {m.game}")
        if not await wait_logged_in((a, b), LOGIN_WAIT):
            logging.getLogger(__name__).warning(
                "lane %s: a player not logged in after %ds; new players", lane_id, LOGIN_WAIT
            )
            _close((a, b))
            restarts += 1
            a, b = new_players()
            await wait_logged_in((a, b), LOGIN_WAIT)  # (still not: the game times out, infra)
        a.update_team(teams[m.team_a])
        b.update_team(teams[m.team_b])
        # (the oracle's true sets, issue #65: each player is told the other's team; unused off)
        for me, theirs in ((a, m.team_b), (b, m.team_a)):
            if hasattr(me, "set_opponent_team"):
                me.set_opponent_team(teams[theirs])
        before, before_b = set(a.battles), set(b.battles)
        # the counters live on the lane's players: log this game's increase only
        fb0 = [(getattr(me, "fallbacks", 0), getattr(me, "search_fallbacks", 0)) for me in (a, b)]
        err0 = [getattr(me, "decision_errors", 0) for me in (a, b)]
        challenger, opponent = (a, b) if m.a_challenges else (b, a)
        timed_out = False
        t_start = time.time()
        try:
            await asyncio.wait_for(challenger.battle_against(opponent, n_battles=1), GAME_TIMEOUT)
        except TimeoutError:
            # a game that never starts or never ends (2026-10-08: three lanes waited forever on
            # their first challenge) must not hold the lane: skipped, logged without a result
            timed_out = True
            logging.getLogger(__name__).warning("pair %d game %d: no finished game after %ds",
                                                m.pair, m.game, GAME_TIMEOUT)  # fmt: skip
        new = [a.battles[k] for k in a.battles if k not in before]
        battle = new[0] if new else None
        new_b = [b.battles[k] for k in b.battles if k not in before_b]
        team_ok = bool(
            battle
            and new_b
            and sorted(_base(p.species) for p in battle.team.values()) == expected[m.team_a]
            and sorted(_base(p.species) for p in new_b[0].team.values()) == expected[m.team_b]
        )
        plan = getattr(a, "plans", {}).get(battle.battle_tag) if battle else None
        plan_b = getattr(b, "plans", {}).get(battle.battle_tag) if battle else None
        # the final KO happens without another decision: record the end state once more
        if plan is not None and plan.exec_state is not None:
            plan.exec_state.observe(battle)
        if plan_b is not None and plan_b.exec_state is not None and new_b:
            plan_b.exec_state.observe(new_b[0])
        row = asdict(m) | {
            "bot_a": bot_a,
            "bot_b": bot_b,
            "battle": battle.battle_tag if battle else None,
            "a_won": None if battle is None else battle.won,
            "turns": battle.turn if battle else None,
            "capped": bool(battle and battle.turn >= TURN_CAP),
            "team_ok": team_ok,
            "lead_a": plan.lead if plan else None,
            "lead_b": plan_b.lead if plan_b else None,
            # (2026-11-08, #43) the leads that played (the battle's first switch-ins: a searched
            # lead is not the plan's), as seen by A's battle
            **dict(zip(("led_a", "led_b"), first_leads(battle), strict=True)),
            "plan_a": plan.to_log() if plan else None,
            "plan_b": plan_b.to_log() if plan_b else None,
            "fallbacks_a": getattr(a, "fallbacks", 0) - fb0[0][0],
            "fallbacks_b": getattr(b, "fallbacks", 0) - fb0[1][0],
            "search_fallbacks_a": getattr(a, "search_fallbacks", 0) - fb0[0][1],
            "search_fallbacks_b": getattr(b, "search_fallbacks", 0) - fb0[1][1],
        }
        errors = [getattr(me, "decision_errors", 0) - e for me, e in zip((a, b), err0, strict=True)]
        row |= game_end(battle, team_ok, timed_out, errors) | decisions_of(battle, a, b)
        # (the game's wall clock: a cut-short game's idle side -- paper_results' hang check)
        row |= {"t_start": round(t_start, 1), "t_end": round(time.time(), 1)}
        rows.append(row)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
        # (2026-11-28, E18) a cut-short game whose battle still lives on the server (a wall-clock
        # cap, a game stuck at the team preview, a hung decision): its row is written above as
        # before; now the battle is ended on the server and the lane renewed -- the old players
        # went on playing it and held the lane's next challenge for a whole GAME_TIMEOUT (infra)
        live = live_battle((a, battle), (b, new_b[0] if new_b else None)) if timed_out else None
        if live is not None:
            await forfeit_on_server(*live, FORFEIT_WAIT)
        if timed_out and (battle is None or live is not None):
            # (a game that never started: the players may be stuck; one cut short: see above)
            _close((a, b))
            restarts += 1
            a, b = new_players()
    _close((a, b))
    return rows


# (2026-11-13, the pre-registered ladder window: no heavy job while a ladder game is played)
# ALPHA_YIELD_LADDER=1 (the paper queue's runs; off by default): before each game, wait while a
# ladder session is active -- data/ladder/RUNNING exists, or a process runs scripts/ladder.py
LADDER_FLAG = Path(__file__).resolve().parents[3] / "data" / "ladder" / "RUNNING"


def ladder_active() -> bool:
    """A ladder session running: its flag file, or a ladder process (ladder_process)."""
    return LADDER_FLAG.exists() or ladder_process()


def is_ladder_argv(argv: list[bytes]) -> bool:
    """A Python process running scripts/ladder.py (not a shell or a grep naming it)."""
    return (
        bool(argv)
        and b"python" in argv[0].rsplit(b"/", 1)[-1]
        and any(a.endswith(b"scripts/ladder.py") for a in argv[1:3])
    )


def ladder_process() -> bool:
    me = os.getpid()
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) == me:
            continue
        try:
            argv = (p / "cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if is_ladder_argv(argv):
            return True
    return False


async def yield_to_ladder(where: str) -> float:
    """With ALPHA_YIELD_LADDER=1: wait (30 s polls) while ladder_active(); the seconds waited,
    logged at the start and the end of a wait."""
    if os.environ.get("ALPHA_YIELD_LADDER") != "1" or not ladder_active():
        return 0.0
    t0 = time.time()
    logging.getLogger(__name__).warning("%s: a ladder session is active; waiting", where)
    while ladder_active():
        await asyncio.sleep(30)
    waited = time.time() - t0
    logging.getLogger(__name__).warning(
        "%s: the ladder session ended; waited %.0f s", where, waited
    )
    return waited


def game_end(battle, team_ok: bool, timed_out: bool, errors: list[int]) -> dict:
    """A game's ``end`` (ENDS) and, for an agent failure, the side that failed ("a" / "b"; A's
    battle seen). ``errors``: each side's decisions that raised during the game."""
    if battle is None or not team_ok:
        return {"end": "infra", "errors_a": errors[0], "errors_b": errors[1]}
    out: dict = {"errors_a": errors[0], "errors_b": errors[1]}
    if timed_out and battle.turn == 0 and not any(errors):  # (never past the team preview)
        return out | {"end": "infra"}
    loser = inactive_loser(battle)
    if timed_out and any(errors):  # (a decision that raised: the game hung on that side)
        out |= {"end": "agent", "agent_failure": "a" if errors[0] else "b"}
    elif battle.turn >= TURN_CAP:
        out["end"] = "turn_cap"
    elif timed_out:
        out["end"] = "wall_cap"
    elif loser is not None:  # (the server's timer ended it: no decision in time)
        out |= {"end": "agent", "agent_failure": loser}
    else:
        out["end"] = "natural"
    return out


def inactive_loser(battle) -> str | None:
    """'a' (the battle's own side) / 'b' when the server's timer ended the game ("... lost due to
    inactivity"), else None."""
    if battle is None or battle.won is None:
        return None
    for m in getattr(battle, "_replay_data", None) or []:
        if any("lost due to inactivity" in str(x) for x in m[1:]):
            return "b" if battle.won else "a"
    return None


def decisions_of(battle, a, b) -> dict:
    """Each side's decision log of the battle (``SearchPlayer.pop_decisions``: [start time,
    seconds, iterations] per decision, the lead's seconds) -- the paper's latency; {} for bots
    without one."""
    if battle is None:
        return {}
    out = {}
    for side, me in (("a", a), ("b", b)):
        if me is not None and hasattr(me, "pop_decisions"):
            d = me.pop_decisions(battle.battle_tag)
            out |= {f"dec_{side}": d["dec"], f"lead_s_{side}": d["lead_s"]}
    return out


def player_config(player) -> dict:
    """The resolved settings of a player (the paper: every run's effective configuration):
    its public scalar attributes and the belief's switches."""
    out = {"class": type(player).__name__}
    for k, v in sorted(vars(player).items()):
        if k.startswith("_") or k in ("decision_log", "lead_seconds", "records", "plans"):
            continue
        if isinstance(v, (str, int, float, bool, type(None))) or (
            isinstance(v, tuple) and all(isinstance(x, (str, int, float, bool)) for x in v)
        ):
            out[k] = v
    belief = getattr(player, "belief", None)
    if belief is not None:
        out["belief"] = {k: v for k, v in sorted(vars(belief).items())
                         if isinstance(v, (bool, int, float, str)) and not k.startswith("_")}  # fmt: skip
    batcher = getattr(player, "batcher", None)
    if batcher is not None:
        out["batcher"] = {k: v for k, v in sorted(vars(batcher).items())
                          if isinstance(v, (bool, int, float, str, tuple)) and not k.startswith("_")}  # fmt: skip
    return out


def log_players(log_path: str, lane, players: dict) -> None:
    """One line per lane in ``<log>.players.jsonl``: each side's bot and resolved settings."""
    row = {"time": time.strftime("%Y-%m-%dT%H:%M:%S"), "pid": os.getpid(), "lane": str(lane),
           "players": {side: {"bot": bot, "config": player_config(p) if p is not None else None}
                       for side, (bot, p) in players.items()}}  # fmt: skip
    path = str(log_path).removesuffix(".jsonl") + ".players.jsonl"
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, default=str) + "\n")


def _worker(args):
    bot_a, bot_b, lanes, port, pool_dir, heldout, log_path, wid, extras = args
    import logging
    import signal

    logging.basicConfig(level=logging.WARNING)

    def stop(*_):  # an early stop (sequential test): this worker's own processes go too
        for c in mp.active_children():
            c.terminate()
        os._exit(1)

    signal.signal(signal.SIGTERM, stop)

    async def run():
        return await asyncio.gather(
            *[
                _lane(bot_a, bot_b, ms, port, pool_dir, heldout, f"{wid}x{i}", log_path, extras)
                for i, ms in enumerate(lanes)
            ]
        )

    return [r for lane in asyncio.run(run()) for r in lane]


def run_arena(
    bot_a: str,
    bot_b: str,
    n_pairs: int,
    pool_dir: str = str(DEFAULT_POOL),
    ports: tuple[int, ...] = (8000,),
    procs: int = 4,
    lanes_per_proc: int = 6,
    seed: int = 0,
    heldout: bool = False,
    log_dir: str = "data/eval",
    trace: bool = False,
    replays: bool = False,
    stop=None,
    poll: float = 20.0,
    pairs: bool = False,
) -> dict:
    """``stop``: called with the logged rows every ``poll`` seconds; True ends the run early
    (the workers are terminated; the summary covers the games logged so far)."""
    if pairs:  # a pool of fixed real-game pairs (pair_schedule)
        schedule = pair_schedule(pool_dir, n_pairs)
    else:
        schedule = make_schedule(sorted(load_team_files(pool_dir)), n_pairs, seed)
    # keep both games of a pair in the same lane (not required, but keeps logs readable)
    pairs = [schedule[i : i + 2] for i in range(0, len(schedule), 2)]
    n_lanes = procs * lanes_per_proc
    lanes = [[m for pr in pairs[i::n_lanes] for m in pr] for i in range(n_lanes)]
    Path(log_dir).mkdir(parents=True, exist_ok=True)
    run_id = f"{time.strftime('%Y%m%d-%H%M%S')}_{bot_a}_vs_{bot_b}{'_heldout' if heldout else ''}"
    log_path = claim_log(str(Path(log_dir) / f"{run_id}.jsonl"))
    run_id = Path(log_path).stem
    extras = {}
    if trace:
        extras["trace_dir"] = str(Path(log_dir) / "traces" / run_id)
    if replays:
        extras["replay_dir"] = str(Path(log_dir) / "replays" / run_id)
    jobs = [
        (
            bot_a,
            bot_b,
            lanes[w * lanes_per_proc : (w + 1) * lanes_per_proc],
            ports[w % len(ports)],
            pool_dir,
            pool_dir if heldout else None,
            log_path,
            w,
            extras,
        )
        for w in range(procs)
    ]
    t0 = time.time()
    meta = run_meta(bot_a, bot_b, n_pairs=n_pairs, procs=procs, lanes=lanes_per_proc, seed=seed,
                    heldout=heldout, pool=pool_dir)  # fmt: skip
    meta_path = Path(log_path).with_suffix(".meta.json")
    meta_path.write_text(json.dumps(meta, indent=1))
    stopped = False
    if stop is None:
        # non-daemonic workers: a search bot starts its own MCTS process pool
        with ProcessPoolExecutor(procs, mp_context=mp.get_context("spawn")) as pool:
            rows = [r for part in pool.map(_worker, jobs) for r in part]
    else:
        ctx = mp.get_context("spawn")
        workers = [ctx.Process(target=_worker, args=(j,)) for j in jobs]
        for w in workers:
            w.start()
        try:
            while any(w.is_alive() for w in workers):
                time.sleep(poll)
                if stop(read_log(log_path)):
                    stopped = True
                    break
        finally:
            for w in workers:
                if w.is_alive():
                    w.terminate()
            for w in workers:
                w.join()
        rows = read_log(log_path)
    res = summarize(rows) | {"log": log_path, "seconds": round(time.time() - t0, 1),
                             "stopped_early": stopped}  # fmt: skip
    meta_path.write_text(json.dumps(meta | {"result": res}, indent=1))
    return res


def claim_log(path: str) -> str:
    """A new run's row log, created exclusively: ``path``, or ``<stem>_<pid>.jsonl`` when another
    run started in the same second already holds it (2026-11-12: two A/Bs launched together
    appended to one log, their rows inseparable -- the battle ids repeat across servers)."""
    for p in (path, path.removesuffix(".jsonl") + f"_{os.getpid()}.jsonl"):
        try:
            with open(p, "x", encoding="utf-8"):
                return p
        except FileExistsError:
            continue
    raise FileExistsError(path)


def run_schedule(bot_a: str, bot_b: str, schedule: list[Match], pool_dir: str, log_path: str,
                 ports: tuple[int, ...] = (8000,), procs: int = 4, lanes_per_proc: int = 2,
                 heldout: bool = False, replay_dir: str | None = None) -> list[dict]:  # fmt: skip
    """Play any list of matches (teams from ``pool_dir``), spread over procs x lanes; one JSONL
    row per game appended to ``log_path``. ``run_arena`` is this with the paired schedule.
    ``replay_dir``: each game's replay saved there by both bots (their own views: the full
    log, for an analysis after the games)."""
    extras = {"replay_dir": replay_dir} if replay_dir else {}
    n_lanes = procs * lanes_per_proc
    lanes = [schedule[i::n_lanes] for i in range(n_lanes)]
    jobs = [
        (bot_a, bot_b, lanes[w * lanes_per_proc : (w + 1) * lanes_per_proc], ports[w % len(ports)],
         pool_dir, pool_dir if heldout else None, log_path, w, extras)
        for w in range(procs)
    ]  # fmt: skip
    with ProcessPoolExecutor(procs, mp_context=mp.get_context("spawn")) as pool:
        return [r for part in pool.map(_worker, jobs) for r in part]


def write_meta(log_path: str, meta: dict, resume: bool = False) -> None:
    """A run's ``<log>.meta.json`` (run_meta); a resumed run's appended to its ``resumes``."""
    path = Path(str(log_path).removesuffix(".jsonl") + ".meta.json")
    if resume and path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        meta = old | {"resumes": [*old.get("resumes", []), meta]}
    path.write_text(json.dumps(meta, indent=1, default=str), encoding="utf-8")


def run_meta(bot_a: str, bot_b: str, **args) -> dict:
    """Everything needed to compare runs later: code version, settings, bot definitions."""
    from alpha_poke.eval.bots import VARIANTS

    def git(*cmd):
        try:
            return subprocess.run(["git", *cmd], capture_output=True, text=True).stdout.strip()
        except OSError:
            return None

    return {
        "commit": git("rev-parse", "--short", "HEAD"),
        "dirty": bool(git("status", "--porcelain", "--untracked-files=no")),
        "env": {k: v for k, v in sorted(os.environ.items()) if k.startswith("ALPHA_")},  # fmt: skip
        "args": args,
        "bots": {b: repr(VARIANTS.get(b, "baseline")) for b in (bot_a, bot_b)},
    }


def _score(r: dict) -> float | None:
    """1 / 0 for a win / loss of A, 0.5 for a tie (or a game ended at the turn cap), None if
    missing."""
    end = r.get("end")
    if end == "infra":
        return None
    if end == "agent":  # (the failing agent loses)
        return 0.0 if r.get("agent_failure") == "a" else 1.0
    if r.get("capped") or end in ("turn_cap", "wall_cap"):
        return 0.5
    if r["a_won"] is not None:
        return float(r["a_won"])
    if r.get("battle") and r.get("turns") is not None:
        return 0.5
    return None


def first_leads(battle) -> tuple:
    """(our lead, the opponent's) of a battle as its log shows them (the first switch-ins), as
    species ids; Nones without a battle or log."""
    from alpha_poke.analysis.roles import to_id

    if battle is None:
        return (None, None)
    me = battle.player_role or "p1"
    first: dict = {}
    for m in getattr(battle, "_replay_data", []) or []:
        if len(m) > 3 and m[1] == "switch" and m[2][:2] not in first:
            first[m[2][:2]] = to_id(m[3].split(",")[0])
        if len(first) == 2:
            break
    other = "p2" if me == "p1" else "p1"
    return (first.get(me), first.get(other))


def end_of(r: dict) -> str:
    """A row's end (ENDS); a row logged before 2026-11-13 has none: no battle or ``failed`` an
    infrastructure failure, the turn cap's ``capped``, else "natural" (a tie and a wall-clock cap
    were not told apart then)."""
    if r.get("end"):
        return r["end"]
    if not r.get("battle") or r.get("failed"):
        return "infra"
    if r.get("capped"):
        return "turn_cap"
    return "natural"


def final_rows(rows: list[dict]) -> list[dict]:
    """One row per game (pair, game): its last attempt in the log (the raw log keeps them all)."""
    last: dict = {}
    for i, r in enumerate(rows):  # (a row without its game number: kept as it is)
        last[(r["pair"], r["game"]) if "game" in r else ("row", i)] = r
    return list(last.values())


def resume_status(rows: list[dict]) -> dict[tuple, tuple[str, int]]:
    """(pair, game) -> (status, attempts): "done" (a scored end), "retry" (an infrastructure
    failure with replays left: MAX_RETRIES) or "exhausted" (the pair left out)."""
    out: dict = {}
    n: dict = {}
    for r in rows:
        k = (r["pair"], r["game"])
        n[k] = n.get(k, 0) + 1
        out[k] = end_of(r)
    return {k: ("done" if e != "infra" else "retry" if n[k] <= MAX_RETRIES else "exhausted", n[k])
            for k, e in out.items()}  # fmt: skip


def unplayed(schedule: list[Match], rows: list[dict]) -> list[Match]:
    """The schedule's games to play on resuming a run: not in the log yet, or an infrastructure
    failure with replays left (resume_status; ``attempt`` set: the replay's number)."""
    from dataclasses import replace

    st = resume_status(rows)
    out = []
    for m in schedule:
        status, n = st.get((m.pair, m.game), (None, 0))
        if status is None:
            out.append(m)
        elif status == "retry":
            out.append(replace(m, attempt=n))
    return out


def read_log(path: str) -> list[dict]:
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def pair_scores(rows: list[dict]) -> list[float]:
    """A's mean score of every pair with both games finished."""
    by_pair: dict[int, list[float]] = {}
    for r in final_rows(rows):
        s = _score(r)
        if s is not None:
            by_pair.setdefault(r["pair"], []).append(s)
    return [sum(v) / len(v) for v in by_pair.values() if len(v) == 2]


def pair_score_map(rows: list[dict]) -> dict[int, float]:
    """Pair -> A's mean score over its two games (pairs with both games finished)."""
    by_pair: dict[int, list[float]] = {}
    for r in final_rows(rows):
        s = _score(r)
        if s is not None:
            by_pair.setdefault(r["pair"], []).append(s)
    return {k: sum(v) / len(v) for k, v in by_pair.items() if len(v) == 2}


def pentanomial(scores: list[float]) -> list[int]:
    """Pairs by A's points over the two games: [0, 0.5, 1, 1.5, 2] (fishtest's pentanomial: a
    pair split 1-1 -- each side won with the same team, or two ties -- counts as 1)."""
    out = [0] * 5
    for x in scores:
        out[min(4, max(0, round(4 * x)))] += 1
    return out


def score_elo(score: float) -> float:
    score = min(max(score, 1e-6), 1 - 1e-6)
    return -400 * math.log10(1 / score - 1)


def pair_stats(scores: list[float]) -> dict:
    """Paired statistics of A's pair scores: the mean with its 95% interval (the pairs' own
    variance: the games' noise included), Elo with its interval, normalized Elo (the score's
    distance from even in standard deviations of a pair, x 800 / ln 10 -- comparable across
    designs: its resolution, as fishtest's nElo), the pentanomial and the share of decisive pairs."""
    n = len(scores)
    if n < 2:
        return {"pairs": n}
    mean = sum(scores) / n
    var = sum((x - mean) ** 2 for x in scores) / (n - 1)
    ci = 1.96 * math.sqrt(var / n)
    penta = pentanomial(scores)
    return {"pairs": n, "score": round(mean, 4), "ci95": round(ci, 4),
            "elo": round(score_elo(mean), 1),
            "elo_ci95": [round(score_elo(mean - ci), 1), round(score_elo(mean + ci), 1)],
            "nelo": round((mean - 0.5) / math.sqrt(var) * 800 / math.log(10), 1) if var > 0 else None,
            "pentanomial": penta, "decisive": round((penta[0] + penta[4]) / n, 3),
            "wdl": [sum(1 for x in scores if x > 0.5), sum(1 for x in scores if x == 0.5),
                    sum(1 for x in scores if x < 0.5)]}  # fmt: skip


def paired_difference(x: dict[int, float], y: dict[int, float]) -> dict:
    """Two evaluations against the same opponent on the same pairs (x and y: pair -> score): the
    mean of each pair's difference x - y, its 95% interval, and the interval if the two were
    independent (what comparing their own intervals assumes)."""
    ks = sorted(set(x) & set(y))
    n = len(ks)
    if n < 2:
        return {"pairs": n}
    d = [x[k] - y[k] for k in ks]
    mean = sum(d) / n
    var = sum((v - mean) ** 2 for v in d) / (n - 1)

    def var_of(z):
        m = sum(z[k] for k in ks) / n
        return sum((z[k] - m) ** 2 for k in ks) / (n - 1)

    return {"pairs": n, "diff": round(mean, 4), "ci95": round(1.96 * math.sqrt(var / n), 4),
            "ci95_if_independent": round(1.96 * math.sqrt((var_of(x) + var_of(y)) / n), 4)}  # fmt: skip


def elo_score(elo: float) -> float:
    return 1 / (1 + 10 ** (-elo / 400))


def sprt_llr(scores: list[float], elo0: float, elo1: float) -> float:
    """Log-likelihood ratio of H1 (A is elo1 stronger) against H0 (elo0) from paired scores:
    the normal approximation of the generalized SPRT on the pair means (pentanomial: each
    pair's score is 0, 1/4, ..., 1), as fishtest's GSPRT."""
    n = len(scores)
    if n < 2:
        return 0.0
    s0, s1 = elo_score(elo0), elo_score(elo1)
    mean = sum(scores) / n
    var = max(sum((x - mean) ** 2 for x in scores) / n, 1e-3)
    return (s1 - s0) * (2 * mean - s0 - s1) * n / (2 * var)


def summarize(rows: list[dict]) -> dict:
    rows = final_rows(rows)  # (one result per game: its last attempt)
    scored = [(r, _score(r)) for r in rows]
    done = [(r, s) for r, s in scored if s is not None]
    n = len(done)
    total = sum(s for _, s in done)
    by_pair: dict[int, list[float]] = {}
    for r, s in done:
        by_pair.setdefault(r["pair"], []).append(s)
    scores = [sum(v) / len(v) for v in by_pair.values() if len(v) == 2]
    mean = sum(scores) / max(len(scores), 1)
    var = sum((x - mean) ** 2 for x in scores) / max(len(scores) - 1, 1)
    p = total / max(n, 1)
    # (the pair as the unit, 2026-10-31: a pair won, drawn -- split 1-1, or both games tied -- or
    # lost; its score is the pairs' mean, which equals the win rate: the pentanomial and nElo
    # say how much of it the decisive pairs carry)
    ps = pair_stats(scores)
    wdl = [sum(1 for x in scores if x > 0.5), sum(1 for x in scores if x == 0.5),
           sum(1 for x in scores if x < 0.5)]  # fmt: skip
    return {
        "games": n,
        "a_wins": sum(1 for _, s in done if s == 1.0),
        "ties": sum(1 for _, s in done if s == 0.5),
        "win_rate": round(p, 4),  # ties count as half a win
        "ci95_naive": round(1.96 * math.sqrt(p * (1 - p) / max(n, 1)), 4),
        "pairs": len(scores),
        "paired_mean": round(mean, 4),
        "ci95_paired": round(1.96 * math.sqrt(var / max(len(scores), 1)), 4),
        "split_pairs": sum(1 for x in scores if x == 0.5),
        "pair_wdl": wdl,
        "pentanomial": ps.get("pentanomial"),
        "elo": ps.get("elo"),
        "elo_ci95": ps.get("elo_ci95"),
        "nelo": ps.get("nelo"),
        "fallbacks_a": sum(r["fallbacks_a"] or 0 for r in rows),  # per-game counts
        "fallbacks_b": sum(r["fallbacks_b"] or 0 for r in rows),
        # the search's failures (a heuristic decision instead; 2026-10-14: per game only, the
        # summary showed 0 while gen 4 / 5's evaluations had 5 / 3)
        "search_fallbacks_a": sum(r.get("search_fallbacks_a") or 0 for r in rows),
        "search_fallbacks_b": sum(r.get("search_fallbacks_b") or 0 for r in rows),
        "failed_games": len(rows) - n,
        "team_mismatches": sum(1 for r in rows if not r.get("team_ok", True)),
    }
