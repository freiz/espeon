"""Paired run of two outside agents (E14: Kakuna, side A, against Foul Play), scored from a logging
server's battle logs (see alpha_poke.eval.outside_pair).

Usage:
  SHOWDOWN_LOGGED=1 scripts/start_showdown.sh 8010     # the logging server (once)
  uv run python scripts/eval/vs_outside.py --pairs 1 --fixed-pairs --pool <pool> --port 8010 \\
      --agent Kakuna --attention flash --search-ms 1000 --parallelism 4
"""

import argparse
import json

from alpha_poke.eval.outside_pair import run_outside_pair
from alpha_poke.teams import DEFAULT_POOL

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pairs", type=int, default=1)
    ap.add_argument("--pool", default=str(DEFAULT_POOL))
    ap.add_argument("--port", type=int, default=8010, help="the logging server's port")
    ap.add_argument("--lanes", type=int, default=2)
    # side A: a Metamon agent, as C2 (GPU, its team-preview lead by argmax)
    ap.add_argument("--agent", default="Kakuna")
    ap.add_argument("--attention", default=None, help="flash: require flash_attn (as C2)")
    # side B: Foul Play, as C1
    ap.add_argument("--search-ms", type=int, default=1000)
    ap.add_argument("--parallelism", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--fixed-pairs", action="store_true", help="a pool of fixed pairs")
    ap.add_argument("--log-dir", default="data/eval")
    ap.add_argument("--resume", default="")
    a = ap.parse_args()
    opp_a = {"kind": "metamon", "agent": a.agent, "temperature": None, "gpu": True,
             "login_wait": 45, "attention": a.attention}  # fmt: skip
    opp_b = {"kind": "foulplay", "search_ms": a.search_ms, "parallelism": a.parallelism}
    res = run_outside_pair(opp_a, opp_b, a.pairs, a.pool, a.port, a.lanes, a.seed, a.log_dir,
                           pairs=a.fixed_pairs, resume=a.resume)  # fmt: skip
    print(
        f"metamon({a.agent}) vs foulplay({a.search_ms}ms x{a.parallelism}): {res['a_wins']}W "
        f"{res['ties']}T / {res['games']} = {res['win_rate']:.1%}; failed {res['failed_games']}; "
        f"team mismatches {res['team_mismatches']}; {res['seconds']}s"
    )
    print(json.dumps({"log": res["log"], "agent_logs": res["agent_logs"]}))
