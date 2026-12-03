"""Paired evaluation statistics (alpha_poke.eval.arena: pentanomial, pair_stats,
paired_difference) on made-up logs."""

from alpha_poke.eval.arena import pair_score_map, pair_stats, paired_difference, pentanomial


def _rows(results: list[tuple[int, bool | None]]) -> list[dict]:
    return [{"pair": k, "a_won": w, "battle": "b", "turns": 10} for k, w in results]


def test_pentanomial_and_pair_stats():
    # pair 0: A wins both; 1: split; 2: B wins both; 3: one tie (None with a battle) and a win
    m = pair_score_map(_rows([(0, True), (0, True), (1, True), (1, False), (2, False), (2, False),
                              (3, None), (3, True), (4, True)]))  # fmt: skip
    assert m == {0: 1.0, 1: 0.5, 2: 0.0, 3: 0.75}  # (pair 4: one game only)
    assert pentanomial(list(m.values())) == [1, 0, 1, 1, 1]
    st = pair_stats(list(m.values()))
    assert st["pairs"] == 4 and st["score"] == 0.5625 and st["decisive"] == 0.5
    assert st["elo"] > 0 and st["elo_ci95"][0] < st["elo"] < st["elo_ci95"][1]


def test_a_paired_difference_is_tighter_when_the_pairs_agree():
    """Two runs whose pair scores move together: the pair-by-pair interval is narrower than the
    two runs' own intervals combined; unrelated runs: about the same."""
    x = {k: (1.0 if k % 3 == 0 else 0.5 if k % 3 == 1 else 0.0) for k in range(60)}
    y = {k: v - 0.05 * (k % 2) for k, v in x.items()}
    d = paired_difference(x, y)
    assert d["pairs"] == 60 and d["diff"] > 0 and d["ci95"] < d["ci95_if_independent"] / 5


def test_a_summary_counts_pairs_won_drawn_and_lost():
    """eval.arena.summarize: the pair as the unit -- won, drawn (split 1-1) or lost -- beside the
    win rate it equals, with the pentanomial and Elo."""
    from alpha_poke.eval.arena import summarize

    rows = _rows(
        [(0, True), (0, True), (1, True), (1, False), (2, False), (2, False), (3, True), (3, True)]
    )
    rows = [r | {"fallbacks_a": 0, "fallbacks_b": 0} for r in rows]
    s = summarize(rows)
    assert s["pair_wdl"] == [2, 1, 1] and s["pentanomial"] == [1, 0, 1, 0, 2]
    assert s["paired_mean"] == s["win_rate"] == 0.625 and s["elo"] > 0


def test_a_guess_is_played_mixed():
    """selfplay.player.greedy_choice: the most visited option, unless others are within the
    value margin -- then drawn by visits among them (a guess played mixed); never one far behind."""
    import random

    from alpha_poke.selfplay.player import greedy_choice

    options, mean = [(0, 600), (1, 300), (2, 100)], [0.42, 0.41, 0.20]
    assert greedy_choice(options, mean, 0.0, random.Random(0)) == 0
    picks = [greedy_choice(options, mean, 0.02, random.Random(s)) for s in range(400)]
    assert 2 not in picks and 0.55 < picks.count(0) / 400 < 0.8


def test_the_final_choice_by_value():
    """2026-11-04, off by default: the best mean among the options with at least this share of the
    top's visits; never an option below the share, or unvisited, however good its mean."""
    import random

    from alpha_poke.selfplay.player import greedy_choice

    options, mean = [(0, 600), (1, 300), (2, 100), (3, 0)], [0.40, 0.45, 0.60, 0.90]
    rng = random.Random(0)
    assert greedy_choice(options, mean, 0.0, rng) == 0
    assert greedy_choice(options, mean, 0.0, rng, 0.33) == 1
    assert greedy_choice(options, mean, 0.0, rng, 0.75) == 0
    assert greedy_choice(options, mean, 0.0, rng, 0.1) == 2
    assert greedy_choice([(0, 0), (1, 0)], [0.5, 0.6], 0.0, rng, 0.33) == 0  # (nothing visited)


def test_the_final_choice_by_a_lower_confidence_bound():
    """2026-11-04, off by default: a good mean needs its visits; below a tenth of the top's it is
    out, unvisited too."""
    import random

    from alpha_poke.selfplay.player import greedy_choice

    rng = random.Random(0)
    options, mean = [(0, 900), (1, 100), (2, 50), (3, 0)], [0.40, 0.44, 0.90, 0.95]
    assert greedy_choice(options, mean, 0.0, rng, lcb=0.2) == 1  # (0.44 - 0.02 > 0.40 - 0.007)
    assert greedy_choice(options, mean, 0.0, rng, lcb=1.0) == 0  # (0.44 - 0.1 < 0.40 - 0.033)
    assert greedy_choice(options, mean, 0.0, rng) == 0


def test_the_cpu_search_takes_the_same_lower_confidence_bound():
    from alpha_poke.agents.search_player import lcb_index
    from alpha_poke.selfplay.player import greedy_choice

    total = 1050
    means = {"a": 0.40, "b": 0.44, "c": 0.90}
    orders = [("a", 900 / total, None), ("b", 100 / total, None), ("c", 50 / total, None)]
    options = [(0, 900), (1, 100), (2, 50)]
    for lcb in (0.0, 0.2, 1.0):
        want = greedy_choice(options, [means[o[0]] for o in orders], 0.0, None, lcb=lcb)
        assert lcb_index(orders, means, total, lcb) == want


def test_the_most_visited_is_the_default_final_choice(monkeypatch):
    """Protocol v8 (2026-11-19, the registered decision rule after L1, L2 and FP): the most visited
    action is the players' default final choice again; ALPHA_LCB=1 is LCB, the default
    2026-11-12 to 2026-11-19 (the ladder agent). Self-play's data generation keeps the most
    visited."""
    import inspect

    from alpha_poke.agents.search_player import LCB_DEFAULT, SearchPlayer
    from alpha_poke.selfplay.player import SelfPlayPlayer

    assert LCB_DEFAULT == 0.0
    for env, want in ((None, 0.0), ("1", 1.0), ("0.5", 0.5)):
        monkeypatch.delenv("ALPHA_LCB", raising=False)
        if env is not None:
            monkeypatch.setenv("ALPHA_LCB", env)
        assert SearchPlayer(None, battle_format="gen9ou", start_listening=False).lcb == want
    assert inspect.signature(SelfPlayPlayer).parameters["lcb"].default == 0.0


def test_the_ladder_search_mixes_a_guess_as_the_batched_bots():
    """Issue #7 (2026-11-09): the CPU search's choice (the ladder) with a value margin draws as
    greedy_choice does, by visits among the near-equal options, never one far behind; margin 0 is
    the old choice, the most visited, and draws nothing."""
    import random

    from alpha_poke.agents.search_player import choice_index
    from alpha_poke.selfplay.player import greedy_choice

    total = 1000
    means = {"flipturn": 0.695, "switch greattusk": 0.703, "scald": 0.60}
    orders = [("flipturn", 0.55, None), ("switch greattusk", 0.40, None), ("scald", 0.05, None)]
    assert choice_index(orders, means, total, 0.0, 0.0, None) == (0, None)
    picks = []
    for s in range(400):
        pick, drawn = choice_index(orders, means, total, 0.0, 0.02, random.Random(s))
        want = greedy_choice([(0, 550), (1, 400), (2, 50)], [0.695, 0.703, 0.60], 0.02,
                             random.Random(s))  # fmt: skip
        assert pick == want and drawn == ["flipturn", "switch greattusk"]
        picks.append(pick)
    assert 2 not in picks and 0.45 < picks.count(0) / 400 < 0.65
    # a clear choice is not drawn
    clear = {"flipturn": 0.70, "switch greattusk": 0.62, "scald": 0.60}
    assert choice_index(orders, clear, total, 0.0, 0.02, random.Random(0)) == (0, None)


def test_the_rating_input_override():
    """2026-11-01: ALPHA_RATING_A / _B ("own,opponent") set the network's rating input of a bot;
    unset, the log's (0 on a local server) -- the old behaviour."""
    from alpha_poke.eval.bots import parse_ratings

    assert parse_ratings(None) is None and parse_ratings("") is None
    assert parse_ratings("1800,1800") == (1800, 1800) and parse_ratings("0,0") == (0, 0)
    assert parse_ratings((1500, 1600)) == (1500, 1600)


def test_the_opponent_as_intuition_switch_is_off_by_default(monkeypatch):
    """Issue #7 (2026-11-13): ALPHA_OPP_MIX (or the bot's opp_mix) > 0 passes ``opp_mix`` to the
    search; unset / 0 passes nothing, so the search call is the one before the switch."""
    from alpha_poke.agents.search_player import SearchPlayer

    monkeypatch.delenv("ALPHA_OPP_MIX", raising=False)
    p = SearchPlayer(None, battle_format="gen9ou", start_listening=False)
    assert p.opp_mix == 0.0 and p._opp_mix_kw() == {}
    monkeypatch.setenv("ALPHA_OPP_MIX", "0.5")
    p = SearchPlayer(None, battle_format="gen9ou", start_listening=False)
    assert p._opp_mix_kw() == {"opp_mix": 0.5}
    p = SearchPlayer(None, battle_format="gen9ou", start_listening=False, opp_mix="0.25")
    assert p._opp_mix_kw() == {"opp_mix": 0.25}


def test_determinized_searches_merge_as_foul_play_merges_them():
    """The paper's ablation (2026-11-13): independent one-world searches merged at the root --
    visits summed per slot, the mean weighted by them, names / legal from any search; the switch
    is off by default (one ISMCTS tree)."""
    import inspect

    from alpha_poke.selfplay.player import SelfPlayPlayer, merge_determinized

    a = {"visits": [30, 10, 0], "mean": [0.6, 0.4, 0.5], "names": ["tackle", "switch x", ""],
         "legal": [True, True, False], "prior": [0.5, 0.5, 0.0], "q": 0.55,
         "opp_visits": [20, 20], "opp_unmapped": 0}  # fmt: skip
    b = {"visits": [10, 30, 0], "mean": [0.2, 0.8, 0.5], "names": ["tackle", "switch x", "flail"],
         "legal": [True, True, True], "prior": [0.3, 0.7, 0.0], "q": 0.65,
         "opp_visits": [5, 35], "opp_unmapped": 1}  # fmt: skip
    m = merge_determinized([a, b])
    assert m["visits"] == [40, 40, 0]
    assert abs(m["mean"][0] - (30 * 0.6 + 10 * 0.2) / 40) < 1e-12
    assert abs(m["mean"][1] - (10 * 0.4 + 30 * 0.8) / 40) < 1e-12
    assert m["names"] == ["tackle", "switch x", "flail"] and m["legal"] == [True, True, True]
    assert m["prior"] == [0.4, 0.6, 0.0] and abs(m["q"] - 0.6) < 1e-12
    assert m["opp_visits"] == [25, 55] and m["opp_unmapped"] == 1
    assert merge_determinized([a]) is a
    assert inspect.signature(SelfPlayPlayer).parameters["determinize"].default == 0


def test_the_policy_player_argmax_and_sampling():
    """The paper's C5 (2026-11-13): tau 0 is a true argmax (ties by name, deterministic, an
    option without an order skipped); tau > 0 samples from prior ** (1 / tau) as before."""
    import random

    from alpha_poke.agents.policy_player import policy_choice

    prior = {"tackle": 0.4, "ember": 0.4, "switch x": 0.2}
    order = {"tackle": "T", "ember": "E", "switch x": "S"}.get
    assert all(policy_choice(prior, 0, random.Random(s), order) == "E" for s in range(20))
    assert policy_choice(prior, 0, None, {"tackle": "T"}.get) == "T"  # (ember has no order)
    assert policy_choice({"a": 0.0}, 0, None, {"a": "A"}.get) is None
    draws = [policy_choice(prior, 1.0, random.Random(s), order) for s in range(2000)]
    assert 0.15 < draws.count("S") / 2000 < 0.25
    sharp = [policy_choice(prior, 0.05, random.Random(s), order) for s in range(400)]
    assert "S" not in sharp and {"T", "E"} == set(sharp)


def test_the_lcb_dead_zone_keeps_the_most_visited_on_small_gaps(monkeypatch):
    """2026-11-17, off by default (ALPHA_LCB_MARGIN unset or 0: LCB as before): LCB's choice is
    played only if its mean is ahead of the most visited one's by more than the margin -- the same
    in the batched bots' greedy_choice and the CPU search's lcb_index."""
    import random

    from alpha_poke.agents.search_player import lcb_index
    from alpha_poke.selfplay.player import greedy_choice

    rng = random.Random(0)
    total = 1000
    options, mean = [(0, 900), (1, 100)], [0.40, 0.44]  # LCB at 0.2 prefers 1 (gap 0.04)
    means = {"a": 0.40, "b": 0.44}
    orders = [("a", 0.9, None), ("b", 0.1, None)]
    monkeypatch.delenv("ALPHA_LCB_MARGIN", raising=False)
    assert greedy_choice(options, mean, 0.0, rng, lcb=0.2) == 1  # (unset: as before)
    assert lcb_index(orders, means, total, 0.2) == 1
    monkeypatch.setenv("ALPHA_LCB_MARGIN", "0.05")  # the gap 0.04 is inside the dead zone
    assert greedy_choice(options, mean, 0.0, rng, lcb=0.2) == 0
    assert lcb_index(orders, means, total, 0.2) == 0
    monkeypatch.setenv("ALPHA_LCB_MARGIN", "0.03")  # outside it: LCB's choice stands
    assert greedy_choice(options, mean, 0.0, rng, lcb=0.2) == 1
    assert lcb_index(orders, means, total, 0.2) == 1
    assert lcb_index(orders, means, total, 0.2, margin=0.05) == 0  # (an explicit margin)
    monkeypatch.setenv("ALPHA_LCB_MARGIN", "0.05")
    assert greedy_choice(options, mean, 0.0, rng) == 0  # (no LCB: the margin is moot)
