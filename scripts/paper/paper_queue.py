"""The paper's run queue (2026-11-13; the paper repository's experiments.md, issues #68-#77): waits
for the pool (``<pool>/meta.json``) and the protocol acceptance (``data/eval/acceptance/
passed.json``), validates the pool and records its hashes, then plays the registered runs of
scripts/paper/paper_runs.json one at a time, each with its registered environment (every inherited
ALPHA_* dropped first), ALPHA_GAME_TIMEOUT=7200 and a versions manifest next to its log. A run
whose games are not all done (an interruption, infrastructure failures with replays left) is
resumed (``--resume <log>``) up to MAX_INVOCATIONS times. Runs on hold (the file's "hold") are
skipped until released; the file is re-read before each run. A run with ``"extends": "<id>"``
(2026-11-14: C4 played in two pre-declared parts) continues that run's log in its directory with
its own, larger ``pairs`` (the fixed pairs are a prefix, so the resume plays only the added ones);
its versions manifests are named after it.

  systemd-run --user --unit paper-queue -p MemoryMax=36G -p MemorySwapMax=0 \\
      --working-directory=$PWD .venv/bin/python scripts/paper/paper_queue.py \\
      --pool data/derived/teams/pools/fair_test
  ... scripts/paper/paper_queue.py --pool ... --resume     # after an interruption: the state file's

State: data/eval/paper/queue_state.json; log: data/eval/paper/queue.log (and the journal); each
run in data/eval/paper/<id>/ (its log, <log>.versions.json, stdout.log).
"""

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

from alpha_poke.eval.arena import read_log, resume_status  # noqa: E402

RUNS = ROOT / "scripts" / "paper" / "paper_runs.json"
OUT = ROOT / "data" / "eval" / "paper"
ACCEPTANCE = ROOT / "data" / "eval" / "acceptance" / "passed.json"
MAX_INVOCATIONS = 4  # (the first and up to three resumes: infrastructure replays are two)
POLL = 600
SCRIPTS = {"eval_pairs": "scripts/eval/eval_pairs.py", "foulplay": "scripts/eval/vs_foulplay.py",
           "metamon": "scripts/eval/vs_metamon.py",
           # (v8, 2026-11-19: E14, two outside agents scored from a logging server's battle logs)
           "outside": "scripts/eval/vs_outside.py"}  # fmt: skip
# processes of another evaluation or self-play: never two heavy runs at once
HEAVY = ("scripts/eval/eval_pairs.py", "scripts/eval/vs_foulplay.py", "scripts/eval/vs_metamon.py",
         "scripts/eval/vs_outside.py", "scripts/selfplay.py", "scripts/train_pv.py")  # fmt: skip
METAMON = Path(os.environ.get("METAMON_DIR", str(Path.home() / "Source" / "metamon")))


def say(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    OUT.mkdir(parents=True, exist_ok=True)
    with open(OUT / "queue.log", "a", encoding="utf-8") as f:
        f.write(line + "\n")


# ---- versions ------------------------------------------------------------------------------
_HASHES: dict = {}


def sha256(path: Path) -> str | None:
    """A file's sha256, cached by (path, size, mtime) in data/eval/paper/hashes.json."""
    if not path.exists():
        return None
    st = path.stat()
    cache = OUT / "hashes.json"
    if not _HASHES and cache.exists():
        _HASHES.update(json.loads(cache.read_text(encoding="utf-8")))
    key = f"{path.resolve()}|{st.st_size}|{st.st_mtime_ns}"
    if key not in _HASHES:
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        _HASHES[key] = h.hexdigest()
        OUT.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(_HASHES), encoding="utf-8")
    return _HASHES[key]


def git(cwd: Path, *args: str) -> str | None:
    try:
        r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout.strip() if r.returncode == 0 else None


def repo_state(cwd: Path) -> dict:
    """A checkout's commit and its uncommitted changes (tracked files): their list and a hash."""
    if not (cwd / ".git").exists():
        return {"path": str(cwd), "commit": None}
    diff = git(cwd, "diff", "HEAD") or ""
    files = [x for x in (git(cwd, "diff", "HEAD", "--name-only") or "").splitlines() if x]
    return {"commit": git(cwd, "rev-parse", "HEAD"), "dirty_files": files,
            "diff_sha256": hashlib.sha256(diff.encode()).hexdigest() if diff else None}  # fmt: skip


def frozen_hashes(env: dict) -> dict:
    """The learned components' files: the networks, the set model, the belief files."""
    out = {}
    for side in ("A", "B"):
        run = env.get(f"ALPHA_MODEL_{side}")
        if run:
            for f in ("best.safetensors", "best.pt", "config.json"):
                out[f"{run}/{f}"] = sha256(ROOT / run / f)  # (by path: C9's B is another)
    if env.get("ALPHA_SETMODEL"):
        out["setmodel"] = sha256(ROOT / env["ALPHA_SETMODEL"])
    for f in ("belief/belief_model.pkl", "belief/reveal_model.pkl", "setmodel/reveal_rates.json"):
        out[f] = sha256(ROOT / "data" / "derived" / f)
    return out


def engine_versions() -> dict:
    out = {"poke_engine_patch": "0.0.48 + alpha-poke patch",
           "patches_tree": git(ROOT, "rev-parse", "HEAD:rust/patches")}  # fmt: skip
    for mod in ("poke_engine", "alpha_search"):
        try:
            r = subprocess.run([sys.executable, "-c", f"import {mod}; print({mod}.__file__)"],
                               capture_output=True, text=True, timeout=120, cwd=ROOT)  # fmt: skip
            path = Path(r.stdout.strip())
            out[f"{mod}_file"] = str(path)
            out[f"{mod}_sha256"] = sha256(path) if path.is_file() else None
        except (OSError, subprocess.TimeoutExpired):
            out[f"{mod}_file"] = None
    return out


# (2026-11-13, the user's decision) the flash_attn wheel installed in Metamon's venv
FLASH_WHEEL_URL = ("https://github.com/mjun0812/flash-attention-prebuild-wheels/releases/download/"
                   "v0.10.0/flash_attn-2.8.3%2Bcu130torch2.14-cp310-cp310-manylinux_2_24_x86_64."
                   "manylinux_2_28_x86_64.whl")  # fmt: skip
FLASH_WHEEL_SHA256 = "df988d420ebe7eece55dfcc637d8e53ec5b98734359f2cd25e7a2c38505a80ec"


def metamon_attention() -> str:
    """flash_attn's version when Metamon's venv has it (cpu_flash_patch.apply then leaves amago's
    FlashAttention alone, on CUDA), else the pure-PyTorch stand-in."""
    try:
        r = subprocess.run([str(METAMON / ".venv" / "bin" / "python"), "-I", "-c",
                            "import flash_attn; print(flash_attn.__version__)"],
                           capture_output=True, text=True, timeout=120, cwd="/")  # fmt: skip
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"
    if r.returncode == 0 and r.stdout.strip():
        return f"flash_attn {r.stdout.strip()} (GPU)"
    return (
        "pure-PyTorch stand-in for FlashAttention (local_scripts/cpu_flash_patch.py; flash_attn "
        "not installed in Metamon's venv)"
    )


def metamon_versions() -> dict:
    snaps = METAMON / "cache" / "pretrained_models" / "models--jakegrigsby--metamon" / "snapshots"
    files = {}
    if snaps.exists():
        for f in sorted(snaps.rglob("*")):
            if f.is_symlink() or f.is_file():
                files[str(f.relative_to(snaps))] = os.path.basename(os.path.realpath(f))
    preview = (
        METAMON / "metamon" / "backend" / "team_preview" / "gen9ou_high_elo_v4" / "best_model.pt"
    )
    local = {f.name: sha256(f) for f in sorted((METAMON / "local_scripts").glob("*.py"))}
    return repo_state(METAMON) | {
        "checkpoints (snapshot/file -> blob sha256)": files,
        "team_preview_checkpoint": str(preview.relative_to(METAMON)),
        "team_preview_sha256": sha256(preview),
        "temperature": "its default (1.0): no --temperature passed",
        "attention": metamon_attention(),
        "local_scripts (untracked) sha256": local,
    }


def foulplay_versions() -> dict:
    """Foul Play's commit (+ our patch), its Smogon statistics cache (the month it equals among
    data/raw/smogon/*/chaos/gen9ou-0.json) and its set-data snapshot (file hashes, dates)."""
    fp = ROOT / "external" / "foul-play"
    out = repo_state(fp)
    stats = fp / "fp" / "data" / "smogon_stats_cache" / "gen9ou-0.json"
    out["smogon_stats_sha256"] = sha256(stats)
    month = None
    if stats.exists():
        mine = json.loads(stats.read_text(encoding="utf-8"))
        for src in sorted((ROOT / "data" / "raw" / "smogon").glob("*/chaos/gen9ou-0.json")):
            try:
                if json.loads(src.read_text(encoding="utf-8")).get("data") == mine:
                    month = src.parts[-3]
                    break
            except (OSError, ValueError):
                continue
    out["smogon_stats_month"] = month
    sets = fp / "fp" / "data" / "pkmn_sets_cache" / "gen9ou"
    out["set_data"] = {f.name: {"sha256": sha256(f), "mtime": time.strftime(
        "%Y-%m-%d %H:%M", time.localtime(f.stat().st_mtime))} for f in sorted(sets.glob("*.json"))}  # fmt: skip
    return out


def hardware() -> dict:
    gpu = None
    for exe in ("nvidia-smi", "/usr/lib/wsl/lib/nvidia-smi"):
        try:
            gpu = subprocess.run([exe, "--query-gpu=name,memory.total,driver_version",
                                  "--format=csv,noheader"], capture_output=True, text=True,
                                 timeout=60).stdout.strip()  # fmt: skip
            break
        except (OSError, subprocess.TimeoutExpired):
            continue
    cpu = next((x.split(":", 1)[1].strip() for x in open("/proc/cpuinfo", encoding="utf-8")
                if x.startswith("model name")), None)  # fmt: skip
    mem = next(
        x.split()[1] for x in open("/proc/meminfo", encoding="utf-8") if x.startswith("MemTotal")
    )
    return {"cpu": cpu, "cores": os.cpu_count(), "mem_kb": int(mem), "gpu": gpu}


def versions(run: dict, env: dict, cmd: list, pool: Path) -> dict:
    out = {
        "run": run["id"], "issue": run.get("issue"), "pairs": run["pairs"],
        "time": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "code": repo_state(ROOT),
        "frozen": frozen_hashes(env),
        "showdown": repo_state(ROOT / "vendor" / "pokemon-showdown"),
        "engine": engine_versions(),
        "pool": {"path": str(pool), "meta_sha256": sha256(pool / "meta.json")},
        "hardware": hardware(),
        "env": {k: v for k, v in sorted(env.items()) if k.startswith("ALPHA_") or k == "PYTHONHASHSEED"},
        "command": cmd,
    }  # fmt: skip
    if run["kind"] in ("foulplay", "outside"):
        out["foul_play"] = foulplay_versions()
    if run["kind"] == "outside":
        out["showdown_logged"] = repo_state(ROOT / "vendor" / "pokemon-showdown-logged")
    if run["kind"] in ("metamon", "outside"):
        args = run.get("args", [])
        flash = "--attention" in args and args[args.index("--attention") + 1] == "flash"
        out["metamon"] = metamon_versions() | {
            "attention_run": "flash_attn required (--attention flash: evaluate_seq.py asserts it, "
            "no stand-in)"
            if flash
            else "the stand-in only if flash_attn is missing (as before)",
            "flash_attn_wheel": {"url": FLASH_WHEEL_URL, "sha256": FLASH_WHEEL_SHA256},
        }
    return out


# ---- the pool ------------------------------------------------------------------------------
def check_pool(pool: Path, pairs: int) -> dict:
    """The pool's files: pairs 0..pairs-1 present (pair<k>_a / _b), each parsed as a team; the
    sha256 of meta.json and of every pair file."""
    from alpha_poke.teams import load_team_files

    out: dict = {"path": str(pool), "meta_sha256": sha256(pool / "meta.json")}
    try:
        teams = load_team_files(pool)
    except Exception as e:  # noqa: BLE001 - reported, the queue does not start
        return out | {"ok": False, "error": repr(e)}
    want = [f"pair{k:03d}_{x}" for k in range(pairs) for x in "ab"]
    missing = [w for w in want if w not in teams]
    out["files"] = {f.name: sha256(f) for f in sorted(pool.glob("pair*.txt"))}
    out["pair_files"] = len(out["files"])
    out["missing"] = missing
    out["ok"] = not missing
    return out


# ---- runs ----------------------------------------------------------------------------------
def run_env(cfg: dict, run: dict) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("ALPHA_")}
    # (the pre-registered ladder window: the games wait while a ladder session is active)
    env["ALPHA_YIELD_LADDER"] = "1"
    layers = [cfg["common"]] + ([cfg["gpu"]] if run.get("gpu") else []) + [run.get("env", {})]
    for layer in layers:
        for k, v in layer.items():
            if k.startswith("_"):
                continue
            if v is None:
                env.pop(k, None)
            else:
                env[k] = str(v)
    return env


def command(run: dict, pool: Path, run_dir: Path, resume: str | None) -> list:
    cmd = [sys.executable, SCRIPTS[run["kind"]], *run["args"], "--pool", str(pool),
           "--pairs", str(run["pairs"]), "--log-dir", str(run_dir)]  # fmt: skip
    return cmd + (["--resume", resume] if resume else [])


def pool_of(run: dict, pool: Path) -> Path:
    """A run's pool: the queue's (the test pool), or the run's own ``pool`` (registry 2026-11-14:
    E15 plays C1 / C2's settings on the forum teams)."""
    return ROOT / run["pool"] if run.get("pool") else pool


def run_dir_of(run: dict) -> Path:
    """A run's directory: its own, or its base run's for an extension (``extends``: the same log
    continued to more pairs)."""
    return OUT / run.get("extends", run["id"])


def find_log(run_dir: Path) -> Path | None:
    logs = [p for p in run_dir.glob("*.jsonl") if not p.name.endswith(".players.jsonl")]
    return max(logs, key=lambda p: p.stat().st_mtime) if logs else None


def left(log: Path | None, pairs: int) -> int:
    """The planned games (pairs 0..pairs-1, two each) still to play: never logged, or an
    infrastructure failure with replays left."""
    rows = read_log(str(log)) if log else []
    st = resume_status(rows)
    return sum(1 for k in range(pairs) for g in (0, 1)
               if st.get((k, g), (None,))[0] in (None, "retry"))  # fmt: skip


def heavy_jobs() -> list[str]:
    """Other evaluation / self-play / training processes (not ours: we have none running)."""
    me = os.getpid()
    out = []
    for p in Path("/proc").iterdir():
        if not p.name.isdigit() or int(p.name) == me:
            continue
        try:
            args = (p / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if any(h in args for h in HEAVY) and "paper_queue.py" not in args:
            out.append(f"{p.name}: {args[:160]}")
    return out


# the code under test (the registry: tagged before the acceptance; a later fix a new tag): the
# working tree must equal the queue's tag here before every run
GUARDED = ("src", "rust", "scripts/eval/eval_pairs.py", "scripts/eval/vs_foulplay.py", "scripts/eval/vs_metamon.py",
           # (v8, 2026-11-20: E14's runner and the logging server's setup)
           "scripts/eval/vs_outside.py", "scripts/start_showdown.sh",
           "scripts/paper/paper_queue.py", "scripts/paper/paper_results.py", "scripts/paper/paper_runs.json")  # fmt: skip


def code_differs(tag: str) -> list[str]:
    """The guarded files that differ between the working tree and ``tag`` (tracked files; an
    unknown tag: ["<tag> unknown"]); paper_runs.json counts only if it differs in more than its
    runs' holds."""
    if git(ROOT, "rev-parse", "--verify", "--quiet", f"{tag}^{{commit}}") is None:
        return [f"{tag} unknown"]
    out = git(ROOT, "diff", "--name-only", tag, "--", *GUARDED)
    diff = [x for x in (out or "").splitlines() if x]
    if RUNS_FILE in diff:  # (a hold released or set: a decision of the registry, not code)
        tagged = git(ROOT, "show", f"{tag}:{RUNS_FILE}")
        try:
            now = (ROOT / RUNS_FILE).read_text(encoding="utf-8")
            if tagged is not None and without_holds(tagged) == without_holds(now):
                diff.remove(RUNS_FILE)
        except (OSError, ValueError):
            pass
    return diff


RUNS_FILE = "scripts/paper/paper_runs.json"


def without_holds(text: str) -> str:
    """paper_runs.json with every run's "hold" removed (registry 2026-11-14, the review of the
    whole plan): releasing a hold (e.g. C11's after its smoke) is the registry's decision, logged
    in git and the registry, and does not change the protocol's code, so the guard ignores it."""
    cfg = json.loads(text)
    for r in cfg.get("runs", []):
        r.pop("hold", None)
    return json.dumps(cfg, sort_keys=True)


def wait_for_ladder(rid: str) -> None:
    """Before a run's invocation: wait while a ladder session is active (eval.arena.ladder_active;
    the games themselves wait between games too), the wait logged."""
    from alpha_poke.eval.arena import ladder_active

    if not ladder_active():
        return
    t0 = time.time()
    say(f"WAIT {rid}: a ladder session is active (data/ladder/RUNNING or scripts/ladder.py)")
    while ladder_active():
        time.sleep(60)
    say(f"RESUME {rid}: the ladder session ended after {time.time() - t0:.0f} s")


def load_state(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"runs": {}}


def save_state(path: Path, state: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    tmp.replace(path)


def play(run: dict, cfg: dict, pool: Path, state: dict, state_path: Path, tag: str = "") -> str:
    rid = run["id"]
    if tag:
        diff = code_differs(tag)
        if diff:
            say(
                f"STOP {rid}: the code differs from {tag}: {diff[:8]} -- tag the change (a new "
                "paper-protocol-vN, dated in the registry) and restart with --resume --tag"
            )
            return "code_changed"
    rs = state["runs"].setdefault(rid, {"status": "pending", "invocations": 0})
    run_dir = run_dir_of(run)
    run_dir.mkdir(parents=True, exist_ok=True)
    env = run_env(cfg, run)
    if env.get("ALPHA_GAME_TIMEOUT") != "7200":  # (the registry: explicit in every run)
        say(f"REFUSE {rid}: ALPHA_GAME_TIMEOUT is {env.get('ALPHA_GAME_TIMEOUT')!r}, not 7200")
        return "refused"
    frozen = frozen_hashes(env)
    ref = state.setdefault("frozen", {})
    changed = {k: (ref[k], v) for k, v in frozen.items() if k in ref and ref[k] != v}
    if changed:
        say(f"STOP {rid}: a frozen component changed since the first run: {changed}")
        return "frozen_changed"
    ref.update({k: v for k, v in frozen.items() if k not in ref})
    run_pool = pool_of(run, pool)
    if run_pool != pool:  # (a run's own pool: checked like the queue's, its meta hash kept)
        check = check_pool(run_pool, run["pairs"])
        if not check["ok"]:
            say(f"REFUSE {rid}: its pool {run_pool} failed the check: "
                f"{check.get('error') or check.get('missing', [])[:6]}")  # fmt: skip
            return "refused"
        seen = state.setdefault("run_pools", {}).setdefault(rid, check["meta_sha256"])
        if seen != check["meta_sha256"]:
            say(f"STOP {rid}: its pool's meta.json changed since its first invocation")
            return "pool_changed"
    while rs["invocations"] < MAX_INVOCATIONS:
        log = find_log(run_dir)
        todo = left(log, run["pairs"])
        if log is not None and todo == 0:
            break
        wait_for_ladder(rid)
        cmd = command(run, run_pool, run_dir, str(log) if log else None)
        ver = versions(run, env, cmd, run_pool)
        rs.update(status="running", invocations=rs["invocations"] + 1, started=rs.get("started")
                  or time.strftime("%Y-%m-%d %H:%M:%S"), log=str(log) if log else None)  # fmt: skip
        save_state(state_path, state)
        say(f"START {rid} (issue #{run.get('issue')}, invocation {rs['invocations']}, "
            f"{todo} games to play): {' '.join(cmd[1:])}")  # fmt: skip
        vname = (f"versions_{rid}_{rs['invocations']}.json" if run.get("extends")
                 else f"versions_{rs['invocations']}.json")  # fmt: skip
        (run_dir / vname).write_text(json.dumps(ver, indent=1), encoding="utf-8")
        with open(run_dir / "stdout.log", "a", encoding="utf-8") as out:
            code = subprocess.run(
                cmd, cwd=ROOT, env=env, stdout=out, stderr=subprocess.STDOUT
            ).returncode
        log = find_log(run_dir)
        if log is not None:  # (the manifest next to the log: the first invocation's, the rest kept)
            vpath = Path(str(log).removesuffix(".jsonl") + ".versions.json")
            if not vpath.exists():
                vpath.write_text(json.dumps(ver, indent=1), encoding="utf-8")
            else:
                old = json.loads(vpath.read_text(encoding="utf-8"))
                old.setdefault("resumes", []).append(ver)
                vpath.write_text(json.dumps(old, indent=1), encoding="utf-8")
        rs["log"] = str(log) if log else None
        say(f"EXIT {rid}: code {code}; {left(log, run['pairs'])} games left; log {log}")
        save_state(state_path, state)
    log = find_log(run_dir)
    todo = left(log, run["pairs"])
    rs.update(status="done" if log is not None and todo == 0 else "incomplete",
              finished=time.strftime("%Y-%m-%d %H:%M:%S"))  # fmt: skip
    save_state(state_path, state)
    say(
        f"FINISH {rid}: {rs['status']} ({todo} games left; harvest: scripts/paper/paper_results.py {log})"
    )
    return rs["status"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", required=True)
    ap.add_argument("--runs", default=str(RUNS))
    ap.add_argument("--out", default="", help="the runs' directory (default data/eval/paper)")
    ap.add_argument("--state", default="", help="default: <out>/queue_state.json")
    ap.add_argument("--resume", action="store_true", help="continue the state file's queue")
    ap.add_argument("--only", nargs="*", default=None, help="these run ids only")
    ap.add_argument("--tag", default="paper-protocol-v5",
                    help="the protocol tag the working tree must equal ('' : no check)")  # fmt: skip
    ap.add_argument("--no-acceptance", action="store_true",
                    help="(development pools only) start without the acceptance file")  # fmt: skip
    a = ap.parse_args()
    global OUT
    OUT = Path(a.out).resolve() if a.out else OUT
    pool, state_path = ROOT / a.pool, Path(a.state or OUT / "queue_state.json")
    if state_path.exists() and not a.resume:
        sys.exit(f"{state_path} exists: --resume to continue it (or move it away)")
    state = load_state(state_path)
    say(f"queue up (pid {os.getpid()}): pool {pool}, runs {a.runs}, state {state_path}, tag "
        f"{a.tag or '-'} ({git(ROOT, 'rev-parse', a.tag) if a.tag else '-'})")  # fmt: skip
    while not (pool / "meta.json").exists():
        say(f"waiting for {pool}/meta.json")
        time.sleep(POLL)
    while not a.no_acceptance:
        acc = json.loads(ACCEPTANCE.read_text(encoding="utf-8")) if ACCEPTANCE.exists() else {}
        if acc.get("passed"):
            say(f"acceptance: {json.dumps(acc)}")
            break
        say(f"waiting for the protocol acceptance ({ACCEPTANCE})")
        time.sleep(POLL)
    cfg = json.loads(Path(a.runs).read_text(encoding="utf-8"))
    need = max(r["pairs"] for r in cfg["runs"])
    check = check_pool(pool, need)
    (OUT / f"pool_{pool.name}.json").write_text(json.dumps(check, indent=1), encoding="utf-8")
    say(f"pool check: ok={check['ok']}, {check.get('pair_files')} pair files, meta "
        f"{check['meta_sha256']}, missing {len(check.get('missing', []))}")  # fmt: skip
    if not check["ok"]:
        sys.exit("the pool check failed: the queue does not start")
    state.setdefault("pool", {"path": str(pool), "meta_sha256": check["meta_sha256"]})
    if state["pool"]["meta_sha256"] != check["meta_sha256"]:
        sys.exit("the pool's meta.json changed since the queue started: stop")
    save_state(state_path, state)
    while True:
        cfg = json.loads(Path(a.runs).read_text(encoding="utf-8"))  # (holds released meanwhile)
        runs = [r for r in cfg["runs"] if a.only is None or r["id"] in a.only]
        todo = [
            r
            for r in runs
            if state["runs"].get(r["id"], {}).get("status") not in ("done", "incomplete")
        ]
        ready = [r for r in todo if not r.get("hold")]
        if not todo:
            say(
                "queue finished: "
                + json.dumps({k: v.get("status") for k, v in state["runs"].items()})
            )
            return
        if not ready:
            say("held: " + ", ".join(f"{r['id']} ({r['hold'][:60]}...)" for r in todo))
            time.sleep(POLL)
            continue
        others = heavy_jobs()
        if others:
            say(f"waiting: other heavy jobs running: {others[:3]}")
            time.sleep(POLL)
            continue
        status = play(ready[0], cfg, pool, state, state_path, a.tag)
        if status in ("frozen_changed", "refused", "code_changed"):
            sys.exit(f"{ready[0]['id']}: {status}: the queue stops")


if __name__ == "__main__":
    main()
