"""agents/setmodel_belief (issue #56, phase 2): the masked set model's pools as the search's
opposing sets, on a belief with ``setmodel`` (off by default). The module alone, with fake
pools (no model, no battle): the consistency filters, the evidence's pick, the empty pool's
fallback, the cache; then a few draws through engine_state.sample_set (a fake predictor and a
tiny random SetModel saved to tmp_path)."""

import random

import pytest

from alpha_poke.agents import setmodel_belief as SB

STATUS = {"toxic", "recover", "nastyplot", "stealthrock"}


def _choose(draws, rng=None, **kw):
    args = {"revealed": [], "item": None, "tera": None, "ruled_out": (), "u": None,
            "is_status": lambda m: m in STATUS, "is_move": lambda m: m != "fakemove",
            "fill": lambda moves, it: moves + ["filler"] * (4 - len(moves))}  # fmt: skip
    args.update(kw)
    return SB.choose(draws, rng or random.Random(0), **args)


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    SB.set_predictor(lambda qs: [None] * len(qs))
    monkeypatch.setattr(SB, "BELIEF_MIX", 0.0)  # (the pool alone; the floor: its own test)
    monkeypatch.delenv("ALPHA_SETMODEL_MIX", raising=False)
    yield
    SB.set_predictor(None)


def test_filters_ruled_out_items_and_assault_vest_with_a_status_move():
    draws = [(("a", "b", "c", "toxic"), "assaultvest", "water"),
             (("a", "b", "c", "d"), "choicescarf", "fire"),
             (("a", "b", "c", "d"), "leftovers", "water")]  # fmt: skip
    seen = {_choose(draws, random.Random(j), ruled_out=("choicescarf",))[1] for j in range(50)}
    assert seen == {"leftovers"}
    # a status move shown: no Assault Vest even in a draw without one
    av = [(("a", "b", "c", "d"), "assaultvest", "water")] + draws[2:]
    seen = {_choose(av, random.Random(j), revealed=["recover"])[1] for j in range(50)}
    assert seen == {"leftovers"}
    # a known item: every draw (the query was given it)
    assert _choose(draws[:1], item="assaultvest")[1] == "assaultvest"


def test_tera_known_prefers_its_draws_and_sets_it_otherwise():
    draws = [(("a", "b", "c", "d"), "leftovers", "water"),
             (("e", "f", "g", "h"), "lifeorb", "fire")]  # fmt: skip
    outs = [_choose(draws, random.Random(j), tera="fire") for j in range(30)]
    assert {o[0][0] for o in outs} == {"e"} and {o[2] for o in outs} == {"fire"}
    out = _choose(draws, tera="steel")
    assert out[2] == "steel"


def test_moves_keep_the_revealed_drop_unknown_and_fill():
    draws = [(("x", "fakemove", "b", "c"), "leftovers", "water")]
    moves, *_ = _choose(draws, revealed=["x", "q"])
    assert moves[:2] == ["x", "q"] and "fakemove" not in moves and len(moves) == 4
    moves, *_ = _choose([(("a", "fakemove", "toxic", "b"), "x", "w")], item="assaultvest")
    assert moves == ["a", "b", "filler", "filler"]  # (no status move with an Assault Vest)


def test_empty_or_inconsistent_pool_falls_back():
    assert _choose([]) is None and _choose(None) is None
    draws = [(("a", "b", "c", "d"), "choicescarf", "fire")]
    assert _choose(draws, ruled_out=("choicescarf",)) is None


def test_evidence_picks_the_item_with_the_pools_prior_then_a_draw_with_it():
    draws = [(("a", "b", "c", "d"), "leftovers", "water")] * 3 + [
        (("e", "f", "g", "h"), "choicespecs", "fairy")]  # fmt: skip
    priors = []

    def evidence(prior):
        priors.append(prior)
        return ("choicespecs", "infiltrator", "SPREAD") if prior is not None else None

    out = _choose(draws, evidence=evidence)
    assert priors[0] == {"leftovers": 0.75, "choicespecs": 0.25}
    assert out == (["e", "f", "g", "h"], "choicespecs", "fairy", "infiltrator", "SPREAD")
    # the item fixed: evidence(None) gives the ability and spread, the item stays
    out = _choose(draws[:1], item="leftovers", evidence=lambda p: (None, "ab", "SP"))
    assert out[1] == "leftovers" and out[3:] == ("ab", "SP")
    # the move order's Choice Scarf: a draw with it when there is one
    sc = draws + [(("s", "t", "u", "v"), "choicescarf", "dark")]
    out = _choose(sc, rng=random.Random(1), order=lambda it: ("SP", "choicescarf"))
    assert out[1] == "choicescarf" and out[0] == ["s", "t", "u", "v"] and out[4] == "SP"


def test_stratified_quantile_takes_items_by_frequency():
    draws = [(("a",), "leftovers", "w")] * 3 + [(("b",), "choicescarf", "w")]
    assert _choose(draws, u=0.1)[1] == "leftovers" and _choose(draws, u=0.9)[1] == "choicescarf"


def test_cache_batches_and_hits():
    calls = []

    def fake(qs):
        calls.append(list(qs))
        return [[(("a", "b", "c", "d"), "leftovers", "water")] for _ in qs]

    SB.set_predictor(fake)
    names = ("Great Tusk", "Zamazenta-*", "Kingambit")
    keys = [SB.query(n, names, ["b", "a"], None) for n in names]
    assert keys[1][0] == "zamazenta" and keys[0][2] == ("a", "b")
    SB.prefetch(keys)
    assert len(calls) == 1 and len(calls[0]) == 3
    for k in keys:
        assert SB.pool(k)[0][1] == "leftovers"
    SB.prefetch(keys)
    assert len(calls) == 1 and SB.STATS["hits"] == 3 and SB.STATS["misses"] == 0
    SB.pool(SB.query("Great Tusk", names, ["c"], None))  # (a miss: predicted alone)
    assert len(calls) == 2 and SB.STATS["misses"] == 1


# ---------------------------------------------------------------------------------------------
# through engine_state.sample_set

NAMES = ("Kyurem", "Slowking-Galar", "Great Tusk", "Kingambit", "Iron Valiant", "Dragapult")


@pytest.fixture(scope="module")
def belief():
    from alpha_poke.agents.belief_state import BeliefModel

    return BeliefModel.load()


def _mon(species, *moves, item=None):
    from poke_env.battle import Pokemon

    mon = Pokemon(species=species, gen=9)
    for m in moves:
        mon._add_move(m)
    if item is not None:
        mon.item = item
    return mon


def _on(belief):
    import copy

    b = copy.copy(belief)
    b.setmodel = True
    return b


def _key(s):
    return (s.moves, s.item, s.ability, s.tera, s.stats, s.nature, s.evs, s.forme)


def test_sample_set_on_draws_from_the_pool_and_falls_back_when_empty(belief):
    from alpha_poke.agents.engine_state import sample_set

    pools = {"dragapult": [(("dracometeor", "shadowball", "uturn", "flamethrower"),
                            "choicespecs", "ghost")]}  # fmt: skip
    SB.set_predictor(lambda qs: [pools.get(q[0]) for q in qs])
    on = _on(belief)
    s = sample_set(on, _mon("dragapult", "shadowball"), NAMES, random.Random(0), 1.0)
    assert s.item == "choicespecs" and s.tera == "ghost"
    assert s.moves[0] == "shadowball" and set(s.moves) == {"dracometeor", "shadowball", "uturn",
                                                         "flamethrower"}  # fmt: skip
    # the log rules Specs out: the belief's own draw, exactly as with the switch off
    for j in range(20):
        a = sample_set(on, _mon("dragapult"), NAMES, random.Random(j), 1.0,
                       no_items=("choicespecs",))  # fmt: skip
        b = sample_set(belief, _mon("dragapult"), NAMES, random.Random(j), 1.0,
                       no_items=("choicespecs",))  # fmt: skip
        assert _key(a) == _key(b)
    # no pool (a species the model lacks): the belief's
    a = sample_set(on, _mon("kingambit"), NAMES, random.Random(3), 1.0)
    assert _key(a) == _key(sample_set(belief, _mon("kingambit"), NAMES, random.Random(3), 1.0))


def test_switch_off_never_reads_the_model(belief):
    from alpha_poke.agents.engine_state import sample_set

    def boom(qs):
        raise AssertionError("the set model read with the switch off")

    SB.set_predictor(boom)
    for j in range(20):
        sample_set(belief, _mon("dragapult", "shadowball"), NAMES, random.Random(j), 1.0)


def test_a_tiny_checkpoint_end_to_end(belief, tmp_path, monkeypatch):
    """A random SetModel saved and loaded by the module (cpu): the drawn sets are legal and keep
    the revealed move and item."""
    pytest.importorskip("torch")
    from alpha_poke.agents.engine_state import sample_set
    from alpha_poke.belief import setmodel as S

    side = [["dragapult", ["dracometeor", "shadowball", "uturn", "flamethrower"], "choicespecs",
             "infiltrator", "ghost", 5, 2],
            ["kingambit", ["suckerpunch", "kowtowcleave", "ironhead", "swordsdance"], "leftovers",
             "supremeoverlord", "dark", 5, 2]]  # fmt: skip
    vocab = S.Vocab.build([side], [], min_count=1)
    path = tmp_path / "tiny.pt"
    S.SetModel(vocab, d=16, layers=1, heads=2).save(path)
    monkeypatch.setenv("ALPHA_SETMODEL", str(path))
    monkeypatch.setenv("ALPHA_SETMODEL_DEVICE", "cpu")
    SB.set_predictor(None)
    on = _on(belief)
    for j in range(5):
        s = sample_set(on, _mon("kingambit", "suckerpunch", item="leftovers"), NAMES,
                       random.Random(j), 1.0)  # fmt: skip
        assert s.item == "leftovers" and "suckerpunch" in s.moves and len(set(s.moves)) == 4
    assert SB.STATS["calls"] == 1 and SB.STATS["hits"] == 4
    SB.set_predictor(None)


def test_a_known_tera_type_is_in_the_query(belief):
    """2026-11-11: a terastallized Zarude's pool was drawn without its tera type and filtered
    after -- every world lost its Knock Off. The known tera type (terastallized, or a past game's
    set) now goes into the model's query: the moves are drawn given it."""
    from alpha_poke.agents.engine_state import KnownSet, sample_set

    seen = []

    def fake(qs):
        seen.extend(qs)
        return [[(("dracometeor", "shadowball", "uturn", "flamethrower"), "choicespecs", q[4] or "ghost")]
                for q in qs]  # fmt: skip

    SB.set_predictor(fake)
    s = sample_set(_on(belief), _mon("dragapult"), NAMES, random.Random(0), 1.0,
                   known=KnownSet(moves=[], tera="fairy"))  # fmt: skip
    assert seen and seen[-1][4] == "fairy" and s.tera == "fairy"
    assert SB.query("Dragapult", NAMES, [], None, "fairy")[4] == "fairy"


def test_the_belief_floor_takes_its_share_of_the_worlds(belief, monkeypatch):
    """BELIEF_MIX of the worlds are the belief's own draw (a set the belief finds common is
    never in none of the worlds); the rest the pool's."""
    from alpha_poke.agents.engine_state import sample_set

    SB.set_predictor(lambda qs: [[(("splash", "shadowball", "uturn", "flamethrower"), "choicespecs",
                                   "ghost")] for _ in qs])  # fmt: skip
    monkeypatch.setattr(SB, "BELIEF_MIX", 0.25)
    on = _on(belief)
    draws = [sample_set(on, _mon("dragapult"), NAMES, random.Random(j), 1.0) for j in range(800)]
    share = sum("splash" not in s.moves for s in draws) / len(draws)
    assert abs(share - 0.25) < 0.05
    monkeypatch.setenv("ALPHA_SETMODEL_MIX", "0")
    assert SB.belief_mix() == 0.0


def test_the_model_draws_given_a_known_tera_type(tmp_path):
    pytest.importorskip("torch")
    from alpha_poke.belief import setmodel as S

    side = [["dragapult", ["dracometeor", "shadowball", "uturn", "flamethrower"], "choicespecs",
             "infiltrator", "ghost", 5, 2],
            ["kingambit", ["suckerpunch", "kowtowcleave", "ironhead", "swordsdance"], "leftovers",
             "supremeoverlord", "dark", 5, 2]]  # fmt: skip
    vocab = S.Vocab.build([side], [], min_count=1)
    m = S.SetModel(vocab, d=16, layers=1, heads=2)
    out = m.predict([("dragapult", ["dragapult", "kingambit"], ["uturn"], None, "dark"),
                     ("dragapult", ["dragapult", "kingambit"], ["uturn"], None)], n_worlds=16,
                    n_draws=16)  # fmt: skip
    assert {w[2] for w in out[0]["worlds"]} == {"dark"}
    assert all("uturn" in w[0] for w in out[0]["worlds"] + out[1]["worlds"])
