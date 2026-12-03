"""A test-pool comparison's result, only once it is complete (registry 2026-11-14 morning,
"Reporting at the v1 cut"; the disclosure of 2026-11-22): a comparison is finished when every
registered replicate of it on the test pool is done (its run and its -r2.. -r4 in
scripts/paper/paper_runs.json, all "done" in data/eval/paper/queue_state.json). Until then only its
health is shown -- games, end reasons, failures, fallbacks -- and no score is computed.

  uv run python scripts/paper/harvest.py C6          # health only, or the pooled result once complete
  uv run python scripts/paper/harvest.py C1 --json
  uv run python scripts/paper/harvest.py E18 --runs scripts/paper/post_runs.json --out data/eval/paper/post

A finished comparison is scored by scripts/paper/paper_results.py (its replicates pooled with
--group), from data/eval/paper/checked/<run>.jsonl where a manual check exists
(scripts/paper/manual_checks.py; for the post queue, under --out data/eval/paper/post, also
data/eval/paper/checked/). A replicated comparison's exact replicate check reads the games'
replays; where no log has its replays (the public release), the check recorded from them,
data/eval/paper/replicate_check.json, is read instead.
"""

import argparse
import collections
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1].parent
RUNS = ROOT / "scripts" / "paper" / "paper_runs.json"
OUT = ROOT / "data" / "eval" / "paper"
# (the registry: C6-C9 are pooled with the second test pool, fair_confirm, once it is played; its
# queue runs as a second instance with its own state and run directories)
CONFIRM = ROOT / "data" / "eval" / "paper_confirm"  # (the registered --out of the second queue)
DUPLICATE_LIMIT = 0.005  # (registry: above 0.5% of replicate games identical: stop, find the cause)
# (registry 2026-11-24 20:23: a comparison registered without --replays -- C10 alone -- is checked
# by the coarse signature as first registered, above 1% of games: stop)
COARSE_LIMIT = 0.01


def canonical(run: str) -> str:
    """A comparison's id from any of its replicates' ids (C6-r2 -> C6)."""
    return re.sub(r"-r\d+$", "", run)


def replicates(base: str, runs: list[dict]) -> list[str]:
    """The retained registered replicates of a comparison on the test pool: its id and <id>-rN,
    without those marked "dropped" (the registry's drop order at a cut: C6-C9 reported at three,
    the run file recording the dropped replicate with its date and reason)."""
    pat = re.compile(rf"^{re.escape(canonical(base))}(-r\d+)?$")
    return [r["id"] for r in runs
            if pat.match(r["id"]) and not r.get("extends") and not r.get("dropped")]  # fmt: skip


def complete(base: str, runs: list[dict], state: dict) -> tuple[list[str], dict]:
    """(the retained replicates, their status); a comparison is complete when the list is nonempty
    and every one is done."""
    reps = replicates(base, runs)
    return reps, {r: state.get(r, {}).get("status", "not started") for r in reps}


def link_replays(log: str) -> None:
    """paper_results.py reads a log's replays from ``<log>.replays``; a manually checked copy
    (``checked/<run>.jsonl``) has none of its own, so it gets a link to its run's replays (kept here,
    not in the guarded paper_results.py, so that the protocol tag is unchanged)."""
    p = Path(log)
    own = Path(str(p).removesuffix(".jsonl") + ".replays")
    if p.parent.name != "checked" or own.exists():
        return
    runs = sorted((p.parent.parent / p.stem).glob("*.replays"))
    if runs:
        own.symlink_to(runs[-1].resolve(), target_is_directory=True)


def score_command(logs: list[str], second: list[str] | None) -> list[str]:
    """paper_results.py's arguments: one log, or one --group per pool (label, then its logs)."""
    cmd = [sys.executable, str(ROOT / "scripts" / "paper" / "paper_results.py")]
    for log in logs + (second or []):
        link_replays(log)
    if len(logs) == 1 and not second:
        return cmd + logs
    cmd += ["--group", "fair_test", *logs]
    return cmd + (["--group", "fair_confirm", *second] if second else [])


def replicate_gate(res: dict, n_reps: int, replays_kept: bool = True) -> str | None:
    """Why a replicated result may not be shown (None: it may): the registered check on exact
    battle logs needs every scored game's replay, and above 0.5% identical games the run is stopped
    until the cause is found. A comparison registered without replays (replays_kept False) gets
    the coarse check instead (registry 2026-11-24 20:23)."""
    if n_reps < 2:
        return None
    if not replays_kept:
        co = res.get("replicate_check") or {}
        if not co.get("games"):
            return "no games for the coarse replicate check"
        if co["sharing_a_signature"] > COARSE_LIMIT * co["games"]:
            return (f"{co['sharing_a_signature']} of {co['games']} replicate games share a coarse "
                    f"signature (limit {COARSE_LIMIT:.0%}): find the cause before reading it")  # fmt: skip
        return None
    ex = (res.get("replicate_check") or {}).get("exact")
    if not ex or not ex.get("games"):
        return "no replay could be read for the exact-replicate check"
    if ex.get("without_replay"):
        return f"{ex['without_replay']} scored games have no readable replay (coverage incomplete)"
    if ex["identical_to_another"] > DUPLICATE_LIMIT * ex["games"]:
        return (f"{ex['identical_to_another']} of {ex['games']} replicate games identical to another "
                f"replicate's (limit {DUPLICATE_LIMIT:.1%}): find the cause before reading it")  # fmt: skip
    return None


def recorded_check(
    base: str, reps: list[str], logs: list[str], res: dict, out: Path = OUT
) -> dict | None:
    """The exact replicate check as scripts/paper/replicate_check.py recorded it from the replays
    (``<out>/replicate_check.json``), for a copy of the logs without the replays (the public
    release): used only when none of the logs has its replays beside it, the record names the
    same replicates, and it counts the same scored games as this pooling. None otherwise."""
    if any(Path(str(x).removesuffix(".jsonl") + ".replays").exists() for x in logs):
        return None
    f = out / "replicate_check.json"
    if not f.exists():
        return None
    rec = next((r for r in json.loads(f.read_text(encoding="utf-8"))
                if r.get("comparison") == base), None)  # fmt: skip
    games = (res.get("replicate_check") or {}).get("games")
    if not rec or rec.get("replicates") != reps or rec.get("scored") != games:
        return None
    return {"games": rec["games"], "identical_to_another": rec["identical_to_another"],
            "without_replay": rec["without_replay"], "share": rec["share"],
            "source": f"{f.name} (scripts/paper/replicate_check.py, from the replays)"}  # fmt: skip


def log_of(run: str, out: Path = OUT) -> Path | None:
    """The run's scored log: its manual check, ``<out>/checked/<run>.jsonl``, or for a queue whose
    --out lies under the paper queue's (the post queue's post/) the paper queue's checked/ (E17's
    check is data/eval/paper/checked/E17.jsonl); else the run directory's newest log."""
    dirs = [out / "checked"] + ([OUT / "checked"] if OUT.resolve() in out.resolve().parents else [])
    for d in dirs:
        if (checked := d / f"{run}.jsonl").exists():
            return checked
    found = sorted(x for x in (out / run).glob("*.jsonl") if not x.name.endswith(".players.jsonl"))
    return found[-1] if found else None


def confirm_logs(reps: list[str]) -> list[str] | None:
    """The second pool's logs of these replicates when every one is done there; None otherwise."""
    state_file = CONFIRM / "queue_state.json"
    if not state_file.exists():
        return None
    state = json.loads(state_file.read_text(encoding="utf-8"))["runs"]
    if not all(state.get(r, {}).get("status") == "done" for r in reps):
        return None
    logs = [log_of(r, CONFIRM) for r in reps]
    return [str(x) for x in logs] if all(logs) else None


def health(log: Path) -> dict:
    """Games, end reasons, failures and fallbacks: nothing that depends on who won."""
    rows = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines() if x.strip()]
    ends = collections.Counter(r.get("end") or "?" for r in rows)
    return {"rows": len(rows), "games": len({(r.get("pair"), r.get("game")) for r in rows}),
            "ends": dict(ends),
            "search_fallbacks": sum(int(r.get("search_fallbacks_a") or 0) + int(r.get("search_fallbacks_b") or 0)
                                    for r in rows),
            "agent_failures": sum(1 for r in rows if r.get("end") == "agent")}  # fmt: skip


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("run", help="a comparison's id (C1, C6, E11-pol, ...)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument(
        "--runs", type=Path, default=RUNS, help="the run file (default: the paper queue's)"
    )
    ap.add_argument(
        "--out", type=Path, default=OUT, help="that queue's --out (default: the paper queue's)"
    )
    a = ap.parse_args()
    base = canonical(a.run)
    runs = json.loads(a.runs.read_text(encoding="utf-8"))["runs"]
    state = json.loads((a.out / "queue_state.json").read_text(encoding="utf-8"))["runs"]
    reps, status = complete(base, runs, state)
    if not reps:
        sys.exit(f"{base}: not a registered run")
    if not all(s == "done" for s in status.values()):
        print(f"{base}: in progress ({sum(s == 'done' for s in status.values())} of {len(reps)} "
              f"replicates done: {status}); no score is computed before every replicate is done")  # fmt: skip
        for r in reps:
            lg = log_of(r, a.out)
            if lg is not None:
                print(f"  {r}: {json.dumps(health(lg))}")
        return 0
    logs = [str(log_of(r, a.out)) for r in reps]
    second = confirm_logs(reps)
    pools = ["fair_test"] + (["fair_confirm"] if second else [])
    cmd = score_command(logs, second)
    res = json.loads(subprocess.run(cmd + ["--json"], capture_output=True, text=True,
                                    check=True).stdout)  # fmt: skip
    kept = all("--replays" in r["args"] for r in runs if r["id"] in reps)
    rec = recorded_check(base, reps, logs, res, a.out) if kept and len(reps) > 1 else None
    if rec:
        res["replicate_check"]["exact"] = rec  # (the logs without their replays: the release)
    why = replicate_gate(res, len(reps), kept)
    if why:
        print(f"{base}: {why}; no score shown (replicates {reps}, pools {pools})")
        return 1
    if a.json:
        print(json.dumps(res | {"pools": pools, "replicates": reps}))
        return 0
    print(f"{base}: replicates {reps}; pools {pools}", flush=True)
    if not kept and len(reps) > 1:
        co = res["replicate_check"]
        print(f"  registered without replays: coarse replicate check only, {co['sharing_a_signature']} "
              f"of {co['games']} games share a signature (registry 2026-11-24 20:23)", flush=True)  # fmt: skip
    if rec:  # (paper_results' own exact check found no replay: its output with the recorded one)
        print(json.dumps(res, indent=1, default=str))
        return 0
    return subprocess.run(cmd).returncode


if __name__ == "__main__":
    sys.exit(main())
