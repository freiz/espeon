"""scripts/paper/holm.py: Holm's step-down adjustment."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "paper"))

import holm as hm  # noqa: E402


def test_holm_steps_down_and_stays_monotone():
    adj = hm.holm({"a": 0.01, "b": 0.04, "c": 0.03})
    assert adj["a"] == 0.03 and adj["c"] == 0.06 and adj["b"] == 0.06


def test_an_unfinished_comparison_is_not_rejected_and_counts_in_the_family():
    adj = hm.holm({"a": 0.02, "b": None})
    assert adj["a"] == 0.04 and adj["b"] is None
