"""The protocol acceptance (scripts/paper/paper_acceptance.py): a replicate run (<id>-r<k>) must equal
its base run apart from its id and note (2026-11-14), and the registered runs do."""

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "paper_acceptance", ROOT / "scripts" / "paper" / "paper_acceptance.py"
)
pa = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(pa)


def run(rid, **kw):
    return {"id": rid, "kind": "eval_pairs", "pairs": 300, "args": ["g_ma", "p_mb"], "env": {"X": "1"},
            "hold": None, "_note": "base"} | kw  # fmt: skip


def test_replicates_equal_their_base():
    runs = [run("C5"), run("C5-r2", _note="replicate 2"), run("C6"), run("C6-r2")]
    assert pa.replicate_mismatches(runs) == {}


def test_a_replicate_that_differs_is_named_with_its_fields():
    runs = [run("C7"), run("C7-r2", env={"X": "2"}), run("C7-r3", pairs=150, args=["g_ma", "g_mb"])]
    assert pa.replicate_mismatches(runs) == {"C7-r2": ["env"], "C7-r3": ["args", "pairs"]}


def test_a_replicate_without_its_base():
    assert pa.replicate_mismatches([run("C8-r2")]) == {"C8-r2": ["no base run C8"]}


def test_the_registered_replicates_equal_their_base_runs():
    cfg = json.loads((ROOT / "scripts" / "paper" / "paper_runs.json").read_text(encoding="utf-8"))
    assert pa.replicate_mismatches(cfg["runs"]) == {}


def test_an_extension_equals_its_base_apart_from_pairs_and_hold():
    base = run("C4", pairs=150, kind="foulplay")
    ext = run("C4-ext", pairs=300, kind="foulplay", extends="C4", hold="after C4", _note="part 2")
    assert pa.extension_mismatches([base, ext]) == {}


def test_an_extension_that_differs_or_does_not_extend_is_named():
    base = run("C4", pairs=150)
    assert pa.extension_mismatches(
        [base, run("C4-ext", pairs=300, extends="C4", env={"X": "2"})]
    ) == {"C4-ext": ["env"]}
    assert pa.extension_mismatches([base, run("C4-ext", pairs=150, extends="C4")]) == {
        "C4-ext": ["pairs not above the base's"]
    }
    assert pa.extension_mismatches([run("C4-ext", pairs=300, extends="C4")]) == {
        "C4-ext": ["no base run C4"]
    }


def test_the_registered_extensions_equal_their_base_runs():
    cfg = json.loads((ROOT / "scripts" / "paper" / "paper_runs.json").read_text(encoding="utf-8"))
    assert pa.extension_mismatches(cfg["runs"]) == {}


def row(end="natural", t_end=100.0, fa=0, fb=0, a="g_ma", b="g_mb"):
    return {
        "end": end,
        "t_end": t_end,
        "search_fallbacks_a": fa,
        "search_fallbacks_b": fb,
        "bot_a": a,
        "bot_b": b,
    }


def test_load_passes_on_natural_and_turn_cap_endings_without_fallbacks():
    v = pa.load_verdict([row(), row("turn_cap"), row()], before=200.0, stdout_failures=3)
    assert v["ok"] and v["games"] == 3 and v["stdout_search_failed"] == 3


def test_load_fails_on_a_search_fallback_or_a_bad_ending():
    assert not pa.load_verdict([row(), row(fa=1)], before=200.0)["ok"]
    assert not pa.load_verdict([row(), row("wall_cap")], before=200.0)["ok"]
    assert not pa.load_verdict([row("infra")], before=200.0)["ok"]


def test_load_ignores_games_ended_by_the_stop_and_needs_one_game():
    v = pa.load_verdict([row(t_end=50.0), row("infra", t_end=250.0, fa=2)], before=200.0)
    assert v["ok"] and v["games"] == 1
    assert not pa.load_verdict([row(t_end=250.0)], before=200.0)["ok"]


def test_load_records_but_does_not_judge_a_policy_players_fallbacks():
    v = pa.load_verdict([row(b="p_mb", fb=2), row(b="p_mb")], before=200.0)
    assert v["ok"] and v["policy_fallbacks"] == 2 and v["search_fallbacks"] == 0
    assert not pa.load_verdict([row(b="p_mb", fa=1)], before=200.0)["ok"]


def run_def(rid, kind, bot, env=None):
    return {"id": rid, "kind": kind, "args": [bot, "--fixed-pairs"], "env": env or {}}


def test_expected_gpu_iterations_follow_the_runs_own_setting():
    exp = dict(((s, k), v) for s, k, v in pa.expected(
        {"id": "C11", "kind": "eval_pairs", "args": ["g_ma", "g_mb"],
         "env": {"ALPHA_SEARCH_ITERATIONS": "6400", "ALPHA_DETERMINIZE_B": "32"}}))  # fmt: skip
    assert exp[("a", "full_iters")] == 6400 and exp[("b", "full_iters")] == 6400
    assert exp[("b", "determinize")] == 32
    plain = dict(((s, k), v) for s, k, v in pa.expected(
        {"id": "C7", "kind": "eval_pairs", "args": ["g_ma", "g_mb"], "env": {}}))  # fmt: skip
    assert plain[("a", "full_iters")] == 1600


def test_expected_e11_variants_against_kakuna():
    ref = dict(((s, k), v) for s, k, v in pa.expected(run_def("E11-ref", "metamon", "g_ma")))
    assert ref[("a", "full_iters")] == 1600 and ref[("a", "lead_ms")] == 0
    assert ("a", "threads") not in ref  # (the GPU search, not the timed CPU one)
    pol = dict(((s, k), v) for s, k, v in pa.expected(run_def("E11-pol", "metamon", "p_ma")))
    assert pol[("a", "policy_worlds")] == 32 and pol[("a", "tau")] == 0.0
    cpu = dict(((s, k), v) for s, k, v in pa.expected(
        run_def("C2", "metamon", "s_ismcts_ma", {"ALPHA_SEARCH_MS": "1000"})))  # fmt: skip
    assert cpu[("a", "threads")] == 4 and cpu[("a", "lead_ms")] == 1000


def test_a_replicate_is_judged_by_its_base_runs_rules():
    """2026-11-20 (v8's first acceptance pass): E4-leaf-r2, the handcrafted-evaluation search on
    side A as E4-leaf, was judged as a GPU run and failed on A's network."""
    import importlib.util
    from pathlib import Path

    spec = importlib.util.spec_from_file_location(
        "acc", Path(__file__).resolve().parents[1] / "scripts" / "paper" / "paper_acceptance.py"
    )
    acc = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(acc)
    run = {"id": "E4-leaf", "kind": "eval_pairs", "args": ["s_ismcts", "s_ismcts_ma"],
           "env": {"ALPHA_SEARCH_MS": "1000", "ALPHA_SEARCH_THREADS": "4"}}  # fmt: skip
    assert acc.expected(run | {"id": "E4-leaf-r2"}) == acc.expected(run)
    assert not any(k == "model" for _, k, _ in acc.expected(run | {"id": "E4-leaf-r2"}))
