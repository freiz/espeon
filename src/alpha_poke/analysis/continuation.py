"""Counterfactual continuations (#58 T2, 2026-11-12): from a position (one belief world's engine
state), force a candidate for our side, then let both sides play on in poke-engine to the end
-- the question "what happens if play continues this way for a dozen turns", which a leaf value
answers only in one guess.

- The game runs in the engine, not on Showdown: a mid-game position cannot be started there.
  Each turn: both sides' options (``poke_engine.options``), one choice per side by its policy,
  the turn's outcome drawn by its probability and the context advanced as the search's tree
  advances it -- the history step, the reveal bits, the turn counted when it is over
  (``alpha_search.play_step``; 2026-11-12 review: the first version kept the position's
  history and reveal all game long and counted a faint's switch as a turn).
- A world is played with everything in it known to both policies (a sampled world, as the
  search's): the estimate is over the belief's worlds, not one hidden truth.
- Side two's policy sees the state with the sides swapped (``swap``): every policy plays side
  one of the state it is given.
- Luck shared between candidates: a continuation's random stream is seeded by (position, world,
  repeat), not by the candidate.

Policies: ``FirstOption`` (tests), ``SearchPolicy`` (the batched GPU search: our bot, or with
``plan`` a plan-executing player, alpha_search plan.rs).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

import poke_engine as pe

TURN_CAP = 150  # turns after the position: a stall loop past this is scored a draw


def swap(state: str) -> str:
    """The state string with the sides exchanged (side one <-> side two; the rest is global)."""
    parts = state.split("/")
    parts[0], parts[1] = parts[1], parts[0]
    return "/".join(parts)


def swap_history(history: str) -> str:
    """A history string ("ONE/TWO[/H,R,H,R];...", side one's view) in side two's view: each step's
    two actions exchanged, and its heals (2026-11-12 review: the first version gave side two
    side one's history -- its own actions read as its foe's)."""
    out = []
    for step in history.split(";"):
        if not step:
            continue
        parts = step.split("/", 2)
        a, b = parts[0], parts[1] if len(parts) > 1 else ""
        if len(parts) > 2:
            h = (parts[2].split(",") + ["0"] * 4)[:4]
            out.append(f"{b}/{a}/{h[2]},{h[3]},{h[0]},{h[1]}")
        else:
            out.append(f"{b}/{a}")
    return ";".join(out)


def swap_context(ctx: tuple) -> tuple:
    """A context (reveal bits [12: ours, theirs], (own, opponent rating), turn, history) for the
    other side: the reveal halves, the ratings and each history step's sides exchanged."""
    reveal, (own, opp), turn, history = ctx[:4]
    reveal = list(reveal)
    return (reveal[6:12] + reveal[:6], (opp, own), turn, swap_history(history)) + tuple(ctx[4:])


def outcome(state: pe.State) -> float | None:
    """1 side one won, 0 lost, 0.5 both out, None: not over."""
    one = any(p.hp > 0 for p in state.side_one.pokemon)
    two = any(p.hp > 0 for p in state.side_two.pokemon)
    if one and two:
        return None
    return 0.5 if one == two else (1.0 if one else 0.0)


class FirstOption:
    """The first legal option (tests)."""

    def choose(self, state: str, ctx: tuple, options: list[str], rng: random.Random) -> str:
        return options[0]


@dataclass
class SearchPolicy:
    """The batched search (``selfplay.batcher.Batcher``) on the one world: the most visited
    option, or with ``lcb`` > 0 the best mean - lcb / sqrt(visits) among those with at least a
    tenth of the top's visits; ``plan``: a plan-executing player (alpha_search plan.rs)."""

    batcher: object
    iterations: int = 400
    plan: str | None = None
    lcb: float = 1.0
    timeout: float = 600.0

    def choose(self, state: str, ctx: tuple, options: list[str], rng: random.Random) -> str:
        if len(options) == 1:
            return options[0]
        fut = self.batcher.submit([state], [ctx], self.iterations, rng.randrange(1 << 30),
                                  (0.0, 10.0), plan=self.plan)  # fmt: skip
        rec = fut.result(timeout=self.timeout)[0]
        seen = [(n, v, m) for n, v, m in zip(rec["names"], rec["visits"], rec["mean"], strict=True)
                if n in options and v > 0]  # fmt: skip
        if not seen:
            return rng.choice(options)
        top = max(v for _, v, _ in seen)
        if self.lcb > 0:
            near = [x for x in seen if x[1] >= 0.1 * top]
            return max(near, key=lambda x: x[2] - self.lcb / x[1] ** 0.5)[0]
        return max(seen, key=lambda x: x[1])[0]


def play_out(state: str, ctx: tuple, first: tuple[str | None, str | None], ours, theirs,
             rng: random.Random, turn_cap: int = TURN_CAP) -> tuple[float, int]:  # fmt: skip
    """Play ``state`` to the end: (side one's score 1 / 0.5 / 0, steps played). ``first``: the
    first step's moves forced (None: the policy's); ``ours`` / ``theirs``: the sides' policies
    (``choose(state, ctx, options, rng)``, side one's view); ``ctx``: side one's context at the
    position, advanced step by step (``alpha_search.play_step``); ``turn_cap``: steps."""
    import alpha_search

    here, c1 = state, tuple(ctx)
    for t in range(turn_cap):
        s = pe.State.from_string(here)
        done = outcome(s)
        if done is not None:
            return done, t
        o1, o2 = pe.options(s)
        m1 = first[0] if t == 0 and first[0] else ours.choose(here, c1, o1, rng)
        m2 = (first[1] if t == 0 and first[1]
              else theirs.choose(swap(here), swap_context(c1), o2, rng))  # fmt: skip
        here, c = alpha_search.play_step(here, m1, m2, rng.random(), c1)
        c1 = (list(c[0]), tuple(c[1]), c[2], c[3]) + tuple(c1[4:])
    return 0.5, turn_cap
