"""Bot factory for local evaluations (all bots connect to local servers only)."""

import os

from poke_env.player import MaxBasePowerPlayer, Player, RandomPlayer, SimpleHeuristicsPlayer

# bot name -> (player class: "knowledge" heuristic / "search" ISMCTS / "policy" network policy,
# keyword arguments). Older variants (LLM plans, determinized search, the MLP network, the
# heuristic bot's ablations) were removed on 2026-10-08; their results: doc/results-legacy.md
# (LLM plans, the heuristic knowledge bot) and doc/results.md (determinized search).
from alpha_poke.servers import account, local_server

# the default network of the variants that take ALPHA_MODEL_A / _B (2026-10-28: the
# self-play start; the release's copy: selfplay.runner's MODEL, the module not released)
DEFAULT_MODEL = "data/train/v75/runs/v6arch-pp-v75"

VARIANTS: dict[str, tuple[str, dict]] = {
    # heuristic bot with the computed plan
    "knowledge": ("knowledge", {}),
    # ISMCTS (design D12), one tree over 32 belief worlds, handcrafted evaluation at the leaves
    "s_ismcts": ("search", {"worlds": 32}),
    # CPU ISMCTS with the model given at run time (ALPHA_MODEL_A / ALPHA_MODEL_B): comparisons
    # of any two networks, Foul Play anchors
    **{
        f"s_ismcts_m{x}": (
            "search",
            {
                "worlds": 32,
                "net_policy": "both",
                "model": os.environ.get(f"ALPHA_MODEL_{x.upper()}", DEFAULT_MODEL),
                # (2026-11-11) this side's belief switches, as g_ma / g_mb's (on top of
                # ALPHA_BELIEF's, every belief's)
                "belief": os.environ.get(f"ALPHA_BELIEF_{x.upper()}"),
                # (2026-11-11, #57) this side's progress tie-break rules and margin (unset:
                # ALPHA_PROGRESS / ALPHA_PROGRESS_MARGIN; agents.progress_rules)
                "progress": os.environ.get(f"ALPHA_PROGRESS_{x.upper()}"),
                "progress_margin": os.environ.get(f"ALPHA_PROGRESS_MARGIN_{x.upper()}"),
                # (2026-11-13, #7) this side's opponent-as-intuition weight (unset: ALPHA_OPP_MIX)
                "opp_mix": os.environ.get(f"ALPHA_OPP_MIX_{x.upper()}"),
            },
        )  # fmt: skip
        for x in ("a", "b")
    },
    # the same search, the networks on the GPU: every game of a process shares one batcher per
    # network (selfplay.batcher, as in self-play) — no root noise, the most visited option,
    # ALPHA_SEARCH_ITERATIONS (default 3,000) iterations and 32 worlds per decision
    **{
        f"g_m{x}": (
            "batched",
            {
                "model": os.environ.get(f"ALPHA_MODEL_{x.upper()}", DEFAULT_MODEL),
                "dtype": os.environ.get(f"ALPHA_GPU_DTYPE_{x.upper()}"),
                # per side (equal-cost comparisons of networks of different sizes); else
                # ALPHA_SEARCH_ITERATIONS
                "iters": os.environ.get(f"ALPHA_SEARCH_ITERATIONS_{x.upper()}"),
                # the moves-left term "slope,cap,threshold" (selfplay.batcher.parse_ml; v6)
                "ml": os.environ.get(f"ALPHA_ML_{x.upper()}"),
                # (2026-10-31) regret matching at the root (its exploration weight; 0 = PUCT)
                # and the mixed choice where it is a guess (the value margin; 0 = the most visited)
                "root_rm": os.environ.get(f"ALPHA_ROOT_RM_{x.upper()}"),
                "mix": os.environ.get(f"ALPHA_MIX_{x.upper()}"),
                # (2026-10-31) the belief's switches, comma-separated (BeliefModel's booleans:
                # belief_state.apply_switches): rake, f1_all, stratify, move_rake, library, setmodel
                "belief": os.environ.get(f"ALPHA_BELIEF_{x.upper()}"),
                # (2026-11-01) the network's rating input, "own,opponent" (0 = unknown); unset:
                # the log's (0 on a local server)
                "ratings": os.environ.get(f"ALPHA_RATING_{x.upper()}"),
                # (2026-11-01) the belief worlds of a decision's one tree (default 32)
                "worlds": os.environ.get(f"ALPHA_WORLDS_{x.upper()}"),
                # (2026-11-04) the final choice: the best mean among the options with at least
                # this share of the top's visits (unset: the most visited)
                "by_value": os.environ.get(f"ALPHA_BY_VALUE_{x.upper()}"),
                # (2026-11-04) or the best mean - lcb / sqrt(visits) (unset: LCB_DEFAULT, 0 since
                # protocol v8, the most visited; on 2026-11-12 to 2026-11-19; 1: LCB)
                "lcb": os.environ.get(f"ALPHA_LCB_{x.upper()}"),
                # (2026-11-05) the team prior's weight in the worlds' moves (unset: as before)
                "move_beta": os.environ.get(f"ALPHA_MOVE_BETA_{x.upper()}"),
                # (2026-11-08, #43) the lead searched this many ms (unset: the rule's lead)
                "lead_ms": os.environ.get(f"ALPHA_LEAD_SEARCH_MS_{x.upper()}"),
                # (lead tests only) a file: every game's searched and rule's leads written there,
                # the game forfeited (SearchPlayer.lead_scan: the scan before an A/B)
                "lead_scan": os.environ.get(f"ALPHA_LEAD_SCAN_{x.upper()}"),
                # (2026-11-11, #57) the progress tie-break among the final choice's near ties:
                # rules ("all" or comma-separated: agents.progress_rules.RULES) and the value
                # margin (unset: ALPHA_PROGRESS / ALPHA_PROGRESS_MARGIN; both unset: off)
                "progress": os.environ.get(f"ALPHA_PROGRESS_{x.upper()}"),
                "progress_margin": os.environ.get(f"ALPHA_PROGRESS_MARGIN_{x.upper()}"),
                # (2026-11-12, #58 T1) a plan-executing player: "stall", "hazard" or
                # "setup"[:bonus[:weight]] (alpha_search plan.rs; unset: the normal search)
                "plan": os.environ.get(f"ALPHA_PLAN_{x.upper()}"),
                # (2026-11-13, the paper's ablation) Foul Play's scheme: this many worlds, each in
                # its own tree, the iterations shared equally (unset: one ISMCTS tree)
                "determinize": os.environ.get(f"ALPHA_DETERMINIZE_{x.upper()}"),
                # (2026-11-13, the paper's C7 / C8, issue #65) "sets" / "moves": the worlds'
                # opposing sets (or moves) the true ones, given by the arena (agents.oracle; local
                # games only; unset: the belief's)
                "oracle": os.environ.get(f"ALPHA_ORACLE_{x.upper()}"),
            },
        )
        for x in ("a", "b")
    },  # fmt: skip
    # no search: the network's own policy (argmax-like, tau 0.05; rating input unknown, as the
    # bots in self-play), the model given at run time — comparisons of two networks without
    # the search making up for the prior
    **{
        f"p_m{x}": (
            "policy",
            {
                "model": os.environ.get(f"ALPHA_MODEL_{x.upper()}", DEFAULT_MODEL),
                # (2026-11-13) ALPHA_POLICY_TAU_A / _B: 0 = argmax (the paper's C5); unset 0.05
                "tau": float(os.environ.get(f"ALPHA_POLICY_TAU_{x.upper()}") or 0.05),
                "rating": 0,
                "ratings": os.environ.get(f"ALPHA_RATING_{x.upper()}"),
                # (2026-11-01) the belief worlds its prior is averaged over (one network call each)
                "policy_worlds": int(os.environ.get(f"ALPHA_POLICY_WORLDS_{x.upper()}") or 4),
            },
        )
        for x in ("a", "b")
    },  # fmt: skip
}
BASELINES = {
    "heuristic": SimpleHeuristicsPlayer,
    "max_bp": MaxBasePowerPlayer,
    "random": RandomPlayer,
}
BOT_NAMES = sorted(VARIANTS) + sorted(BASELINES)


def make_bot(
    kind: str,
    name: str,
    port: int,
    team: str,
    concurrency: int = 1,
    heldout_pool: str | None = None,
    trace_dir: str | None = None,
    replay_dir: str | None = None,
    server_configuration=None,
    account_configuration=None,
    overrides: dict | None = None,
) -> Player:
    """``team``: a Showdown-format team (replaced per battle with ``update_team``).
    ``heldout_pool``: use the belief model trained without that pool's teams. ``overrides``:
    keyword arguments replacing the variant's own (e.g. its ``model``)."""
    kw = dict(
        account_configuration=account_configuration or account(name),
        battle_format="gen9ou",
        server_configuration=server_configuration or local_server(port),
        max_concurrent_battles=concurrency,
        team=team,
    )
    if replay_dir:
        kw["save_replays"] = replay_dir
    if kind in VARIANTS:
        from alpha_poke.agents.belief_state import BeliefModel, apply_switches

        cls_name, extra = VARIANTS[kind]
        extra = extra | (overrides or {})
        if cls_name == "batched":
            return _batched_bot(extra["model"], heldout_pool, trace_dir, kw, extra.get("dtype"),
                                extra.get("iters"), extra.get("ml"), extra.get("root_rm"),
                                extra.get("mix"), extra.get("belief"), extra.get("ratings"),
                                extra.get("worlds"), extra.get("by_value"),
                                extra.get("lcb"), extra.get("move_beta"),
                                extra.get("lead_ms"), extra.get("lead_scan"),
                                extra.get("progress"), extra.get("progress_margin"),
                                extra.get("plan"), extra.get("determinize"),
                                oracle=extra.get("oracle"))  # fmt: skip
        if cls_name == "search":
            from alpha_poke.agents.search_player import SearchPlayer as cls
        elif cls_name == "policy":
            from alpha_poke.agents.policy_player import PolicyPlayer as cls

            extra = extra | {"ratings": parse_ratings(extra.get("ratings"))}
        else:
            from alpha_poke.agents.knowledge_player import KnowledgePlayer as cls
        opts = extra.pop("belief", None)
        belief = apply_switches(BeliefModel.load(heldout_pool=heldout_pool), opts)
        return cls(belief, trace_dir=trace_dir, **extra, **kw)
    return BASELINES[kind](**kw)


def parse_ratings(text) -> tuple[int, int] | None:
    """ "own,opponent" -> the rating input (0 = unknown); None / "" -> None (the log's)."""
    if text is None or isinstance(text, tuple) or str(text).strip() == "":
        return text or None
    own, opp = (int(v) for v in str(text).split(","))
    return own, opp


# (model, dtype, ml) -> Batcher, one per network in each (worker) process
_BATCHERS: dict = {}


def _batched_bot(model: str, heldout_pool, trace_dir, kw, dtype: str | None = None,
                 iters: str | None = None, ml: str | None = None, root_rm: str | None = None,
                 mix: str | None = None, belief_opts: str | None = None,
                 ratings: str | None = None, worlds: str | None = None,
                 by_value: str | None = None, lcb: str | None = None,
                 move_beta: str | None = None, lead_ms: str | None = None,
                 lead_scan: str | None = None, progress: str | None = None,
                 progress_margin: str | None = None, plan: str | None = None,
                 determinize: str | None = None, oracle: str | None = None) -> Player:  # fmt: skip
    import random

    from alpha_poke.agents.belief_state import BeliefModel, apply_switches
    from alpha_poke.agents.search_player import LCB_DEFAULT
    from alpha_poke.selfplay.batcher import Batcher, parse_ml
    from alpha_poke.selfplay.player import SelfPlayPlayer

    key = (model, dtype, parse_ml(ml), float(root_rm or 0))
    if key not in _BATCHERS:
        _BATCHERS[key] = Batcher(model, leaves=8, threads=2, dtype=dtype, ml=key[2], root_rm=key[3])
    iters = int(iters or os.environ.get("ALPHA_SEARCH_ITERATIONS") or 3000)
    belief = apply_switches(BeliefModel.load(heldout_pool=heldout_pool), belief_opts)
    return SelfPlayPlayer(
        belief, trace_dir=trace_dir, worlds=int(worlds or 32),
        net_policy="both", model=model, batcher=_BATCHERS[key], full_frac=1.0,
        full_iters=iters, noise=(0.0, 10.0), greedy=True, record=False, mix=float(mix or 0),
        by_value=float(by_value or 0), lcb=float(lcb) if lcb is not None else LCB_DEFAULT,
        move_beta=float(move_beta) if move_beta is not None else None,
        lead_ms=int(lead_ms) if lead_ms else 0, lead_scan=lead_scan or "",
        progress=progress, progress_margin=progress_margin, plan=plan or None,
        determinize=int(determinize or 0), oracle=oracle or None,
        turn_cap=int(os.environ.get("ALPHA_TURN_CAP", 300)), ratings=parse_ratings(ratings),
        seed=random.randrange(1 << 30), **kw,
    )  # fmt: skip
