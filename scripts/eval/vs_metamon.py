"""Paired evaluation of one of our bots against a Metamon agent (alpha_poke.eval.external,
2026-11-12; #55). Metamon runs from its own checkout (METAMON_DIR, default ~/Source/metamon)
through local_scripts/evaluate_seq.py, playing the teams we assign in order; on our local server.

  uv run python scripts/eval/vs_metamon.py s_ismcts_ma --pool data/teams/pools/fair1000 --pairs 5 \\
      --lanes 1 --agent Kakuna --replays
"""

import argparse
import json

from alpha_poke.eval.bots import BOT_NAMES
from alpha_poke.eval.external import run_vs_metamon
from alpha_poke.teams import DEFAULT_POOL

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("bot", choices=BOT_NAMES)
    ap.add_argument("--pairs", type=int, default=5)
    ap.add_argument("--pool", default=str(DEFAULT_POOL))
    ap.add_argument(
        "--fixed-pairs", action="store_true", help="a pool of fixed pairs (pair<k>_a/_b)"
    )
    ap.add_argument("--ports", type=int, nargs="+", default=[8002, 8003])
    ap.add_argument("--lanes", type=int, default=1)
    ap.add_argument("--agent", default="Kakuna")
    ap.add_argument("--temperature", type=float, default=None)
    ap.add_argument("--cpu", action="store_true", help="Metamon on the CPU")
    ap.add_argument("--replays", action="store_true")
    ap.add_argument("--trace", action="store_true")
    ap.add_argument(
        "--attention",
        choices=["flash", "standin"],
        default=None,
        help="flash: Metamon must run the real flash_attn (the paper's runs); unset: as before",
    )
    ap.add_argument("--log-dir", default="data/eval", help="where the run's log goes")
    ap.add_argument("--resume", default="")
    a = ap.parse_args()
    res = run_vs_metamon(a.bot, a.pairs, a.pool, tuple(a.ports), a.lanes, a.agent, a.temperature,
                         not a.cpu, trace=a.trace, replays=a.replays, pairs=a.fixed_pairs,
                         resume=a.resume, log_dir=a.log_dir, attention=a.attention)  # fmt: skip
    print(f"{a.bot} vs metamon({a.agent}): {res['a_wins']}W {res['ties']}T / {res['games']} = "
          f"{res['win_rate']:.1%}  paired {res['paired_mean']:.1%} +- {res['ci95_paired']:.1%}; "
          f"failed {res['failed_games']}; team mismatches {res['team_mismatches']}; {res['seconds']}s")  # fmt: skip
    print(json.dumps({"log": res["log"], "opponent_logs": res["opponent_logs"]}))
