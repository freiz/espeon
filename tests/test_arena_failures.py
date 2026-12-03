"""The paper's failure classes in the arena logs (2026-11-13; registry "Failures"): every game's
end and attempt, resume replaying infrastructure failures up to twice, one result per game,
agent failures lost, protocol draws 0.5 -- and outside agents' failures classified likewise."""

from types import SimpleNamespace

from alpha_poke.eval.arena import (
    MAX_RETRIES,
    Match,
    _score,
    end_of,
    final_rows,
    game_end,
    resume_status,
    summarize,
    unplayed,
)
from alpha_poke.eval.external import external_end


def _battle(turn=30, won=True, log=()):
    return SimpleNamespace(turn=turn, won=won, battle_tag="battle-gen9ou-1", _replay_data=list(log))


def test_game_end_classes():
    assert game_end(None, False, False, [0, 0])["end"] == "infra"
    assert game_end(_battle(), False, False, [0, 0])["end"] == "infra"  # (a team mismatch)
    assert game_end(_battle(), True, False, [0, 0])["end"] == "natural"
    assert game_end(_battle(turn=300, won=None), True, False, [0, 0])["end"] == "turn_cap"
    assert game_end(_battle(won=None), True, True, [0, 0])["end"] == "wall_cap"
    assert game_end(_battle(turn=0, won=None), True, True, [0, 0])["end"] == "infra"
    hung = game_end(_battle(won=None), True, True, [0, 2])
    assert hung["end"] == "agent" and hung["agent_failure"] == "b"
    timer = ["", "-message", "B lost due to inactivity."]
    lost = game_end(_battle(won=True, log=[timer]), True, False, [0, 0])
    assert lost["end"] == "agent" and lost["agent_failure"] == "b"


def test_scores_by_end():
    row = {"battle": "b", "turns": 40, "a_won": None}
    assert _score(row | {"end": "agent", "agent_failure": "a"}) == 0.0
    assert _score(row | {"end": "agent", "agent_failure": "b"}) == 1.0
    assert _score(row | {"end": "wall_cap"}) == 0.5
    assert _score(row | {"end": "turn_cap"}) == 0.5
    assert _score(row | {"end": "natural"}) == 0.5  # (a natural tie)
    assert _score(row | {"end": "infra"}) is None
    # old rows (no end): as before
    assert _score(row | {"a_won": True}) == 1.0 and _score({"battle": None, "a_won": None}) is None
    assert (
        end_of({"battle": None}) == "infra"
        and end_of({"battle": "b", "capped": True}) == "turn_cap"
    )
    assert end_of({"battle": "b", "failed": "x"}) == "infra"


def test_resume_replays_infrastructure_failures_twice():
    schedule = [Match(k, g, f"a{k}", f"b{k}", True) for k in (0, 1, 2) for g in (0, 1)]
    ok = {"battle": "b", "a_won": True, "end": "natural"}
    infra = {"battle": None, "a_won": None, "end": "infra"}
    rows = [{"pair": 0, "game": 0} | ok, {"pair": 0, "game": 1} | infra,
            {"pair": 1, "game": 0} | {"battle": "b", "end": "wall_cap", "a_won": None},
            {"pair": 1, "game": 1} | {"battle": "b", "end": "agent", "agent_failure": "a"}]  # fmt: skip
    left = unplayed(schedule, rows)
    assert [(m.pair, m.game, m.attempt) for m in left] == [(0, 1, 1), (2, 0, 0), (2, 1, 0)]
    rows += [{"pair": 0, "game": 1} | infra] * MAX_RETRIES
    st = resume_status(rows)
    assert st[(0, 1)] == ("exhausted", 1 + MAX_RETRIES) and st[(1, 0)][0] == "done"
    assert [(m.pair, m.game) for m in unplayed(schedule, rows)] == [(2, 0), (2, 1)]
    # a replay that succeeds: done, its last attempt the result
    rows2 = rows[:2] + [{"pair": 0, "game": 1, "attempt": 1} | ok]
    assert resume_status(rows2)[(0, 1)] == ("done", 2)
    assert len(final_rows(rows2)) == 2


def test_summary_uses_one_result_per_game():
    base = {"fallbacks_a": 0, "fallbacks_b": 0, "team_ok": True, "turns": 30}
    rows = [base | {"pair": 0, "game": 0, "battle": None, "a_won": None, "end": "infra"},
            base | {"pair": 0, "game": 0, "battle": "b", "a_won": True, "end": "natural", "attempt": 1},
            base | {"pair": 0, "game": 1, "battle": "c", "a_won": False, "end": "natural"}]  # fmt: skip
    s = summarize(rows)
    assert s["games"] == 2 and s["failed_games"] == 0 and s["pairs"] == 1


def test_outside_agent_failures():
    started, preview = _battle(won=None), _battle(turn=0, won=None)
    crash = "Traceback ...\nZeroDivisionError: division by zero"
    assert external_end(started, "exited (1)", True, 0, crash)["end"] == "agent"
    assert external_end(started, "exited (1)", True, 0, crash)["agent_failure"] == "b"
    harness = "websockets.exceptions.ConnectionClosedError: no close frame"
    assert external_end(started, "exited (1)", True, 0, harness)["end"] == "infra"
    assert external_end(preview, "exited (1)", True, 0, crash)["end"] == "infra"
    assert external_end(started, "no finished game", False, 0, "")["end"] == "wall_cap"
    assert external_end(started, "no finished game", False, 1, "")["agent_failure"] == "a"
    assert external_end(None, "no finished game", False, 0, "")["end"] == "infra"
    assert external_end(_battle(), None, False, 0, "")["end"] == "natural"


def test_decision_log_per_battle():
    """A search player's decisions logged per battle ([start, seconds, iterations]), taken once."""
    from alpha_poke.agents.search_player import SearchPlayer
    from alpha_poke.eval.arena import decisions_of

    p = SearchPlayer.__new__(SearchPlayer)
    p.decision_log, p.lead_seconds, p._iters = {}, {"battle-gen9ou-1": 0.5}, {"battle-gen9ou-1": 99}
    p._evals = {"battle-gen9ou-1": 1500}
    p._log_decision("battle-gen9ou-1", 0.0)
    out = decisions_of(_battle(), p, None)
    assert out["lead_s_a"] == 0.5 and out["dec_a"][0][2] == 99 and len(out["dec_a"]) == 1
    assert decisions_of(_battle(), p, None)["dec_a"] == []


def test_yield_to_the_ladder(tmp_path, monkeypatch):
    """The pre-registered ladder window: a game waits while data/ladder/RUNNING exists (with
    ALPHA_YIELD_LADDER=1 only); a shell naming scripts/ladder.py is no ladder session."""
    import asyncio

    from alpha_poke.eval import arena

    flag = tmp_path / "RUNNING"
    monkeypatch.setattr(arena, "LADDER_FLAG", flag)
    monkeypatch.setattr(arena, "ladder_process", lambda: False)  # (a real session may run)
    assert not arena.ladder_active()
    flag.touch()
    assert arena.ladder_active()
    monkeypatch.delenv("ALPHA_YIELD_LADDER", raising=False)
    assert asyncio.run(arena.yield_to_ladder("t")) == 0.0  # (off by default: no wait)
    monkeypatch.setenv("ALPHA_YIELD_LADDER", "1")
    monkeypatch.setattr(arena.asyncio, "sleep", _unflag(flag))
    assert asyncio.run(arena.yield_to_ladder("t")) >= 0.0 and not flag.exists()


def _unflag(flag):
    async def sleep(_):
        flag.unlink()

    return sleep


def test_ladder_process_matcher():
    from alpha_poke.eval.arena import is_ladder_argv

    assert is_ladder_argv([b"/x/.venv/bin/python3", b"scripts/ladder.py", b"--public"])
    assert is_ladder_argv([b"python", b"/home/u/alpha-poke-ladder/scripts/ladder.py"])
    assert not is_ladder_argv([b"/bin/bash", b"-c", b"grep scripts/ladder.py"])
    assert not is_ladder_argv([b"python", b"scripts/ladder_report.py"])
