"""A game cut short by the arena's wall clock while its battle lives on the server (2026-11-28,
E18): the old players went on playing it (max concurrent battles 1), so the lane's next challenge
waited the whole GAME_TIMEOUT and was logged as an infrastructure failure. Now the arena forfeits
the cut-short battle on the server (after its row is written: still the protocol draw) and the
lane gets new players. A fake server plays the games as Showdown does with one battle a player:
a challenge is accepted only once both players' earlier battle has ended."""

import asyncio
import json
from types import SimpleNamespace

import alpha_poke.eval.arena as arena
import alpha_poke.eval.bots as bots
from alpha_poke.eval.arena import Match


class _Flag:
    def is_set(self) -> bool:
        return True


class _Battle:
    def __init__(self, tag: str, team: str):
        self.battle_tag, self.turn, self.won, self.finished = tag, 0, None, False
        self.team = {"p1: x": SimpleNamespace(species=team)}
        self.player_role, self._replay_data = "p1", []


class _Server:
    """``plan[n]``: the n-th battle's length in turns (0.01 s each); "never": it never ends by
    itself; "preview": it never gets past the team preview (turn 0)."""

    def __init__(self, plan):
        self.plan, self.n, self.forfeits, self.battles = plan, 0, [], {}

    async def run(self, tag: str, length) -> None:
        sides = self.battles[tag]
        while not sides[0][1].finished:
            await asyncio.sleep(0.01)
            if sides[0][1].finished:
                break
            if length != "preview":
                for _, bt in sides:
                    bt.turn += 1
            if isinstance(length, int) and sides[0][1].turn >= length:
                self.finish(tag, winner=sides[0][0])

    def finish(self, tag: str, winner) -> None:
        for p, bt in self.battles[tag]:
            bt.won, bt.finished = p is winner, True

    async def message(self, sender, message: str, room: str) -> None:
        if message == "/forfeit" and room in self.battles:  # (Showdown: the sender loses)
            self.forfeits.append((sender.name, room))
            if not self.battles[room][0][1].finished:
                other = next(p for p, _ in self.battles[room] if p is not sender)
                self.finish(room, winner=other)


class _Client:
    def __init__(self, server: _Server, owner):
        self.logged_in, self.loop = _Flag(), asyncio.get_running_loop()
        self.server, self.owner = server, owner

    async def send_message(self, message: str, room: str = "", message_2=None) -> None:
        await self.server.message(self.owner, message, room)


class _Player:
    def __init__(self, name: str, server: _Server):
        self.name, self.server, self.battles, self.closed, self.team = name, server, {}, False, None
        self.ps_client = _Client(server, self)

    def update_team(self, team) -> None:
        self.team = team

    def live(self) -> bool:
        return any(not bt.finished for bt in self.battles.values())

    async def battle_against(self, opponent, n_battles=1):
        while self.live() or opponent.live():  # (one battle a player: the accept waits)
            await asyncio.sleep(0.01)
        srv = self.server
        tag, length = f"battle-gen9ou-{srv.n}", srv.plan[srv.n]
        srv.n += 1
        srv.battles[tag] = [(p, _Battle(tag, p.team)) for p in (self, opponent)]
        for p, bt in srv.battles[tag]:
            p.battles[tag] = bt
        # (the game runs on the server: cancelling this wait does not end it)
        game = asyncio.get_running_loop().create_task(srv.run(tag, length))
        srv.tasks = [*getattr(srv, "tasks", []), game]
        while not self.battles[tag].finished:
            await asyncio.sleep(0.01)

    def close(self) -> None:
        self.closed = True


def _run_lane(tmp_path, monkeypatch, plan, matches):
    server = _Server(plan)
    made: list = []

    def fake_make_bot(bot, name, port, team, **kw):
        made.append(_Player(name, server))
        return made[-1]

    monkeypatch.setattr(bots, "make_bot", fake_make_bot)
    monkeypatch.setattr(arena, "LOGIN_WAIT", 0.2)
    monkeypatch.setattr(arena, "GAME_TIMEOUT", 0.5)
    monkeypatch.setattr(arena, "FORFEIT_WAIT", 1.0)
    monkeypatch.setattr(arena, "load_team_files", lambda pool: {"t0": "x", "t1": "y"})
    monkeypatch.setattr(arena, "_species", lambda packed: [packed])
    monkeypatch.setattr(arena, "_base", lambda species: species)
    log = tmp_path / "run.jsonl"
    rows = asyncio.run(arena._lane("x", "y", matches, 8000, "pool", None, 3, str(log), {}))
    logged = [json.loads(x) for x in log.read_text().splitlines()]
    return rows, logged, made, server


def _who_played(made, tag):
    return sorted(p.name for p in made if tag in p.battles)


def test_a_wall_capped_game_is_forfeited_and_the_lane_gets_new_players(tmp_path, monkeypatch):
    ms = [Match(0, 0, "t0", "t1", True), Match(0, 1, "t1", "t0", False),
          Match(1, 0, "t0", "t1", True)]  # fmt: skip
    rows, logged, made, server = _run_lane(tmp_path, monkeypatch, [5, "never", 5], ms)
    # (before the fix: the third game waited on the old players' endless battle -- "infra")
    assert [r["end"] for r in rows] == ["natural", "wall_cap", "natural"]
    assert [r["end"] for r in logged] == ["natural", "wall_cap", "natural"]
    capped = rows[1]
    # the capped game's row as before: a protocol draw, the battle unfinished when recorded
    assert capped["battle"] == "battle-gen9ou-1" and capped["a_won"] is None
    assert 0 < capped["turns"] < arena.TURN_CAP and capped["capped"] is False
    assert arena._score(capped) == 0.5
    # ended on the server by side A, once; the next game on new players
    tag = made[0].name[1:]
    assert server.forfeits == [(f"A{tag}", "battle-gen9ou-1")]
    assert server.battles["battle-gen9ou-1"][0][1].finished
    assert _who_played(made, "battle-gen9ou-0") == [f"A{tag}", f"B{tag}"]
    assert _who_played(made, "battle-gen9ou-1") == [f"A{tag}", f"B{tag}"]
    assert _who_played(made, "battle-gen9ou-2") == [f"A{tag}r1", f"B{tag}r1"]
    assert [p.name for p in made] == [f"A{tag}", f"B{tag}", f"A{tag}r1", f"B{tag}r1"]
    assert all(p.closed for p in made)


def test_a_game_stuck_at_team_preview_is_forfeited_too(tmp_path, monkeypatch):
    """E18's other orphan: a timed-out game still at the team preview (an infrastructure row,
    turn 0) blocked the lane's next game as well."""
    ms = [Match(0, 0, "t0", "t1", True), Match(0, 1, "t1", "t0", False)]
    rows, _, made, server = _run_lane(tmp_path, monkeypatch, ["preview", 5], ms)
    assert [r["end"] for r in rows] == ["infra", "natural"]
    assert rows[0]["turns"] == 0 and rows[0]["battle"] == "battle-gen9ou-0"
    tag = made[0].name[1:]
    assert server.forfeits == [(f"A{tag}", "battle-gen9ou-0")]
    assert _who_played(made, "battle-gen9ou-1") == [f"A{tag}r1", f"B{tag}r1"]


def test_finished_games_keep_their_players_and_send_nothing(tmp_path, monkeypatch):
    ms = [Match(0, 0, "t0", "t1", True), Match(0, 1, "t1", "t0", False)]
    rows, _, made, server = _run_lane(tmp_path, monkeypatch, [5, 5], ms)
    assert [r["end"] for r in rows] == ["natural", "natural"]
    assert server.forfeits == [] and len(made) == 2
