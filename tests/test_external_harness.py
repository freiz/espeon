"""The outside-agent harness's fixes of 2026-11-14 (the independent harness review): each game in
the seat its schedule gives it, whatever the lane count or a resume; a game that had ended keeps
its result when the opponent's process exits right after; the opponent's log lines timestamped."""

import io
import json
from types import SimpleNamespace

from alpha_poke.eval.arena import Match, pair_schedule
from alpha_poke.eval.external import _pump, external_end, lane_plan


def _schedule(n):
    out = []
    for k in range(n):  # (as arena.pair_schedule: the challenger alternates within a pair)
        out += [
            Match(k, 0, f"p{k}a", f"p{k}b", k % 2 == 0),
            Match(k, 1, f"p{k}b", f"p{k}a", k % 2 == 1),
        ]
    return out


def test_schedule_alternates_the_seat_within_a_pair(tmp_path):
    for k in range(3):
        (tmp_path / f"pair{k:03d}_a.txt").write_text("x")
        (tmp_path / f"pair{k:03d}_b.txt").write_text("x")
    s = pair_schedule(str(tmp_path))
    assert [m.a_challenges for m in s] == [True, False, False, True, True, False]


def _check(plan, games):
    flat = [m for lane in plan for m in lane]
    assert sorted((m.pair, m.game) for m in flat) == sorted((m.pair, m.game) for m in games)
    return [{m.a_challenges for m in lane} for lane in plan]


def test_lane_plan_keeps_each_games_seat():
    games = _schedule(10)  # 10 games each seat
    for lanes in (2, 3, 4):
        seats = _check(lane_plan(games, lanes), games)
        assert all(len(s) == 1 for s in seats)  # one seat per lane: no restart
        assert {True} in seats and {False} in seats
    one = lane_plan(games, 1)
    assert len(one) == 1 and _check(one, games)
    # one lane: the seats one after the other (a single switch, one opponent restart)
    flags = [m.a_challenges for m in one[0]]
    assert sum(1 for x, y in zip(flags, flags[1:], strict=False) if x != y) == 1


def test_lane_plan_after_a_resume():
    """A resume plays what is left: every game still in its scheduled seat (before 2026-11-14
    the lanes were re-dealt and the seat followed the lane's parity)."""
    games = [m for m in _schedule(10) if m.pair not in (0, 2, 4, 6)]  # (pairs 0..6 even: done)
    plan = lane_plan(games, 2)
    for lane in plan:
        assert len({m.a_challenges for m in lane}) == 1
    split = {True: 0, False: 0}
    for m in (m for lane in plan for m in lane):
        split[m.a_challenges] += 1
    assert split == {True: 6, False: 6}  # (each pair: one game each seat)
    only = [m for m in games if m.a_challenges]
    assert all(len(lane) for lane in lane_plan(only, 4)) and _check(lane_plan(only, 4), only)


def test_opponent_exit_after_the_game_keeps_its_result():
    """The opponent process exited (its watcher fired first) but the battle had finished: the
    game's own result, not the opponent's agent failure (before: a win for A whatever the result)."""
    crash = "Traceback ...\nZeroDivisionError: division by zero"
    done = SimpleNamespace(turn=30, won=False, finished=True, battle_tag="b", _replay_data=[])
    end = external_end(done, "opponent of lane 0 exited (0)", True, 0, crash)
    assert end["end"] == "natural" and "agent_failure" not in end
    # still mid-game: the opponent's agent failure, as before
    mid = SimpleNamespace(turn=30, won=None, finished=False, battle_tag="b", _replay_data=[])
    assert external_end(mid, "exited (1)", True, 0, crash)["agent_failure"] == "b"


def test_pump_timestamps_each_line():
    out = io.StringIO()
    _pump(io.BytesIO(b"INFO Searching for a move\nINFO Choice: move x\n"), out)
    lines = out.getvalue().splitlines()
    assert len(lines) == 2
    for ln in lines:
        t, _, rest = ln.partition(" ")
        assert float(t) > 1.7e9 and rest.startswith("INFO")


class _Flag:
    def __init__(self, on: bool):
        self.on = on

    def is_set(self) -> bool:
        return self.on


class _Client:
    def __init__(self, logged_in: bool):
        self.logged_in = _Flag(logged_in)


class _StuckPlayer:
    """A player that never finishes a game; ``login`` False: one whose login failed."""

    def __init__(self, name: str, login: bool):
        self.name, self.ps_client, self.battles, self.closed = name, _Client(login), {}, False

    def update_team(self, team) -> None:
        pass

    async def battle_against(self, opponent, n_battles=1):
        import asyncio

        await asyncio.sleep(60)

    def close(self) -> None:
        self.closed = True


def test_a_lane_gets_new_players_after_a_failed_login_or_a_game_that_never_started(
    tmp_path, monkeypatch
):
    """2026-11-19 (protocol v8, D2-6400-om0): a player whose login failed under load never plays;
    its lane used to time out on every later game. Now a player not logged in before a game, or a
    game that timed out without starting, gives the lane new players (fresh names); the games are
    still infrastructure rows (replayed by the resume)."""
    import asyncio

    import alpha_poke.eval.arena as arena
    import alpha_poke.eval.bots as bots
    from alpha_poke.eval.arena import Match

    made_all: list = []

    def fake_make_bot(bot, name, port, team, **kw):
        # (the very first B never logs in; every later player does)
        first_b = name.startswith("B") and not any(p.name.startswith("B") for p in made_all)
        p = _StuckPlayer(name, login=not first_b)
        made_all.append(p)
        return p

    monkeypatch.setattr(bots, "make_bot", fake_make_bot)
    monkeypatch.setattr(arena, "LOGIN_WAIT", 0.2)
    monkeypatch.setattr(arena, "GAME_TIMEOUT", 0.3)
    monkeypatch.setattr(arena, "load_team_files", lambda pool: {"t0": "x", "t1": "y"})
    monkeypatch.setattr(arena, "_species", lambda packed: [packed])
    log = tmp_path / "run.jsonl"
    ms = [Match(0, 0, "t0", "t1", True), Match(0, 1, "t1", "t0", False)]
    rows = asyncio.run(arena._lane("x", "y", ms, 8000, "pool", None, 3, str(log), {}))
    names = [p.name for p in made_all]
    tag = names[0][1:]
    # first pair (B not logged in) -> new pair before game 0; game 0 times out unstarted -> a
    # third pair for game 1; game 1 times out too -> a fourth pair, closed at the end
    assert names[::2] == [f"A{tag}", f"A{tag}r1", f"A{tag}r2", f"A{tag}r3"]
    assert names[1::2] == [f"B{tag}", f"B{tag}r1", f"B{tag}r2", f"B{tag}r3"]
    assert all(p.closed for p in made_all)
    assert [r["end"] for r in rows] == ["infra", "infra"]
    assert [json.loads(x)["end"] for x in log.read_text().splitlines()] == ["infra", "infra"]
