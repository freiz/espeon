"""alpha_poke.belief.setmodel (issue #56, phase 1): the masks (revealed values only as targets,
HIDDEN elsewhere), the losses' legality guard, and the draws (coherent, legal, the revealed
values kept; the moves' marginals the sampler's own: they sum to the free slots and match the
draws' frequencies)."""

import collections

import numpy as np
import pytest

torch = pytest.importorskip("torch")

from alpha_poke.belief import setmodel as S  # noqa: E402

# (species, revealed moves, item, ability, tera, move actions, switch-ins)
SIDE = [
    ["greattusk", ["rapidspin", "headlongrush"], "boosterenergy", "protosynthesis", "", 5, 2],
    ["gholdengo", ["makeitrain", "shadowball", "nastyplot", "recover"], "", "goodasgold",
     "fairy", 9, 3],
    ["kingambit", [], "", "", "", 0, 0],
]  # fmt: skip


class _Rev:
    def p(self, attr, value, ins):
        return 0.5

    def p_move(self, sid, move, acts):
        return 0.25


class _Set:
    moves = frozenset({"earthquake", "knockoff", "icespinner", "bulkup", "closecombat",
                       "stealthrock"})  # fmt: skip
    item, tera = "leftovers", "steel"


def _vocab():
    return S.Vocab.build([SIDE], [{"greattusk": _Set()}], min_count=1)


def test_encode_and_batch_masks():
    v = _vocab()
    d = S.encode_replays([SIDE], v, _Rev())
    assert (d.mv[0, 0] > 0).sum() == 2 and (d.mv[0, 2] > 0).sum() == 0
    assert d.mvw[0, 0, 0] == 4.0 and d.itw[0, 0] == 2.0 and d.it[0, 1] == 0  # (not revealed)
    rng = np.random.default_rng(0)
    for _ in range(50):
        b = S.make_batch(d, rng)
        tok = b["tok"][0]
        # a revealed move is either an input or a target, never both; unrevealed: no target
        for j in range(3):
            inp = {x for x in tok[j, 4:] if x > S.HIDDEN}
            tg = {x for x in b["mv_tg"][0, j] if x > 0}
            assert not inp & tg and inp | tg == {x for x in d.mv[0, j] if x > 0}
            assert (tok[j, 4:] == S.HIDDEN).sum() == 4 - len(inp)
        assert b["it_tg"][0, 1] == 0 and tok[1, 1] == S.HIDDEN  # the hidden item: no label
        assert (tok[3:] == S.PAD).all()


def test_predict_draws_are_coherent_and_marginals_are_the_samplers():
    from alpha_poke.belief.priors import legal_moves

    torch.manual_seed(0)
    v = _vocab()
    m = S.SetModel(v, d=32, layers=1, heads=2)
    d = S.encode_replays([SIDE], v, _Rev())
    b = S._to(S.make_batch(d, np.random.default_rng(0)), "cpu")
    ls = m.losses(b)
    assert all(torch.isfinite(s) for s, _ in ls.values())
    q = ("greattusk", ("greattusk", "gholdengo", "kingambit"), ("rapidspin",), None)
    out = m.predict([q], n_worlds=400, n_draws=400, seed=1)[0]
    legal = legal_moves("greattusk")
    assert abs(sum(out["moves"].values()) - 3) < 1e-4 and "rapidspin" not in out["moves"]
    assert abs(sum(out["item"].values()) - 1) < 1e-4
    freq = collections.Counter()
    for moves, item, tera in out["worlds"]:
        assert len(set(moves)) == 4 and "rapidspin" in moves and set(moves) <= legal
        assert item in out["item"] and tera in out["tera"]
        freq.update(x for x in moves if x != "rapidspin")
    for mv, p in out["moves"].items():
        assert abs(freq[mv] / 400 - p) < 0.06, mv
    # a revealed item is kept in every world
    out = m.predict([q[:3] + ("choicescarf",)], n_worlds=8, seed=2)[0]
    assert out["item"] is None and all(w[1] == "choicescarf" for w in out["worlds"])
