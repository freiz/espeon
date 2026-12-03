"""The selection's record (teams/selection/<run>/) from the local pools and logs, scrubbed for
the repository (README "Data, licenses": no game ids, player names, nicknames or timestamps;
forum sets without authors or titles).

  python scripts/team_selection/export.py seeds    # pools/cands_nov -> seeds.json
  python scripts/team_selection/export.py card     # pools/card_nov -> card_opponents.json.gz
  python scripts/team_selection/export.py games    # pools + eval logs -> games.csv.gz
  python scripts/team_selection/export.py games --stages vtest_team_028 --append
                                                   # one stage's games replaced / added
  python scripts/team_selection/export.py agents <agent output dir> ...  -> agents.jsonl.gz
  python scripts/team_selection/export.py legacy   # 2026-11 only: the reports of the git-ignored
                                                   # first run (data/selfplay/diag/teams/)
  python scripts/team_selection/export.py six      # the chosen pool (teams/pools/ladder_robust)
                                                   # with its card and round-robin results
  python scripts/team_selection/export.py all      # all of it, the 2026-11 run's inputs
  (--dir <record>: default teams/selection/2026-11; --pools <dir>: where seeds / card / games read
  the run's pools, default data/derived/teams/pools -- the 2026-11 run's were archived on
  2026-11-13: --pools data/derived/teams/pools/_archive)

games: every stage's pool (meta.json rows: team, opponent, group) joined with its last log
(data/selfplay/diag/*_<pool>.jsonl; card6: game 0 only, as the card used it) -> one row per game:
stage, pair, game, team (the selection's id: selection.team_id), opp (the card opponent's index;
the round robin: bot B's team), group (variant tests), a_won (1 / 0 / empty: a draw or an error),
turns.
"""

import argparse
import json
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import (  # noqa: E402
    CARD_POOL,
    LOGS,
    POOLS,
    SEED_POOL,
    add_dir,
    games,
    log_rows,
    read_json,
    write_games,
    write_json,
)

from alpha_poke import paths  # noqa: E402
from alpha_poke.teams.selection import team_id  # noqa: E402

# the 2026-11 run's played stages, in the order they ran
STAGES = ["screen1", "screen2", "vtest1", "vtest_team_019", "vtest_team_023", "vtest_team_024", "vtest_team_025",
          "vtest_team_026", "vtest_team_028", "vtest_team_029", "vtest_team_036", "card6", "card_final", "rr_final"]  # fmt: skip
LEGACY = LOGS / "teams"  # the first run's scripts and reports (git-ignored)
AGENT_DIRS = [LEGACY / "agent_pilot", LEGACY / "agent_round1"]
# where a seed came from, without names or titles
KEEP = {"forum": ("catalog_id", "sources", "date"), "ladder_top": ("sets", "games", "players", "mean_rating", "win", "margin", "smargin"),
        "top_player": ("max_rating", "games", "wins", "last", "revealed_games"),
        "earlier": ("pool", "stage2", "stage2_date", "games", "stage2_1028"), "current": ("pool",)}  # fmt: skip
DATE = {"forum": "date", "top_player": "last", "earlier": "stage2_date"}
# (the "current" seeds: teams/pools/ladder_robust of 2026-11-09, now ladder_robust_20261109)
SCRUB_LOG = {"session_id", "uuid", "credential_expires_at"}


def export_seeds(d: Path, pools: Path = POOLS) -> None:
    src = pools / SEED_POOL
    meta = read_json(src / "meta.json")
    teams = []
    for t in meta["teams"]:
        p = t["provenance"]
        prov = {k: p[k] for k in KEEP[t["source"]] if k in p} | {
            "min_species_usage": p.get("min_species_usage")
        }
        if t["source"] == "current":
            prov["pool"] = prov["pool"].replace("ladder_robust/", "ladder_robust_20261109/")
        date = p.get(DATE.get(t["source"], ""), "2026-11-09" if t["source"] == "current" else None)
        teams.append({"file": t["file"], "seed_id": t["seed_id"], "source": t["source"], "date": date, "team": t["team"],
                      "provenance": prov, "metrics": t["metrics"], "export": (src / f"{t['file']}.txt").read_text(encoding="utf-8")})  # fmt: skip
    out = {"pool": SEED_POOL, "kind": meta["kind"], "note": meta["note"], "data": meta["data"], "threats": meta["threats"],
           "counts": meta["counts"], "found_before_selection": meta["found_before_selection"],
           "measure_checks_spearman": meta["measure_checks_spearman"],
           "definitions": "alpha_poke.teams.seed_metrics (metrics), scripts/team_selection/seeds.py (sources)", "teams": teams}  # fmt: skip
    write_json(d / "seeds.json", out)
    print(d / "seeds.json", len(teams), "seeds")


def export_card(d: Path, pools: Path = POOLS) -> None:
    src = pools / CARD_POOL
    from alpha_poke.selfplay.teams import species_names

    meta = read_json(src / "meta.json")
    opps = []
    for i, o in enumerate(meta["opponents"]):
        text = (src / f"opp_{i:03d}.txt").read_text(encoding="utf-8")
        opps.append({"index": i, "rating": o["rating"], "tags": o["tags"], "stratum": o["stratum"], "weight": o["weight"],
                     "team": "|".join(sorted(species_names(text))), "export": text})  # fmt: skip
    keep = {
        k: meta[k]
        for k in ("kind", "since", "min_rating", "seed", "natural", "seen", "stats", "note")
    }
    write_json(d / "card_opponents.json.gz", {"pool": CARD_POOL, **keep, "opponents": opps})
    print(d / "card_opponents.json.gz", len(opps), "opponents")


def stage_rows(stage: str, pools: Path = POOLS) -> list[dict]:
    meta = read_json(pools / stage / "meta.json")
    out = []
    for r in log_rows(stage):
        if stage == "card6" and r.get("game", 0) != 0:
            continue
        c = meta["rows"][r["pair"]]
        if meta["kind"] == "round_robin":  # (game 0: bot A has team a; game 1: the teams exchanged)
            ta, tb = (c["a"], c["b"]) if r["game"] == 0 else (c["b"], c["a"])
            team, opp, group = ta, tb, ""
        else:
            team, opp, group = team_id(stage, c["team"]), c["opp"], c.get("group", "")
        out.append({"stage": stage, "pair": r["pair"], "game": r["game"], "team": team, "opp": opp, "group": group,
                    "a_won": None if r.get("a_won") is None else float(r["a_won"]), "turns": r["turns"]})  # fmt: skip
    return out


def export_games(d: Path, stages: list[str], append: bool = False, pools: Path = POOLS) -> None:
    rows = (
        [r for r in games(d) if r["stage"] not in stages]
        if append and (d / "games.csv.gz").exists()
        else []
    )
    for s in stages:
        x = stage_rows(s, pools)
        print(f"  {s}: {len(x)} games")
        rows += x
    write_games(d, rows)
    print(d / "games.csv.gz", len(rows), "games")


def export_agents(d: Path, dirs: list[Path]) -> None:
    """The agents' outputs (<seed>.json) and their `claude -p` logs (the final JSON message and
    stderr), without session ids."""
    out = []
    for src in dirs:
        for f in sorted(src.glob("team_*")):
            text = f.read_text(encoding="utf-8")
            if f.suffix == ".json":
                out.append({"run": src.name, "file": f.name, "output": json.loads(text)})
                continue
            body, _, err = text.partition("\n--- stderr\n")
            try:
                msg = json.loads(body)
            except ValueError:
                msg = {"unparsed": body}
            msg = {k: v for k, v in msg.items() if k not in SCRUB_LOG}
            for x in msg.get("permission_denials") or []:
                x.pop("tool_use_id", None)
            out.append({"run": src.name, "file": f.name, "log": msg, "stderr": err.strip()})
    import gzip

    with gzip.GzipFile(d / "agents.jsonl.gz", "wb", mtime=0) as f:
        f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in out).encode("utf-8"))
    print(d / "agents.jsonl.gz", len(out), "files")


def export_legacy(d: Path) -> None:
    """The first run's reports as they were written (2026-11-12 / 13)."""
    for name in ("stages.json", "variants.jsonl", "variants.md", "results.json", "seed_tags.json", "rank_card.json",
                 "rank_card.md", "rr_final.md"):  # fmt: skip
        shutil.copyfile(LEGACY / name, d / name)
        print(d / name)


def export_six(d: Path, pool: str = "ladder_robust") -> None:
    """The six (the user, 2026-11-13) with their card and round-robin results."""
    src = paths.TRACKED_POOLS / pool
    meta = read_json(src / "meta.json")
    card_res = read_json(d / "rank_card.json")["mix"]["teams"]
    order = sorted(card_res, key=lambda t: -card_res[t]["score_eps15"])
    rr = read_json(d / "rr_final.json") if (d / "rr_final.json").exists() else {}
    teams = []
    for t in meta["teams"]:
        f = t["file"]
        teams.append({"file": f, "team": t["team"], "style": t.get("style"), "card_overall": card_res[f]["overall"],
                      "card_score_eps15": card_res[f]["score_eps15"], "card_rank": order.index(f) + 1,
                      "card_worst_tag": card_res[f]["worst_tag"],
                      "rr_score": round(rr["score"][f], 4) if f in rr.get("score", {}) else None,
                      "rr_bt_elo": round(rr["bt_elo"][f], 1) if f in rr.get("bt_elo", {}) else None,
                      "export": (src / f"{f}.txt").read_text(encoding="utf-8")})  # fmt: skip
    out = {"decided": "2026-11-13, the user: the card's best and the round robin's best, with diversity",
           "pool": f"teams/pools/{pool}", "records_since": meta.get("records_since"), "teams": teams}  # fmt: skip
    write_json(d / "final_six.json", out)
    print(d / "final_six.json", [t["file"] for t in teams])


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("what", choices=["seeds", "card", "games", "agents", "legacy", "six", "all"])
    ap.add_argument("dirs", nargs="*", type=Path, help="agents: the agent output directories")
    ap.add_argument("--stages", default=",".join(STAGES), help="games: the pools, in order")
    ap.add_argument("--append", action="store_true", help="games: keep the other stages' rows")
    ap.add_argument("--pools", type=Path, default=POOLS,
                    help="seeds / card / games: the run's pools (2026-11: data/derived/teams/pools/_archive)")  # fmt: skip
    add_dir(ap)
    a = ap.parse_args()
    a.dir.mkdir(parents=True, exist_ok=True)
    if a.what in ("seeds", "all"):
        export_seeds(a.dir, a.pools)
    if a.what in ("card", "all"):
        export_card(a.dir, a.pools)
    if a.what in ("games", "all"):
        export_games(a.dir, a.stages.split(","), a.append, a.pools)
    if a.what in ("agents", "all"):
        export_agents(a.dir, a.dirs or AGENT_DIRS)
    if a.what in ("legacy", "all"):
        export_legacy(a.dir)
    if a.what in ("six", "all"):
        export_six(a.dir)


if __name__ == "__main__":
    main()
