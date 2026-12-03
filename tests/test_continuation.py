"""#58 T2 (alpha_poke.analysis.continuation): positions played on to the end in poke-engine."""

import random
from pathlib import Path

import pytest

pe = pytest.importorskip("poke_engine")
pq = pytest.importorskip("pyarrow.parquet")

from alpha_poke.analysis import continuation as C  # noqa: E402

DATA = Path(__file__).resolve().parent / "fixtures" / "positions_v75.parquet"


def _rows():
    cols = ["state", "reveal", "rating_own", "rating_opp", "turn", "history"]
    for r in pq.ParquetFile(DATA).read_row_group(0, columns=cols).to_pylist():
        yield r, (list(r["reveal"]), (r["rating_own"], r["rating_opp"]), r["turn"], r["history"])


def test_swaps_and_engine_moves():
    r, ctx = next(_rows())
    s = r["state"]
    assert C.swap(C.swap(s)) == s and C.swap(s) != s
    a, b = pe.State.from_string(s), pe.State.from_string(C.swap(s))
    assert [p.id for p in a.side_one.pokemon] == [p.id for p in b.side_two.pokemon]
    c = C.swap_context(ctx)
    assert c[0] == ctx[0][6:12] + ctx[0][:6] and c[1] == ctx[1][::-1] and C.swap_context(c) == ctx
    # (2026-11-12 review) side two's history: each step's sides exchanged, and its heals
    h = "m:ZAMAZENTA:BODYPRESS/s:GARGANACL:CORVIKNIGHT;p::/d::;m:BLISSEY:SOFTBOILED/m:CLODSIRE:TOXIC/50,0,0,6"
    assert C.swap_history(h) == ("s:GARGANACL:CORVIKNIGHT/m:ZAMAZENTA:BODYPRESS;d::/p::;"
                                 "m:CLODSIRE:TOXIC/m:BLISSEY:SOFTBOILED/0,6,50,0")  # fmt: skip
    assert C.swap_history(C.swap_history(h)) == h
    if ctx[3]:
        assert c[3] == C.swap_history(ctx[3]) and c[3] != ctx[3]


class _Forced:
    """Records what it was asked; plays the first option."""

    def __init__(self):
        self.seen = []

    def choose(self, state, ctx, options, rng):
        self.seen.append((state, ctx[2], options))
        return options[0]


def test_positions_are_played_to_the_end_alike_for_a_seed():
    n = 0
    for r, ctx in _rows():
        out = [C.play_out(r["state"], ctx, (None, None), C.FirstOption(), C.FirstOption(),
                          random.Random(3)) for _ in range(2)]  # fmt: skip
        assert out[0] == out[1] and out[0][0] in (0.0, 0.5, 1.0) and out[0][1] <= C.TURN_CAP
        n += 1
    assert n >= 40


def test_the_first_turn_forced_then_the_policies_with_their_own_view():
    r, ctx = next(x for x in _rows() if len(pe.options(pe.State.from_string(x[0]["state"]))[0]) > 2)
    o1, _ = pe.options(pe.State.from_string(r["state"]))
    ours, theirs = _Forced(), _Forced()
    C.play_out(r["state"], ctx, (o1[-1], None), ours, theirs, random.Random(0), turn_cap=3)
    assert len(ours.seen) <= 2 and len(theirs.seen) <= 3  # (our first turn forced)
    state0, turn0, _ = theirs.seen[0]
    assert state0 == C.swap(r["state"]) and turn0 == ctx[2]


def _norm(step: str) -> list:
    """A history step's actions as the network reads them (kind, actor, target; "p" / "d")."""
    return [a.split(":")[:3] if a[:1] in "mts" and a else a[:1] for a in step.split("/")[:2]]


def test_the_context_advances_as_the_search_s_tree_advances_it():
    """(2026-11-12 review) each step: one history step more (kept to the last 8), the reveal bits
    only gained, the turn counted once the turn is over (a faint's switch is no new turn); the
    step recorded is one the tree records for that joint action (alpha_search.tree_steps)."""
    alpha_search = pytest.importorskip("alpha_search")
    checked = 0
    for r, ctx in list(_rows())[:25]:
        here, c = r["state"], ctx
        rng = random.Random(1)
        for _ in range(12):
            s = pe.State.from_string(here)
            if C.outcome(s) is not None:
                break
            o1, o2 = pe.options(s)
            m1, m2 = rng.choice(o1), rng.choice(o2)
            nxt, c2 = alpha_search.play_step(here, m1, m2, rng.random(), c)
            steps = [x for x in c2[3].split(";") if x]
            before = [x for x in c[3].split(";") if x]
            assert len(steps) == min(8, len(before) + 1)
            kept = before[len(before) + 1 - len(steps) :]
            assert [_norm(x) for x in steps[:-1]] == [_norm(x) for x in kept]
            assert all(b | a == b for a, b in zip(c[0], c2[0], strict=True))  # (bits only gained)
            assert c2[2] in (c[2], c[2] + 1)
            slots1 = alpha_search.slot_names([here])[0]
            slots2 = alpha_search.slot_names([C.swap(here)])[0]
            if m1 in slots1 and m2 in slots2:
                tree, log = alpha_search.tree_steps(
                    here, slots1.index(m1), slots2.index(m2), steps[-1]
                )
                structural = lambda a: a[:6]  # noqa: E731 (kind, tera, actor, target, prevented, fainted first)
                assert any((structural(t1), structural(t2)) == (structural(log[0]), structural(log[1]))
                           for _, t1, t2, _, _ in tree), (m1, m2, steps[-1])  # fmt: skip
                checked += 1
            here, c = nxt, (list(c2[0]), tuple(c2[1]), c2[2], c2[3])
    assert checked >= 50
