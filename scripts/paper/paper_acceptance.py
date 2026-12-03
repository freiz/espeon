"""The protocol acceptance (the paper repository's experiments.md, "Common rules"; a gate before the
queue starts on fair_test): on development data (fair_nov2000), on the tagged protocol code --

  configs   every registered run (scripts/paper/paper_runs.json) for one pair through the queue; each
            run's resolved settings (<log>.players.jsonl, its versions manifest) checked against
            the registry: the lead per family, the GPU bots' moves-left term and iterations, the
            set model, the oracle / determinization / policy switches, the outside agents' budget,
            ALPHA_GAME_TIMEOUT=7200; the harvester scores each log
  infra     a forced infrastructure failure retried: a local run on a port with no server (the
            games never start), then --resume on the servers: the replays are attempt 1 and the
            raw log keeps both; an outside agent killed before its game starts, then --resume
  agent     a forced agent failure scored as a loss: our bot raising from turn 3 (ALPHA_FAULT_AT:
            no legal decision, the game hangs) locally and against Foul Play; Foul Play killed in
            a started game (its crash: the outside agent's failure, by the harness's pattern)
  gate      the queue refuses a run without ALPHA_GAME_TIMEOUT=7200

The fault-injection steps use short wall-clock caps (ALPHA_GAME_TIMEOUT 90 / 300 s): the
injection's means, never a registered run's setting. Writes data/eval/acceptance/<date>/ (logs,
results.json) and data/eval/acceptance/<date>.md; on success data/eval/acceptance/passed.json.

  .venv/bin/python scripts/paper/paper_acceptance.py [--steps configs infra agent gate]

A partial acceptance (2026-11-14, the user's plan A: after a change that touches only some paths,
e.g. the outside-agent harness): ``--partial --only C1 C2 ...`` re-runs the given steps and, in
``configs``, only the given runs; it passes only on top of an earlier full pass (passed.json),
which it records as its base. Every ``configs`` step also checks statically that each replicate
run (``<id>-r<k>``) equals its base run apart from its id and note.
"""

import argparse
import importlib.util
import json
import os
import re
import signal
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TAG = "paper-protocol-v6"  # set from --tag in main
ONLY: list = []  # (--only: the configs step's runs; empty = all)
sys.path.insert(0, str(ROOT / "src"))

from alpha_poke.agents.search_player import LCB_DEFAULT  # noqa: E402
from alpha_poke.eval.arena import read_log  # noqa: E402

POOL = "data/derived/teams/pools/fair_nov2000"
PY = sys.executable
ML3 = [0.005, 0.03, 0.5, True]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "paper" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


results = _load("paper_results")
queue = _load("paper_queue")


def say(out: Path, msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with open(out / "acceptance.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


def base_env(**extra) -> dict:
    cfg = json.loads((ROOT / "scripts" / "paper" / "paper_runs.json").read_text(encoding="utf-8"))
    env = {k: v for k, v in os.environ.items() if not k.startswith("ALPHA_")}
    for layer in (cfg["common"], cfg["gpu"]):
        env |= {k: str(v) for k, v in layer.items() if not k.startswith("_") and v is not None}
    # (the pre-registered ladder window: its games wait while a ladder session is active)
    return env | {"ALPHA_YIELD_LADDER": "1"} | {k: str(v) for k, v in extra.items()}


def logs_in(d: Path) -> list[Path]:
    return sorted(p for p in d.glob("*.jsonl") if not p.name.endswith(".players.jsonl"))


def harvest(log: Path, pairs: int | None = None) -> dict:
    h = results.harvest(read_log(str(log)), list(range(pairs)) if pairs else None)
    return {k: h[k] for k in ("log_rows", "games", "replayed_attempts", "planned_pairs",
                              "effective_pairs", "excluded_pairs", "ends", "agent_failures",
                              "fallback_games", "protocol_draws")} | {"score": h["result"].get("score")}  # fmt: skip


# ---- configs -------------------------------------------------------------------------------
def _gpu_side(s: str, env: dict) -> list[tuple[str, str, object]]:
    """A GPU search side's registered settings: iterations from the side's variable, else the
    run's own ALPHA_SEARCH_ITERATIONS (C11, E12, E3-n4-6400: 6,400), else the queue's 1,600."""
    x = s.upper()
    iters = int(
        env.get(f"ALPHA_SEARCH_ITERATIONS_{x}") or env.get("ALPHA_SEARCH_ITERATIONS") or 1600
    )
    return [(s, "full_iters", iters), (s, "batcher.ml", ML3),
            (s, "oracle", env.get(f"ALPHA_ORACLE_{x}")),
            (s, "determinize", int(env.get(f"ALPHA_DETERMINIZE_{x}") or 0)),
            (s, "lcb", float(env.get(f"ALPHA_LCB_{x}") or LCB_DEFAULT)),
            (s, "worlds", int(env.get(f"ALPHA_WORLDS_{x}") or 32))]  # fmt: skip


def _model(s: str, env: dict) -> tuple[str, str, object]:
    return (s, "model", env.get(f"ALPHA_MODEL_{s.upper()}") or "data/train/v75/runs/r2-gen1-spall")


def expected(run: dict) -> list[tuple[str, str, object]]:
    """(side, setting, value) the registry asks of a run's resolved players."""
    rid, kind, env = run["id"], run["kind"], run.get("env", {})
    # (2026-11-20, v8's first pass: a replicate, <id>-r<k>, is its base run's configuration again,
    # so the rules below that name a run apply to its replicates too -- E4-leaf-r2 was judged as a
    # GPU run before)
    rid = re.sub(r"-r\d+$", "", rid)
    out = []
    if (
        kind == "outside"
    ):  # (v8, E14: no side is our bot; its checks are the log's and the harvest's)
        return out
    ours = run["args"][0]
    if kind in ("foulplay", "metamon") and ours.startswith("g_m"):
        # (E11's GPU variants against Kakuna, 2026-11-14: the fixed-budget GPU search, heuristic lead)
        return [*_gpu_side("a", env), ("a", "lead_ms", 0), _model("a", env)]
    if kind in ("foulplay", "metamon") and ours.startswith("p_m"):
        # (E11-pol: the policy alone, C5's B)
        return [("a", "policy_worlds", 32), ("a", "tau", 0.0), _model("a", env)]
    if kind in ("foulplay", "metamon") or rid.startswith("E2-self") or rid == "E4-leaf":
        ms = int(env.get("ALPHA_SEARCH_MS", 1000))
        out += [("a", "search_ms", ms), ("a", "threads", 4)]
        if rid != "E4-leaf":  # (the outside-agent family: the lead at the move budget)
            out.append(("a", "lead_ms", ms))
        if env.get("ALPHA_SEARCH_MIN_MS"):
            out.append(("a", "search_min_ms", int(env["ALPHA_SEARCH_MIN_MS"])))
        out.append(("a", "opp_mix", float(env.get("ALPHA_OPP_MIX_A", 0))))
        # (v8, 2026-11-19: the final choice, the most visited unless the run sets LCB)
        out.append(("a", "lcb", float(env.get("ALPHA_LCB") or LCB_DEFAULT)))
        return out
    sides = ("a", "b")
    for s in sides:  # (the GPU family: the rule's lead on both sides, but E4's lead item)
        lead = int(env.get("ALPHA_LEAD_SEARCH_MS_A") or 0) if s == "a" else 0
        out.append((s, "lead_ms", lead))
    for s, bot in zip(sides, run["args"][:2], strict=True):
        if bot.startswith("g_m"):
            out += _gpu_side(s, env)
        if bot.startswith("p_m"):
            out += [(s, "policy_worlds", 32), (s, "tau", 0.0)]
        setmodel = env.get(f"ALPHA_BELIEF_{s.upper()}") == "setmodel" or (
            "ALPHA_BELIEF" not in env or env["ALPHA_BELIEF"] is not None
        )
        out.append((s, "belief.setmodel", setmodel))
        out.append(_model(s, env))
    return out


def check_run(run: dict, d: Path) -> dict:
    logs = logs_in(d)
    if not logs:
        return {"ok": False, "why": "no log"}
    log = logs[-1]
    lanes = [json.loads(x) for x in Path(str(log).removesuffix(".jsonl") + ".players.jsonl")
             .read_text(encoding="utf-8").splitlines() if x.strip()]  # fmt: skip
    cfgs = [ln["players"] for ln in lanes if "players" in ln]
    bad = []
    for side, key, want in expected(run):
        for c in cfgs:
            conf = (c.get(side) or {}).get("config") or {}
            got = conf
            for part in key.split("."):
                got = got.get(part) if isinstance(got, dict) else None
            if key == "belief.setmodel":  # (unset on a belief without it)
                got = bool(got)
            if got != want:
                bad.append(f"{side}.{key}: {got!r} != {want!r}")
                break
    ver = json.loads(
        Path(str(log).removesuffix(".jsonl") + ".versions.json").read_text(encoding="utf-8")
    )
    if ver["env"].get("ALPHA_GAME_TIMEOUT") != "7200":
        bad.append(f"ALPHA_GAME_TIMEOUT {ver['env'].get('ALPHA_GAME_TIMEOUT')!r}")
    if "--attention" in run["args"]:  # (Metamon on the real flash_attn: its harness says so)
        logs = list(d.glob("external/*/opponent_lane*.log")) + list(
            d.glob("external/*/agent_a_lane*.log")  # (E14: Metamon is side A)
        )
        if not logs or not all("attention: flash_attn" in x.read_text(encoding="utf-8", errors="replace")
                               for x in logs):  # fmt: skip
            bad.append("Metamon's log does not show flash_attn")
    h = harvest(log, run["pairs"])
    if h["effective_pairs"] != run["pairs"]:
        bad.append(f"effective pairs {h['effective_pairs']}")
    cmds = [ln["opponent_cmd"] for ln in lanes if "opponent_cmd" in ln]
    return {"ok": not bad, "bad": bad, "log": os.path.relpath(log, ROOT), "harvest": h,
            "lanes": len(cfgs), "opponent_cmd": cmds[:1],
            "resolved": {s: {k: ((c.get(s) or {}).get("config") or {}).get(k)
                             for k in ("class", "lead_ms", "full_iters", "search_ms", "threads",
                                       "search_min_ms", "oracle", "determinize", "lcb", "worlds",
                                       "policy_worlds", "tau", "opp_mix", "model", "ratings")}
                         for c in cfgs[:1] for s in ("a", "b")},
            "env": ver["env"]}  # fmt: skip


def replicate_mismatches(runs: list) -> dict:
    """Each replicate run (``<id>-r<k>``) against its base run: the fields that differ apart from
    the id and the note (2026-11-14: replicates are the same configuration played again)."""
    by_id = {r["id"]: r for r in runs}
    bad = {}
    for r in runs:
        m = re.match(r"(.+)-r(\d+)$", r["id"])
        if not m:
            continue
        base = by_id.get(m.group(1))
        if base is None:
            bad[r["id"]] = ["no base run " + m.group(1)]
            continue
        diff = sorted(k for k in set(base) | set(r) if k not in ("id", "_note")
                      and base.get(k) != r.get(k))  # fmt: skip
        if diff:
            bad[r["id"]] = diff
    return bad


def extension_mismatches(runs: list) -> dict:
    """Each extending run (``"extends": "<id>"``, 2026-11-14: C4's pre-declared second part)
    against its base run: the fields that differ apart from the id, the note, the pairs, the hold
    and ``extends``; and its pairs must exceed the base's (it continues the base's log)."""
    by_id = {r["id"]: r for r in runs}
    bad = {}
    for r in runs:
        b = r.get("extends")
        if not b:
            continue
        base = by_id.get(b)
        if base is None:
            bad[r["id"]] = ["no base run " + b]
            continue
        skip = ("id", "_note", "pairs", "hold", "extends")
        diff = sorted(k for k in set(base) | set(r) if k not in skip and base.get(k) != r.get(k))
        if r["pairs"] <= base["pairs"]:
            diff.append("pairs not above the base's")
        if diff:
            bad[r["id"]] = diff
    return bad


def step_configs(out: Path) -> dict:
    cfg = json.loads((ROOT / "scripts" / "paper" / "paper_runs.json").read_text(encoding="utf-8"))
    reps = replicate_mismatches(cfg["runs"]) | extension_mismatches(cfg["runs"])
    say(
        out,
        f"configs: replicates and extensions equal their base runs: "
        f"{'ok' if not reps else 'FAIL ' + str(reps)}",
    )
    if ONLY:
        unknown = sorted(set(ONLY) - {r["id"] for r in cfg["runs"]})
        if unknown:
            say(out, f"configs: unknown run ids {unknown}")
            return {"ok": False, "why": f"unknown run ids {unknown}", "replicates": reps}
        cfg["runs"] = [r for r in cfg["runs"] if r["id"] in ONLY]
    # (2026-11-14) an extension continues its base run's log: checked statically above, not played
    ext = [r["id"] for r in cfg["runs"] if r.get("extends")]
    if ext:
        say(out, f"configs: extensions checked against their base runs, not played: {ext}")
        cfg["runs"] = [r for r in cfg["runs"] if not r.get("extends")]
    # (2026-11-14) a run held for code that does not exist yet ("needs v8 ...") cannot be played
    unbuilt = [r["id"] for r in cfg["runs"] if str(r.get("hold") or "").startswith("needs v8")]
    if unbuilt:
        say(out, f"configs: not played, their code is not built (held 'needs v8'): {unbuilt}")
        cfg["runs"] = [r for r in cfg["runs"] if r["id"] not in unbuilt]
    for r in cfg["runs"]:  # (one pair each; the holds' unregistered parts given a value to run)
        r["pairs"], r["hold"] = 1, None
        if r["id"] == "E4-lead":
            r["env"] = {"ALPHA_LEAD_SEARCH_MS_A": "1000"}
    d = out / "configs"
    d.mkdir(parents=True, exist_ok=True)
    runs_file = d / "runs.json"
    runs_file.write_text(json.dumps(cfg, indent=1), encoding="utf-8")
    say(out, f"configs: {len(cfg['runs'])} runs through the queue, one pair each")
    resume = ["--resume"] if (d / "queue_state.json").exists() else []
    subprocess.run([PY, "scripts/paper/paper_queue.py", "--pool", POOL, "--runs", str(runs_file),
                    "--out", str(d), "--no-acceptance", "--tag", TAG, *resume], cwd=ROOT,
                   check=False)  # fmt: skip
    res = {r["id"]: check_run(r, d / r["id"]) for r in cfg["runs"]}
    for rid, v in res.items():
        say(
            out,
            f"configs {rid}: {'ok' if v['ok'] else 'FAIL ' + '; '.join(v.get('bad', [v.get('why', '')]))}",
        )
    return {
        "ok": all(v["ok"] for v in res.values()) and not reps,
        "runs": res,
        "replicates": reps or "ok",
        "only": ONLY or "all",
    }


# ---- infrastructure / agent failures ----------------------------------------------------------
def eval_pairs(args: list, env: dict, log_dir: Path) -> subprocess.CompletedProcess:
    return subprocess.run([PY, "scripts/eval/eval_pairs.py", *args, "--log-dir", str(log_dir)], cwd=ROOT,
                          env=env, capture_output=True, text=True)  # fmt: skip


def pids(pattern: str) -> list[int]:
    out = []
    for p in Path("/proc").iterdir():
        if p.name.isdigit():
            try:
                if pattern in (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(
                    errors="replace"
                ):
                    out.append(int(p.name))
            except OSError:
                continue
    return out


def external(kind: str, args: list, env: dict, log_dir: Path, kill_after: str | None = None,
             kill_delay: float = 0.0) -> dict:  # fmt: skip
    """Run vs_foulplay / vs_metamon; with ``kill_after`` the opponent process is killed (by PID)
    once its log shows that line (+ ``kill_delay`` s): "Logging in" = before the game starts,
    "Initialized battle" = in a started game."""
    script = {"foulplay": "scripts/eval/vs_foulplay.py", "metamon": "scripts/eval/vs_metamon.py"}[
        kind
    ]
    p = subprocess.Popen([PY, script, *args, "--log-dir", str(log_dir)], cwd=ROOT, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)  # fmt: skip
    killed = None
    if kill_after:
        t0 = time.time()
        while p.poll() is None and time.time() - t0 < 900 and killed is None:
            time.sleep(1)
            logs = sorted((log_dir / "external").glob("*/opponent_lane0.log"))
            if logs and kill_after in logs[-1].read_text(encoding="utf-8", errors="replace"):
                time.sleep(kill_delay)
                for pid in pids("run.py --websocket-uri"):
                    os.kill(pid, signal.SIGKILL)
                    killed = pid
    out, _ = p.communicate()
    return {"code": p.returncode, "killed": killed, "tail": out[-800:]}


def fp_pool(out: Path) -> str:
    """A one-pair pool for the Foul Play steps: fair_nov2000's first pair with no Roaring Moon
    (absent from Foul Play's statistics cache, it crashes Foul Play: paper_runs.json's hold), so
    the injected faults are the only ones."""
    import shutil

    d = out / "pool_fp"
    if not (d / "pair000_a.txt").exists():
        d.mkdir(parents=True, exist_ok=True)
        src = ROOT / POOL
        for k in range(2000):
            a, b = src / f"pair{k:03d}_a.txt", src / f"pair{k:03d}_b.txt"
            if "Roaring Moon" not in a.read_text(encoding="utf-8") + b.read_text(encoding="utf-8"):
                shutil.copy(a, d / "pair000_a.txt")
                shutil.copy(b, d / "pair000_b.txt")
                (d / "source.txt").write_text(f"{POOL} pair {k}\n", encoding="utf-8")
                break
    return os.path.relpath(d, ROOT)


def step_infra(out: Path) -> dict:
    res = {}
    d = out / "infra_local"
    d.mkdir(parents=True, exist_ok=True)
    # games that never start (no server on 8009): infrastructure; resumed on the servers
    r1 = eval_pairs(["g_ma", "g_mb", "--pool", POOL, "--pairs", "1", "--procs", "1", "--lanes", "1",
                     "--ports", "8009"], base_env(ALPHA_GAME_TIMEOUT=90), d)  # fmt: skip
    log = logs_in(d)[-1]
    first = [r.get("end") for r in read_log(str(log))]
    r2 = eval_pairs(["g_ma", "g_mb", "--pool", POOL, "--pairs", "1", "--procs", "1", "--lanes", "1",
                     "--resume", str(log)], base_env(), d)  # fmt: skip
    rows = read_log(str(log))
    h = harvest(log, 1)
    ok = (first == ["infra", "infra"] and [r.get("attempt") for r in rows] == [0, 0, 1, 1]
          and h["effective_pairs"] == 1 and h["replayed_attempts"] == 2
          and all(r.get("end") != "infra" for r in rows[2:]))  # fmt: skip
    res["local"] = {"ok": ok, "first_ends": first, "rows": [(r["pair"], r["game"], r.get("attempt"), r.get("end")) for r in rows],
                    "harvest": h, "codes": [r1.returncode, r2.returncode], "log": os.path.relpath(log, ROOT)}  # fmt: skip
    say(out, f"infra local: {'ok' if ok else 'FAIL'} {res['local']['rows']}")
    # Foul Play killed before its game starts, then --resume
    d = out / "infra_foulplay"
    d.mkdir(parents=True, exist_ok=True)
    env = base_env(ALPHA_SEARCH_MS=1000, ALPHA_SEARCH_THREADS=4, ALPHA_LEAD_SEARCH_MS=1000)
    args = ["s_ismcts_ma", "--pool", fp_pool(out), "--fixed-pairs", "--pairs", "1", "--lanes", "1",
            "--ports", "8000", "--search-ms", "1000", "--parallelism", "4"]  # fmt: skip
    e1 = external("foulplay", args, env, d, kill_after="Logging in")
    log = logs_in(d)[-1]
    first = [(r["game"], r.get("end")) for r in read_log(str(log))]
    e2 = external("foulplay", [*args, "--resume", str(log)], env, d)
    rows = read_log(str(log))
    h = harvest(log, 1)
    ok = (any(e == "infra" for _, e in first) and h["effective_pairs"] == 1
          and h["replayed_attempts"] >= 1)  # fmt: skip
    res["foulplay"] = {"ok": ok, "killed": e1["killed"], "first_ends": first,
                       "rows": [(r["pair"], r["game"], r.get("attempt"), r.get("end")) for r in rows],
                       "harvest": h, "log": os.path.relpath(log, ROOT), "codes": [e1["code"], e2["code"]]}  # fmt: skip
    say(out, f"infra foulplay: {'ok' if ok else 'FAIL'} {res['foulplay']['rows']}")
    return {"ok": all(v["ok"] for v in res.values())} | res


def step_agent(out: Path) -> dict:
    res = {}
    d = out / "agent_local"
    d.mkdir(parents=True, exist_ok=True)
    # our A raising from turn 3: no legal decision, the game hangs to its cap (300 s here)
    eval_pairs(["g_ma", "g_mb", "--pool", POOL, "--pairs", "1", "--procs", "1", "--lanes", "1",
                "--fixed-sides", "--once"], base_env(ALPHA_GAME_TIMEOUT=300, ALPHA_FAULT_AT="A:3"), d)  # fmt: skip
    log = logs_in(d)[-1]
    rows = read_log(str(log))
    h = harvest(log, 1)
    ok = ([(r.get("end"), r.get("agent_failure")) for r in rows] == [("agent", "a")]
          and h["score"] == 0.0)  # fmt: skip
    res["local"] = {"ok": ok, "rows": [(r["game"], r.get("end"), r.get("agent_failure"), r.get("errors_a")) for r in rows],
                    "harvest": h, "log": os.path.relpath(log, ROOT)}  # fmt: skip
    say(out, f"agent local: {'ok' if ok else 'FAIL'} {res['local']['rows']}")
    env = base_env(ALPHA_SEARCH_MS=1000, ALPHA_SEARCH_THREADS=4, ALPHA_LEAD_SEARCH_MS=1000)
    args = ["s_ismcts_ma", "--pool", fp_pool(out), "--fixed-pairs", "--pairs", "1", "--lanes", "1",
            "--ports", "8000", "--search-ms", "1000", "--parallelism", "4"]  # fmt: skip
    # ours raising against Foul Play (our names start "ab")
    d = out / "agent_ours_foulplay"
    d.mkdir(parents=True, exist_ok=True)
    external("foulplay", args, env | {"ALPHA_GAME_TIMEOUT": "300", "ALPHA_FAULT_AT": "ab:3"}, d)
    log = logs_in(d)[-1]
    rows = read_log(str(log))
    h = harvest(log, 1)
    ok = (
        all((r.get("end"), r.get("agent_failure")) == ("agent", "a") for r in rows)
        and h["score"] == 0.0
    )
    res["ours_vs_foulplay"] = {"ok": ok, "rows": [(r["game"], r.get("end"), r.get("agent_failure")) for r in rows],
                               "harvest": h, "log": os.path.relpath(log, ROOT)}  # fmt: skip
    say(out, f"agent ours vs foulplay: {'ok' if ok else 'FAIL'} {res['ours_vs_foulplay']['rows']}")
    # Foul Play killed 20 s into a started game: its failure, our win; its log kept for the check
    d = out / "agent_foulplay_crash"
    d.mkdir(parents=True, exist_ok=True)
    e = external("foulplay", args, env, d, kill_after="Initialized battle", kill_delay=20)
    log = logs_in(d)[-1]
    rows = read_log(str(log))
    crash = [r for r in rows if r.get("end") == "agent"]
    ok = bool(crash) and all(r.get("agent_failure") == "b" and "failure_log" in r for r in crash)
    res["foulplay_crash"] = {"ok": ok, "killed": e["killed"],
                             "rows": [(r["game"], r.get("attempt"), r.get("end"), r.get("agent_failure")) for r in rows],
                             "harvest": harvest(log, 1), "log": os.path.relpath(log, ROOT)}  # fmt: skip
    say(out, f"agent foulplay crash: {'ok' if ok else 'FAIL'} {res['foulplay_crash']['rows']}")
    return {"ok": all(v["ok"] for v in res.values())} | res


# ---- full load (registry 2026-11-14 morning, item 3) -----------------------------------------
LOAD_FAMILIES = (
    "C7",
    "C5",
    "C11",
)  # g vs g at 1,600 (oracle); g vs policy; 6,400 with B = 32 trees
LOAD_SECONDS = 600
LOAD_ENDS = {"natural", "turn_cap"}


def is_search_bot(name: str) -> bool:
    """A searching player (g_ GPU, s_ CPU); policy-only players (p_) do not search."""
    return str(name).startswith(("g_", "s_"))


def load_verdict(rows: list[dict], before: float, stdout_failures: int = 0) -> dict:
    """The full-load check's rule on one family's rows: the games finished before the stop
    (``t_end`` < ``before``) must be at least one, all end naturally or at the turn cap, and no
    SEARCHING side may have a search fallback (a failed or timed-out search: what overload causes).
    A policy-only side's fallbacks are recorded, not judged (2026-11-14: the policy player falls
    back in about 1% of games under light load too -- 17-25 per 2,000 games in E7-r2's policy runs
    -- an edge case of its own, not load). ``stdout_failures`` ("search failed" lines, which a stop
    can add) is recorded, not judged."""
    done = [r for r in rows if r.get("t_end") is not None and r["t_end"] < before]
    ends: dict[str, int] = {}
    for r in done:
        ends[str(r.get("end"))] = ends.get(str(r.get("end")), 0) + 1
    search_fb = policy_fb = 0
    for r in done:
        for side in ("a", "b"):
            n = int(r.get(f"search_fallbacks_{side}") or 0)
            if is_search_bot(r.get(f"bot_{side}", "")):
                search_fb += n
            else:
                policy_fb += n
    bad = sorted(e for e in ends if e not in LOAD_ENDS)
    ok = bool(done) and not bad and search_fb == 0
    return {"ok": ok, "games": len(done), "ends": ends, "search_fallbacks": search_fb,
            "policy_fallbacks": policy_fb, "stdout_search_failed": stdout_failures,
            "bad_ends": bad}  # fmt: skip


def gpu_sampler(path: Path, stop) -> None:
    while not stop.is_set():
        q = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,utilization.gpu",
                            "--format=csv,noheader,nounits"], capture_output=True, text=True)  # fmt: skip
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{time.time():.0f},{q.stdout.strip()}\n")
        stop.wait(10)


def step_load(out: Path) -> dict:
    import threading

    cfg = json.loads((ROOT / "scripts" / "paper" / "paper_runs.json").read_text(encoding="utf-8"))
    by_id = {r["id"]: r for r in cfg["runs"]}
    res = {}
    for rid in LOAD_FAMILIES:
        run = dict(by_id[rid], pairs=300)
        d = out / "load" / rid
        d.mkdir(parents=True, exist_ok=True)
        env = queue.run_env(cfg, run)
        cmd = queue.command(run, ROOT / POOL, d, None)
        stop = threading.Event()
        gpu = d / "gpu.csv"
        t = threading.Thread(target=gpu_sampler, args=(gpu, stop), daemon=True)
        t.start()
        with open(d / "stdout.log", "w", encoding="utf-8") as so:
            p = subprocess.Popen(cmd, cwd=ROOT, env=env, stdout=so, stderr=subprocess.STDOUT,
                                 start_new_session=True)  # fmt: skip
            try:
                p.wait(timeout=LOAD_SECONDS)
            except subprocess.TimeoutExpired:
                pass
            before = time.time()
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGTERM)
                try:
                    p.wait(timeout=60)
                except subprocess.TimeoutExpired:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()
        stop.set()
        t.join(timeout=15)
        logs = logs_in(d)
        rows = read_log(str(logs[-1])) if logs else []
        sf = (d / "stdout.log").read_text(encoding="utf-8", errors="replace").count("search failed")
        v = load_verdict(rows, before, sf)
        mem, util = [], []
        for line in gpu.read_text(encoding="utf-8").splitlines() if gpu.exists() else []:
            parts = [x.strip() for x in line.split(",")]
            if len(parts) == 3 and parts[1].isdigit() and parts[2].isdigit():
                mem.append(int(parts[1]))
                util.append(int(parts[2]))
        v |= {"gpu_mem_peak_mib": max(mem) if mem else None,
              "gpu_util_mean": round(sum(util) / len(util), 1) if util else None,
              "cmd": " ".join(cmd[1:3]) + " ... --procs " + run["args"][run["args"].index("--procs") + 1]}  # fmt: skip
        res[rid] = v
        say(out, f"load {rid}: {'ok' if v['ok'] else 'FAIL'} {v}")
    return {"ok": all(v["ok"] for v in res.values())} | res


def step_gate(out: Path) -> dict:
    cfg = json.loads((ROOT / "scripts" / "paper" / "paper_runs.json").read_text(encoding="utf-8"))
    cfg["common"] = {k: v for k, v in cfg["common"].items() if k != "ALPHA_GAME_TIMEOUT"}
    run = dict(cfg["runs"][0], pairs=1)
    queue.OUT = out / "gate"
    status = queue.play(run, cfg, ROOT / POOL, {"runs": {}}, out / "gate" / "state.json")
    ok = status == "refused" and not logs_in(out / "gate" / run["id"])
    say(out, f"gate: {'ok' if ok else 'FAIL'} (a run without ALPHA_GAME_TIMEOUT: {status})")
    return {"ok": ok, "status": status}


def report(out: Path, res: dict, tag: str, commit: str) -> str:
    lines = [f"# Protocol acceptance {out.name} (fair_nov2000, development data)", "",
             f"Code: tag `{tag}` = {commit}. Steps: "
             + ", ".join(f"{k} ({v.get('tag', tag)})" for k, v in res.items()) + ". "
             f"**{'PASSED' if all(v['ok'] for v in res.values()) else 'FAILED'}**.", ""]  # fmt: skip
    if "configs" in res:
        lines += ["## Effective configurations (one pair per registered run)", "",
                  "| run | ok | resolved A | resolved B | score | ends |", "|---|---|---|---|---|---|"]  # fmt: skip
        for rid, v in res["configs"]["runs"].items():
            rs = v.get("resolved", {})
            fmt = lambda c: ", ".join(f"{k}={x}" for k, x in (c or {}).items()  # noqa: E731
                                      if x not in (None, "") and k not in ("model", "class"))  # fmt: skip
            lines.append(f"| {rid} | {'ok' if v['ok'] else 'FAIL: ' + '; '.join(v.get('bad', []))} | "
                         f"{fmt(rs.get('a'))} | {fmt(rs.get('b'))} | {v.get('harvest', {}).get('score')} | "
                         f"{json.dumps(v.get('harvest', {}).get('ends'))} |")  # fmt: skip
        lines.append("")
    for step in ("infra", "agent"):
        if step in res:
            lines += [f"## {step}", ""]
            for k, v in res[step].items():
                if k != "ok" and isinstance(v, dict):  # (a resumed step also carries "tag")
                    lines.append(f"- {k}: **{'ok' if v['ok'] else 'FAIL'}**; rows (game, attempt / end, side): "
                                 f"{v.get('rows')}; harvest: effective pairs {v['harvest']['effective_pairs']}, "
                                 f"score {v['harvest']['score']}, replayed {v['harvest']['replayed_attempts']}, "
                                 f"ends {json.dumps(v['harvest']['ends'])}; log `{v['log']}`")  # fmt: skip
            lines.append("")
    if "load" in res:
        lines += ["## load (each GPU search family at the registered concurrency)", "",
                  "| family | ok | games | ends | search fallbacks | 'search failed' lines | GPU MiB peak | GPU util % |",
                  "|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for k, v in res["load"].items():
            if k != "ok" and isinstance(v, dict):
                lines.append(f"| {k} | {'ok' if v['ok'] else 'FAIL'} | {v['games']} | {json.dumps(v['ends'])} | "
                             f"{v['search_fallbacks']} | {v['stdout_search_failed']} | {v['gpu_mem_peak_mib']} | "
                             f"{v['gpu_util_mean']} |")  # fmt: skip
        lines.append("")
    if "gate" in res:
        lines += [
            "## gate",
            "",
            f"- a run without ALPHA_GAME_TIMEOUT=7200: {res['gate']['status']}",
            "",
        ]
    return "\n".join(lines)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", nargs="+", default=["gate", "infra", "agent", "load", "configs"])
    ap.add_argument("--tag", default="paper-protocol-v5")
    ap.add_argument("--resume-dir", default="", help="an interrupted acceptance's directory")
    ap.add_argument("--only", nargs="+", default=[], help="configs: only these run ids (partial)")
    ap.add_argument(
        "--partial",
        action="store_true",
        help="a partial acceptance on top of the last full pass (passed.json)",
    )
    a = ap.parse_args()
    ONLY = a.only
    if a.only and not a.partial:
        ap.error("--only needs --partial")
    base = None
    if a.partial:
        pj = ROOT / "data" / "eval" / "acceptance" / "passed.json"
        base = json.loads(pj.read_text(encoding="utf-8")) if pj.exists() else None
        if not (base and base.get("passed")):
            ap.error("--partial needs an earlier pass (data/eval/acceptance/passed.json)")
        base = base.get("base", base) if base.get("partial") else base  # (always the full pass)
    TAG = a.tag  # (the inner queue's code guard checks the same tag: it defaulted to v5 before)
    commit = subprocess.run(
        ["git", "rev-parse", f"{a.tag}^{{commit}}"], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()
    head = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True
    ).stdout.strip()
    date = time.strftime("%Y%m%d-%H%M")
    out = ROOT / "data" / "eval" / "acceptance" / date
    res = {}
    if a.resume_dir:  # (an interrupted acceptance: the steps passed there are kept)
        out = ROOT / a.resume_dir
        date = out.name
        old = json.loads((out / "results.json").read_text(encoding="utf-8"))
        res = {k: v | {"tag": v.get("tag", "the run before the resume (acceptance.log)")}
               for k, v in old.items() if v.get("ok")}  # fmt: skip
    out.mkdir(parents=True, exist_ok=True)
    say(out, f"acceptance on tag {a.tag} ({commit}); HEAD {head}"
        + (f"; resumed, kept: {sorted(res)}" if a.resume_dir else ""))  # fmt: skip
    steps = {
        "gate": step_gate,
        "infra": step_infra,
        "agent": step_agent,
        "configs": step_configs,
        "load": step_load,
    }
    from alpha_poke.eval.arena import ladder_active

    for s in a.steps:
        if s in res:
            continue
        while ladder_active():  # (the ladder window: no step starts during a round)
            say(out, f"{s}: waiting for the ladder session to end")
            time.sleep(120)
        res[s] = steps[s](out) | {"tag": a.tag, "commit": commit}
        (out / "results.json").write_text(json.dumps(res, indent=1, default=str), encoding="utf-8")
    md = report(out, res, a.tag, commit)
    (out.parent / f"{date}.md").write_text(md + "\n", encoding="utf-8")
    passed = all(v["ok"] for v in res.values()) and (a.partial or set(a.steps) >= set(steps))
    say(out, f"acceptance {'PASSED' if passed else 'not passed'}: {out.parent / (date + '.md')}")
    if passed:
        (out.parent / "passed.json").write_text(json.dumps(
            {"passed": True, "tag": a.tag, "commit": commit, "date": date,
             "report": f"data/eval/acceptance/{date}.md"}
            | ({"partial": {"steps": a.steps, "only": a.only or "all"}, "base": base}
               if a.partial else {}), indent=1), encoding="utf-8")  # fmt: skip
