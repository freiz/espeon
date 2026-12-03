"""W1 (registry 2026-11-21 07:21): wasteful actions under the two final choices, from the replays
side A kept (eval_pairs.py --replays: <log>.replays/<player> - <battle>.html, side A's own view).

  uv run python scripts/paper/w1_wasteful.py data/eval/diag/W1-mv data/eval/diag/W1-lcb

The registered measures, side A's move decisions, each judged when the move is executed (the
state the protocol shows at its |move| line; each of these fails in Showdown):
  (a) recovery at full HP: Recover, Roost, Slack Off, Soft-Boiled, Milk Drink, Moonlight, Morning
      Sun, Synthesis, Shore Up, Rest, used by a Pokemon at full HP;
  (b) a hazard at its limit: Stealth Rock or Sticky Web already up on the opposing side, Spikes at
      3 layers, Toxic Spikes at 2;
  (c) a status move into a target already statused: Toxic, Will-O-Wisp, Thunder Wave, Spore,
      Sleep Powder, Hypnosis, Yawn, Glare (Nuzzle excepted), the opposing active Pokemon holding
      a non-volatile status.
A move decision: a |move| line of side A's without a [from] tag (no locked-in turn, no move called
by another move or ability), Struggle excepted. Rates per 1,000 decisions, a 95% interval by a
bootstrap over pairs (10,000 draws, seed 0); the paired difference most visited - LCB on the
pairs both runs played. Descriptive, no test. Writes data/eval/diag/analysis/W1-wasteful.json and W1-wasteful.md (W1.json is the queue's score analysis).
"""

import argparse
import collections
import glob
import html
import json
import random
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "eval" / "diag" / "analysis"

RECOVERY = {"recover", "roost", "slackoff", "softboiled", "milkdrink", "moonlight", "morningsun",
            "synthesis", "shoreup", "rest"}  # fmt: skip
HAZARD_LIMIT = {"stealthrock": 1, "stickyweb": 1, "spikes": 3, "toxicspikes": 2}
STATUS_MOVES = {"toxic", "willowisp", "thunderwave", "spore", "sleeppowder", "hypnosis", "yawn",
                "glare"}  # fmt: skip
MEASURES = ("recovery_full_hp", "hazard_at_limit", "status_into_statused")


def to_id(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def replay_log(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    m = re.search(r'class="battle-log-data">(.*?)</script>', text, re.S)
    return html.unescape(m.group(1)) if m else ""


def _ident(s: str):
    m = re.match(r"^(p[12])[a-d]?: (.*)$", (s or "").strip())
    return (m.group(1), m.group(2)) if m else None


def _hp(field: str):
    """'323/323' / '45/100 par' / '0 fnt' -> (hp, max or None, status or '')."""
    parts = (field or "").split()
    if not parts:
        return None, None, ""
    hp = parts[0]
    status = parts[1] if len(parts) > 1 else ""
    if "/" in hp:
        a, b = hp.split("/", 1)
        return int(a), int(b), status
    return int(hp) if hp.isdigit() else 0, None, status


def events(log: str, me: str) -> dict:
    """Side ``me``'s move decisions and the wasteful ones in one game's log."""
    foe = "p2" if me == "p1" else "p1"
    hp: dict[tuple, tuple] = {}
    status: dict[tuple, str] = {}
    active: dict[str, tuple] = {}
    hazards = {s: collections.Counter() for s in ("p1", "p2")}
    out = {"decisions": 0, **{k: 0 for k in MEASURES}, "examples": []}
    turn = 0
    for line in log.splitlines():
        if not line.startswith("|"):
            continue
        f = line.split("|")[1:]
        kind = f[0] if f else ""
        if kind == "turn":
            turn = int(f[1])
        elif kind in ("switch", "drag", "replace") and len(f) >= 3:
            who = _ident(f[1])
            if who:
                active[who[0]] = who
                if len(f) >= 4:
                    h, mx, st = _hp(f[3])
                    hp[who] = (h, mx)
                    status[who] = st if st not in ("fnt",) else ""
        elif kind in ("-damage", "-heal", "-sethp") and len(f) >= 3:
            who = _ident(f[1])
            if who:
                h, mx, st = _hp(f[2])
                hp[who] = (h, mx)
                if st and st != "fnt":
                    status[who] = st
        elif kind == "-status" and len(f) >= 3:
            who = _ident(f[1])
            if who:
                status[who] = f[2]
        elif kind == "-curestatus" and len(f) >= 2:
            who = _ident(f[1])
            if who:
                status[who] = ""
        elif kind == "-cureteam" and len(f) >= 2:
            who = _ident(f[1])
            if who:
                for k in list(status):
                    if k[0] == who[0]:
                        status[k] = ""
        elif kind == "-sidestart" and len(f) >= 3:
            side = f[1][:2]
            cond = to_id(f[2].replace("move: ", ""))
            if cond in HAZARD_LIMIT:
                hazards[side][cond] = min(HAZARD_LIMIT[cond], hazards[side][cond] + 1)
        elif kind == "-sideend" and len(f) >= 3:
            side = f[1][:2]
            hazards[side][to_id(f[2].replace("move: ", ""))] = 0
        elif kind == "-swapsideconditions":
            hazards["p1"], hazards["p2"] = hazards["p2"], hazards["p1"]
        elif kind == "move" and len(f) >= 3:
            who = _ident(f[1])
            if not who or who[0] != me:
                continue
            if any(x.startswith("[from]") for x in f[3:]) or to_id(f[2]) == "struggle":
                continue
            out["decisions"] += 1
            mv = to_id(f[2])
            hit = None
            if mv in RECOVERY:
                h, mx = hp.get(who, (None, None))
                if mx and h == mx:
                    hit = "recovery_full_hp"
            elif mv in HAZARD_LIMIT and hazards[foe][mv] >= HAZARD_LIMIT[mv]:
                hit = "hazard_at_limit"
            elif mv in STATUS_MOVES:
                tgt = active.get(foe)
                if tgt and status.get(tgt):
                    hit = "status_into_statused"
            if hit:
                out[hit] += 1
                out["examples"].append({"turn": turn, "measure": hit, "move": f[2]})
    return out


def _species_ids(text: str) -> frozenset:
    out = set()
    for block in re.split(r"\n\s*\n", text.strip()):
        head = block.strip().splitlines()[0] if block.strip() else ""
        head = re.sub(r" \((M|F)\)$", "", head.split(" @ ")[0].strip())
        m = re.match(r"^.*\(([^()]+)\)$", head)
        if head:
            out.add(to_id((m.group(1) if m else head).split("-")[0]))
    return frozenset(out)


def _pool_of(d: Path) -> Path:
    """The run's pool, from its log's meta.json (eval_pairs writes the pool's path there)."""
    meta = next(iter(sorted(d.glob("*.meta.json"))))
    pool = json.loads(meta.read_text(encoding="utf-8"))["args"]["pool"]
    return Path(pool) if Path(pool).is_absolute() else ROOT / pool


def run_dir(d: Path, pool: Path | None = None) -> dict[int, dict]:
    """pair -> summed counts of side A over the pair's games, from one run's log and replays.
    Battle ids repeat across the run's processes (each on its own server), so a replay is matched
    to its row by the battle id, side A's six species (the row's team file) and the turn count."""
    logs = sorted(glob.glob(str(d / "*.jsonl")))
    logs = [x for x in logs if not x.endswith(".players.jsonl")]
    pool = pool or _pool_of(d)
    teams: dict[str, frozenset] = {}
    by_battle: dict[str, list] = collections.defaultdict(list)
    for lg in logs:
        for ln in open(lg, encoding="utf-8"):
            r = json.loads(ln)
            if r.get("battle"):
                by_battle[r["battle"]].append(r)
                t = r["team_a"]
                if t not in teams:
                    teams[t] = _species_ids((pool / f"{t}.txt").read_text(encoding="utf-8"))
    unmatched = 0
    pairs: dict[int, dict] = collections.defaultdict(lambda: collections.Counter())
    examples = []
    for rep in sorted(glob.glob(str(d / "*.replays" / "A*.html"))):
        p = Path(rep)
        player, battle = p.stem.split(" - ", 1)
        log = replay_log(p)
        m = re.search(r"^\|player\|(p[12])\|" + re.escape(player) + r"\|", log, re.M)
        if not m:
            unmatched += 1
            continue
        mine = frozenset(to_id(x.split(",")[0].split("-")[0])
                         for x in re.findall(r"^\|poke\|" + m.group(1) + r"\|([^|]*)", log, re.M))  # fmt: skip
        turns = re.findall(r"^\|turn\|(\d+)", log, re.M)
        last = int(turns[-1]) if turns else 0
        cands = [r for r in by_battle.get(battle, []) if teams.get(r["team_a"]) == mine]
        if len(cands) > 1:
            cands = [r for r in cands if int(r.get("turns", -1)) == last] or cands
        if len(cands) != 1:
            unmatched += 1
            continue
        row = cands[0]
        if not row.get("team_ok", True):
            continue
        ev = events(log, m.group(1))
        c = pairs[int(row["pair"])]
        c["games"] += 1
        for k in ("decisions", *MEASURES):
            c[k] += ev[k]
        examples += [{"battle": battle, **e} for e in ev["examples"]]
    return {"pairs": dict(pairs), "examples": examples, "unmatched_replays": unmatched}


def _rate(cs, k):
    d = sum(c["decisions"] for c in cs)
    return 1000 * sum(c[k] for c in cs) / d if d else float("nan")


def summarize(a: dict, b: dict | None, draws: int = 10000, seed: int = 0) -> dict:
    rng = random.Random(seed)
    res = {}
    for name, run in (("mv", a), ("lcb", b)):
        if run is None:
            continue
        ps = list(run["pairs"].values())
        res[name] = {"pairs": len(ps), "games": sum(c["games"] for c in ps),
                     "decisions": sum(c["decisions"] for c in ps),
                     "unmatched_replays": run["unmatched_replays"]}  # fmt: skip
        for k in MEASURES:
            boot = sorted(_rate([ps[rng.randrange(len(ps))] for _ in ps], k) for _ in range(draws))
            res[name][k] = {"count": sum(c[k] for c in ps), "per_1000": round(_rate(ps, k), 2),
                            "ci95": [round(boot[int(0.025 * draws)], 2),
                                     round(boot[int(0.975 * draws)], 2)]}  # fmt: skip
    if b is not None:
        common = sorted(set(a["pairs"]) & set(b["pairs"]))
        res["paired"] = {"pairs": len(common)}
        for k in MEASURES:
            pa = [a["pairs"][i] for i in common]
            pb = [b["pairs"][i] for i in common]
            diff = _rate(pa, k) - _rate(pb, k)
            boot = []
            for _ in range(draws):
                idx = [rng.randrange(len(common)) for _ in common]
                boot.append(_rate([pa[i] for i in idx], k) - _rate([pb[i] for i in idx], k))
            boot.sort()
            res["paired"][k] = {"mv_minus_lcb_per_1000": round(diff, 2),
                                "ci95": [round(boot[int(0.025 * draws)], 2),
                                         round(boot[int(0.975 * draws)], 2)]}  # fmt: skip
    return res


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("mv", help="W1-mv's run directory")
    ap.add_argument("lcb", nargs="?", default="", help="W1-lcb's run directory")
    ap.add_argument("--examples", type=int, default=0, help="print N examples per measure")
    ap.add_argument("--no-write", action="store_true")
    a = ap.parse_args()
    mv = run_dir(Path(a.mv))
    lcb = run_dir(Path(a.lcb)) if a.lcb else None
    res = summarize(mv, lcb)
    print(json.dumps(res, indent=1))
    if a.examples:
        for k in MEASURES:
            for e in [e for e in mv["examples"] if e["measure"] == k][: a.examples]:
                print(k, e)
    if not a.no_write:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "W1-wasteful.json").write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
        lines = ["## W1: wasteful actions (side A's move decisions, per 1,000)", ""]
        for name in ("mv", "lcb"):
            if name in res:
                r = res[name]
                lines.append(f"- {name}: {r['pairs']} pairs, {r['games']} games, "
                             f"{r['decisions']} decisions; " + "; ".join(
                                 f"{k} {r[k]['per_1000']} [{r[k]['ci95'][0]}, {r[k]['ci95'][1]}] "
                                 f"({r[k]['count']})" for k in MEASURES))  # fmt: skip
        if "paired" in res:
            p = res["paired"]
            lines.append(f"- most visited - LCB, {p['pairs']} pairs: " + "; ".join(
                f"{k} {p[k]['mv_minus_lcb_per_1000']:+} [{p[k]['ci95'][0]}, {p[k]['ci95'][1]}]"
                for k in MEASURES))  # fmt: skip
        (OUT / "W1-wasteful.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
