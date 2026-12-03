"""scripts/paper/manual_checks.py: a check changes its game's last attempt only."""

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("mc", ROOT / "scripts" / "paper" / "manual_checks.py")
mc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mc)


def test_a_check_reclassifies_the_last_attempt_and_keeps_the_harness_class():
    rows = [{"pair": 35, "game": 0, "end": "infra"}, {"pair": 35, "game": 1, "end": "natural", "a_won": False},
            {"pair": 35, "game": 0, "end": "infra"}]  # fmt: skip
    out, n = mc.apply(
        rows, [{"pair": 35, "game": 0, "end": "agent", "agent_failure": "b", "reason": "x"}]
    )
    assert n == 1 and out[0] == rows[0] and out[1] == rows[1]
    assert (
        out[2]["end"] == "agent"
        and out[2]["agent_failure"] == "b"
        and out[2]["end_harness"] == "infra"
    )
    assert rows[2]["end"] == "infra"  # (the input untouched)


def test_a_check_without_its_game_is_an_error():
    with pytest.raises(SystemExit):
        mc.apply(
            [{"pair": 1, "game": 0, "end": "infra"}],
            [{"pair": 2, "game": 0, "end": "agent", "agent_failure": "b", "reason": "x"}],
        )
