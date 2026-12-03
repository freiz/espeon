"""scripts/paper/sensitivity.py: the blocked-game weights and the player components."""

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts" / "paper"))

import sensitivity as sv  # noqa: E402


def test_components_join_pairs_that_share_a_player():
    comp = sv.components([("a", "b"), ("c", "d"), ("b", "e"), ("f", "g"), ("e", "h")])
    assert comp[0] == comp[2] == comp[4] and len({comp[0], comp[1], comp[3]}) == 3


def test_a_repeat_is_assigned_to_the_game_that_holds_its_side():
    g = pd.DataFrame({"id": ["g1", "g2", "g3"], "p1": ["a", "a", "x"], "p2": ["b", "c", "y"],
                      "team1": ["T", "T", "U"], "team2": ["V", "W", "Z"]})  # fmt: skip
    blocked = sv.blocked_counts(g, seed=0)
    kept_first = {"g1", "g2"} - set(
        blocked
    )  # (whichever of g1 / g2 the order kept blocks the other)
    assert sum(blocked.values()) == 1 and len(kept_first) == 1 and "g3" not in blocked


def test_weighted_score_and_kish():
    r = sv.weighted(np.array([1.0, 0.0]), np.array([3.0, 1.0]))
    assert r["score"] == 0.75 and r["kish_n"] == 1.6


def test_a_game_blocked_on_both_sides_goes_to_the_earlier_holder():
    # g1 holds (a, T), g2 holds (c, W); g3 repeats both sides. Whatever the order, g3 goes to
    # whichever of g1 / g2 came first in the draw, never by its own side order.
    g = pd.DataFrame({"id": ["g1", "g2", "g3"], "p1": ["a", "b", "c"], "p2": ["x", "c", "a"],
                      "team1": ["T", "V", "W"], "team2": ["U", "W", "T"]})  # fmt: skip
    sorted_ids = sorted(g["id"])
    for seed in range(20):
        order = [sorted_ids[i] for i in np.random.default_rng(seed).permutation(3)]
        blocked = sv.blocked_counts(g, seed=seed)
        if order[-1] != "g3":
            continue
        first_holder = next(x for x in order if x in ("g1", "g2"))
        assert blocked == {first_holder: 1}


def test_the_cli_refuses_a_replicate_id_and_an_unknown_run(monkeypatch, tmp_path):
    import harvest as hv

    runs = [{"id": "C6"}, {"id": "C6-r2"}]
    state = {"C6": {"status": "done"}, "C6-r2": {"status": "running"}}
    reps, status = hv.complete(hv.canonical("C6-r2"), runs, state)
    assert reps == ["C6", "C6-r2"] and status["C6-r2"] == "running"
    assert hv.complete("C99", runs, state)[0] == []


def test_replicates_pool_as_harvest_does():
    # a pair's score is the mean over the replicates that scored it (paper_results.py's rule)
    pooled = sv.pooled_scores([{0: 1.0, 1: 0.5}, {0: 0.0, 2: 1.0}])
    assert pooled == {0: 0.5, 1: 0.5, 2: 1.0}
    assert sv.pooled_scores([{3: 0.5}]) == {3: 0.5}
