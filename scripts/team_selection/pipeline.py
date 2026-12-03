"""The agents' stage end to end (#59, the user 2026-11-12): the builder / critic agents propose
variants seed after seed (the LLM side costs no local resources) while each finished seed's
variants are tested on the GPU -- ONE test at a time (12 workers x ~1.8 GB each; two tests filled
the 47 GB, 2026-11-12); finished tests are exported into the record, reported (results.json) and
merged into the registry.

  python scripts/team_selection/pipeline.py team_011,team_012,... [--out <agent dir>]
      [--agents <earlier agent dirs, for the registry>] [--dir teams/selection/2026-11]

Per seed: agent_variants.py -> registry.py -> vtest_pairs.py <seed> -> eval_pairs.py (systemd unit
vt-<seed>: --fixed-sides --once, 400 iterations, 40 min a game at most, the r2-gen1-spall network
on both sides) -> export.py games --append -> vtest_report.py <seed> -> registry.py.
GPU work: pause self-play first; run from a file (multiprocessing), never from stdin.
"""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import POOLS, RECORD, WORK, latest_log  # noqa: E402

from alpha_poke import paths  # noqa: E402

ROOT = paths.ROOT
HERE = Path(__file__).resolve().parent
PY = sys.executable
MODEL = "data/train/v75/runs/r2-gen1-spall"


def active(unit: str) -> bool:
    return subprocess.run(["systemctl", "--user", "is-active", "-q", unit]).returncode == 0


def step(script: str, *args) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PY, str(HERE / script), *map(str, args)], cwd=ROOT, capture_output=True, text=True
    )


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("seeds", help="comma-separated seed ids")
    ap.add_argument(
        "--out", type=Path, default=WORK / "agents", help="the agents' output directory"
    )
    ap.add_argument(
        "--agents",
        nargs="*",
        type=Path,
        default=[],
        help="earlier agent directories (the registry)",
    )
    ap.add_argument("--dir", type=Path, default=RECORD)
    a = ap.parse_args()
    seeds = a.seeds.split(",")
    rec = ["--dir", a.dir]
    agent_dirs = [*a.agents, a.out]
    done, launched = set(), set()

    def registry():
        step("registry.py", *agent_dirs, *rec)

    def report_finished():
        for s in list(launched - done):
            if not active(f"vt-{s}"):
                step("export.py", "games", "--stages", f"vtest_{s}", "--append", *rec)
                r = step("vtest_report.py", s, *rec)
                print(f"== {s} tested\n{r.stdout}{r.stderr[-300:]}", flush=True)
                done.add(s)
                registry()

    for s in seeds:
        r = step("agent_variants.py", s, "--out", a.out)
        print(
            f"== {s} agents: {r.stdout.strip()[-400:]} {r.stderr[-200:] if r.returncode else ''}",
            flush=True,
        )
        registry()
        pool = POOLS / f"vtest_{s}"
        if pool.exists():
            ok = True
            print(f"   pool exists: {pool.name}", flush=True)
        else:
            b = step("vtest_pairs.py", s, *rec)
            print(f"   pool: {b.stdout.strip()} {b.stderr.strip()[-200:]}", flush=True)
            ok = b.returncode == 0
        if ok and active(f"vt-{s}"):
            launched.add(s)
            continue
        log = latest_log(f"vtest_{s}")
        if (
            ok
            and log
            and sum(1 for _ in open(log, encoding="utf-8"))
            >= json.loads((pool / "meta.json").read_text())["pairs"]
        ):
            launched.add(s)  # (played already: reported below)
            continue
        if ok:
            while any(active(f"vt-{x}") for x in seeds):
                report_finished()
                time.sleep(60)
            subprocess.run(["systemctl", "--user", "reset-failed", f"vt-{s}"], capture_output=True)
            subprocess.run(["systemd-run", "--user", "--unit", f"vt-{s}", "-p", "MemoryMax=30G", f"--working-directory={ROOT}",
                            f"--setenv=PATH={os.environ['PATH']}", "--setenv=PYTHONHASHSEED=0",
                            f"--setenv=ALPHA_MODEL_A={MODEL}", f"--setenv=ALPHA_MODEL_B={MODEL}",
                            "--setenv=ALPHA_SEARCH_ITERATIONS=400", "--setenv=ALPHA_GAME_TIMEOUT=2400",
                            PY, "scripts/eval/eval_pairs.py", "g_ma", "g_mb", "--pool", str(pool), "--fixed-sides", "--once",
                            "--procs", "12", "--run", f"vt{s[-3:]}", *(["--resume", str(log)] if log else [])], cwd=ROOT, capture_output=True)  # fmt: skip
            launched.add(s)
        report_finished()
    while launched - done:
        report_finished()
        time.sleep(60)
    print("pipeline done", flush=True)


if __name__ == "__main__":
    main()
