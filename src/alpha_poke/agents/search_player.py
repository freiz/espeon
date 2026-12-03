"""Search player: ISMCTS over belief-sampled worlds (design D12, rust/alpha_search).

Team preview (computed plan, lead) is the KnowledgePlayer's. Every decision: ``worlds``
determinizations from the belief model (engine_state.build_state) go to ONE information-set
tree; the time spent building them is taken out of the search budget. With a transformer model
(design D13) the per-world contexts (history, public-information bits, ratings, turn) come from
``net_context`` (their time is taken out of the budget too), the network gives the leaf values
and, with ``net_policy``, the PUCT priors (the network on the CPU, Rust inference; the GPU search
is selfplay.batcher's). The most visited option that maps to a legal order is played. Any failure
falls back to the KnowledgePlayer's heuristic decision (counted in ``search_fallbacks``).
"""

import asyncio
import json
import logging
import math
import os
import random
import time
from pathlib import Path

import alpha_search
from poke_env.player.battle_order import ForfeitBattleOrder

from alpha_poke.agents import net_context, progress_rules
from alpha_poke.agents.consistency import request_mismatch
from alpha_poke.agents.engine_state import build_worlds, engine_move_to_order
from alpha_poke.agents.knowledge_player import KnowledgePlayer, sync_tera_types
from alpha_poke.agents.oracle import check_mode as check_oracle
from alpha_poke.agents.oracle import true_sets
from alpha_poke.analysis.roles import to_id

log = logging.getLogger("alpha_poke.search")
TURN_CAP = int(os.environ.get("ALPHA_TURN_CAP", 300))  # = eval.arena.TURN_CAP


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _is_transformer(model_dir: str) -> bool:
    try:
        cfg = json.loads((Path(model_dir) / "config.json").read_text())
        return cfg.get("arch") == "transformer"
    except (OSError, ValueError):
        return False


# The players' final choice by a lower confidence bound, the constant of lcb_index /
# selfplay.player.greedy_choice. On by default 2026-11-12 to 2026-11-19 (protocol v7, the ladder
# agent: A/Bs at 1,600 iterations, +26 Elo [+9, +44] and +17 [+4, +30] over the most visited).
# Off by default since protocol v8 (2026-11-19, the registered decision rule): at 6,400
# iterations against EI-2's policy the most visited action scored +6.2 points [+4.2, +8.2] above
# it on fresh pairs (L1; D1 +8.0), 50.2% head to head; LCB with a dead zone was -4.7 [-6.6, -2.7]
# below the most visited (L2); against Foul Play +3.7 [-0.7, +8.0] for the most visited (FP, no
# veto). ALPHA_LCB=1 (search player) / ALPHA_LCB_A=1 (eval bots) gives LCB. Self-play's data
# generation keeps the most visited (SelfPlayPlayer's lcb default 0).
LCB_DEFAULT = 0.0


def lcb_margin() -> float:
    """(2026-11-17, off by default: 0 = LCB as before) LCB with a dead zone: an option LCB prefers
    over the most visited one is played only if its mean is ahead by more than this
    (ALPHA_LCB_MARGIN; doc/design-final-choice.md §5.4, the paper registry's L2)."""
    return _env_float("ALPHA_LCB_MARGIN", 0.0)


def lcb_index(
    orders: list, means: dict, total: int, lcb: float, margin: float | None = None
) -> int:
    """Which of the legal ``orders`` [(option, visit share, order)], most visited first, to play:
    the first, or with ``lcb`` > 0 the best mean - lcb / sqrt(visits) among those with at least a
    tenth of the top's visits (doc/results.md, "What a deeper search changes"), kept only if its
    mean is ahead of the first's by more than ``margin`` (lcb_margin() when None)."""
    if lcb <= 0:
        return 0
    visits = [s * total for _, s, _ in orders]
    near = [i for i, v in enumerate(visits) if v > 0 and v >= 0.1 * visits[0]]
    pick = max(near, key=lambda i: means[orders[i][0]] - lcb / math.sqrt(visits[i]), default=0)
    margin = lcb_margin() if margin is None else margin
    if margin > 0 and means[orders[pick][0]] - means[orders[0][0]] <= margin:
        return 0
    return pick


def choice_index(orders: list, means: dict, total: int, lcb: float, mix: float,
                 rng) -> tuple[int, list | None]:  # fmt: skip
    """The played one of ``orders`` (as lcb_index) and, with ``mix`` > 0 (issue #7), one drawn by
    visits among the options whose mean is within ``mix`` of that choice's -- the batched bots'
    selfplay.player.greedy_choice; also the options drawn among (None: no draw, one option)."""
    pick = lcb_index(orders, means, total, lcb)
    if mix <= 0:
        return pick, None
    from alpha_poke.selfplay.player import greedy_choice

    near = [c for c, _, _ in orders if means[c] >= means[orders[pick][0]] - mix]
    pick = greedy_choice([(i, s * total) for i, (_, s, _) in enumerate(orders)],
                         [means[c] for c, _, _ in orders], mix, rng, lcb=lcb)  # fmt: skip
    return pick, (near if len(near) > 1 else None)


class SearchPlayer(KnowledgePlayer):
    def __init__(
        self,
        *args,
        search_ms=None,
        threads=None,
        move_beta=None,
        worlds=None,
        model=None,
        net_policy=None,
        lead_ms=None,
        lead_scan=None,
        progress=None,
        progress_margin=None,
        opp_mix=None,
        oracle=None,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self.search_ms = search_ms or _env_int("ALPHA_SEARCH_MS", 1000)
        self.threads = threads or _env_int("ALPHA_SEARCH_THREADS", 1)  # Rust threads
        # (2026-11-08, the ladder) > 0: search_ms is a maximum, the search may end after this
        # many ms once the most visited option cannot be overtaken or the game is decided
        # (alpha_search Config::min_ms); 0 = always the whole time
        self.search_min_ms = _env_int("ALPHA_SEARCH_MIN_MS", 0)
        # (2026-11-08, issue #43; off by default) > 0: the lead chosen by searching the team
        # preview as a position this many ms (both sides' leads the root's joint switch: the
        # engine's singles team preview), else the rule's (KnowledgePlayer.make_plan)
        self.lead_ms = lead_ms if lead_ms is not None else _env_int("ALPHA_LEAD_SEARCH_MS", 0)
        # (tests of the lead search only) a file: every game's searched lead and the rule's are
        # written there and the game forfeited at once -- the scan before an A/B, which then plays
        # only the pairs where a lead differs (2026-11-08, the user: a pair whose two games would
        # both lead as the rule teaches the A/B nothing)
        self.lead_scan = (lead_scan if lead_scan is not None
                          else os.environ.get("ALPHA_LEAD_SCAN") or "")  # fmt: skip
        self._skip: set[str] = set()
        self.search_fallbacks = 0
        self.revives = 0  # Revival Blessing choices (searched per candidate)
        self.mismatches = 0  # decisions whose request offered options the engine state lacked
        # sampled moves x team-conditioned move marginal ** move_beta (0 = archetype only; default
        # 1 since 2026-10-06: coverage of later revealed moves 61.7% -> 77.3%, design D11)
        self.move_beta = move_beta if move_beta is not None else _env_float("ALPHA_MOVE_BETA", 1.0)
        self.worlds = worlds or _env_int("ALPHA_ISMCTS_WORLDS", 32)
        # leaf values (and priors) from a trained network (run directory, design D13); None =
        # poke-engine's handcrafted evaluation
        self.model = model or os.environ.get("ALPHA_SEARCH_MODEL") or None
        if self.model and not _is_transformer(self.model):
            raise ValueError(f"{self.model}: not a transformer run (the only network)")
        self.model_transformer = bool(self.model)
        # > 0: a fixed number of iterations (leaves) per decision instead of the time budget
        # (equal-work comparisons, e.g. GPU vs CPU search)
        self.search_iterations = _env_int("ALPHA_SEARCH_ITERATIONS", 0)
        # (2026-11-04; on by default 2026-11-12 to 2026-11-19, off since protocol v8; ALPHA_LCB=1
        # turns it on) the final choice by a lower confidence bound: lcb_index
        self.lcb = _env_float("ALPHA_LCB", LCB_DEFAULT)
        # (2026-11-09, issue #7; off by default) > 0: a guess played mixed -- among the options
        # whose mean value is within this margin of the chosen one's, one drawn by visits
        # (selfplay.player.greedy_choice, the batched bots' ALPHA_MIX); 0 = always the same
        # choice in the same position, which a repeat opponent on the ladder learned to exploit
        self.mix = _env_float("ALPHA_SEARCH_MIX", 0.0)
        # (2026-11-09, issue #45; off by default -- self-play never sets it) the opponent game
        # database (opponents.OpponentDB's file): a repeat opponent's past sets in a share of the
        # worlds (engine_state.history_known); read once per battle (the games before this one)
        self.opp_history = os.environ.get("ALPHA_OPP_HISTORY") or ""
        self._histories: dict[str, dict] = {}
        # (not the decision's seeded rng: a different draw per game)
        self._mix_rng = random.Random()
        # PUCT with the network's policy priors: None = off, "both" = both sides, "ours" = ours
        # only (the opponent keeps UCB1)
        self.net_policy = net_policy or os.environ.get("ALPHA_NET_POLICY") or None
        # the moves-left term of the CPU search (ALPHA_ML "slope,cap,threshold"; design v6)
        from alpha_poke.selfplay.batcher import parse_ml

        self.ml = parse_ml(os.environ.get("ALPHA_ML"))
        assert self.net_policy in (None, "both", "ours"), self.net_policy
        # (2026-11-11, issue #57; off by default) the progress tie-break among the near ties of
        # the final choice (agents.progress_rules): rules (ALPHA_PROGRESS, comma-separated or
        # "all") and value margin (ALPHA_PROGRESS_MARGIN); None = off, the choice untouched
        self.progress = progress_rules.Hook.make(progress, progress_margin)
        self._theirs = None  # (the last search's opponent root options: the hook's replies)
        # (2026-11-13, issue #7; off by default) > 0: the search's opponent plays by intuition at
        # this weight -- each of its selections drawn from its priors with this probability, else
        # its best response (alpha_search Config::opp_mix; needs net_policy "both"); 0 = the call
        # unchanged
        self.opp_mix = (
            float(opp_mix) if opp_mix not in (None, "") else _env_float("ALPHA_OPP_MIX", 0.0)
        )
        # (2026-11-13, the paper's C7 / C8, issue #65; off by default) "sets" / "moves": the worlds'
        # opposing sets (or moves) the true ones (agents.oracle) -- local games only: the arena
        # gives the opponent's team before each game (set_opponent_team)
        self.oracle = check_oracle(oracle)
        self._oracle_sets: dict | None = None
        # (2026-11-13, the paper's reporting) per battle: each decision's [start time, seconds,
        # iterations] and the lead's seconds, taken by the arena after the game (pop_decisions);
        # decisions that raised (no legal decision: an agent failure), counted
        self.decision_log: dict[str, list] = {}
        self.lead_seconds: dict[str, float] = {}
        self.decision_errors = 0
        self._iters: dict[str, int] = {}
        self._evals: dict[str, int] = {}  # (the batched search's network evaluations)

    def set_opponent_team(self, packed: str | None) -> None:
        """The opponent's true team of the next game (a packed team; the oracle's: off, kept
        unused)."""
        self._oracle_sets = true_sets(packed) if self.oracle and packed else None

    def _oracle_kw(self) -> dict:
        """build_worlds' ``oracle`` when the switch is on (issue #65), else nothing."""
        mode = getattr(self, "oracle", None)  # (a player built without __init__: off)
        if not mode:
            return {}
        if self._oracle_sets is None:
            raise RuntimeError("oracle on, but no opponent team given (set_opponent_team)")
        return {"oracle": (mode, self._oracle_sets)}

    def _log_decision(self, tag: str, t0: float) -> None:
        if tag not in self.decision_log and len(self.decision_log) >= 64:  # (bounded: the ladder)
            self.decision_log.pop(next(iter(self.decision_log)))
        self.decision_log.setdefault(tag, []).append(
            [round(t0, 3), round(time.time() - t0, 4), self._iters.pop(tag, None),
             self._evals.pop(tag, None)]
        )  # fmt: skip

    def _fault(self, battle) -> None:
        """(the protocol acceptance's fault injection only; off unless ALPHA_FAULT_AT is set)
        ALPHA_FAULT_AT="<name prefix>:<turn>": the player whose name starts so raises from that
        turn on -- no legal decision, the arena's agent failure."""
        spec = os.environ.get("ALPHA_FAULT_AT")
        if spec:
            who, turn = spec.rsplit(":", 1)
            if self.username.startswith(who) and battle.turn >= int(turn):
                raise RuntimeError(f"injected fault (ALPHA_FAULT_AT={spec})")

    def pop_decisions(self, tag: str) -> dict:
        """A finished battle's decision log (arena rows): {"dec": [[start, seconds, iterations,
        network evaluations (the batched search's; else None)]],
        "lead_s": the lead's seconds or None}."""
        return {"dec": self.decision_log.pop(tag, []), "lead_s": self.lead_seconds.pop(tag, None)}

    async def teampreview(self, battle) -> str:
        """The rule's plan and order (KnowledgePlayer); with ``lead_ms`` the lead searched instead
        (``_search_lead``), the rest in the rule's order; any failure: the rule's."""
        t0 = time.time()
        try:
            order = await super().teampreview(battle)
        except BaseException:
            self.decision_errors += 1
            raise
        self.lead_seconds[battle.battle_tag] = round(time.time() - t0, 4)
        if self.lead_ms <= 0 or not order.startswith("/team "):
            return order
        try:
            lead = self._search_lead(battle)
        except (KeyboardInterrupt, SystemExit, asyncio.CancelledError):
            raise
        except BaseException:  # noqa: BLE001 - the rule's lead, never a lost game
            log.exception("lead search failed; the rule's lead")
            return order
        finally:
            self.lead_seconds[battle.battle_tag] = round(time.time() - t0, 4)
        if lead is None:
            return order
        digits = order.split()[1]
        if self.lead_scan:  # (the scan: both leads written, the game forfeited)
            self._skip.add(battle.battle_tag)
            ours = list(battle.team.values())
            with open(self.lead_scan, "a", encoding="utf-8") as f:
                f.write(json.dumps({"battle": battle.battle_tag,
                                    "searched": to_id(ours[lead].species),
                                    "rule": to_id(ours[int(digits[0]) - 1].species)}) + "\n")  # fmt: skip
            return order
        return "/team " + str(lead + 1) + "".join(d for d in digits if d != str(lead + 1))

    def _search_lead(self, battle) -> int | None:
        """The team preview searched as a position (issue #43): the belief's worlds of the preview
        (our six known, the opponent's six drawn), the engine's team preview on, both sides'
        root options their leads; our most visited one (its index in battle.team's order)."""
        t0 = time.time()
        names = self._opp_team_names(battle)
        rng = random.Random(f"{battle.battle_tag}:lead")
        states = build_worlds(battle, self.belief, names, rng, self.worlds,
                              move_beta=self.move_beta, **self._history_kw(battle),
                              **self._oracle_kw())  # fmt: skip
        texts = []
        for st in states:
            parts = st.to_string().split("/")
            parts[5] = "true"  # (State's team_preview)
            texts.append("/".join(parts))
        ctxs = (
            net_context.contexts(battle, states, net_context.needs_post(self.model))
            if self.model_transformer
            else None
        )
        ours, n, _, _, theirs = alpha_search.ismcts(
            texts, self.lead_ms, threads=self.threads, model_dir=self.model,
            use_policy=self.net_policy is not None, policy_opponent=self.net_policy == "both",
            contexts=ctxs, ml=self.ml, opponent=True, **self._opp_mix_kw(),
        )  # fmt: skip
        mons = [m.split(",")[0].lower() for m in texts[0].split("/")[0].split("=")[:6]]
        total = sum(v for _, v, _ in ours) or 1
        ranked = sorted(ours, key=lambda x: -x[1])
        best = ranked[0][0] if ranked else ""
        idx = (
            mons.index(best.removeprefix("switch "))
            if best.removeprefix("switch ") in mons
            else None
        )
        if self.trace_dir:
            tt = sum(v for _, v, _ in theirs) or 1
            row = {
                "turn": 0,
                "lead": True,
                "value": round(sum(v * q for _, v, q in ours) / total, 3),
                "search": [[c, round(v / total, 3), round(q, 3)] for c, v, q in ranked[:6]],
                "theirs": [
                    [c, round(v / tt, 3)] for c, v, _ in sorted(theirs, key=lambda x: -x[1])[:6]
                ],
                "chosen": best,
                "rule": self.plans[battle.battle_tag].lead
                if battle.battle_tag in self.plans
                else None,
                "iterations": n,
                "seconds": round(time.time() - t0, 2),
            }
            d = Path(self.trace_dir)
            d.mkdir(parents=True, exist_ok=True)
            with open(d / f"{battle.battle_tag}_{self.username}.jsonl", "a", encoding="utf-8") as f:
                f.write(json.dumps(row) + "\n")
        return idx

    def choose_move(self, battle):
        from alpha_poke.agents.speed import record_choice

        if battle.battle_tag in self._skip:
            return ForfeitBattleOrder()
        t0 = time.time()
        try:
            self._fault(battle)
            order = self._choose_move(battle)
        except BaseException:  # (no legal decision: the arena's agent failure)
            self.decision_errors += 1
            raise
        self._log_decision(battle.battle_tag, t0)
        record_choice(battle, order)  # (the speed observations: our own move each turn)
        return order

    def _choose_move(self, battle):
        if battle.turn >= TURN_CAP:  # evaluation: a draw at the cap (eval.arena scores it 0.5)
            return ForfeitBattleOrder()
        try:
            order = self._search(battle)
            if order is not None:
                return order
        except (KeyboardInterrupt, SystemExit, asyncio.CancelledError):
            raise
        except BaseException as e:  # noqa: BLE001 - never lose (or hang) a game to a search bug;
            # BaseException: an engine panic (pyo3 PanicException) is not an Exception
            log.exception("search failed; heuristic decision")
            self._trace_fallback(battle, f"error: {e!r}"[:300])
        self.search_fallbacks += 1
        return super().choose_move(battle)

    def _history_kw(self, battle) -> dict:
        """build_worlds' ``history`` for this battle's opponent ({} when off or unknown): the
        database's sets of the games before this one, read at the battle's first decision."""
        if not self.opp_history:
            return {}
        tag = battle.battle_tag
        if tag not in self._histories:
            hist = {}
            try:
                from alpha_poke.agents.opponents import OpponentDB

                name = battle.opponent_username or ""
                hist = OpponentDB.load(self.opp_history).history_sets(name, now=time.time())
                if hist:
                    log.info("%s: history of %s (%d species)", tag, name, len(hist))
            except Exception:  # (a missing / broken database: the belief alone)
                log.exception("opponent history unavailable")
            self._histories[tag] = hist
        return {"history": self._histories[tag]} if self._histories[tag] else {}

    def _opp_mix_kw(self) -> dict:
        """The search's ``opp_mix`` argument when the switch is on (issue #7), else nothing."""
        mix = getattr(self, "opp_mix", 0.0)  # (a player built without __init__: off)
        return {"opp_mix": mix} if mix > 0 else {}

    def _run(self, states, ctxs, budget: int, rng) -> tuple[list, int]:
        """A search of ``states`` (``budget`` ms): ([(option, visits, mean value)], iterations);
        with the progress hook on, the opponent's root options in ``_theirs`` (the search
        returns them, it searches the same)."""
        res = alpha_search.ismcts(
            [s.to_string() for s in states],
            budget,
            iterations=self.search_iterations,
            threads=self.threads,
            model_dir=self.model,
            use_policy=self.net_policy is not None,
            policy_opponent=self.net_policy == "both",
            contexts=ctxs,
            ml=self.ml,
            **({"min_ms": min(self.search_min_ms, budget)} if self.search_min_ms > 0 else {}),
            **({"opponent": True} if self.progress is not None else {}),
            **self._opp_mix_kw(),
        )
        self._theirs = res[4] if len(res) > 4 else None
        return res[0], res[1]

    def _revive(self, battle):
        """Revival Blessing's choice (a fainted mon back at half HP; the engine's own pick, L166,
        needs the foe's pending move, unknown here): each candidate's state after it, searched (the time split between them), the best root
        value. (2026-10-11: the search ran as for a switch, its options -- live benched mons --
        had no order, and the heuristic chose.)"""
        cands = list(battle.available_switches)
        if len(cands) <= 1:
            return self.create_order(cands[0]) if cands else None
        names = self._opp_team_names(battle)
        rng = random.Random(f"{battle.battle_tag}:{battle.turn}:revive")
        budget = max(20, self.search_ms // len(cands))
        vals = {}
        for m in cands:
            states = build_worlds(battle, self.belief, names, rng, self.worlds,
                                  move_beta=self.move_beta, force_switch=False, revived=m.species,
                                  **self._history_kw(battle), **self._oracle_kw())  # fmt: skip
            ctxs = (
                net_context.contexts(battle, states, net_context.needs_post(self.model))
                if self.model_transformer
                else None
            )
            ours, _ = self._run(states, ctxs, budget, rng)
            total = sum(v for _, v, _ in ours) or 1
            vals[m.species] = sum(v * q for _, v, q in ours) / total
        self.revives += 1
        best = max(cands, key=lambda m: vals[m.species])
        log.info("revive (%s turn %d): %s", battle.battle_tag, battle.turn, vals)
        return self.create_order(best)

    def _search(self, battle):
        sync_tera_types(battle)
        if battle.reviving:
            return self._revive(battle)
        if battle.active_pokemon is None or battle.opponent_active_pokemon is None:
            self._trace_fallback(battle, "no active pokemon")
            return None
        names = self._opp_team_names(battle)
        rng = random.Random(f"{battle.battle_tag}:{battle.turn}:{len(battle.available_moves)}")
        t0 = time.time()
        states = build_worlds(battle, self.belief, names, rng, self.worlds,
                              move_beta=self.move_beta, **self._history_kw(battle),
                              **self._oracle_kw())  # fmt: skip
        issues = request_mismatch(battle, states[0])
        if issues:
            self.mismatches += 1
            log.warning("request / engine state mismatch (%s turn %d): %s", battle.battle_tag,
                        battle.turn, issues)  # fmt: skip
        ctxs = (
            net_context.contexts(battle, states, net_context.needs_post(self.model))
            if self.model_transformer
            else None
        )
        budget = max(20, self.search_ms - int((time.time() - t0) * 1000))
        ours, n = self._run(states, ctxs, budget, rng)
        self._iters[battle.battle_tag] = n
        total = sum(v for _, v, _ in ours) or 1
        ranked = sorted(((c, v / total) for c, v, _ in ours), key=lambda kv: -kv[1])
        means = {c: q for c, _, q in ours}
        value = sum(v * q for _, v, q in ours) / total
        orders = [(c, s, engine_move_to_order(self, battle, c)) for c, s in ranked]
        orders = [(c, s, o) for c, s, o in orders if o is not None]
        if not orders:
            self._trace_fallback(battle, f"no legal order among {[c for c, _ in ranked[:6]]}")
            return None
        pick, drawn = choice_index(orders, means, total, self.lcb, self.mix, self._mix_rng)
        progress = None
        if self.progress is not None:  # (after lcb / mix: on their choice and its near ties)
            pick, progress = self._progress(battle, orders, means, total, pick, states, value)
        chosen, _, order = orders[pick]
        if self.trace_dir:
            self._trace_search(battle, ranked, means, value, chosen, n, time.time() - t0, drawn,
                               progress)  # fmt: skip
        return order

    def _progress(
        self, battle, orders, means, total, pick, states, value
    ) -> tuple[int, dict | None]:
        """The progress hook on the final choice (issue #57): the option to play (its index in
        ``orders``) and the firing's trace (None: the choice stands)."""
        opts = [progress_rules.RootOption(c, s * total, means[c]) for c, s, _ in orders]
        theirs = [(c, v) for c, v, _ in self._theirs or []] or None
        res = self.progress.apply(battle, opts, orders[pick][0], states, theirs=theirs, value=value)
        if res.changed:
            pick = next(i for i, (c, _, _) in enumerate(orders) if c == res.chosen)
        self.progress.record(battle, orders[pick][0], value)
        return pick, (res.trace() if res.changed else None)

    def forget(self, tag: str) -> None:
        super().forget(tag)
        if self.progress is not None:
            self.progress.forget(tag)

    def _trace_fallback(self, battle, reason: str) -> None:
        """Why the search gave no order (the heuristic decides instead)."""
        if not self.trace_dir:
            return
        row = {
            "turn": battle.turn,
            "fallback": reason,
            "force_switch": battle.force_switch,
            "moves": [m.id for m in battle.available_moves],
            "switches": [m.species for m in battle.available_switches],
        }
        d = Path(self.trace_dir)
        d.mkdir(parents=True, exist_ok=True)
        with open(d / f"{battle.battle_tag}_{self.username}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")

    def _trace_search(self, battle, ranked, means, value, chosen, iters, seconds,
                      drawn=None, progress=None) -> None:  # fmt: skip
        """One decision: ``search`` [option, visit share, its mean value], ``value`` the root's
        (the visit-weighted mean: the search's estimate of our winning chance, 2026-10-29: for
        the game reviews); ``drawn`` the options a mixed choice was drawn among (``mix``);
        ``progress`` the progress tie-break's change (rules, margin, both options; issue #57)."""
        me, opp = battle.active_pokemon, battle.opponent_active_pokemon
        row = {
            "turn": battle.turn,
            "me": me.species,
            "me_hp": round(me.current_hp_fraction, 3),
            "opp": opp.species,
            "opp_hp": round(opp.current_hp_fraction, 3),
            "our_fainted": sum(m.fainted for m in battle.team.values()),
            "their_fainted": sum(m.fainted for m in battle.opponent_team.values()),
            "value": round(value, 3),
            "search": [[c, round(s, 3), round(means[c], 3)] for c, s in ranked[:6]],
            "chosen": chosen,
            "iterations": iters,
            "seconds": round(seconds, 2),
            **({"drawn": drawn} if drawn else {}),
            **({"progress": progress} if progress else {}),
        }
        d = Path(self.trace_dir)
        d.mkdir(parents=True, exist_ok=True)
        with open(d / f"{battle.battle_tag}_{self.username}.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(row) + "\n")
