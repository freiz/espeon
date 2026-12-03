"""Paths and loaders shared by scripts/team_selection/ (the #59 ladder team selection,
doc/team_design.md; the computations: alpha_poke.teams.selection).

Where things are:
  teams/selection/<run>/        tracked: the selection's record (README.md there) -- seeds, the
                                card's opponents, every game's result, the variants, the reports;
                                every analysis step reads only this
  data/derived/teams/pools/     the pools the games are played from (eval_pairs.py --fixed-sides);
                                the 2026-11 run's in pools/_archive/ since 2026-11-13
  data/selfplay/diag/           eval_pairs.py's logs; export.py brings them into the record
  data/derived/teams/selection/ local work files with names (seed provenance, agent runs); not
                                published
"""

import csv
import gzip
import io
import json
import os
from pathlib import Path

from alpha_poke import paths

RECORD = Path(os.environ.get("ALPHA_SELECTION") or paths.TEAMS / "selection" / "2026-11")
WORK = paths.TEAM_DATA / "selection"
LOGS = paths.SELFPLAY / "diag"
POOLS = paths.POOLS
CARD_POOL = "card_nov"
SEED_POOL = "cands_nov"
GAME_FIELDS = ["stage", "pair", "game", "team", "opp", "group", "a_won", "turns"]


def add_dir(ap) -> None:
    ap.add_argument(
        "--dir", type=Path, default=RECORD, help=f"the selection's record (default {RECORD})"
    )


def read_json(p: Path):
    if p.suffix == ".gz":
        with gzip.open(p, "rt", encoding="utf-8") as f:
            return json.load(f)
    return json.loads(p.read_text(encoding="utf-8"))


def write_json(p: Path, obj, indent=1) -> None:
    text = json.dumps(obj, indent=indent, ensure_ascii=False) + "\n"
    if p.suffix == ".gz":
        with gzip.GzipFile(p, "wb", mtime=0) as f:  # (mtime 0: the same bytes for the same data)
            f.write(text.encode("utf-8"))
    else:
        p.write_text(text, encoding="utf-8")


def seeds(d: Path = RECORD) -> dict:
    """seeds.json: {"teams": [{"file", "seed_id", "source", "team", "provenance", "metrics",
    "export"}], ...}."""
    return read_json(d / "seeds.json")


def card(d: Path = RECORD) -> dict:
    """card_opponents.json.gz: the card pool's meta and "opponents" [{"index", "rating", "tags",
    "stratum", "weight", "team", "export"}]."""
    return read_json(d / "card_opponents.json.gz")


def variants(d: Path = RECORD) -> list[dict]:
    p = d / "variants.jsonl"
    return (
        [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()]
        if p.exists()
        else []
    )


def team_texts(d: Path = RECORD) -> dict[str, str]:
    """Every candidate's export by id: the seeds (team_NNN) and the agents' variants (team_NNN_k)."""
    out = {t["file"]: t["export"] for t in seeds(d)["teams"]}
    out.update({r["id"]: r["team"] for r in variants(d) if r.get("team")})
    return out


def score(row: dict) -> float:
    return 0.5 if row["a_won"] is None else float(row["a_won"])


def games(d: Path = RECORD, stages=None) -> list[dict]:
    """games.csv.gz rows (optionally of some stages), typed: pair / game / turns int, opp int (a
    card opponent's index) or str (the round robin's other team), a_won 1.0 / 0.0 / None."""
    with gzip.open(d / "games.csv.gz", "rt", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        if stages is not None and r["stage"] not in stages:
            continue
        r["pair"], r["game"], r["turns"] = int(r["pair"]), int(r["game"]), int(r["turns"])
        r["opp"] = int(r["opp"]) if r["opp"].isdigit() else r["opp"]
        r["a_won"] = None if r["a_won"] == "" else float(r["a_won"])
        out.append(r)
    return out


def write_games(d: Path, rows: list[dict]) -> None:
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=GAME_FIELDS, lineterminator="\n")
    w.writeheader()
    for r in rows:
        a = r["a_won"]
        w.writerow({**{k: r.get(k, "") for k in GAME_FIELDS}, "a_won": "" if a is None else int(a)})
    with gzip.GzipFile(d / "games.csv.gz", "wb", mtime=0) as f:
        f.write(buf.getvalue().encode("utf-8"))


def latest_log(pool: str) -> Path | None:
    """The pool's last eval_pairs.py log (data/selfplay/diag/<stamp>_<bots>_<pool>.jsonl)."""
    logs = sorted(LOGS.glob(f"*_{pool}.jsonl"))
    return logs[-1] if logs else None


def log_rows(pool: str) -> list[dict]:
    log = latest_log(pool)
    if log is None:
        return []
    with open(log, encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


def write_pairs(out: Path, pairs: list[tuple[str, str]], meta: dict) -> Path:
    """A fixed-pairs pool: pair<k>_a.txt (ours), pair<k>_b.txt, meta.json (indent 0, as before)."""
    if out.exists():
        raise SystemExit(f"{out} exists")
    out.mkdir(parents=True)
    for k, (a, b) in enumerate(pairs):
        (out / f"pair{k:03d}_a.txt").write_text(a, encoding="utf-8")
        (out / f"pair{k:03d}_b.txt").write_text(b, encoding="utf-8")
    (out / "meta.json").write_text(json.dumps(meta, indent=0), encoding="utf-8")
    return out
