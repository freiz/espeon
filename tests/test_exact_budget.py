"""The determinized trees' exact budget (2026-11-13, the user's decision for the paper's C6 / E5):
BatchSearch's ``limit`` stops every tree at exactly its iterations (the batcher's 8-leaf rounds
went past them: 32 x 50 ended at ~1,950); without it the search is unchanged, draw for draw."""

import queue
from concurrent.futures import Future
from pathlib import Path

import pytest

alpha_search = pytest.importorskip("alpha_search")
pq = pytest.importorskip("pyarrow.parquet")

FIXTURES = Path(__file__).resolve().parent / "fixtures"
MODEL = FIXTURES / "tiny_net"
DATA = FIXTURES / "positions_v75.parquet"


def _rows(n: int = 3) -> list:
    t = pq.ParquetFile(DATA).read_row_group(0, columns=["state", "reveal", "rating_own",
                                                       "rating_opp", "turn", "history"])  # fmt: skip
    return [r for r in t.to_pylist() if r["turn"] > 2][:n]


def _search(row, target: int, seed: int, **kw):
    """The batcher's loop on the CPU network: 8-leaf rounds until ``target`` iterations."""
    ctx = (list(row["reveal"]), (row["rating_own"], row["rating_opp"]), row["turn"], row["history"])
    bs = alpha_search.BatchSearch([row["state"]], [ctx], seed=seed, threads=1, **kw)
    stuck = 0
    while bs.stats()[0] < target and stuck < 50:
        before = bs.stats()[0]
        b = bs.collect(8)
        if b["rows"]:
            bs.apply(*bs.evaluate_cpu(str(MODEL)))
        stuck = stuck + 1 if bs.stats()[0] == before else 0
    return bs.stats()[0], bs.record()


# (targets the 8-leaf rounds do not end on: 200 was one too while the fixture's positions made
# rounds of other sizes -- the human data's; on the positions of our evaluation games the rounds
# are all 8 leaves, the old way stops at 200 exactly and needs no limit there)
@pytest.mark.parametrize("target", [50, 204])
def test_a_limited_tree_stops_at_exactly_its_iterations(target):
    over = 0
    for i, row in enumerate(_rows()):
        n, _ = _search(row, target, seed=i, limit=target)
        assert n == target
        m, _ = _search(row, target, seed=i)
        over += m - target
    assert over > 0  # (the old way passes the target: what the limit fixes)


def test_no_limit_is_the_search_as_before():
    """limit=None (the reference's one tree) and no argument: the same search, visit for visit."""
    for i, row in enumerate(_rows()):
        a = _search(row, 200, seed=7 + i)
        b = _search(row, 200, seed=7 + i, limit=None)
        assert a[0] == b[0] and a[1]["visits"] == b[1]["visits"] and a[1]["mean"] == b[1]["mean"]


def test_the_batcher_passes_the_limit_only_for_exact_searches(monkeypatch):
    from alpha_poke.selfplay import batcher as B

    seen = []
    monkeypatch.setattr(B.alpha_search, "BatchSearch", lambda *a, **kw: seen.append(kw) or object())
    bt = B.Batcher.__new__(B.Batcher)
    bt.queue, bt.ml, bt.full, bt.root_rm = queue.SimpleQueue(), (0.0, 0.0, 0.0, False), False, 0.0
    for exact in (False, True):
        bt.queue.put((["s"], [None], 50, 1, (0.0, 10.0), None, exact, Future()))
    active: list = []
    bt._intake(active, block=False)
    assert "limit" not in seen[0] and seen[1]["limit"] == 50 and len(active) == 2
