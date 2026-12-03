"""A batch's way to the network (issue #15, 2026-11-03: fewer copies, the same rows): collect_many's
batch is the searches' own batches in order, at any number of threads, and on the GPU the staged
path gives what the plain one gives."""

from pathlib import Path

import numpy as np
import pytest

alpha_search = pytest.importorskip("alpha_search")
pq = pytest.importorskip("pyarrow.parquet")
torch = pytest.importorskip("torch")

FIXTURES = Path(__file__).resolve().parent / "fixtures"
MODEL = FIXTURES / "tiny_net"
DATA = FIXTURES / "positions_v75.parquet"
COLUMNS = ("sparse", "dense", "global", "mask", "hsparse", "hdense", "ent2", "glob2", "ent3",
           "glob3", "ent4", "post", "reveal", "turn", "rating", "eval")  # fmt: skip
DTYPES = {"sparse": np.int32, "hsparse": np.int32, "turn": np.int32, "rating": np.int32,
          "mask": np.uint8, "reveal": np.uint8}  # fmt: skip


def _searches(n: int, full: bool = False) -> list:
    rows = pq.read_table(DATA, columns=["state", "reveal", "rating_own", "rating_opp", "turn",
                                        "history"]).to_pylist()  # fmt: skip
    out = []
    for i, r in enumerate(rows[:n]):
        ctx = (list(r["reveal"]), (r["rating_own"], r["rating_opp"]), r["turn"], r["history"])
        out.append(alpha_search.BatchSearch([r["state"]] * 4, [ctx] * 4, seed=i, threads=1, vl=1,
                                            full=full))  # fmt: skip
    return out


@pytest.mark.parametrize("threads", [1, 2, 5])
@pytest.mark.parametrize("full", [False, True])
def test_collect_many_is_the_searches_batches_in_order(threads, full):
    alone = [s.collect(8) for s in _searches(9, full)]
    batch, rows, failed = alpha_search.collect_many(_searches(9, full), 8, threads)
    assert not any(failed) and rows == [b["rows"] for b in alone]
    assert batch["rows"] == sum(rows) > 0
    for c in COLUMNS:
        assert batch[c] == b"".join(b[c] for b in alone), c


def test_the_bytes_are_the_numbers_little_endian():
    b = _searches(1)[0].collect(8)
    n = b["rows"]
    turn = np.frombuffer(b["turn"], np.dtype(DTYPES["turn"]).newbyteorder("<"))
    assert len(turn) == n and (turn >= 0).all()
    assert len(b["sparse"]) % 4 == 0 and len(b["dense"]) % 4 == 0


@pytest.mark.skipif(not torch.cuda.is_available(), reason="the staged path is the GPU's")
def test_the_staged_path_gives_what_the_plain_path_gives():
    from alpha_poke.agents.gpu_net import GpuNet

    batch, _, _ = alpha_search.collect_many(_searches(9), 8, 2)
    staged = GpuNet(str(MODEL), dtype="fp32")
    assert staged.use_graphs
    v, lg, tr = staged.result(staged.launch(batch))
    v2, lg2, tr2 = GpuNet(str(MODEL), dtype="fp32", graphs=False)(batch)
    assert np.allclose(v, v2, atol=1e-5) and (tr is None) == (tr2 is None)
    finite = np.isfinite(lg2)
    assert (np.isfinite(lg) == finite).all() and np.allclose(lg[finite], lg2[finite], atol=1e-5)
