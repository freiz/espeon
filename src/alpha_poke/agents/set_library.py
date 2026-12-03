"""The set library (issue #56): the complete sets people built -- the team catalog's complete
teams (``teams.catalog``, one per near-duplicate family, every family: no split in play), indexed
by species -- fused with the belief in ``engine_state.sample_set`` on a belief with ``library``
(off by default until its search A/B).

The fusion, per slot (#40's library model, ``scripts/eval_set_model.py``): with N the library's
sets of the species that fit everything the battle established (every revealed move, the
revealed / inferred item, ability and tera type, no ruled-out item), a value's probability is

    P(x) = (n_x + alpha * P_belief(x)) / (N + alpha)

(n_x of them with x): a library set's value with probability N / (N + alpha) -- ``weight`` --,
else the belief's draw. alpha -> inf is the belief alone.

The alphas: the offline sweep of phase 0 (``scripts/eval_set_model.py``, split time, cutoff
2025-06, item hidden; 2026-11-11, issue #56):

  item   alpha 4-8 best at every k (moves revealed 0..3), NLL lower too:
         top-1 belief -> alpha 6: 0.459 -> 0.511 (k=0) ... 0.490 -> 0.590 (k=3)
  tera   top-1 best around alpha 16-64 (a small gain)
  moves  by #40's "share" (the true unseen moves' share of a drawn world -- the one that matters
         in play: a flatter belief lost 25 Elo, #40): the belief alone best at k = 0-1 (0.628,
         0.613; any library weight costs share there), flat at k = 2 (0.575 at alpha 0.5,
         0.572 the belief), alpha 0.5 best at k >= 3 (0.538 vs 0.488). (Moderate alphas, 8-16,
         lower "a true move in none of the 32 worlds" a lot -- 0.106 -> 0.062 at k=0 -- but
         cost share at k = 0-1: share decides.)
"""

import collections
import math
from dataclasses import dataclass

ALPHA_ITEM = 6.0
ALPHA_TERA = 32.0
# by the moves revealed: 0, 1, 2, 3 or more (inf: the belief alone; k = 2: about neutral)
ALPHA_MOVES = (math.inf, math.inf, 4.0, 0.5)
# (2026-11-11, the ladder check -- the games as played, the later-shown parts as targets: the
# library at these alphas cost item / tera at k = 0 -- item share -0.055, tera top-1 -0.061 --
# and helped only at k >= 2; the catalog's sets are not the ladder's) the variants to test:
# the library only from MIN_K revealed moves on (``engine_state.sample_set``), and each slot's
# share at most LAMBDA_MAX. The defaults: the sweep's scheme as it was
MIN_K = 0
LAMBDA_MAX = 1.0


@dataclass(frozen=True)
class LibSet:
    moves: tuple[str, ...]  # 4 move ids, sorted
    item: str  # item id ("none": none)
    ability: str  # ability id ("" if the export names none)
    tera: str  # tera type, lower case ("" if the export names none)


_SETS: dict | None = None  # species id -> (LibSet, ...)
_OVERRIDE: dict | None = None
_POOLS: dict = {}


def _load() -> dict:
    from poke_env.data import GenData

    from alpha_poke.analysis.roles import to_id
    from alpha_poke.coach.team import parse_team
    from alpha_poke.teams import catalog

    known = GenData.from_gen(9).moves
    out: dict = collections.defaultdict(list)
    for e in catalog.load(dedup=True):
        if not e.complete:
            continue
        try:
            team = parse_team(e.text)
        except Exception:  # noqa: BLE001 (a team the parser cannot read: not in the library)
            continue
        for sid, k in team.items():
            if len(k.moves) != 4 or len(set(k.moves)) != 4 or not all(m in known for m in k.moves):
                continue
            out[sid].append(LibSet(tuple(sorted(k.moves)), k.item or "none",
                                   to_id(k.ability or ""), (k.tera or "").lower()))  # fmt: skip
    return {sid: tuple(v) for sid, v in out.items()}


def sets() -> dict:
    """Species id -> its library sets (loaded once per process, ~0.4 s; or ``use``'s)."""
    global _SETS
    if _OVERRIDE is not None:
        return _OVERRIDE
    if _SETS is None:
        _SETS = _load()
    return _SETS


def use(index: dict | None) -> None:
    """Replace the library (the evaluation's train split, tests): species id -> [LibSet];
    None: the catalog's again."""
    global _OVERRIDE
    _OVERRIDE = None if index is None else {k: tuple(v) for k, v in index.items()}
    _POOLS.clear()


def weight(n: int, alpha: float) -> float:
    """The library's share N / (N + alpha) (0 without sets or at alpha inf), at most
    LAMBDA_MAX."""
    if n <= 0 or math.isinf(alpha):
        return 0.0
    return min(LAMBDA_MAX, n / (n + alpha))


def alpha_moves(revealed: int) -> float:
    return ALPHA_MOVES[min(revealed, len(ALPHA_MOVES) - 1)]


def pool(sid: str, revealed, item: str | None, ability: str | None, tera: str | None,
         ruled_out: tuple = ()) -> tuple:  # fmt: skip
    """The species' library sets that contradict nothing the battle established: every revealed
    move among its four, its item the known one (``item``: revealed, inferred, known or a forme's
    required one; None: unknown), none of the ruled-out items, its ability / tera type the known
    one (a set naming none: no contradiction). Cached."""
    key = (sid, tuple(sorted(revealed)), item, ability, tera, tuple(sorted(ruled_out)))
    out = _POOLS.get(key)
    if out is None:
        if len(_POOLS) > 20_000:
            _POOLS.clear()
        shown = set(revealed)
        out = tuple(
            s
            for s in sets().get(sid, ())
            if shown <= set(s.moves)
            and (item is None or s.item == item)
            and s.item not in ruled_out
            and (not ability or not s.ability or s.ability == ability)
            and (not tera or not s.tera or s.tera == tera)
        )
        _POOLS[key] = out
    return out
