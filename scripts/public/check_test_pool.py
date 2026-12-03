"""Check the distributed test pool against its manifest and its source games.

  uv run python scripts/public/check_test_pool.py                  # the manifest and the registry
  uv run python scripts/public/check_test_pool.py --replays 20     # and the first 20 pairs' source
                                                                   # replays (downloaded, ~2 s each)
  uv run python scripts/public/check_test_pool.py --replays 300    # every pair (about 10 minutes)

What it checks:
- every file MANIFEST.sha256 lists has that hash (games.parquet, the candidate table with player
  names and ratings, is listed but not released, and is reported as such);
- MANIFEST.sha256 and meta.json are byte-identical to the copies timestamped in the registry
  before the pool's first game (registry/registry-stamps/20261121d/, with their .ots proofs);
- the pool's public record (data/eval/paper/fair_test_public.json) names the same team files with
  the same hashes, one substitute id per pair, and there is one source game per pair;
- with --replays N: for the first N pairs, the source game's public replay
  (https://replay.pokemonshowdown.com/<id>.json, p1 -> pair<k>_a, p2 -> pair<k>_b) has the same six
  species as the team, and every part it reveals (moves, item, ability, tera type) is in the
  team file: the teams keep their source games' revealed parts (an ability a forme change brings,
  such as Ogerpon's Embody Aspect after Tera, is counted apart: it is not the set's ability).

It prints counts only; nothing is written. Part of the public release (not of the code the
experiments ran): it reads the pool with the released alpha_poke modules.
"""

import argparse
import hashlib
import json
import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
POOL = ROOT / "data" / "derived" / "teams" / "pools" / "fair_test"
STAMP = ROOT / "registry" / "registry-stamps" / "20261121d"
PUBLIC = ROOT / "data" / "eval" / "paper" / "fair_test_public.json"
REPLAY = "https://replay.pokemonshowdown.com/{}.json"
NOT_RELEASED = {"games.parquet"}


def sha256(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def to_id(s: str | None) -> str:
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def form_ability(ability: str) -> bool:
    """An ability a forme change brings, not the set's: Ogerpon's Embody Aspect after Tera,
    Terapagos' Tera Shell and Teraform Zero."""
    a = to_id(ability)
    return a.startswith("embodyaspect") or a in {"terashell", "teraformzero"}


def parse_team(text: str) -> list[dict]:
    """A Showdown export team: per mon its species, item, ability, tera type and moves (ids)."""
    mons = []
    for block in re.split(r"\n\s*\n", text.strip()):
        lines = [x.strip() for x in block.splitlines() if x.strip()]
        if not lines:
            continue
        head, _, item = lines[0].partition(" @ ")
        head = re.sub(r"\s*\((M|F)\)\s*$", "", head)
        m = re.match(r"^.*\(([^()]+)\)\s*$", head)  # "Nickname (Species)"
        species = m.group(1) if m else head
        mon = {"species": to_id(species), "item": to_id(item), "ability": "", "tera": "",
               "moves": set()}  # fmt: skip
        for x in lines[1:]:
            if x.startswith("Ability:"):
                mon["ability"] = to_id(x.split(":", 1)[1])
            elif x.startswith("Tera Type:"):
                mon["tera"] = to_id(x.split(":", 1)[1])
            elif x.startswith("- "):
                mon["moves"].add(to_id(x[2:]))
        mons.append(mon)
    return mons


def check_files() -> tuple[list[str], dict]:
    bad, info = [], {}
    want = {}
    for line in (POOL / "MANIFEST.sha256").read_text(encoding="utf-8").splitlines():
        h, name = line.split("  ", 1)
        want[name] = h
    have = {p.name for p in POOL.iterdir() if p.is_file() and p.name != "MANIFEST.sha256"}
    ok = sum(1 for n, h in want.items() if n in have and sha256(POOL / n) == h)
    missing = sorted(set(want) - have)
    info["manifest"] = {"listed": len(want), "matching": ok, "not released": missing}
    bad += [
        f"manifest: {n} differs" for n, h in want.items() if n in have and sha256(POOL / n) != h
    ]
    bad += [f"manifest: {n} missing" for n in missing if n not in NOT_RELEASED]
    bad += [f"manifest: {n} not listed" for n in sorted(have - set(want))]
    for f in ("MANIFEST.sha256", "meta.json"):
        if (STAMP / f).read_bytes() != (POOL / f).read_bytes():
            bad.append(f"registry: {f} differs from the timestamped copy in {STAMP.name}")
    info["registry stamp"] = {"snapshot": STAMP.name,
                              "proofs": sorted(p.name for p in STAMP.glob("*.ots"))}  # fmt: skip
    meta = json.loads((POOL / "meta.json").read_text(encoding="utf-8"))
    pub = json.loads(PUBLIC.read_text(encoding="utf-8"))
    n = len(pub["pairs"])
    if len(meta["games"]) != n:
        bad.append(f"{len(meta['games'])} source games for {n} pairs")
    for p in pub["pairs"]:
        if [sha256(POOL / f) for f in p["files"]] != p["sha256"]:
            bad.append(f"public record: pair {p['pair']}'s hashes differ")
    if len({p["id"] for p in pub["pairs"]}) != n:
        bad.append("public record: substitute ids repeat")
    info["pairs"] = n
    if (POOL / "rates.json").exists() and sha256(POOL / "rates.json") != meta["rates"]["sha256"]:
        bad.append("rates.json differs from meta.json's hash")
    return bad, info


def check_replays(n: int, pause: float) -> tuple[list[str], dict]:
    import requests

    from alpha_poke.replay.parser import parse_replay

    meta = json.loads((POOL / "meta.json").read_text(encoding="utf-8"))
    counts = {"pairs": 0, "mons": 0, "revealed parts": 0, "not kept": 0, "species differ": 0,
              "not fetched": 0, "form abilities (not a set choice)": 0}  # fmt: skip
    bad = []
    session = requests.Session()
    session.headers["User-Agent"] = "espeon-test-pool-check"
    for k, gid in enumerate(meta["games"][:n]):
        if k:
            time.sleep(pause)
        try:
            r = session.get(REPLAY.format(gid), timeout=30)
            r.raise_for_status()
            rep = parse_replay(r.json())
        except Exception as e:  # noqa: BLE001
            counts["not fetched"] += 1
            bad.append(f"pair {k}: source replay not read ({type(e).__name__})")
            continue
        counts["pairs"] += 1
        for side, x in (("p1", "a"), ("p2", "b")):
            team = parse_team((POOL / f"pair{k:03d}_{x}.txt").read_text(encoding="utf-8"))
            recs = [m for m in rep.teams[side] if not m.phantom]
            by = {m["species"]: m for m in team}
            if sorted(to_id(m.species) for m in recs) != sorted(by):
                # (team preview names some formes generically, e.g. Urshifu-*: match by prefix)
                pre = sorted(to_id(m.species).removesuffix("*") for m in recs)
                if not all(any(s.startswith(p) for s in by) for p in pre):
                    counts["species differ"] += 1
                    bad.append(f"pair {k}{x}: the species differ from the source game")
                    continue
            for m in recs:
                ids = [to_id(f) for f in [m.species, *m.forms]]
                mon = next((by[i] for i in ids if i in by), None) or next(
                    (v for s, v in by.items() if any(s.startswith(i) for i in ids if i)), None
                )
                if mon is None:
                    continue
                counts["mons"] += 1
                parts = [("move", to_id(mv), to_id(mv) in mon["moves"]) for mv in m.moves]
                if m.item:
                    parts.append(("item", to_id(m.item), to_id(m.item) == mon["item"]))
                if m.ability and form_ability(m.ability):
                    counts["form abilities (not a set choice)"] += 1
                elif m.ability:
                    parts.append(("ability", to_id(m.ability), to_id(m.ability) == mon["ability"]))
                if m.tera_type:
                    parts.append(("tera", to_id(m.tera_type), to_id(m.tera_type) == mon["tera"]))
                counts["revealed parts"] += len(parts)
                for kind, _, ok in parts:
                    if not ok:
                        counts["not kept"] += 1
                        bad.append(f"pair {k}{x}: a revealed {kind} is not in the team")
    return bad, counts


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--replays", type=int, default=0, help="check the first N pairs' source games")
    ap.add_argument("--pause", type=float, default=2.0, help="seconds between downloads")
    a = ap.parse_args()
    bad, info = check_files()
    print(json.dumps(info, indent=1))
    if a.replays:
        b2, counts = check_replays(a.replays, a.pause)
        bad += b2
        print(json.dumps({"source games": counts}, indent=1))
    for x in bad[:50]:
        print("FAIL", x)
    print(f"test pool: {'FAIL, ' + str(len(bad)) + ' problems' if bad else 'ok'}")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
