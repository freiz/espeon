"""A clean pool's quality check after its build, before its first game (registry 2026-11-21:
fair_test). Independent of the build's own parser: it reads each pair's replay again and checks
the team files against what the replay shows.

  uv run python scripts/paper/pool_quality.py --pool data/derived/teams/pools/fair_test

Defects (a build error; the registry's rule: fix the code, rebuild the whole pool):
  species   the team file's six species equal the replay's team preview (a "-*" preview, e.g.
            Urshifu-*, matches its base; the species sent in must then match the file's forme)
  revealed  every move, item, ability and Tera type the replay reveals for a side is in its file
  validate  fair.validate_clean passes (clean pools only)
A revealed item or ability is credited to the Pokemon the protocol names; where a line names two
(``[of]``), either one's set may hold it. Pokemon whose moves, item or ability can change hands in
the game (Trick, Thief, Skill Swap, Trace, Transform, Mimic, ...) stop being checked from that
point; on sides with Zoroark (Illusion), a Sticky Barb (it passes on contact with no protocol
line) and a Tera forme's ability (Embody Aspect, Tera Shell) a mismatch is a note, not a defect.

Descriptive (reported, every pair kept): game length (games over by turn 3), the share of each
side's moves / items / abilities / Tera revealed rather than filled, the ratings (both sides >=
1500), species under 1% usage in Smogon's >= 1500 statistics of the pool's month, the same six
species in more than one pair. Writes data/eval/paper/pool_quality_<pool>.json (game ids and
species only: no player names or nicknames).
"""

import argparse
import collections
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

OUT = ROOT / "data" / "eval" / "paper"
TRANSFER_MOVES = {"trick", "switcheroo", "thief", "covet", "bestow"}
TRANSFER_ABILITIES = {"magician", "pickpocket", "symbiosis"}
MOVES_ON_CONTACT = {"stickybarb"}
TERA_ABILITIES = {
    "embodyaspectteal",
    "embodyaspectwellspring",
    "embodyaspecthearthflame",
    "embodyaspectcornerstone",
    "terashell",
    "teraformzero",
}
ABILITY_SWAP = {"skillswap", "roleplay", "entrainment", "doodle", "simplebeam", "worryseed"}
ABILITY_SPREAD = {"mummy", "lingeringaroma", "wanderingspirit"}
# in-battle formes -> the forme a team file names
BATTLE_FORMES = {
    "palafinhero": "palafin", "miniormeteor": "minior", "mimikyubusted": "mimikyu",
    "eiscuenoice": "eiscue", "morpekohangry": "morpeko", "cramorantgulping": "cramorant",
    "cramorantgorging": "cramorant", "terapagosterastal": "terapagos",
    "terapagosstellar": "terapagos", "darmanitangalarzen": "darmanitangalar",
    "ogerpontealtera": "ogerpon", "ogerponwellspringtera": "ogerponwellspring",
    "ogerponhearthflametera": "ogerponhearthflame",
    "ogerponcornerstonetera": "ogerponcornerstone", "shayminsky": "shaymin",
}  # fmt: skip


def to_id(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def base_id(species: str) -> str:
    return to_id(species.split("-")[0])


# ---- the team files (Showdown export format)


def parse_team(text: str) -> dict[str, dict]:
    """species id -> {"species", "item", "ability", "tera", "moves"} (ids)."""
    out = {}
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [ln.strip() for ln in block.strip().splitlines() if ln.strip()]
        if not lines:
            continue
        head = lines[0]
        item = ""
        if " @ " in head:
            head, item = head.rsplit(" @ ", 1)
        head = re.sub(r" \((M|F)\)$", "", head.strip())
        m = re.match(r"^.*\(([^()]+)\)$", head)
        species = m.group(1) if m else head
        mon = {"species": species, "item": to_id(item), "ability": "", "tera": "", "moves": set()}
        for ln in lines[1:]:
            if ln.startswith("Ability:"):
                mon["ability"] = to_id(ln.split(":", 1)[1])
            elif ln.startswith("Tera Type:"):
                mon["tera"] = to_id(ln.split(":", 1)[1])
            elif ln.startswith("- "):
                mon["moves"].add(to_id(ln[2:]))
        out[to_id(species)] = mon
    return out


# ---- the replay


def _ident(s: str) -> tuple[str, str] | None:
    m = re.match(r"^(p[12])[a-d]?: (.*)$", s.strip())
    return (m.group(1), m.group(2)) if m else None


def _tag(fields: list[str], name: str) -> str | None:
    for f in fields:
        if f.startswith(f"[{name}]"):
            return f[len(name) + 2 :].strip()
    return None


def reveals(log: str) -> dict:
    """What the replay shows per side: preview species, the species each nickname was sent in as,
    and per nickname the moves / items / abilities / Tera seen (credits: a set of nicknames, any
    of which may hold it), plus the nicknames that stopped being checked."""
    preview = {"p1": [], "p2": []}
    sent: dict[tuple, str] = {}
    moves: dict[tuple, set] = collections.defaultdict(set)
    items: list[tuple[frozenset, str]] = []
    abilities: list[tuple[frozenset, str]] = []
    tera: dict[tuple, str] = {}
    lock_moves: set = set()
    lock_item: set = set()
    lock_ability: set = set()

    def credit(store, owners, value, locked):
        owners = frozenset(o for o in owners if o)
        if any(o in locked for o in owners):  # (one of them may hold it after a transfer)
            return
        if owners and value:
            store.append((owners, to_id(value)))

    for line in log.splitlines():
        if not line.startswith("|"):
            continue
        f = line.split("|")[1:]
        kind = f[0] if f else ""
        if kind == "poke" and len(f) >= 3:
            preview[f[1]].append(f[2].split(",")[0].strip())
            continue
        if kind in ("switch", "drag", "replace") and len(f) >= 3:
            who = _ident(f[1])
            if who and who not in sent:
                sent[who] = f[2].split(",")[0].strip()
            continue
        if len(f) < 2:
            continue
        who = _ident(f[1])
        of = _ident(_tag(f, "of") or "")
        frm = _tag(f, "from") or ""
        frm_kind, _, frm_name = frm.partition(":")
        frm_kind, frm_name = frm_kind.strip().lower(), frm_name.strip()
        if kind == "move" and who and len(f) >= 3:
            if (not frm or "lockedmove" in frm) and to_id(f[2]) not in ("struggle", "recharge"):
                if who not in lock_moves:
                    moves[who].add(to_id(f[2]))
            continue
        if kind == "cant" and who and len(f) >= 4 and f[3] and not f[3].startswith("["):
            if who not in lock_moves:
                moves[who].add(to_id(f[3]))
            continue
        if kind in ("-transform",) and who:
            lock_moves.add(who)
            lock_ability.add(who)
        if kind == "-start" and who and len(f) >= 3 and to_id(f[2]) in ("mimic", "movemimic"):
            lock_moves.add(who)
        if kind == "-terastallize" and who and len(f) >= 3:
            tera[who] = to_id(f[2])
            continue
        if kind == "-item" and who and len(f) >= 3:
            if (
                frm_kind == "move"
                and to_id(frm_name) in TRANSFER_MOVES
                or (frm_kind == "ability" and to_id(frm_name) in TRANSFER_ABILITIES)
            ):
                lock_item.update(x for x in (who, of) if x)
            else:
                credit(items, [who], f[2], lock_item)
                if frm_kind == "ability":  # Frisk: the [of] Pokemon has it
                    credit(abilities, [of or who], frm_name, lock_ability)
            continue
        if kind == "-enditem" and who and len(f) >= 3:
            credit(items, [who], f[2], lock_item)
            if frm_kind == "move" and to_id(frm_name) in TRANSFER_MOVES:
                lock_item.update(x for x in (who, of) if x)
            continue
        if kind == "-ability" and who and len(f) >= 3:
            if frm_kind == "move" and to_id(frm_name) in ABILITY_SWAP:
                lock_ability.update(x for x in (who, of) if x)
            elif frm_kind == "ability" and to_id(frm_name) == "trace":
                credit(abilities, [who], "Trace", lock_ability)
                credit(abilities, [of], f[2], lock_ability)
                lock_ability.add(who)
            else:
                credit(abilities, [who], f[2], lock_ability)
            continue
        if kind == "-activate" and who and len(f) >= 3:
            what = f[2]
            bare = to_id(what[6:] if what.startswith("move: ") else what)  # (Skill Swap: no prefix)
            if bare in ABILITY_SWAP:
                lock_ability.update(x for x in (who, of) if x)
            elif bare in TRANSFER_MOVES:
                lock_item.update(x for x in (who, of) if x)
            elif what.startswith("ability: "):
                credit(abilities, [who], what[9:], lock_ability)
                if to_id(what[9:]) in ABILITY_SPREAD and of:
                    lock_ability.add(of)
                if "[fromitem]" in f:
                    credit(items, [who], "Booster Energy", lock_item)
            elif what.startswith("item: "):
                credit(items, [who], what[6:], lock_item)
        # any other line: "[from] item: X" / "[from] ability: X", the subject's or the [of]'s
        if frm_kind == "item" and frm_name:
            credit(items, [who, of], frm_name, lock_item)
        elif frm_kind == "ability" and frm_name:
            credit(abilities, [who, of], frm_name, lock_ability)
    return {"preview": preview, "sent": sent, "moves": moves, "items": items,
            "abilities": abilities, "tera": tera}  # fmt: skip


# ---- the checks


def _match_species(preview: list[str], team: dict[str, dict]) -> bool:
    want = collections.Counter()
    for sp in preview:
        want[base_id(sp[:-2]) if sp.endswith("-*") else to_id(sp)] += 1
    have = collections.Counter()
    for mon in team.values():
        exact = to_id(mon["species"])
        # a "-*" preview names the base: count the file's forme under its base then
        have[exact if exact in want else base_id(mon["species"])] += 1
    return want == have


def _mon_of(team: dict[str, dict], species: str) -> dict | None:
    sid = to_id(species)
    sid = BATTLE_FORMES.get(sid, sid)
    if sid in team:
        return team[sid]
    hits = [m for k, m in team.items() if base_id(m["species"]) == base_id(species)]
    return hits[0] if len(hits) == 1 else None


def check_pair(log: str, teams: dict[str, dict[str, dict]]) -> dict:
    """teams: {"p1": parsed team file, "p2": ...}. -> {"defects": [...], "notes": [...],
    "revealed": {side: {"moves", "items", "abilities", "tera"}}}"""
    r = reveals(log)
    defects, notes = [], []
    illusion = {s for s in ("p1", "p2") if any(base_id(x) == "zoroark" for x in r["preview"][s])}
    for s in ("p1", "p2"):
        if not _match_species(r["preview"][s], teams[s]):
            defects.append({"side": s, "check": "species", "preview": sorted(r["preview"][s]),
                            "file": sorted(m["species"] for m in teams[s].values())})  # fmt: skip
    owner: dict[tuple, dict | None] = {}
    for who, sp in r["sent"].items():
        mon = _mon_of(teams[who[0]], sp)
        owner[who] = mon
        sid = BATTLE_FORMES.get(to_id(sp), to_id(sp))
        if mon is None or to_id(mon["species"]) != sid:
            (notes if who[0] in illusion else defects).append(
                {"side": who[0], "check": "sent_species", "species": sp,
                 "file": mon["species"] if mon else None}
            )  # fmt: skip
    counts = {s: {"moves": set(), "items": set(), "abilities": set(), "tera": 0} for s in teams}

    def flag(side, check, value, species):
        (notes if side in illusion else defects).append(
            {"side": side, "check": check, "value": value, "species": species}
        )

    for who, mv in r["moves"].items():
        mon = owner.get(who)
        if mon is None:
            continue
        for m in mv:
            counts[who[0]]["moves"].add((to_id(mon["species"]), m))
            if m not in mon["moves"]:
                flag(who[0], "move", m, mon["species"])
    for store, key, plural in (
        (r["items"], "item", "items"),
        (r["abilities"], "ability", "abilities"),
    ):
        for owners, val in store:
            mons = [(o, owner.get(o)) for o in owners if owner.get(o) is not None]
            if not mons:
                continue
            if not any(m[key] == val for _, m in mons):
                o, m = mons[0]
                if val in MOVES_ON_CONTACT or val in TERA_ABILITIES:
                    # (Sticky Barb passes on contact with no protocol line, its first holder not
                    # named; a Tera forme's ability is not the set's)
                    notes.append(
                        {"side": o[0], "check": key, "value": val, "species": m["species"]}
                    )
                    continue
                flag(o[0], key, val, m["species"])
            for o, m in mons:
                if m[key] == val:
                    counts[o[0]][plural].add(to_id(m["species"]))
    for who, t in r["tera"].items():
        mon = owner.get(who)
        if mon is None:
            continue
        counts[who[0]]["tera"] = 1
        if mon["tera"] != t:
            flag(who[0], "tera", t, mon["species"])
    revealed = {s: {"moves": len(c["moves"]), "items": len(c["items"]),
                    "abilities": len(c["abilities"]), "tera": c["tera"]}
                for s, c in counts.items()}  # fmt: skip
    return {"defects": defects, "notes": notes, "revealed": revealed}


def _quantiles(xs: list[float]) -> dict:
    if not xs:
        return {}
    s = sorted(xs)
    q = lambda p: s[min(len(s) - 1, int(p * (len(s) - 1) + 0.5))]  # noqa: E731
    return {"min": s[0], "q25": q(0.25), "median": q(0.5), "q75": q(0.75), "max": s[-1],
            "mean": round(sum(s) / len(s), 3)}  # fmt: skip


def run(pool: Path, pairs: int | None = None, swap_ok: bool = False, table: str = "") -> dict:
    import pandas as pd

    from alpha_poke.analysis import games_lite
    from alpha_poke.data.smogon_stats import DEFAULT_DIR
    from alpha_poke.selfplay import fair

    meta = json.loads((pool / "meta.json").read_text(encoding="utf-8"))
    ids = meta["games"][: pairs or None]
    clean = (pool / "games.parquet").exists()
    table = Path(table) if table else pool / "games.parquet" if clean else Path(games_lite.DEST)
    g = pd.read_parquet(table).drop_duplicates("id").set_index("id")
    rows = [dict(g.loc[i], id=i) for i in ids]
    logs = games_lite.logs(rows)
    report: dict = {"pool": pool.name, "pairs": len(ids), "clean_pool": clean}
    if clean:
        v = fair.validate_clean(pool)
        report["validate_clean"] = {"ok": v["ok"],
                                    "failed": [k for k, c in v["checks"].items() if not c["ok"]]}  # fmt: skip
    defects, notes, swapped = [], [], 0
    shares = {k: [] for k in ("moves", "items", "abilities", "tera")}
    for i, gid in enumerate(ids):
        a = parse_team((pool / f"pair{i:03d}_a.txt").read_text(encoding="utf-8"))
        b = parse_team((pool / f"pair{i:03d}_b.txt").read_text(encoding="utf-8"))
        log = logs[gid]["log"]
        res = check_pair(log, {"p1": a, "p2": b})
        if swap_ok and any(d["check"] == "species" for d in res["defects"]):
            alt = check_pair(log, {"p1": b, "p2": a})
            if not any(d["check"] == "species" for d in alt["defects"]):
                res, swapped = alt, swapped + 1
        for d in res["defects"]:
            defects.append({"pair": i, "game": gid} | d)
        for d in res["notes"]:
            notes.append({"pair": i, "game": gid} | d)
        for s in ("p1", "p2"):
            rv = res["revealed"][s]
            shares["moves"].append(rv["moves"] / 24)
            shares["items"].append(rv["items"] / 6)
            shares["abilities"].append(rv["abilities"] / 6)
            shares["tera"].append(rv["tera"])
    report["defects"] = defects
    report["defects_by_check"] = dict(collections.Counter(d["check"] for d in defects))
    report["notes"] = notes
    if swap_ok:
        report["pairs_with_sides_swapped"] = swapped
    report["revealed_share_per_side"] = {k: _quantiles(v) for k, v in shares.items()}
    report["sides_under_25pct_moves_revealed"] = sum(x < 0.25 for x in shares["moves"])
    p = g.loc[ids]
    turns = [int(t) for t in p.turns]
    report["turns"] = _quantiles(turns) | {"over_by_turn_3": sum(t <= 3 for t in turns)}
    lo = [min(int(a), int(b)) for a, b in zip(p.r1, p.r2, strict=True)]
    report["ratings"] = {
        "both_ge_1500": sum(x >= 1500 for x in lo),
        "lower_side": {"<1400": sum(x < 1400 for x in lo),
                       "1400s": sum(1400 <= x < 1500 for x in lo),
                       "1500s": sum(1500 <= x < 1600 for x in lo),
                       "1600s": sum(1600 <= x < 1700 for x in lo),
                       ">=1700": sum(x >= 1700 for x in lo)},
    }  # fmt: skip
    month = (
        meta.get("stats", {}).get("month")
        or sorted(q.name for q in Path(DEFAULT_DIR).iterdir() if q.is_dir())[-1]
    )
    usage_file = Path(DEFAULT_DIR) / month / "chaos" / "gen9ou-1500.json"
    usage = {to_id(k): v.get("usage", 0.0)
             for k, v in json.loads(usage_file.read_text(encoding="utf-8"))["data"].items()}  # fmt: skip
    rare: dict[str, list[int]] = collections.defaultdict(list)
    comps: dict[tuple, list[int]] = collections.defaultdict(list)
    for i in range(len(ids)):
        for side in "ab":
            team = parse_team((pool / f"pair{i:03d}_{side}.txt").read_text(encoding="utf-8"))
            comps[tuple(sorted(team))].append(i)
            for k, mon in team.items():
                u = usage.get(k, usage.get(base_id(mon["species"]), 0.0))
                if u < 0.01:
                    rare[mon["species"]].append(i)
    report["usage_stats"] = str(usage_file.relative_to(DEFAULT_DIR))
    report["species_under_1pct"] = {k: sorted(set(v)) for k, v in sorted(rare.items())}
    report["pairs_with_a_species_under_1pct"] = len({i for v in rare.values() for i in v})
    report["compositions_in_more_than_one_pair"] = [
        {"species": list(k), "pairs": sorted(set(v))} for k, v in comps.items() if len(set(v)) > 1
    ]
    return report


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--pool", required=True)
    ap.add_argument("--pairs", type=int, default=None, help="the first N pairs (default all)")
    ap.add_argument("--swap-ok", action="store_true",
                    help="a pair's sides may be in either order (pools built before clean_build)")  # fmt: skip
    ap.add_argument("--table", default="", help="games table (default the pool's games.parquet)")
    ap.add_argument("--out", default="")
    a = ap.parse_args()
    pool = Path(a.pool).resolve()
    rep = run(pool, a.pairs, a.swap_ok, a.table)
    out = Path(a.out) if a.out else OUT / f"pool_quality_{pool.name}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rep, indent=1) + "\n", encoding="utf-8")
    print(f"{pool.name}: {rep['pairs']} pairs; defects {rep['defects_by_check'] or 'none'}; "
          f"notes {len(rep['notes'])}; turns {rep['turns']}; "
          f"ratings {rep['ratings']}; pairs with a species < 1%: "
          f"{rep['pairs_with_a_species_under_1pct']}; repeated compositions: "
          f"{len(rep['compositions_in_more_than_one_pair'])} -> {out}")  # fmt: skip
