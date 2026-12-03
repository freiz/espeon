"""The self-play player (design D15-2/3): ISMCTS with the network on the GPU, search settings of
D5 (playout cap randomization, root noise, the move sampled from the visits), and a record of
every decision: the root's network input (world 0 and its context) and the search result in
the network's action slots (``BatchSearch.record``).

Records stay on the player per battle (``records[battle_tag]``); the runner collects them after
each game and adds what only the whole game knows (outcome, the true teams)."""

import asyncio
import logging
import math
import random
import time

from poke_env.player.battle_order import ForfeitBattleOrder

from alpha_poke.agents import net_context, progress_rules
from alpha_poke.agents.consistency import request_mismatch
from alpha_poke.agents.engine_state import build_worlds, engine_move_to_order
from alpha_poke.agents.knowledge_player import KnowledgePlayer, sync_tera_types
from alpha_poke.agents.search_player import SearchPlayer
from alpha_poke.train.positions import KIND_FORCED, KIND_MAIN, KIND_PIVOT

log = logging.getLogger(__name__)


def foe_move_weights(state, rec: dict) -> dict[str, float]:
    """The opponent's root visits by move id (``BatchSearch.record``'s ``opp_visits``: its action
    slots in world 0 -- moves 0-3, the same with tera 4-7; switches left out)."""
    side = state.side_two
    moves = [m.id for m in side.pokemon[int(side.active_index)].moves]
    out: dict[str, float] = {}
    for i, v in enumerate(rec.get("opp_visits") or []):
        if i < 8 and v > 0 and i % 4 < len(moves) and moves[i % 4] != "none":
            out[moves[i % 4]] = out.get(moves[i % 4], 0.0) + float(v)
    return out


def order_is(order, name: str) -> bool:
    """Is the poke-env ``order`` the searched option ``name`` ('earthquake', 'earthquake-tera',
    'switch greattusk')?"""
    o = order.order
    if name.startswith("switch "):
        return getattr(o, "species", None) == name.split(" ", 1)[1]
    tera = name.endswith("-tera")
    return getattr(o, "id", None) == name.removesuffix("-tera") and bool(order.terastallize) == tera


def greedy_choice(options: list[tuple[int, int]], mean: list[float], mix: float, rng,
                  by_value: float = 0.0, lcb: float = 0.0) -> int:  # fmt: skip
    """The evaluation's choice from the root's (option, visits): the most visited, or with
    ``mix`` > 0 one drawn by visits among the options whose value is within ``mix`` of the most
    visited one's (a guess between near-equal options played mixed, not always the same).
    ``by_value`` > 0 (2026-11-04, doc/results.md "What a deeper search changes"; off by default):
    the best mean among the options with at least this share of the top's visits, in place of
    the most visited. ``lcb`` > 0 (the same day, off by default): the best mean - lcb / sqrt(visits)
    among the options with at least a tenth of the top's visits, a lower confidence bound as in
    Leela and KataGo."""
    top = max(options, key=lambda o: o[1])
    best = top[0]
    if lcb > 0:
        from alpha_poke.agents.search_player import lcb_margin

        seen = [(i, v) for i, v in options if v > 0 and v >= 0.1 * top[1]]
        best = max(seen, key=lambda o: mean[o[0]] - lcb / math.sqrt(o[1]), default=top)[0]
        margin = lcb_margin()  # (2026-11-17, off by default) the dead zone, as lcb_index
        if margin > 0 and mean[best] - mean[top[0]] <= margin:
            best = top[0]
    if by_value > 0:
        seen = [i for i, v in options if v > 0 and v >= by_value * top[1]]
        best = max(seen, key=lambda i: mean[i], default=best)
    if mix <= 0:
        return best
    near = [(i, v) for i, v in options if mean[i] >= mean[best] - mix]
    if len(near) < 2:
        return best
    return rng.choices([i for i, _ in near], weights=[v for _, v in near])[0]


def merge_determinized(recs: list[dict]) -> dict:
    """The root statistics of independent one-world searches merged as Foul Play merges its
    determinized searches: per action slot the visits summed and the mean value weighted by them;
    the slot's name from any search that has it; legal if legal in any; the priors averaged; the
    root value weighted by each search's visits; the opponent's visits summed slot by slot (their
    options may differ between worlds: a diagnostic only)."""
    if len(recs) == 1:
        return recs[0]
    n = len(recs[0]["visits"])
    visits = [sum(r["visits"][i] for r in recs) for i in range(n)]
    mean = []
    for i in range(n):
        w = sum(r["visits"][i] for r in recs)
        mean.append(
            sum(r["visits"][i] * r["mean"][i] for r in recs) / w if w else recs[0]["mean"][i]
        )
    names = [
        next((r["names"][i] for r in recs if r["names"][i]), recs[0]["names"][i]) for i in range(n)
    ]
    totals = [sum(r["visits"]) for r in recs]
    q = (sum(t * r["q"] for t, r in zip(totals, recs, strict=True)) / sum(totals)
         if sum(totals) else recs[0]["q"])  # fmt: skip
    out = dict(recs[0])
    out.update(
        visits=visits,
        mean=mean,
        names=names,
        q=q,
        legal=[any(r["legal"][i] for r in recs) for i in range(n)],
        prior=[sum(r["prior"][i] for r in recs) / len(recs) for i in range(n)],
        opp_visits=[
            sum(r["opp_visits"][i] for r in recs) for i in range(len(recs[0]["opp_visits"]))
        ],
        opp_unmapped=sum(r.get("opp_unmapped", 0) for r in recs),
    )
    return out


class SelfPlayPlayer(SearchPlayer):
    """``batcher``: the process's ``selfplay.batcher.Batcher`` (shared by all its games);
    ``choose_move`` is asynchronous (poke-env awaits it), so other games go on while this one
    waits for its search."""

    def __init__(self, *args, batcher=None, full_frac: float = 0.25, full_iters: int = 3000,
                 fast_iters: int = 600, fast_worlds: int = 16,
                 noise: tuple[float, float] = (0.1, 10.0), turn_cap: int = 300, seed: int = 0,
                 greedy: bool = False, record: bool = True, temp_turns: int = 8,
                 temp_late: float = 0.25, loop: tuple | None = None, mix: float = 0.0,
                 by_value: float = 0.0, lcb: float = 0.0,
                 ratings: tuple | None = None, plan: str | None = None, determinize: int = 0,
                 **kwargs):  # fmt: skip
        super().__init__(*args, **kwargs)
        self.ratings = ratings  # (the network's rating input; None: the log's -- net_context)
        assert self.model_transformer and batcher is not None
        self.batcher = batcher
        self.full_frac, self.full_iters, self.fast_iters = full_frac, full_iters, fast_iters
        self.fast_worlds, self.noise, self.turn_cap = fast_worlds, noise, turn_cap
        self.search_timeout = 120.0
        self.rng = random.Random(seed)
        self.records: dict[str, list[dict]] = {}
        # evaluation (eval.bots g_ma / g_mb): the most visited option, nothing recorded
        self.greedy, self.record = greedy, record
        # greedy, mixed where it is a guess (2026-10-31, gen9ou-demo-fp-281900 turn 35: a
        # simultaneous-move guess played as a pure choice is exploitable -- the matrix games'
        # most visited option alone 0.17-0.5 exploitable, the visit mix 0.02-0.07): the options
        # whose value is within ``mix`` of the most visited one's are drawn by their visits
        self.mix = mix
        if by_value > 0 and lcb > 0:  # (2026-11-12 review: by_value would override lcb silently)
            raise ValueError("by_value and lcb are two final-choice rules: set one (ALPHA_LCB_A=0)")
        self.by_value, self.lcb = by_value, lcb
        # (#58 T1, off by default) a plan-executing player: every search biased toward one long
        # plan (selfplay.batcher.submit's ``plan``)
        self.plan = plan
        # (2026-11-13, the paper's ablation; off by default) > 0: Foul Play's scheme with our network
        # -- this many determinized worlds, each searched in its own one-world tree with an equal
        # share of the iterations (the same total leaf evaluations), the root's statistics summed
        # (merge_determinized); 0 = one ISMCTS tree over all the worlds
        self.determinize = determinize
        # the move: sampled from the visits ** (1 / tau), tau = 1 for the first ``temp_turns``
        # turns (variety), then ``temp_late`` (AlphaZero / KataGo: later blunders would make
        # the outcome a noisy label of the position: in gen 2 only 58% of the moves played were
        # the most visited)
        self.temp_turns, self.temp_late = temp_turns, temp_late
        # stalling loops (2026-10-14, design "stall loops"): (quiet, switches, window, tau, eps):
        # when no mon has fainted for ``quiet`` turns and this side switched in ``switches`` of
        # its last ``window`` turns, its moves are sampled at ``tau`` with root noise ``eps``
        # (the loop broken and played out, its states get outcomes); None: off
        self.loop = loop
        # the request each battle's last record answered (a refused choice drops its record)
        self._record_request: dict[str, int] = {}
        self.dropped_records = 0
        # the opponent's root visits by move id at each battle's last turn-start search, (turn,
        # weights): its move still to come after our pivot that turn is drawn from them
        # (engine_state.build_state foe_pending; 2026-10-22 review)
        self._foe_moves: dict[str, tuple[int, dict]] = {}
        # the progress tie-break (issue #57; SearchPlayer's hook): the evaluation bots' only
        # (eval.bots g_ma / g_mb: greedy, nothing recorded) -- self-play data never uses it
        self.progress = self.eval_only(self.progress, self.greedy, self.record)

    @staticmethod
    def eval_only(hook, greedy: bool, record: bool):
        """The progress hook for an evaluation bot (greedy, nothing recorded); None otherwise."""
        return hook if greedy and not record else None

    def choose_move(self, battle):
        return self._choose_and_record(battle)

    async def _choose_and_record(self, battle):
        from alpha_poke.agents.speed import record_choice

        if battle.battle_tag in self._skip:  # (a lead test's skipped game: SearchPlayer)
            from poke_env.player.battle_order import ForfeitBattleOrder

            return ForfeitBattleOrder()
        t0 = time.time()
        try:
            self._fault(battle)
            order = await self._choose_selfplay(battle)
        except BaseException:  # (no legal decision: the arena's agent failure)
            self.decision_errors += 1
            raise
        self._log_decision(battle.battle_tag, t0)
        record_choice(battle, order)  # (the speed observations: our own move each turn)
        return order

    def looping(self, battle) -> bool:
        """This side in a stalling loop (``loop``), from the battle's log (kept on the battle,
        fed the new messages)."""
        if not self.loop:
            return False
        quiet, switches, window = self.loop[:3]
        data = battle._replay_data
        n, st = getattr(battle, "_alpha_loop", (0, None))
        if st is None or n > len(data):
            n, st = 0, {"turn": 0, "faint": 0, "switched": False, "turns": []}
        me = battle.player_role or "p1"
        for m in data[n:]:
            if len(m) < 3:
                continue
            if m[1] == "turn":
                if st["turn"] > 0:
                    st["turns"] = (st["turns"] + [st["switched"]])[-window:]
                st["turn"], st["switched"] = int(m[2]), False
            elif m[1] == "switch" and m[2].startswith(me) and st["turn"] > 0:
                st["switched"] = True
            elif m[1] == "faint":
                st["faint"] = st["turn"]
        battle._alpha_loop = (len(data), st)
        return st["turn"] - st["faint"] >= quiet and sum(st["turns"]) >= switches

    async def _choose_selfplay(self, battle):
        if battle.turn >= self.turn_cap:
            # stalling loops (e.g. endless switching): end the game; the runner marks it capped
            # (its decisions valued as a draw: selfplay.convert)
            return ForfeitBattleOrder()
        try:
            order = await self._search_async(battle)
            if order is not None:
                return order
        except (KeyboardInterrupt, SystemExit, asyncio.CancelledError):
            raise
        except BaseException:  # noqa: BLE001 - never lose a game to a search bug
            log.exception("self-play search failed; heuristic decision")
        self.search_fallbacks += 1
        return KnowledgePlayer.choose_move(self, battle)

    async def _revive_async(self, battle):
        """Revival Blessing's choice (SearchPlayer._revive): each candidate's state after it,
        a fast search each (in parallel on the batcher), the best root value; not recorded (no
        such action in the network's slots)."""
        cands = list(battle.available_switches)
        if len(cands) <= 1:
            return self.create_order(cands[0]) if cands else None
        names = self._opp_team_names(battle)
        futs = []
        for m in cands:
            states = build_worlds(battle, self.belief, names, self.rng, self.fast_worlds,
                                  move_beta=self.move_beta, force_switch=False, revived=m.species,
                                  **self._history_kw(battle), **self._oracle_kw())  # fmt: skip
            ctxs = net_context.contexts(battle, states, self.batcher.post, self.ratings)
            futs.append((m, self.batcher.submit([s.to_string() for s in states], ctxs,
                                                self.fast_iters, self.rng.randrange(1 << 30),
                                                (0.0, 10.0), plan=self.plan)))  # fmt: skip
        vals = {}
        for m, fut in futs:
            res = await asyncio.wait_for(asyncio.wrap_future(fut), timeout=self.search_timeout)
            vals[m.species] = res[0]["q"]
        self.revives += 1
        best = max(cands, key=lambda m: vals[m.species])
        log.info("revive (%s turn %d): %s", battle.battle_tag, battle.turn, vals)
        return self.create_order(best)

    async def _search_async(self, battle):
        sync_tera_types(battle)
        if battle.reviving:
            return await self._revive_async(battle)
        me = battle.active_pokemon
        if me is None or battle.opponent_active_pokemon is None:
            log.warning("no search (%s turn %d): no active mon", battle.battle_tag, battle.turn)
            return None
        # a single legal option (must recharge, Struggle, one mon left to switch in): play it,
        # nothing to search or learn (the engine's state may even disagree, e.g. it lets a
        # recharging mon switch)
        moves, switches = battle.available_moves, battle.available_switches
        if len(moves) + len(switches) == 1 and not battle.can_tera:
            return self.create_order((moves or switches)[0])
        if battle.force_switch:
            kind = KIND_FORCED if me.fainted else KIND_PIVOT
        else:
            kind = KIND_MAIN
        t0 = time.time()
        full = self.rng.random() < self.full_frac
        n_worlds = self.worlds if full else self.fast_worlds
        if self.determinize > 0:
            n_worlds = self.determinize
        names = self._opp_team_names(battle)
        last = self._foe_moves.get(battle.battle_tag)
        pending = last[1] if kind == KIND_PIVOT and last and last[0] == battle.turn else None
        # (the opponent's history sets, as the CPU search's -- 2026-11-12 review: the batched
        # player left them out; off unless ALPHA_OPP_HISTORY, the self-play bots have none)
        states = build_worlds(battle, self.belief, names, self.rng, n_worlds,
                              move_beta=self.move_beta, foe_pending=pending,
                              **self._history_kw(battle), **self._oracle_kw())  # fmt: skip
        issues = request_mismatch(battle, states[0])
        if issues:
            self.mismatches += 1
            log.warning("request / engine state mismatch (%s turn %d): %s", battle.battle_tag,
                        battle.turn, issues)  # fmt: skip
        t1 = time.time()
        ctxs = net_context.contexts(battle, states, self.batcher.post, self.ratings)
        t2 = time.time()
        iters = self.full_iters if full else self.fast_iters
        looping = self.looping(battle)
        noise = (self.loop[4], self.noise[1]) if looping else self.noise
        if self.determinize > 0:
            # one tree per world, an equal share of the iterations each, merged at the root
            share = max(1, iters // len(states))
            # (2026-11-13, the user: each tree exactly its share -- C6's 50, E5's 200 -- not the
            # batcher's 8-leaf rounds past it)
            futs = [self.batcher.submit([s.to_string()], [c], share, self.rng.randrange(1 << 30),
                                        noise, plan=self.plan, exact=True)
                    for s, c in zip(states, ctxs, strict=True)]  # fmt: skip
            parts = await asyncio.wait_for(asyncio.gather(*(asyncio.wrap_future(f) for f in futs)),
                                           timeout=self.search_timeout)  # fmt: skip
            rec, n = merge_determinized([r[0] for r in parts]), sum(r[1] for r in parts)
            rec = dict(rec, net_evals=sum(r[0].get("net_evals") or 0 for r in parts))
        else:
            fut = self.batcher.submit([s.to_string() for s in states], ctxs, iters,
                                      self.rng.randrange(1 << 30), noise, plan=self.plan)  # fmt: skip
            # safety net: a search must never hold a game forever
            res = await asyncio.wait_for(asyncio.wrap_future(fut), timeout=self.search_timeout)
            rec, n = res[0], res[1]
        self._iters[battle.battle_tag] = n
        self._evals[battle.battle_tag] = rec.get("net_evals")
        if kind == KIND_MAIN:
            self._foe_moves[battle.battle_tag] = (battle.turn, foe_move_weights(states[0], rec))
        # the move: sampled from the visits, over options that have an order
        options = [(i, v) for i, v in enumerate(rec["visits"]) if v > 0 and rec["names"][i]]
        orders = {i: engine_move_to_order(self, battle, rec["names"][i]) for i, _ in options}
        options = [(i, v) for i, v in options if orders[i] is not None]
        if not options:
            log.warning("no order for the searched options (%s turn %d): %s; available moves %s, "
                        "switches %s", battle.battle_tag, battle.turn,
                        [(rec["names"][i], v) for i, v in enumerate(rec["visits"]) if v],
                        [m.id for m in battle.available_moves],
                        [m.species for m in battle.available_switches])  # fmt: skip
            return None
        tau = 1.0 if battle.turn <= self.temp_turns else self.temp_late
        if looping:
            tau = self.loop[3]
        if self.greedy:
            tau = 0.0
            slot = greedy_choice(options, rec["mean"], self.mix, self.rng, self.by_value, self.lcb)
            if self.progress is not None:  # (after by_value / lcb / mix: their choice's near ties)
                slot = self._progress_slot(battle, rec, options, slot, states)
        else:
            weights = [v ** (1 / tau) for _, v in options]
            slot = self.rng.choices([i for i, _ in options], weights=weights)[0]
        if not self.record or not order_is(orders[slot], rec["names"][slot]):
            # (an order other than the option searched: a single available move -- Struggle,
            # a locked move -- the engine did not see; the record would name a move not played)
            return orders[slot]
        reveal, ratings, turn, history = ctxs[0][:4]
        # F2: the root's posterior the network saw (x 255 rounded, as positions.py stores it)
        post = [round(v * 255) for v in ctxs[0][4]] if len(ctxs[0]) > 4 else None
        self.records.setdefault(battle.battle_tag, []).append({
            "side": battle.player_role, "turn": battle.turn, "kind": kind, "full": full,
            "worlds": n_worlds, "iterations": n, "seconds": round(time.time() - t0, 3),
            "t_worlds": round(t1 - t0, 4), "t_ctx": round(t2 - t1, 4),
            "t_search": round(time.time() - t2, 4), "tau": tau, "loop": looping,
            "state": states[0].to_string(), "reveal": list(reveal), "ratings": list(ratings),
            "ctx_turn": turn, "history": history, "slot": slot, "post": post,
            **{k: rec[k] for k in ("visits", "mean", "prior", "legal", "names", "q",
                                   "opp_visits", "opp_unmapped")},
        })  # fmt: skip
        self._record_request[battle.battle_tag] = self._n_requests.get(battle.battle_tag, 0)
        return orders[slot]

    def _progress_slot(self, battle, rec: dict, options: list, slot: int, states) -> int:
        """The progress hook on the greedy choice (issue #57): the slot to play; a firing logged
        and traced (``trace_dir``: the battle's trace file, a "progress" row)."""
        names = rec["names"]
        opts = [progress_rules.RootOption(names[i], v, rec["mean"][i]) for i, v in options]
        theirs = progress_rules.opponent_root_options(states[0], rec.get("opp_visits")) or None
        res = self.progress.apply(battle, opts, names[slot], states, theirs=theirs,
                                  value=rec.get("q"))  # fmt: skip
        if res.changed:
            slot = next(i for i, _ in options if names[i] == res.chosen)
            if self.trace_dir:
                import json
                from pathlib import Path

                d = Path(self.trace_dir)
                d.mkdir(parents=True, exist_ok=True)
                with open(
                    d / f"{battle.battle_tag}_{self.username}.jsonl", "a", encoding="utf-8"
                ) as f:
                    f.write(json.dumps({"turn": battle.turn, "progress": res.trace()}) + "\n")
        self.progress.record(battle, names[slot], rec.get("q"))
        return slot

    def forget(self, tag: str) -> None:
        super().forget(tag)
        self._record_request.pop(tag, None)
        self._foe_moves.pop(tag, None)

    def _on_choice_rejected(self, tag: str) -> None:
        # the refused choice was not played: its record goes (the re-request makes a new one);
        # only if the last record answered the latest request (else the refused order was one
        # not recorded: a single option, a fallback). 2026-10-11: a switch out of an unseen
        # trap (Magnet Pull) was refused and the first record was the one converted
        recs = self.records.get(tag)
        if recs and self._record_request.get(tag) == self._n_requests.get(tag, 0):
            recs.pop()
            self._record_request.pop(tag, None)
            self.dropped_records += 1
