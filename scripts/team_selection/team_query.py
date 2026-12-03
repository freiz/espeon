"""The data a team-building agent may query (#59, 2026-11-12; used by agent_variants.py through
`claude -p`, the only command it is allowed to run). Short plain-text answers. seed / evidence /
examples / threats read the selection's record (teams/selection/2026-11, or $ALPHA_SELECTION);
usage / menu need the Smogon statistics in data/raw/smogon; validate needs node (Showdown).

  team_query.py usage <species> [...]     Smogon usage of a species (>= 1500): moves, items, ...
  team_query.py menu [n]                  the metagame's most used species, their standard sets
  team_query.py learnset <species>        the moves it can legally have (Gen 9)
  team_query.py validate < team.txt       Showdown's Gen 9 OU validator on an export (stdin)
  team_query.py seed <team_id>            a seed team's export (e.g. team_007)
  team_query.py evidence <team_id>        how the seed did in our bot's games, by opponent type
  team_query.py examples <tag> [n]        real recent ladder teams of a style / feature tag
  team_query.py threats <team_id>         the recent top threats it has no / one answer to
"""

import collections
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402


def _seed(team: str) -> dict | None:
    return next((t for t in common.seeds(common.RECORD)["teams"] if t["file"] == team), None)


def _stats():
    from alpha_poke.data.smogon_stats import DEFAULT_DIR, UsageStats

    months = sorted(p.name for p in DEFAULT_DIR.iterdir() if p.is_dir())
    return UsageStats.load(DEFAULT_DIR / months[-1] / "chaos" / "gen9ou-1500.json"), months[-1]


def _top(d: dict, n: int, floor: float = 0.02) -> str:
    return ", ".join(f"{k} {v:.0%}" for k, v in list(d.items())[:n] if v >= floor)


def usage(names: list[str]) -> None:
    from alpha_poke.teams.replay_pool import smogon_entry

    st, month = _stats()
    print(f"(Smogon {month}, players >= 1500; moves: share of sets having the move)")
    for sp in names:
        e = smogon_entry(st, sp)
        if e is None:
            print(f"{sp}: no usage data")
            continue
        mv = dict(sorted(e.move_has.items(), key=lambda kv: -kv[1]))
        print(f"{e.name} (usage {e.usage:.1%})\n  moves: {_top(mv, 14)}\n  items: {_top(e.items, 6)}\n"
              f"  abilities: {_top(e.abilities, 3)}\n  tera: {_top(e.tera_types, 6)}\n  spreads: {_top(e.spreads, 4, 0.01)}\n"
              f"  teammates: {', '.join(list(e.teammates)[:10])}")  # fmt: skip


def menu(n: int) -> None:
    st, month = _stats()
    print(
        f"(Smogon {month}, >= 1500: species, usage, standard set = most common item / ability / tera / spread + the 4 moves most sets have)"
    )
    for e in sorted(st.species.values(), key=lambda x: -x.usage)[:n]:
        mv = [k for k, _ in sorted(e.move_has.items(), key=lambda kv: -kv[1])[:4]]
        first = lambda d: next(iter(d), "")  # noqa: E731
        print(
            f"{e.name} {e.usage:.0%}: @ {first(e.items)} | {first(e.abilities)} | tera {first(e.tera_types)} | {first(e.spreads)} | {', '.join(mv)}"
        )


def learnset(sp: str) -> None:
    from alpha_poke.dex import MOVE_IDS
    from alpha_poke.dex import learnset as ls

    moves = ls(sp)
    if moves is None:
        print(f"{sp}: unknown species")
        return
    print(f"{sp}: {len(moves)} moves: " + ", ".join(sorted(m for m in moves if m in MOVE_IDS)))


def validate() -> None:
    from alpha_poke.selfplay.teams import poke_env_clash
    from alpha_poke.teams.validate import check

    text = sys.stdin.read().strip()
    x = check([text])[0]
    if x["n"] == 6 and not x["problems"] and not poke_env_clash(x["text"]):
        print("VALID (Gen 9 OU, 6 Pokemon)")
    else:
        print(
            "NOT VALID: "
            + "; ".join(x["problems"][:10] or [f"{x['n']} Pokemon"] or ["client clash"])
        )


def seed(team: str) -> None:
    t = _seed(team)
    print(t["export"].strip() if t else f"{team}: unknown")


def evidence(team: str) -> None:
    opp = common.card(common.RECORD)["opponents"]
    rows = [(common.score(r), opp[r["opp"]], r["turns"]) for r in common.games(common.RECORD, {"screen1", "screen2"})
            if r["team"] == team]  # fmt: skip
    if not rows:
        print(f"{team}: no games")
        return
    w = sum(c["weight"] for _, c, _ in rows)
    ov = sum(s * c["weight"] for s, c, _ in rows) / w
    print(f"{team}: {len(rows)} games (our bot both sides, 400 iterations, one game per real recent ladder opponent); "
          f"overall (reweighted to the ladder's mix) {ov:.0%}")  # fmt: skip
    by = collections.defaultdict(list)
    for s, c, t in rows:
        by["stratum " + c["stratum"]].append((s, t))
        for tg in c["tags"]:
            by[tg].append((s, t))
    for k, xs in sorted(by.items(), key=lambda kv: -len(kv[1])):
        if len(xs) >= 4:
            print(
                f"  vs {k}: {sum(s for s, _ in xs) / len(xs):.0%} over {len(xs)} games, mean {sum(t for _, t in xs) / len(xs):.0f} turns"
            )


def examples(tag: str, n: int) -> None:
    opps = common.card(common.RECORD)["opponents"]
    hits = [i for i, o in enumerate(opps) if tag in o["tags"]]
    print(f"{len(hits)} of {len(opps)} recent ladder teams tagged {tag!r}; examples:")
    for i in hits[:n]:
        print(f"--- opp_{i:03d} ({', '.join(opps[i]['tags'])})\n{opps[i]['export'].strip()}")
    if not hits:
        print(" ".join(sorted({t for o in opps for t in o["tags"]})))


def threats(team: str) -> None:
    t = _seed(team)
    if t is None:
        print(f"{team}: unknown")
        return
    d = t["metrics"].get("detail", {})
    print(f"{team}: of the recent top-15 threats (their main builds), no answer: {d.get('unanswered') or 'none'}; "
          f"one answer only: {d.get('single') or 'none'}; role slots missing: {d.get('lacking') or 'none'}; "
          f"status with no safe switch-in: {d.get('holes') or 'none'}")  # fmt: skip


def main() -> None:
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return
    cmd, rest = a[0], a[1:]
    if cmd == "usage":
        usage(rest)
    elif cmd == "menu":
        menu(int(rest[0]) if rest else 30)
    elif cmd == "learnset":
        learnset(" ".join(rest))
    elif cmd == "validate":
        validate()
    elif cmd == "seed":
        seed(rest[0])
    elif cmd == "evidence":
        evidence(rest[0])
    elif cmd == "examples":
        examples(rest[0] if len(rest) == 1 else " ".join(x for x in rest if not re.fullmatch(r"\d+", x)),
                 int(rest[-1]) if rest and rest[-1].isdigit() else 3)  # fmt: skip
    elif cmd == "threats":
        threats(rest[0])
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
