"""The opponent game database (issue #45): every ladder opponent's games against us -- the teams
they brought, each Pokémon's revealed set, their leads, their actions -- so that inference about a
repeat opponent can start from what that player has shown (a per-opponent posterior) instead of
the global prior alone.

(The release's copy: the database's reader only. The builder, which reads the ladder's own records
and saved replays, is left out with them; no database is released, and the search player's
switch that reads one, ALPHA_OPP_HISTORY, is off in every registered run.)

  db = OpponentDB.load(path)
  db.profile("<name>")  # {species: SetCounts}: how often each move / item / ability / tera
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from alpha_poke.analysis.roles import to_id

DEFAULT_PATH = "opponents.json"  # under the ladder root

_LOG = re.compile(r'class="battle-log-data">(.*?)</script>', re.S)


# Old evidence fades (the user, 2026-11-09: stale data poisons the posterior -- a player changes
# sets, or shows one set to bait the inference): a game's weight halves every HALF_LIFE_DAYS, and
# only the player's last MAX_GAMES games count. The posterior that uses these weights must also
# keep the global prior's mass (shrinkage), so no amount of history makes another set impossible.
HALF_LIFE_DAYS = 14.0
MAX_GAMES = 30


@dataclass
class SetCounts:
    """A species' revealed parts over a player's games: the (decayed) weight of the games it was
    brought in, and of those that showed each move / item / ability / tera type (once a game)."""

    games: float = 0.0
    moves: Counter = field(default_factory=Counter)
    items: Counter = field(default_factory=Counter)
    abilities: Counter = field(default_factory=Counter)
    teras: Counter = field(default_factory=Counter)


@dataclass
class OpponentDB:
    """{opponent id: {"name", "bot", "games": {battle: game_record}}}."""

    path: Path
    players: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: str | Path) -> OpponentDB:
        p = Path(path)
        players = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        return cls(p, players)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.players, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def has(self, battle: str) -> bool:
        return any(battle in p["games"] for p in self.players.values())

    def add(self, rec: dict, bot: bool | None = None) -> None:
        pid = to_id(rec["name"])
        p = self.players.setdefault(pid, {"name": rec["name"], "bot": None, "games": {}})
        p["name"] = rec["name"]
        if bot is not None:
            p["bot"] = bot
        p["games"][rec["battle"]] = rec

    def games(self, opponent: str) -> list[dict]:
        p = self.players.get(to_id(opponent))
        return sorted(p["games"].values(), key=lambda g: g.get("time") or 0) if p else []

    def profile(self, opponent: str, now: float | None = None,
                half_life_days: float = HALF_LIFE_DAYS,
                max_games: int = MAX_GAMES) -> dict[str, SetCounts]:  # fmt: skip
        """{species: SetCounts} over the player's last ``max_games`` games before time ``now``
        (default: all; for a game, its own start -- the evidence it could have used), each game
        weighted 0.5 ** (age in days / ``half_life_days``)."""
        games = [g for g in self.games(opponent) if now is None or (g.get("time") or 0) < now]
        games = games[-max_games:] if max_games > 0 else games
        ref = now if now is not None else max((g.get("time") or 0 for g in games), default=0)
        out: dict[str, SetCounts] = {}
        for g in games:
            age = max(0.0, ref - (ref if g.get("time") is None else g["time"])) / 86400
            w = 0.5 ** (age / half_life_days) if half_life_days > 0 else 1.0
            for sp, s in g["sets"].items():
                c = out.setdefault(sp, SetCounts())
                c.games += w
                for mv in set(s["moves"]):
                    c.moves[mv] += w
                if s["item"]:
                    c.items[s["item"]] += w
                if s["ability"]:
                    c.abilities[s["ability"]] += w
                if s["tera"]:
                    c.teras[s["tera"]] += w
        return out

    def history_sets(self, opponent: str, now: float | None = None,
                     half_life_days: float = HALF_LIFE_DAYS,
                     max_games: int = MAX_GAMES) -> dict[str, list[tuple[float, dict]]]:  # fmt: skip
        """{species id: [(weight, revealed set)]}: each of the player's last ``max_games`` games
        before ``now`` that brought the species, its revealed set (moves, item, ability, tera; and
        "team", that game's six)
        weighted 0.5 ** (age in days / ``half_life_days``) -- the per-opponent part of the set
        belief (engine_state.history_known)."""
        games = [g for g in self.games(opponent) if now is None or (g.get("time") or 0) < now]
        games = games[-max_games:] if max_games > 0 else games
        ref = now if now is not None else max((g.get("time") or 0 for g in games), default=0)
        out: dict[str, list[tuple[float, dict]]] = {}
        for g in games:
            age = max(0.0, ref - (ref if g.get("time") is None else g["time"])) / 86400
            w = 0.5 ** (age / half_life_days) if half_life_days > 0 else 1.0
            for sp, s in g["sets"].items():
                # (with the game's team: a set goes with its teammates -- history_known)
                out.setdefault(species_key(sp), []).append((w, {**s, "team": g["team"]}))
        return out


def species_key(name: str) -> str:
    """A species' id for matching a history to a battle's mon: Showdown's preview name with the
    hidden forme's "-*" dropped (Zamazenta-* -> zamazenta)."""
    return to_id(name.removesuffix("-*"))
