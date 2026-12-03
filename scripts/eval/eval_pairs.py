"""Paired evaluation on a pool of fixed team pairs (``pair<k>_a.txt`` / ``pair<k>_b.txt``, e.g.
data/derived/teams/pools/wide200: real-game pairs drawn like self-play's), each pair played twice with
the teams exchanged. Networks: ALPHA_MODEL_A / ALPHA_MODEL_B with the bots of eval.bots.

  ALPHA_MODEL_A=<run> ALPHA_MODEL_B=<run> uv run python scripts/eval/eval_pairs.py g_ma g_mb \\
      --pool data/derived/teams/pools/wide200

--resume <log>: an interrupted run, with the same settings (environment and arguments): its
finished games are kept and only the missing ones played, into the same log.
"""

import argparse
import json
import re
import time
from pathlib import Path

from alpha_poke import paths  # noqa: E402
from alpha_poke.eval.arena import (
    Match,
    claim_log,
    read_log,
    run_meta,
    run_schedule,
    summarize,
    unplayed,
    write_meta,
)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("bot_a")
    ap.add_argument("bot_b")
    ap.add_argument("--pool", default=str(paths.pool("wide200")))
    ap.add_argument("--pairs", type=int, default=0, help="the first N pairs (0: all)")
    ap.add_argument("--procs", type=int, default=4)
    ap.add_argument("--lanes", type=int, default=12)
    ap.add_argument("--ports", type=int, nargs="+", default=[8000, 8001, 8002, 8003])
    ap.add_argument("--log-dir", default="data/selfplay/diag")
    # (bot B in another checkout, its own code and engine: alpha_poke.eval.split -- an A/B of two
    # versions; its .venv built there)
    ap.add_argument(
        "--other", default="", help="a checkout running bot B (scripts/eval/eval_pairs_opponent.py)"
    )
    ap.add_argument("--run", default="r", help="a short tag in the split run's player names")
    ap.add_argument(
        "--replays",
        action="store_true",
        help="save each game's replay (both views) next to the log: <log>.replays/",
    )
    ap.add_argument("--resume", default="", help="the log of an interrupted run to finish")
    ap.add_argument(
        "--fixed-sides",
        action="store_true",
        help="bot A always plays pair<k>_a, bot B pair<k>_b (two games a pair, the challenger "
        "alternating): a bot tied to its team, e.g. a plan-executing opponent (#58 T1)",
    )
    ap.add_argument(
        "--once",
        action="store_true",
        help="with --fixed-sides: one game a pair (a score card's team x opponent cells, #59)",
    )
    a = ap.parse_args()
    if a.once and not a.fixed_sides:
        ap.error("--once: only with --fixed-sides")
    if a.resume and a.other:
        ap.error("--resume: not with --other")
    ks = sorted({int(m.group(1)) for f in Path(a.pool).glob("pair*_a.txt")
                 if (m := re.match(r"pair(\d+)_a", f.stem))})  # fmt: skip
    if a.pairs:
        ks = ks[: a.pairs]
    schedule = []
    for k in ks:
        x, y = f"pair{k:03d}_a", f"pair{k:03d}_b"
        if a.fixed_sides:
            schedule += [Match(k, 0, x, y, k % 2 == 0)]
            if not a.once:
                schedule += [Match(k, 1, x, y, k % 2 == 1)]
        else:
            schedule += [Match(k, 0, x, y, k % 2 == 0), Match(k, 1, y, x, k % 2 == 1)]
    Path(a.log_dir).mkdir(parents=True, exist_ok=True)
    log = a.resume or str(Path(a.log_dir) / f"{time.strftime('%Y%m%d-%H%M%S')}_{a.bot_a}_vs_{a.bot_b}_"
                          f"{Path(a.pool).name}.jsonl")  # fmt: skip
    if not a.resume:  # (claimed: two runs started in the same second shared one log, 2026-11-12)
        log = claim_log(log)
    # (2026-11-13, the paper: every run's settings and code version next to its log; a resume adds
    # its own)
    args = {k: v for k, v in vars(a).items() if k not in ("bot_a", "bot_b")}
    write_meta(log, run_meta(a.bot_a, a.bot_b, **args), bool(a.resume))
    if a.resume:
        before = len(schedule)
        schedule = unplayed(schedule, read_log(log))
        retries = sum(1 for m in schedule if m.attempt)
        print(f"resuming {log}: {before - len(schedule)} of {before} games kept, {retries} "
              f"infrastructure failures replayed", flush=True)  # fmt: skip
    if a.other:
        from alpha_poke.eval.split import run_split

        rows = run_split(a.bot_a, a.bot_b, schedule, a.pool, a.pairs, log, a.other, ports=tuple(a.ports),
                         procs=a.procs, lanes_per_proc=a.lanes, run=a.run)  # fmt: skip
    else:
        rows = run_schedule(a.bot_a, a.bot_b, schedule, a.pool, log, ports=tuple(a.ports),
                            procs=a.procs, lanes_per_proc=a.lanes,
                            replay_dir=str(Path(log).with_suffix(".replays")) if a.replays else None)  # fmt: skip
        rows = read_log(log) if a.resume else rows  # (the whole run: the games kept too)
    print("SUMMARY", json.dumps(summarize(rows) | {"log": log}))
