"""#59 (the user, 2026-11-12): targeted variants of seed teams by a Claude agent (`claude -p`, the
logged-in account) that queries the data through team_query.py -- the only command it may run --
and an independent critic agent with the same tools. The seeds stay as they are; accepted
variants (selection.critic_accepts) join the candidates; the simulation decides.

  python scripts/team_selection/agent_variants.py team_007,team_024 [--out <dir>]
  -> <out>/<seed>.json (the builder's weaknesses and variants, each with the critic's verdict),
     <seed>.builder.log, <seed>.critic<k>.log (claude's final JSON message); default out:
     data/derived/teams/selection/agents/. Then registry.py <out> ... -> the record's registry.

The 2026-11 run's prompts named the tool data/selfplay/diag/teams/team_query.py (git-ignored then);
the same script, with the same commands, is scripts/team_selection/team_query.py.
"""

import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import WORK  # noqa: E402

from alpha_poke import paths  # noqa: E402
from alpha_poke.teams.selection import WEAKNESS_GAP, WEAKNESS_MIN_GAMES, critic_accepts  # noqa: E402

ROOT = paths.ROOT
Q = ".venv/bin/python scripts/team_selection/team_query.py"
TOOLS = ["--allowedTools", f"Bash({Q}:*)",
         "--disallowedTools", "Read", "Glob", "Grep", "Edit", "Write", "NotebookEdit", "WebFetch", "WebSearch",
         "Task", "Agent"]  # fmt: skip

BUILDER = f"""You are an expert Pokemon Showdown Gen 9 OU team builder. Work in English; your final message must be JSON only.

A strong player built the seed team {{team}}. Our search-based bot plays it on the ladder (rating ~1600-1800). Propose 0-2 VARIANTS that fix a weakness measured in our bot's games, keeping the team's strengths. The seed itself is not changed.

You can query data with this command only (run it with your Bash tool; read its help first):
  {Q}            (help)
  {Q} seed {{team}}
  {Q} evidence {{team}}       how it did in our bot's games, by opponent type
  {Q} threats {{team}}        top threats with no / one answer, missing roles, status holes
  {Q} usage <species> ...    Smogon usage: common moves / items / abilities / tera / spreads / teammates
  {Q} menu 30                the metagame's most used species and their standard sets
  {Q} learnset <species>
  {Q} examples <tag> 3       real recent ladder teams of a style (stall, hazard stack, sun, rain, ...)
  {Q} validate <<'EOF'       Showdown's validator on a full export (stdin)
  ...export...
  EOF

Rules:
- Start from `evidence` and `threats`. A weakness counts only if it rests on enough games: an opponent type with >= {WEAKNESS_MIN_GAMES} games AND a score at least {round(100 * WEAKNESS_GAP)} points below the team's own overall. Smaller or closer gaps are noise -- in a pilot, a 44% over 43 games turned out 75% on new opponents, and 1/9 turned out 56%. Otherwise only a structural gap counts (an unanswered top threat). If nothing qualifies, propose nothing.
- Each variant changes one or a few slots (a member's set, or one member), aimed at ONE named weakness, and must not open new holes against the common teams.
- Use sets consistent with the usage data (common moves, items, tera, spreads); a new member preferably from the menu with a standard set.
- Validate every variant with `validate` and fix it until VALID.
- Robust against the whole metagame matters more than one matchup; do not counter-team one opponent.

Final message, JSON only:
{{{{"weaknesses_seen": [str], "variants": [{{{{"target": str, "target_tag": str or null (the opponent style / feature tag it targets, exactly as `evidence` names it, e.g. "stall", "hazard stack", "sun"), "target_species": [str] (the threat species it targets, if any), "edit": str, "why": str, "team": str (full export, validated)}}}}]}}}}
"""

CRITIC = f"""You are an independent, strict Pokemon Showdown Gen 9 OU expert. Work in English; your final message must be JSON only.

The seed team {{team}} (built by a strong player; see `{Q} seed {{team}}`) has a proposed variant, aimed at the weakness "{{target}}" ({{edit}}). The builder's reason: {{why}}

The variant:
{{variant}}

You may query data with this command only: {Q} (help; seed / evidence / threats / usage / menu / learnset / examples / validate).
Judge: does the variant plausibly fix that weakness, without opening new holes against the common teams, with common / standard sets by the usage data? When in doubt, reject.

Final message, JSON only:
{{{{"verdict": "accept" | "reject", "addresses_target": true | false, "better_overall": true | false, "plausibility": 1-5, "problems": [{{{{"severity": "high" | "medium" | "low", "what": str}}}}]}}}}
"""


def run(prompt: str, log: Path, max_turns: int = 40) -> dict:
    p = subprocess.run(["claude", "-p", prompt, "--output-format", "json", "--max-turns", str(max_turns), *TOOLS],
                       cwd=ROOT, capture_output=True, text=True, timeout=3600)  # fmt: skip
    log.write_text(p.stdout + "\n--- stderr\n" + p.stderr, encoding="utf-8")
    try:
        out = json.loads(p.stdout)
    except ValueError:
        return {"error": p.stdout[-500:] + p.stderr[-500:]}
    text = out.get("result") or ""
    body = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    m = re.search(r"\{.*\}", body, re.S)
    try:
        ans = json.loads(m.group(0) if m else body)
    except ValueError:
        ans = {"raw": text[-2000:]}
    ans["_meta"] = {
        k: out.get(k) for k in ("num_turns", "total_cost_usd", "duration_ms", "is_error")
    }
    return ans


def main() -> None:
    if len(sys.argv) < 2 or sys.argv[1].startswith("-"):
        print(__doc__)
        return
    teams = sys.argv[1].split(",")
    out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else WORK / "agents"
    out.mkdir(parents=True, exist_ok=True)
    from alpha_poke.selfplay.teams import poke_env_clash
    from alpha_poke.teams.validate import check

    for team in teams:
        dest = out / f"{team}.json"
        if dest.exists():
            continue
        b = run(BUILDER.format(team=team), out / f"{team}.builder.log")
        vs = [v for v in (b.get("variants") or []) if isinstance(v, dict) and v.get("team")][:2]
        for k, v in enumerate(vs):
            x = check([v["team"]])[0]
            v["valid"] = bool(x["n"] == 6 and not x["problems"] and not poke_env_clash(x["text"]))
            v["check_problems"] = x["problems"][:5]
            if not v["valid"]:
                continue
            v["team"] = x["text"].strip()
            c = run(CRITIC.format(team=team, target=v.get("target"), edit=v.get("edit"), why=v.get("why"), variant=v["team"]),
                    out / f"{team}.critic{k}.log", max_turns=25)  # fmt: skip
            v["critic"] = c
            # (the rule, the user 2026-11-12: the critic's accept, aimed at the target, better overall,
            # plausibility >= 3 and no high-severity problem)
            v["accepted"] = critic_accepts(c)
        dest.write_text(json.dumps({"team": team, "builder": {k: b.get(k) for k in ("weaknesses_seen", "_meta", "error", "raw")},
                                    "variants": vs}, ensure_ascii=False, indent=1))  # fmt: skip
        print(team, [(v.get("valid"), v.get("accepted")) for v in vs], b.get("_meta"), flush=True)


if __name__ == "__main__":
    main()
