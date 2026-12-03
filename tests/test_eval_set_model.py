"""scripts/eval_set_model.py (issue #56, phase 0): the belief's marginals are the sampler's own
(its draws' frequencies), the move inclusion probabilities those of a draw without replacement,
the metrics and the library's smoothing as documented."""

import collections
import random
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parents[1] / "scripts"))

import eval_set_model as E  # noqa: E402


def _exact_inclusion(w: list[float], r: int) -> list[float]:
    """Successive sampling, enumerated: P(key among r draws without replacement)."""
    out = [0.0] * len(w)

    def go(left: list[int], p: float, depth: int) -> None:
        if depth == r:
            return
        total = sum(w[i] for i in left)
        for i in left:
            q = p * w[i] / total
            out[i] += q
            go([j for j in left if j != i], q, depth + 1)

    go([i for i, x in enumerate(w) if x > 0], 1.0, 0)
    return out


def test_inclusion_is_successive_sampling():
    w = [5.0, 3.0, 1.0, 0.5, 0.01, 0.0]
    for r in (1, 2, 3):
        got = E.inclusion(np.array(w), r, np.random.default_rng(0), samples=20000)
        want = _exact_inclusion(w, r)
        assert abs(got.sum() - r) < 0.02
        for g, x in zip(got, want, strict=True):
            assert abs(g - x) < 0.01 and (x == 0 or abs(g / x - 1) < 0.1), (r, got, want)
    # (no more keys than draws: all of the positive ones)
    assert list(E.inclusion(np.array([1.0, 0.0, 2.0]), 3, np.random.default_rng(0))) == [1, 0, 1]


NAMES = ("kyurem", "slowkinggalar", "greattusk", "kingambit", "ironvaliant", "dragapult")


def test_belief_marginals_are_the_sampler_frequencies():
    from alpha_poke.agents.belief_state import BeliefModel
    from alpha_poke.agents.engine_state import sample_set

    belief = BeliefModel.load()
    bp = E.BeliefPredictor(belief)
    names = tuple(belief.display(s) for s in NAMES)
    for q in (E.Query("a", "slowkinggalar", NAMES, ("sludgebomb",), None),
              E.Query("b", "greattusk", NAMES, (), "boosterenergy")):  # fmt: skip
        mon = bp.mon(q)
        moves, item, tera = E.belief_marginals(belief, mon, names, np.random.default_rng(0))
        n = 4000
        cm, ci, ct = collections.Counter(), collections.Counter(), collections.Counter()
        for j in range(n):
            s = sample_set(belief, mon, names, random.Random(j), E.MOVE_BETA)
            cm.update(m for m in s.moves if m not in q.moves)
            ci[s.item] += 1
            ct[s.tera] += 1
        assert abs(sum(moves.values()) - (4 - len(q.moves))) < 0.05
        for got, freq in ((moves, cm), (tera, ct)) + (((item, ci),) if item else ()):
            for key in set(got) | set(freq):
                assert abs(got.get(key, 0.0) - freq[key] / n) < 0.035, (q.sid, key)
        assert item is None or q.item is None


def test_score_of_the_truth_itself():
    truth = E.Truth(frozenset({"a", "b", "c", "d"}), "leftovers", "water")
    q = E.Query("x", "s", ("s",), ("a",), None)
    world = E.World(("a", "b", "c", "d"), "leftovers", "water")
    pred = E.Prediction({"b": 1.0, "c": 1.0, "d": 1.0}, {"leftovers": 1.0}, {"water": 1.0},
                        [world] * 32)  # fmt: skip
    s = E.score(q, truth, pred)
    assert s["mv_share"] == 1 and s["mv_none"] == 0 and s["mv_nll"] == 0 and s["mv_set"] == 1
    assert s["item_top1"] == 1 and s["item_none"] == 0 and s["tera_share"] == 1
    # half the worlds miss "d": share 5/6, none 0; a move at 0: the floor
    other = E.World(("a", "b", "c", "e"), "choicescarf", "fire")
    pred = E.Prediction({"b": 1.0, "c": 1.0, "d": 0.0}, {"leftovers": 1.0}, {"water": 1.0},
                        [world, other] * 16)  # fmt: skip
    s = E.score(q, truth, pred)
    assert abs(s["mv_share"] - 5 / 6) < 1e-9 and s["mv_none"] == 0 and s["item_share"] == 0.5
    assert abs(s["mv_nll"] - (-np.log(E.NLL_FLOOR)) / 3) < 1e-9


class _Base(E.Predictor):
    def predict(self, q, n, seed):
        w = E.World(("x", "y", "z", "w"), "leftovers", "fire")
        return E.Prediction({"y": 1.0, "z": 1.0, "w": 1.0}, {"leftovers": 1.0}, {"fire": 1.0},
                            [w] * n)  # fmt: skip


def test_library_smoothing_and_draws():
    sets = {"s": [("f1", E.Truth(frozenset({"x", "a", "b", "c"}), "choicescarf", "water")),
                  ("f2", E.Truth(frozenset({"x", "a", "b", "d"}), "choicescarf", "")),
                  ("f3", E.Truth(frozenset({"q", "a", "b", "d"}), "leftovers", "water"))]}  # fmt: skip
    q = E.Query("x", "s", ("s",), ("x",), None)
    lib = E.LibraryPredictor(_Base(), sets, alpha=2.0)
    p = lib.predict(q, 32, "seed")  # 2 sets match ("x"): z = 4, lambda 1/2
    assert p.moves == {"y": 0.5, "z": 0.5, "w": 0.5, "a": 0.5, "b": 0.5, "c": 0.25, "d": 0.25}
    assert p.item == {"leftovers": 0.5, "choicescarf": 0.5}
    assert p.tera == {"fire": 0.5, "water": 0.25}  # (a set without a tera type: none counted)
    assert {w.item for w in p.worlds} == {"leftovers", "choicescarf"}
    lib.leave_out = "f1"  # (split loo: the query's family left out)
    assert "c" not in lib.predict(q, 32, "seed").moves
    # the item revealed: only the sets with it
    p = E.LibraryPredictor(_Base(), sets, alpha=0.0).predict(
        E.Query("y", "s", ("s",), (), "leftovers"), 8, "s"
    )
    assert all(w.moves == ("a", "b", "d", "q") for w in p.worlds)


def test_fused_marginals_are_the_sampler_frequencies():
    """The live sampler with the belief's library switch on (engine_state._fused_set): its
    draws' frequencies are ``fused_marginals``' -- moves, item and tera, item hidden and shown,
    with 0 (moves alpha inf: item first), 2 and 3 moves revealed (moves first)."""
    from alpha_poke.agents import set_library
    from alpha_poke.agents.belief_state import BeliefModel
    from alpha_poke.agents.engine_state import sample_set
    from alpha_poke.agents.set_library import LibSet

    sets = {"dragapult": [
        LibSet(("dracometeor", "fireblast", "shadowball", "uturn"), "choicespecs", "", "fire"),
        LibSet(("dracometeor", "fireblast", "shadowball", "uturn"), "choicespecs", "", "fire"),
        LibSet(("dracometeor", "shadowball", "thunderbolt", "uturn"), "choicescarf", "", ""),
        LibSet(("dracometeor", "hex", "uturn", "willowisp"), "heavydutyboots", "", "fairy"),
        LibSet(("dragondance", "dragondarts", "phantomforce", "terablast"), "lifeorb", "",
               "ghost"),
    ]}  # fmt: skip
    belief = E.FusedPredictor(BeliefModel.load()).belief
    names = tuple(belief.display(s) for s in NAMES)
    set_library.use(sets)
    try:
        for q in (E.Query("a", "dragapult", NAMES, (), None),
                  E.Query("b", "dragapult", NAMES, ("dracometeor", "uturn"), None),
                  E.Query("c", "dragapult", NAMES, ("dracometeor", "shadowball", "uturn"), None),
                  E.Query("d", "dragapult", NAMES, ("uturn",), "choicespecs")):  # fmt: skip
            mon = E.BeliefPredictor(belief).mon(q)
            moves, item, tera = E.fused_marginals(belief, mon, names, np.random.default_rng(0))
            n = 4000
            cm, ci, ct = collections.Counter(), collections.Counter(), collections.Counter()
            for j in range(n):
                s = sample_set(belief, mon, names, random.Random(j), E.MOVE_BETA)
                cm.update(m for m in s.moves if m not in q.moves)
                ci[s.item] += 1
                ct[s.tera] += 1
            assert abs(sum(moves.values()) - (4 - len(q.moves))) < 0.05, q.qid
            assert abs(sum(tera.values()) - 1) < 1e-6 and (
                item is None or abs(sum(item.values()) - 1) < 1e-6
            )
            for got, freq in ((moves, cm), (tera, ct)) + (((item, ci),) if item else ()):
                for key in set(got) | set(freq):
                    assert abs(got.get(key, 0.0) - freq[key] / n) < 0.035, (q.qid, key)
    finally:
        set_library.use(None)
