"""The variant registry (#59, the user 2026-11-12): every agent-proposed variant with the
builder's target / edit / reason, the critic's verdict / plausibility / problems, validity, the
acceptance rule (selection.critic_accepts), the agents' turns and time, the variant's tags -- and,
once played, its test results (<dir>/results.json, vtest_report.py) -- to look up and to compare
the critic with the games. Rebuilt from the agents' outputs.

  python scripts/team_selection/registry.py <agent output dir> [...] [--dir teams/selection/2026-11]
  -> <dir>/variants.jsonl, variants.md
  (2026-11: data/selfplay/diag/teams/agent_pilot and agent_round1, git-ignored; their content is in
  the record's agents.jsonl.gz)
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import add_dir  # noqa: E402

from alpha_poke.teams.selection import critic_accepts, team_tags  # noqa: E402


def rows_of(dirs: list[Path]) -> list[dict]:
    rows = []
    for d in dirs:
        for f in sorted(Path(d).glob("team_*.json")):
            rec = json.loads(f.read_text(encoding="utf-8"))
            for k, v in enumerate(rec.get("variants") or []):
                c = v.get("critic") or {}
                rows.append({"id": f"{rec['team']}_{k + 1}", "seed": rec["team"], "run": Path(d).name,
                             "weaknesses_seen": rec["builder"].get("weaknesses_seen"), "target": v.get("target"),
                             "target_tag": v.get("target_tag"), "target_species": v.get("target_species"),
                             "edit": v.get("edit"), "why": v.get("why"), "team": v.get("team"), "valid": v.get("valid"),
                             "check_problems": v.get("check_problems"), "critic_verdict": c.get("verdict"),
                             "addresses_target": c.get("addresses_target"), "better_overall": c.get("better_overall"),
                             "plausibility": c.get("plausibility"), "problems": c.get("problems"), "accepted": critic_accepts(c),
                             "builder_meta": rec["builder"].get("_meta"), "critic_meta": c.get("_meta")})  # fmt: skip
    return rows


def render(rows: list[dict]) -> str:
    md = ["# Agent-proposed variants (#59)\n"]
    for r in rows:
        md.append(
            f"## {r['id']} -- {'ACCEPTED' if r['accepted'] else 'rejected'} (critic {r['critic_verdict']}, plausibility {r['plausibility']})\n"
        )
        md.append(
            f"- tags: {r.get('tags')}\n- target: {r['target']}\n- edit: {r['edit']}\n- why: {r['why']}\n- valid: {r['valid']}"
        )
        for q in r["problems"] or []:
            md.append(f"  - [{q.get('severity')}] {q.get('what')}")
        md.append(
            f"- results: {json.dumps(r['results']) if r['results'] else '(not played yet)'}\n"
        )
    return "\n".join(md)


def main() -> None:
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument(
        "agents", nargs="+", type=Path, help="agent output directories (agent_variants.py --out)"
    )
    add_dir(ap)
    ap.add_argument("--out", type=Path, help="where to write (default: --dir)")
    a = ap.parse_args()
    rows = rows_of(a.agents)
    for r in rows:
        r["tags"] = team_tags(r["team"]) if r.get("team") else None
    p = a.dir / "results.json"
    res = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    for r in rows:
        r["results"] = res.get(r["id"])
    out = a.out or a.dir
    out.mkdir(parents=True, exist_ok=True)
    (out / "variants.jsonl").write_text(
        "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8"
    )
    (out / "variants.md").write_text(render(rows), encoding="utf-8")
    print(len(rows), "variants;", sum(r["accepted"] for r in rows), "accepted")


if __name__ == "__main__":
    main()
