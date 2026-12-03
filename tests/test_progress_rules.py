"""The progress tie-break among near-equal root options (issue #57, agents.progress_rules): each
rule on hand-built engine states and root statistics, and the players' hook off = untouched."""

from types import SimpleNamespace

import poke_engine as pe
import pytest

from alpha_poke.agents import progress_rules as pr
from alpha_poke.agents.progress_rules import RootOption, TurnRecord, decide


def mon(species, moves, types=("normal", "typeless"), hp=300, item="none", ability="none",
        spe=200, atk=200, spa=200, status="none"):  # fmt: skip
    return pe.Pokemon(id=species, level=100, types=types, base_types=types, hp=hp, maxhp=300,
                      ability=ability, base_ability=ability, item=item, attack=atk, defense=200,
                      special_attack=spa, special_defense=200, speed=spe, status=status,
                      weight_kg=50.0, moves=[pe.Move(id=m, pp=16) for m in moves],
                      terastallized=False, tera_type=types[0])  # fmt: skip


def side(mons, **kw):
    return pe.Side(pokemon=(mons + [pe.Pokemon.create_fainted()] * 6)[:6],
                   active_index=pe.PokemonIndex("0"), **kw)  # fmt: skip


def world(s1, s2) -> str:
    return pe.State(side_one=s1, side_two=s2, weather=pe.Weather("none"), weather_turns_remaining=0,
                    terrain=pe.Terrain("none"), terrain_turns_remaining=0, trick_room=False,
                    trick_room_turns_remaining=0).to_string()  # fmt: skip


def opts(*rows):
    """[(name, visits, mean)] -> RootOptions (visits out of 1,000)."""
    return [RootOption(n, v, q) for n, v, q in rows]


# a wall (faster than the foe) and a bench
def garganacl(moves=("recover", "stealthrock", "saltcure", "protect"), hp=300, **kw):
    return mon("garganacl", list(moves), types=("rock", "typeless"), hp=hp, spe=250, **kw)


BENCH = [mon("irontreads", ["rapidspin", "earthquake"], types=("ground", "steel")),
         mon("moltres", ["hurricane", "roost"], types=("fire", "flying"), item="heavydutyboots")]  # fmt: skip


def test_rules_parse():
    assert pr.parse_rules("") == frozenset() and pr.parse_rules(None) == frozenset()
    assert pr.parse_rules("all") == frozenset(pr.RULES)
    assert pr.parse_rules("ko, futile") == {"ko", "futile"}
    with pytest.raises(ValueError):
        pr.parse_rules("ko,nonsense")


def test_off_or_no_candidate_leaves_the_choice():
    w = world(side([garganacl()] + BENCH), side([mon("greattusk", ["bulkup", "earthquake"])]))
    o = opts(("recover", 600, 0.50), ("saltcure", 400, 0.50))
    assert decide(o, "recover", [w], rules="").chosen == "recover"
    # a single option within the margin (the rest too few visits): no engine work, no change
    o = opts(("recover", 970, 0.50), ("saltcure", 30, 0.55))
    res = decide(o, "recover", [w], rules="all")
    assert res.chosen == "recover" and not res.changed and not res.scores


def test_futile_recover_at_full_hp():
    # Garganacl is faster: Recover at full HP fails before the foe moves -- a no-op
    w = world(side([garganacl()] + BENCH), side([mon("greattusk", ["bulkup", "earthquake"])]))
    o = opts(("recover", 600, 0.500), ("saltcure", 400, 0.495))
    res = decide(o, "recover", [w], rules="futile", theirs=[("bulkup", 1.0)])
    assert res.changed and res.chosen == "saltcure"
    assert res.fired[0]["rule"] == "futile" and res.fired[0]["from"][0] == "recover"
    assert res.trace()["margin"] == pr.DEFAULT_MARGIN
    # hurt: Recover heals, not futile
    w = world(side([garganacl(hp=150)] + BENCH), side([mon("greattusk", ["bulkup", "earthquake"])]))
    assert not decide(o, "recover", [w], rules="futile", theirs=[("bulkup", 1.0)]).changed


def test_near_futile_small_heal():
    # 95% HP: Recover heals 5% -- near-futile, the attack preferred
    w = world(side([garganacl(hp=285)] + BENCH), side([mon("greattusk", ["bulkup", "earthquake"])]))
    o = opts(("recover", 600, 0.500), ("saltcure", 400, 0.495))
    res = decide(o, "recover", [w], rules="near_futile", theirs=[("bulkup", 1.0)])
    assert res.changed and res.chosen == "saltcure"
    assert res.scores["recover"]["near_futile"] == pytest.approx(
        pr.WEIGHTS["futile"] * pr.NEAR_SCORE
    )
    # the strict rule alone (the conservative set): a 5% heal is no no-op, the search's stands
    assert not decide(o, "recover", [w], rules="futile", theirs=[("bulkup", 1.0)]).changed


def test_stealth_rock_already_up():
    foe = side([mon("greattusk", ["bulkup", "earthquake"]), mon("kingambit", ["kowtowcleave"])],
               side_conditions=pe.SideConditions(stealth_rock=1))  # fmt: skip
    w = world(side([garganacl()] + BENCH), foe)
    o = opts(("stealthrock", 700, 0.500), ("saltcure", 300, 0.490))
    res = decide(
        o, "stealthrock", [w], rules="futile", theirs=[("earthquake", 0.6), ("bulkup", 0.4)]
    )
    assert res.chosen == "saltcure" and res.fired[0]["feature"] == "futile"
    # not up: Stealth Rock does something, the search's choice stands
    w = world(side([garganacl()] + BENCH), side([mon("greattusk", ["bulkup", "earthquake"]),
                                                 mon("kingambit", ["kowtowcleave"])]))  # fmt: skip
    assert decide(o, "stealthrock", [w], rules="futile").chosen == "stealthrock"


@pytest.mark.parametrize("case", ["spikes3", "sub_up", "statused", "boost6", "taunted"])
def test_futile_examples(case):
    """More no-ops found by the engine, not a move list."""
    us = [garganacl(["spikes", "substitute", "toxic", "irondefense"]), *BENCH]
    s1kw, foe, s2kw = {}, mon("greattusk", ["bulkup", "earthquake"]), {}
    o = {"spikes3": "spikes", "sub_up": "substitute", "statused": "toxic", "boost6": "irondefense"}
    if case == "spikes3":
        s2kw = {"side_conditions": pe.SideConditions(spikes=3)}
    elif case == "sub_up":
        s1kw = {"substitute_health": 75, "volatile_statuses": {"substitute"}}
    elif case == "statused":
        foe = mon("greattusk", ["bulkup", "earthquake"], status="burn")
    elif case == "boost6":
        s1kw = {"defense_boost": 6}
    else:
        us = [garganacl(["taunt", "saltcure"]), *BENCH]
        s2kw = {"volatile_statuses": {"taunt"},
                "volatile_status_durations": pe.VolatileStatusDurations(taunt=1)}  # fmt: skip
        o["taunted"] = "taunt"
    if case != "taunted":
        us[0] = garganacl([o[case], "saltcure"])
    w = world(side(us, **s1kw), side([foe, mon("kingambit", ["kowtowcleave"])], **s2kw))
    res = decide(opts((o[case], 600, 0.5), ("saltcure", 400, 0.495)), o[case], [w],
                 rules="futile", theirs=[("bulkup", 1.0)])  # fmt: skip
    assert res.chosen == "saltcure", (case, res.notes["features"])


def test_ko_over_heal_within_the_margin_only():
    # the foe at 10% HP: Salt Cure KOs it (we are faster); the search chose Recover (we are hurt)
    foe = side(
        [mon("greattusk", ["bulkup", "earthquake"], hp=30), mon("kingambit", ["kowtowcleave"])]
    )
    w = world(side([garganacl(hp=150)] + BENCH), foe)
    o = opts(("recover", 600, 0.700), ("saltcure", 400, 0.690))
    res = decide(o, "recover", [w], rules="ko", theirs=[("earthquake", 1.0)])
    assert res.chosen == "saltcure" and res.fired[0]["rule"] == "ko"
    # outside the margin: the search's preference stands
    o = opts(("recover", 600, 0.700), ("saltcure", 400, 0.650))
    assert decide(o, "recover", [w], rules="ko", theirs=[("earthquake", 1.0)]).chosen == "recover"
    # their last mon: the win may override a wider gap (WIN_MARGIN_SCALE x the margin)
    last = side([mon("greattusk", ["bulkup", "earthquake"], hp=30)])
    w = world(side([garganacl(hp=150)] + BENCH), last)
    o = opts(("recover", 600, 0.700), ("saltcure", 400, 0.660))
    res = decide(o, "recover", [w], rules="win", theirs=[("earthquake", 1.0)])
    assert res.chosen == "saltcure" and res.fired[0]["rule"] == "win"
    o = opts(("recover", 600, 0.700), ("saltcure", 400, 0.640))
    assert decide(o, "recover", [w], rules="win", theirs=[("earthquake", 1.0)]).chosen == "recover"
    # "win" alone does not prefer an ordinary KO (not their last mon)
    w2 = world(side([garganacl(hp=150)] + BENCH), foe)
    o = opts(("recover", 600, 0.700), ("saltcure", 400, 0.690))
    assert decide(o, "recover", [w2], rules="win", theirs=[("earthquake", 1.0)]).chosen == "recover"


def test_ko_not_counted_when_they_switch():
    foe = side(
        [mon("greattusk", ["bulkup", "earthquake"], hp=30), mon("kingambit", ["kowtowcleave"])]
    )
    w = world(side([garganacl(hp=150)] + BENCH), foe)
    o = opts(("recover", 600, 0.700), ("saltcure", 400, 0.690))
    assert (
        decide(o, "recover", [w], rules="ko", theirs=[("switch kingambit", 1.0)]).chosen
        == "recover"
    )


def removal_world(foe_types=("rock", "poison"), spikes=2):
    us = side([mon("irontreads", ["rapidspin", "earthquake"], types=("ground", "steel")),
               mon("ogerpon", ["ivycudgel"], types=("grass", "typeless")),
               mon("zamazenta", ["bodypress"], types=("fighting", "typeless")),
               mon("darkrai", ["darkpulse"], types=("dark", "typeless"))],
              side_conditions=pe.SideConditions(spikes=spikes))  # fmt: skip
    return world(us, side([mon("foe", ["spikes", "powergem"], types=foe_types),
                           mon("kingambit", ["kowtowcleave"])]))  # fmt: skip


def test_removal_preferred_with_two_spikes():
    o = opts(("earthquake", 600, 0.600), ("rapidspin", 400, 0.590))
    res = decide(o, "earthquake", [removal_world()], rules="hazard_control",
                 theirs=[("powergem", 1.0)])  # fmt: skip
    assert res.chosen == "rapidspin" and res.fired[0]["rule"] == "hazard_control"
    assert res.notes["our_hazard_load"] >= pr.HAZ_MIN
    # a Ghost spinblocker: Rapid Spin removes nothing (the engine's check, not a move list)
    res = decide(o, "earthquake", [removal_world(("ghost", "typeless"))], rules="hazard_control",
                 theirs=[("powergem", 1.0)])  # fmt: skip
    assert res.chosen == "earthquake"
    # one layer: under the threshold
    res = decide(o, "earthquake", [removal_world(spikes=1)], rules="hazard_control",
                 theirs=[("powergem", 1.0)])  # fmt: skip
    assert res.chosen == "earthquake"


def test_switch_to_remover_and_switch_chip():
    # Garganacl cannot remove: a switch to the spinner (half credit) beats staying in
    us = side([garganacl(["saltcure", "recover"]), mon("irontreads", ["rapidspin", "earthquake"],
                                                       types=("ground", "steel")),
               mon("ogerpon", ["ivycudgel"], types=("grass", "typeless"))],
              side_conditions=pe.SideConditions(spikes=3, stealth_rock=1))  # fmt: skip
    w = world(us, side([mon("foe", ["spikes", "powergem"], types=("rock", "poison"))]))
    o = opts(("saltcure", 600, 0.600), ("switch irontreads", 400, 0.590))
    res = decide(o, "saltcure", [w], rules="hazard_control", theirs=[("powergem", 1.0)])
    assert res.chosen == "switch irontreads"
    # switch_chip: into 3 Spikes + rocks, the grounded mon loses to a Boots / Flying one
    us = side([garganacl(["saltcure"]), mon("ogerpon", ["ivycudgel"], types=("grass", "typeless")),
               mon("moltres", ["hurricane"], types=("fire", "flying"), item="heavydutyboots")],
              side_conditions=pe.SideConditions(spikes=3, stealth_rock=1))  # fmt: skip
    w = world(us, side([mon("foe", ["spikes", "powergem"], types=("rock", "poison"))]))
    o = opts(("switch ogerpon", 600, 0.600), ("switch moltres", 400, 0.590))
    res = decide(o, "switch ogerpon", [w], rules="switch_chip", theirs=[("powergem", 1.0)])
    assert res.chosen == "switch moltres" and res.fired[0]["rule"] == "switch_chip"


def zamazenta(sub=False, boost=6):
    kw = {"defense_boost": boost}
    if sub:
        kw |= {"substitute_health": 75, "volatile_statuses": {"substitute"}}
    return side([mon("zamazenta", ["irondefense", "bodypress", "crunch", "substitute"],
                     types=("fighting", "typeless"), item="leftovers", spe=250),
                 mon("kingambit", ["kowtowcleave"])], **kw)  # fmt: skip


def darkrai():
    return side([mon("darkrai", ["trick", "darkpulse", "icebeam", "sludgebomb"],
                     types=("dark", "typeless"), item="choicespecs", spe=300), *BENCH])  # fmt: skip


def test_trick_answers_a_plus_six_iron_defense_zamazenta():
    w = world(darkrai(), zamazenta())
    o = opts(("darkpulse", 600, 0.650), ("trick", 400, 0.640))
    res = decide(o, "darkpulse", [w], rules="anti_setup",
                 theirs=[("bodypress", 0.6), ("irondefense", 0.4)])  # fmt: skip
    assert res.chosen == "trick" and res.fired[0]["rule"] == "anti_setup"
    assert res.notes["foe_boosts"] == {"defense": 6}
    assert res.notes["features"]["trick"]["choice"] == pytest.approx(1.0)
    # not boosted: no trigger, the search's choice
    res = decide(o, "darkpulse", [world(darkrai(), zamazenta(boost=0))], rules="anti_setup",
                 theirs=[("bodypress", 0.6), ("irondefense", 0.4)])  # fmt: skip
    assert res.chosen == "darkpulse"


def test_trick_into_a_substitute_does_nothing():
    # behind a Substitute Trick fails (Showdown: no bypasssub): no answer, a no-op
    w = world(darkrai(), zamazenta(sub=True))
    o = opts(("trick", 600, 0.650), ("icebeam", 400, 0.640))
    res = decide(o, "trick", [w], rules="futile,anti_setup", theirs=[("irondefense", 1.0)])
    assert res.chosen == "icebeam"
    assert res.notes["features"]["trick"]["futile"] == pytest.approx(1.0)
    assert res.notes["features"]["icebeam"]["sub_broken"] == pytest.approx(1.0)


def test_haze_and_phazing_answer_boosts():
    us = side([mon("toxapex", ["haze", "toxic", "roar"], types=("poison", "water")), *BENCH])
    foe = side([mon("dragonite", ["dragondance", "extremespeed"], types=("dragon", "flying")),
                mon("kingambit", ["kowtowcleave"])], attack_boost=2, speed_boost=2)  # fmt: skip
    w = world(us, foe)
    for answer in ("haze", "roar"):
        o = opts(("toxic", 600, 0.50), (answer, 400, 0.49))
        res = decide(o, "toxic", [w], rules="anti_setup", theirs=[("dragondance", 1.0)])
        assert res.chosen == answer, (answer, res.scores)


def loop_history(values, ours=("recover", "protect"), theirs=("irondefense", "bodypress")):
    return [TurnRecord(turn=10 + i, me="garganacl", opp="zamazenta", ours=ours[i % len(ours)],
                       theirs=theirs[i % len(theirs)], value=v) for i, v in enumerate(values)]  # fmt: skip


def loop_world():
    us = side([garganacl(["recover", "protect", "knockoff"]), *BENCH])
    return world(us, side([mon("zamazenta", ["irondefense", "bodypress"],
                               types=("fighting", "typeless"), item="leftovers"),
                           mon("kingambit", ["kowtowcleave"])]))  # fmt: skip


def test_loop_flat_value_broken():
    o = opts(("protect", 600, 0.500), ("knockoff", 400, 0.495))
    res = decide(o, "protect", [loop_world()], rules="loop_breaker", theirs=[("bodypress", 1.0)],
                 history=loop_history([0.50, 0.49, 0.50, 0.49, 0.50]), value=0.50)  # fmt: skip
    assert res.chosen == "knockoff" and res.fired[0]["rule"] == "loop_breaker"
    assert res.notes["loop"]["flat"] and res.notes["loop"]["turns"] == pr.LOOP_TURNS


def test_loop_rising_value_kept():
    o = opts(("protect", 600, 0.500), ("knockoff", 400, 0.495))
    res = decide(o, "protect", [loop_world()], rules="loop_breaker", theirs=[("bodypress", 1.0)],
                 history=loop_history([0.40, 0.42, 0.44, 0.46, 0.48]), value=0.50)  # fmt: skip
    assert res.chosen == "protect" and not res.notes["loop"]["flat"]
    # not a loop: a gap in the turns, or other actives
    hist = loop_history([0.50, 0.49, 0.50, 0.49, 0.50])
    hist[1].turn = 5
    res = decide(o, "protect", [loop_world()], rules="loop_breaker", history=hist, value=0.5)
    assert res.chosen == "protect" and "loop" not in res.notes


def test_item_removal_tie():
    us = side([garganacl(["saltcure", "knockoff"]), *BENCH])
    w = world(us, side([mon("zamazenta", ["irondefense", "bodypress"],
                            types=("fighting", "typeless"), item="leftovers")]))  # fmt: skip
    o = opts(("saltcure", 600, 0.500), ("knockoff", 400, 0.495))
    res = decide(o, "saltcure", [w], rules="item_removal", theirs=[("bodypress", 1.0)])
    # (a tie's extra: never a change alone -- 2026-11-12, 44 lone changes in the A/B log)
    assert res.scores["knockoff"]["item_removal"] == pytest.approx(pr.WEIGHTS["item_removal"])
    assert pr.WEIGHTS["item_removal"] < pr.MIN_GAIN and res.chosen == "saltcure"


def test_nothing_fires_outside_the_margin():
    foe = side([mon("greattusk", ["bulkup", "earthquake"]), mon("kingambit", ["kowtowcleave"])],
               side_conditions=pe.SideConditions(stealth_rock=1))  # fmt: skip
    w = world(side([garganacl()] + BENCH), foe)
    o = opts(("stealthrock", 700, 0.500), ("saltcure", 300, 0.470))
    res = decide(o, "stealthrock", [w], rules="all", theirs=[("earthquake", 1.0)])
    assert res.chosen == "stealthrock" and not res.fired
    # a wider margin takes it in
    res = decide(o, "stealthrock", [w], rules="all", margin=0.05, theirs=[("earthquake", 1.0)])
    assert res.chosen == "saltcure"


def test_opponent_choices_from_the_log():
    data = [["", "turn", "1"], ["", "move", "p1a: A", "Tackle", "p2a: B"],
            ["", "move", "p2a: B", "Iron Defense", "p2a: B"], ["", "turn", "2"],
            ["", "switch", "p2a: Gambit", "Kingambit, L100, M", "100/100"],
            ["", "move", "p2a: Gambit", "Kowtow Cleave", "p1a: A"]]  # fmt: skip
    b = SimpleNamespace(_replay_data=data, player_role="p1")
    assert pr.opponent_choices(b) == {1: "irondefense", 2: "switch kingambit"}


def test_hook_records_and_fills_their_choices():
    hook = pr.Hook("loop_breaker")
    data = []
    for t in range(9, 14):
        data += [["", "turn", str(t)], ["", "move", "p2a: Z", "Body Press", "p1a: G"]]
    data.append(["", "turn", "14"])
    act = SimpleNamespace(species="garganacl")
    foe = SimpleNamespace(species="zamazenta")
    for t in range(9, 14):
        b = SimpleNamespace(battle_tag="b1", turn=t, force_switch=False, active_pokemon=act,
                            opponent_active_pokemon=foe, _replay_data=data, player_role="p1")  # fmt: skip
        hook.record(b, "protect" if t % 2 else "recover", 0.5)
    b = SimpleNamespace(battle_tag="b1", turn=14, force_switch=False, active_pokemon=act,
                        opponent_active_pokemon=foe, _replay_data=data, player_role="p1")  # fmt: skip
    o = opts(("protect", 600, 0.500), ("knockoff", 400, 0.495))
    res = hook.apply(b, o, "protect", [loop_world()], theirs=[("bodypress", 1.0)], value=0.5)
    assert res.chosen == "knockoff" and res.notes["loop"]["theirs"] == ["bodypress"]
    assert hook.fired == 1
    hook.forget("b1")
    assert "b1" not in hook.history


def test_the_conservative_set_and_the_audit_log(tmp_path, monkeypatch):
    """ "conservative" = futile (strict) + win; ALPHA_PROGRESS_LOG writes one JSON line per
    decision with near ties."""
    import json
    from types import SimpleNamespace

    assert pr.parse_rules("conservative") == {"futile", "win"}
    monkeypatch.setenv("ALPHA_PROGRESS_LOG", str(tmp_path / "audit.jsonl"))
    hook = pr.Hook.make("conservative")
    foe = side([mon("greattusk", ["bulkup", "earthquake"]), mon("kingambit", ["kowtowcleave"])],
               side_conditions=pe.SideConditions(stealth_rock=1))  # fmt: skip
    w = world(side([garganacl()] + BENCH), foe)
    o = opts(("stealthrock", 600, 0.500), ("saltcure", 400, 0.495))
    b = SimpleNamespace(battle_tag="b1", turn=3, force_switch=False, active_pokemon=None,
                        opponent_active_pokemon=None, _replay_data=[], player_role="p1")  # fmt: skip
    res = hook.apply(b, o, "stealthrock", [w], theirs=[("earthquake", 1.0)], value=0.5)
    assert res.chosen == "saltcure"
    files = list(tmp_path.glob("audit.jsonl.*"))
    rows = [json.loads(ln) for ln in files[0].read_text().splitlines()]
    assert rows[0]["changed"] and rows[0]["original"] == "stealthrock" and rows[0]["fired"]
    assert rows[0]["fired"][0]["rule"] == "futile" and rows[0]["options"][0][0] == "stealthrock"


def test_hook_off_by_default(monkeypatch):
    monkeypatch.delenv("ALPHA_PROGRESS", raising=False)
    assert pr.Hook.make() is None and pr.Hook.make("") is None
    monkeypatch.setenv("ALPHA_PROGRESS", "ko,futile")
    monkeypatch.setenv("ALPHA_PROGRESS_MARGIN", "0.03")
    h = pr.Hook.make()
    assert h.rules == {"ko", "futile"} and h.margin == pytest.approx(0.03)
    assert pr.Hook.make("") is None  # (an explicit "": off, whatever the environment)


def test_search_player_off_searches_as_before(monkeypatch):
    """Off: the search call has no extra argument (the same search) and no hook runs."""
    from alpha_poke.agents import search_player

    calls = []

    def fake(*args, **kw):
        calls.append(kw)
        res = ([("recover", 6, 0.5), ("saltcure", 4, 0.49)], 10, 1, 1)
        return res + ([("bulkup", 10, 0.5)],) if kw.get("opponent") else res

    monkeypatch.setattr(search_player.alpha_search, "ismcts", fake)
    p = search_player.SearchPlayer.__new__(search_player.SearchPlayer)
    p.search_iterations, p.threads, p.model, p.net_policy, p.ml, p.search_min_ms = (
        0,
        1,
        None,
        None,
        None,
        0,
    )
    st = pe.State.from_string(world(side([garganacl()]), side([mon("greattusk", ["bulkup"])])))
    for progress in (None, pr.Hook("all")):
        p.progress, p._theirs = progress, None
        ours, n = p._run([st], None, 10, None)
        assert ours[0][0] == "recover" and n == 10
    assert "opponent" not in calls[0] and calls[1]["opponent"] is True
    assert p._theirs == [("bulkup", 10, 0.5)]


def test_selfplay_never_uses_it(monkeypatch):
    """Self-play data (record=True, sampled moves) never gets the hook, even with the variable
    set; the evaluation bots (greedy, nothing recorded) do."""
    from alpha_poke.selfplay.player import SelfPlayPlayer

    monkeypatch.setenv("ALPHA_PROGRESS", "all")
    hook = pr.Hook.make()
    assert hook is not None
    assert SelfPlayPlayer.eval_only(hook, greedy=False, record=True) is None
    assert SelfPlayPlayer.eval_only(hook, greedy=True, record=True) is None
    assert SelfPlayPlayer.eval_only(hook, greedy=True, record=False) is hook


# ---- 2026-11-12: the A/B log's false firings (each test fails on the first version)


def test_no_futility_verdict_when_we_are_ko_d_first():
    """KO'd before moving, every move "does nothing": such (world, reply)s say nothing about the
    move (the log: Make It Rain into Earthquake, Earth Power into Bullet Punch)."""
    us = side([mon("vaporeon", ["surf", "icebeam"], types=("water", "typeless"), hp=10, spe=100),
               *BENCH])  # fmt: skip
    w = world(us, side([mon("tusk", ["earthquake"], types=("ground", "fighting"), spe=300)]))
    o = opts(("surf", 600, 0.30), ("icebeam", 400, 0.30))
    res = decide(o, "surf", [w], rules="futile,near_futile", theirs=[("earthquake", 1.0)])
    assert not res.changed
    assert res.notes["features"]["surf"]["informative"] == 0.0
    assert res.notes["features"]["surf"]["futile"] == 0.0


def test_no_futility_verdict_into_a_pivot():
    """Their U-turn ends the engine's turn at their switch (our move saved for the switch-in):
    the outcome equals doing nothing's, but our move was never carried out (the log's Surf into
    U-turn)."""
    us = side([mon("vaporeon", ["surf", "icebeam"], types=("water", "typeless"), spe=100), *BENCH])
    them = side([mon("tusk", ["uturn"], types=("ground", "fighting"), spe=300),
                 mon("kingambit", ["kowtowcleave"], types=("dark", "steel"))])  # fmt: skip
    o = opts(("surf", 600, 0.50), ("icebeam", 400, 0.50))
    res = decide(o, "surf", [world(us, them)], rules="futile", theirs=[("uturn", 1.0)])
    assert not res.changed and res.notes["features"]["surf"].get("informative", 0.0) == 0.0


def test_strict_futility_needs_every_reply():
    """Knock Off into a likely Protect: a no-op only if they Protect -- a guess, not strict (it
    hits a foe doing nothing); near_futile's partial tier only."""
    us = side([garganacl(["knockoff", "saltcure"]), *BENCH])
    them = side([mon("tusk", ["protect", "earthquake"], types=("ground", "fighting"),
                     item="leftovers")])  # fmt: skip
    o = opts(("knockoff", 600, 0.50), ("saltcure", 400, 0.50))
    res = decide(o, "knockoff", [world(us, them)], rules="futile", theirs=[("protect", 1.0)])
    assert not res.changed
    f = res.notes["features"]["knockoff"]
    assert f["futile"] == pytest.approx(1.0) and f["strict"] < pr.FUTILE_MIN


def test_tera_is_not_progress():
    """recover -> recover-tera "did something" (the tera); like is compared with like now, and a
    -tera option's own tera is not its effect."""
    w = world(side([garganacl()] + BENCH), side([mon("greattusk", ["bulkup", "earthquake"])]))
    o = opts(("recover", 600, 0.500), ("recover-tera", 400, 0.495))
    assert not decide(o, "recover", [w], rules="all", theirs=[("bulkup", 1.0)]).changed
    o = opts(("saltcure", 600, 0.500), ("recover-tera", 400, 0.495))
    assert not decide(o, "saltcure", [w], rules="all", theirs=[("bulkup", 1.0)]).changed
    # a tera Recover at full HP is as futile as the plain one
    o = opts(("recover-tera", 600, 0.500), ("saltcure-tera", 400, 0.495))
    res = decide(o, "recover-tera", [w], rules="futile", theirs=[("bulkup", 1.0)])
    assert res.chosen == "saltcure-tera"


def test_opponent_root_options_include_switches():
    """The batched record's opponent slots: moves 0-3, tera 4-7, switch 8 + team index."""
    st = world(side([garganacl()]), side([mon("greattusk", ["bulkup", "earthquake"]),
                                          mon("kingambit", ["kowtowcleave"])]))  # fmt: skip
    visits = [0] * 14
    visits[1], visits[4], visits[9] = 30, 10, 60
    got = dict(pr.opponent_root_options(st, visits))
    assert got == {"earthquake": 30.0, "bulkup-tera": 10.0, "switch kingambit": 60.0}


def test_decided_positions_are_left_alone():
    foe = side([mon("greattusk", ["bulkup", "earthquake"]), mon("kingambit", ["kowtowcleave"])],
               side_conditions=pe.SideConditions(stealth_rock=1))  # fmt: skip
    w = world(side([garganacl()] + BENCH), foe)
    for q in (0.01, 0.99):
        o = opts(("stealthrock", 700, q), ("saltcure", 300, q))
        assert not decide(o, "stealthrock", [w], rules="all").changed


def test_switch_chip_spares_ordinary_switches():
    """A neutral Stealth Rock (1/8) is every switch's cost: no penalty (the log: 130 changes)."""
    us = side([garganacl(["saltcure"]), mon("ogerpon", ["ivycudgel"], types=("grass", "typeless")),
               mon("moltres", ["hurricane"], types=("fire", "flying"), item="heavydutyboots")],
              side_conditions=pe.SideConditions(stealth_rock=1))  # fmt: skip
    w = world(us, side([mon("foe", ["powergem"], types=("rock", "poison"))]))
    o = opts(("switch ogerpon", 600, 0.600), ("switch moltres", 400, 0.590))
    assert not decide(o, "switch ogerpon", [w], rules="switch_chip").changed


def test_damage_is_no_answer_to_an_attacking_booster():
    """Against a +2 Attack Dragonite a strong attack is not an "answer" (it was: damage counted);
    Haze is."""
    us = side([mon("toxapex", ["haze", "surf", "toxic"], types=("poison", "water"), spa=400),
               *BENCH])  # fmt: skip
    foe = side([mon("dragonite", ["dragondance", "extremespeed"], types=("dragon", "flying")),
                mon("kingambit", ["kowtowcleave"])], attack_boost=2)  # fmt: skip
    o = opts(("toxic", 600, 0.50), ("surf", 400, 0.49))
    res = decide(o, "toxic", [world(us, foe)], rules="anti_setup", theirs=[("dragondance", 1.0)])
    assert res.chosen == "toxic" and not res.scores["surf"].get("anti_setup")


def test_loop_breaker_strict():
    o = opts(("protect", 600, 0.150), ("knockoff", 400, 0.145))
    # a low-value loop: often a comeback (#57) -- kept
    res = decide(o, "protect", [loop_world()], rules="loop_breaker", theirs=[("bodypress", 1.0)],
                 history=loop_history([0.15, 0.14, 0.15, 0.14, 0.15]), value=0.15)  # fmt: skip
    assert not res.changed and not res.notes["loop"]["flat"]
    # their choices unknown: no loop
    hist = loop_history([0.50, 0.49, 0.50, 0.49, 0.50])
    hist[2].theirs = None
    o = opts(("protect", 600, 0.500), ("knockoff", 400, 0.495))
    res = decide(o, "protect", [loop_world()], rules="loop_breaker", history=hist, value=0.5)
    assert not res.changed and "loop" not in res.notes
    # damage alone breaks nothing (the foe heals it back)
    us = side([garganacl(["recover", "protect", "saltcure"]), *BENCH])
    w = world(us, side([mon("zamazenta", ["irondefense", "bodypress"],
                            types=("fighting", "typeless"))]))  # fmt: skip
    o = opts(("protect", 600, 0.500), ("saltcure", 400, 0.495))
    res = decide(o, "protect", [w], rules="loop_breaker", theirs=[("bodypress", 1.0)],
                 history=loop_history([0.50, 0.49, 0.50, 0.49, 0.50]), value=0.5)  # fmt: skip
    assert res.notes["loop"]["flat"]
    # (Salt Cure's lasting volatile is not one of the loop's lasting effects: no change)
    assert not res.changed


def test_our_pivot_is_no_answer():
    """Our U-turn ends the engine's turn before their Iron Defense: their boosts "dropped" against
    doing nothing's (the log's U-turn as an anti-setup answer). An unfinished turn compares
    nothing."""
    us = side([mon("tusk", ["uturn", "earthquake"], types=("ground", "fighting"), spe=300), *BENCH])
    foe = side([mon("zamazenta", ["irondefense", "bodypress"], types=("fighting", "typeless"),
                    spe=100)], defense_boost=2)  # fmt: skip
    o = opts(("earthquake", 600, 0.50), ("uturn", 400, 0.495))
    res = decide(o, "earthquake", [world(us, foe)], rules="anti_setup",
                 theirs=[("irondefense", 1.0)])  # fmt: skip
    assert not res.changed and not res.scores.get("uturn")


def test_strict_futility_covers_every_move_of_theirs():
    """Mirror Coat fails against Slack Off, the one reply the search expected -- not against
    their special attack: no strict verdict; and Sucker Punch into a status move is a guess,
    near_futile's partial tier, never a change alone."""
    us = side([mon("milotic", ["mirrorcoat", "suckerpunch", "scald"], types=("water", "typeless")),
               *BENCH])  # fmt: skip
    foe = side([mon("slowking", ["slackoff", "psyshock"], types=("water", "psychic"), spe=50)])
    w = world(us, foe)
    o = opts(("mirrorcoat", 600, 0.50), ("scald", 400, 0.495))
    res = decide(o, "mirrorcoat", [w], rules="futile", theirs=[("slackoff", 1.0)])
    assert not res.changed and res.notes["features"]["mirrorcoat"]["strict"] < pr.FUTILE_MIN
    o = opts(("suckerpunch", 600, 0.50), ("scald", 400, 0.495))
    res = decide(o, "suckerpunch", [w], rules="near_futile", theirs=[("slackoff", 1.0)])
    assert not res.changed
    assert -pr.MIN_GAIN < res.scores["suckerpunch"]["near_futile"] < 0
