"""The masked set model (issue #56, phase 2: alpha_poke.belief.setmodel) as the source of the
search's opposing sets, on a belief with ``setmodel`` (default off: engine_state.sample_set's one
gate; build_worlds' one prefetch).

Per opposing mon the model gives a pool of N_DRAWS coherent draws (moves, item, tera type) for a
query (species, its team's species, the moves it showed, its known item), sampled at the
temperatures ALPHA_SETMODEL_T. A world's set is one draw of the pool consistent with everything
the battle established that the model did not see:

  - a known / inferred / forme-required item (in the query: the draws are given it); a gone item:
    none (the draws' moves kept);
  - an unknown item: never one the log rules out (``ruled_out``: issue #50's, no Choice item when
    two moves were used in one stint, no Assault Vest with a status move), no Assault Vest with a
    status move among the draw's moves;
  - a terastallized (or history-given) tera type: in the query (the model draws the moves given
    it; 2026-11-11: a pool drawn without it and filtered after lost a terastallized Zarude's Knock
    Off -- every world Power Whip, a lost game); the draws with it, else any draw with it set;
  - the history's known set (#45) and a transform's copied moves: in the query (``revealed``),
    Illusion's moves out of it (sample_set's ``exclude``).

Moves the engine does not know are dropped and missing slots filled from the belief's move
weights. The ability and the spread stay the belief's (own / known / F1's / ability_probs; the
known spread / F1's / the move order's). Evidence keeps the last word: with F1's damage candidates
the item is picked by the evidence, its prior the pool's item marginal (EPS_PRIOR of the belief's
raked one under it, so an item the pool lacks stays possible), then the world's moves and tera
from a draw with that item; a move order only a Choice Scarf explains (_sample_spread) likewise.
No draw consistent (or no model, an unknown species): None -- the belief's own draw. And a share
BELIEF_MIX of the worlds (ALPHA_SETMODEL_MIX) is the belief's own draw anyway: a floor under the
model's sharpened draws, so a set the belief finds common is never in none of the worlds.

The model is loaded once per process, lazily (ALPHA_SETMODEL: the checkpoint; ALPHA_SETMODEL_DEVICE:
cuda if there is one, else cpu; bf16 on a GPU), behind a lock (the ladder plays battles in
threads). The pools sit in an LRU cache keyed by the query: a decision's prefetch fills every
opposing mon's in one batched call; its other worlds and the later turns with nothing new shown
hit the cache.

  ALPHA_BELIEF=setmodel  [ALPHA_SETMODEL=data/derived/setmodel/v1.pt]  [ALPHA_SETMODEL_T=0.5,1,1]
"""

from __future__ import annotations

import collections
import os
import threading
import zlib

from alpha_poke.analysis.roles import to_id

N_DRAWS = 64  # draws per query (the pool)
CACHE_SIZE = 4096  # queries kept (LRU)
EPS_PRIOR = 0.1  # the belief's raked item marginal under the pool's, as the evidence's prior
DEFAULT_T = (0.5, 1.0, 1.0)  # (moves, item, tera) sampling temperatures (#56: T 0.5 on moves)
BELIEF_MIX = 0.2  # a world's share drawn by the belief instead (ALPHA_SETMODEL_MIX overrides)

_LOCK = threading.RLock()
_CACHE: collections.OrderedDict = collections.OrderedDict()
_STATE: dict = {"predict": None}
STATS: collections.Counter = collections.Counter()  # hits / misses / calls / queries


# ---------------------------------------------------------------------------------------------
# the model


def _config() -> tuple[str, tuple[float, float, float], str]:
    from alpha_poke import paths

    path = os.environ.get("ALPHA_SETMODEL") or str(paths.DATA / "derived" / "setmodel" / "v1.pt")
    t = [float(x) for x in (os.environ.get("ALPHA_SETMODEL_T") or "").split(",") if x.strip()]
    temp = tuple(t + list(DEFAULT_T[len(t) :]))[:3]
    dev = os.environ.get("ALPHA_SETMODEL_DEVICE")
    if not dev:
        import torch

        dev = "cuda" if torch.cuda.is_available() else "cpu"
    return path, temp, dev


def _model_predictor():
    """The configured checkpoint's predictor (ALPHA_SETMODEL, _T, _DEVICE)."""
    from alpha_poke.belief.setmodel import SetModel

    path, temp, dev = _config()
    return model_predictor(SetModel.load(path, dev), temp, dev)


def model_predictor(model, temp: tuple, dev: str):
    """A SetModel's predictor at the sampling temperatures ``temp``: queries -> per query its
    draws (None: a species it lacks)."""
    import contextlib

    import torch

    species = set(model.vocab.species.values[3:])

    def predict(qs: list) -> list:
        ok = [q for q in qs if q[0] in species]
        out: dict = {}
        if ok:
            seed = zlib.crc32(repr(ok).encode())
            amp = (torch.autocast("cuda", dtype=torch.bfloat16) if dev.startswith("cuda")
                   else contextlib.nullcontext())  # fmt: skip
            with amp:
                res = model.predict(ok, n_worlds=N_DRAWS, n_draws=N_DRAWS, seed=seed, temp=temp)
            for q, r in zip(ok, res, strict=True):
                out[q] = [tuple(w) for w in r["worlds"]]
        return [out.get(q) for q in qs]

    return predict


def set_predictor(fn) -> None:
    """The pools' source (tests: a fake; None: the checkpoint's, loaded at the next query); the
    cache emptied."""
    with _LOCK:
        _STATE["predict"] = fn
        _CACHE.clear()
        STATS.clear()


def _predictor():
    with _LOCK:
        if _STATE["predict"] is None:
            _STATE["predict"] = _model_predictor()
        return _STATE["predict"]


# ---------------------------------------------------------------------------------------------
# queries, the cache


def belief_mix() -> float:
    v = os.environ.get("ALPHA_SETMODEL_MIX")
    return float(v) if v else BELIEF_MIX


def query(species: str, team_names, revealed, item: str | None, tera: str | None = None) -> tuple:
    """The model's query: (species id, team species ids, revealed moves sorted, known item, known
    tera type)."""

    def sid(n: str) -> str:
        return to_id(n.replace("-*", ""))

    return (sid(species), tuple(sid(n) for n in team_names), tuple(sorted(set(revealed))[:4]),
            item or None, tera or None)  # fmt: skip


def prefetch(keys) -> None:
    """The pools of ``keys`` not cached yet, in one batched call."""
    with _LOCK:
        todo = list(dict.fromkeys(k for k in keys if k not in _CACHE))
        if not todo:
            return
        pools = _predictor()(todo)
        STATS["calls"] += 1
        STATS["queries"] += len(todo)
        for k, p in zip(todo, pools, strict=True):
            _CACHE[k] = p
        while len(_CACHE) > CACHE_SIZE:
            _CACHE.popitem(last=False)


def pool(key: tuple) -> list | None:
    """The query's draws (cached; a miss predicted alone)."""
    with _LOCK:
        if key in _CACHE:
            STATS["hits"] += 1
            _CACHE.move_to_end(key)
            return _CACHE[key]
        STATS["misses"] += 1
        prefetch([key])
        return _CACHE.get(key)


def prefetch_battle(battle, team_names) -> None:
    """A decision's prefetch: every opposing mon's query as the battle shows it (its moves, its
    item; a world's history set or an Illusion's correction is another query -- a miss there,
    predicted then)."""
    from alpha_poke.agents.belief_state import _MOVES, _preview_name
    from alpha_poke.agents.engine_state import _tera
    from alpha_poke.agents.pokeview import own_moves

    mons = list(battle.opponent_team.values())
    seen = {to_id(m.species) for m in mons}
    mons += [m for m in battle.teampreview_opponent_team or [] if to_id(m.species) not in seen]
    keys = []
    for m in mons[:6]:
        item = m.item if m.item not in (None, "unknown_item") else None
        moves = [x for x in own_moves(m) if x in _MOVES][:4]
        tera = _tera(m) if m.is_terastallized else None
        keys.append(query(_preview_name(m, team_names), team_names, moves, item, tera))
    prefetch(keys)


# ---------------------------------------------------------------------------------------------
# a world's set from the pool


def consistent(draws, revealed, item: str | None, tera: str | None, ruled_out, is_status) -> list:
    """The draws a world may take: an unknown item (``item`` None) not ruled out, no Assault
    Vest with a status move; the known tera type's draws (none: all, the tera type then set)."""
    out = []
    shown = [m for m in revealed if is_status(m)]
    for moves, it, te in draws or ():
        if item is None and (it in ruled_out or (it == "assaultvest" and (
                shown or any(map(is_status, moves))))):  # fmt: skip
            continue
        out.append((moves, it, te))
    if tera:
        out = [d for d in out if d[2] == tera] or out
    return out


def choose(draws, rng, *, revealed, item, tera, ruled_out, is_status, is_move, fill,
           evidence=None, order=None, u=None) -> tuple | None:  # fmt: skip
    """(moves, item, tera, ability from the evidence or None, spread or None) from the pool, or
    None (no draw consistent). ``item``: the world's item if fixed (known, required, "none" when
    gone), else None (drawn). ``evidence(prior)``: F1 -- with an item marginal (the item drawn),
    (item, ability, spread) or None; with None (the item fixed), (None, ability, spread) or None.
    ``order(item)``: the move order's (spread, item) or None. ``fill(moves, item)``: the moves
    completed to four by the belief. ``u``: a stratified world's quantile (the drawn item's)."""
    cands = consistent(draws, revealed, item, tera, ruled_out, is_status)
    if not cands:
        return None
    ability = spread = None
    freq = collections.Counter(d[1] for d in cands)
    if item is None:
        ev = evidence({i: n / len(cands) for i, n in freq.items()}) if evidence else None
        if ev is not None:
            item, ability, spread = ev
            pick = [d for d in cands if d[1] == item] or cands
            d = rng.choice(pick)
        elif u is not None:  # (the items in the order of their frequency: u's quantile)
            ranked = sorted(cands, key=lambda d: (-freq[d[1]], d[1]))
            d = ranked[min(int(u * len(ranked)), len(ranked) - 1)]
            item = d[1]
        else:
            d = rng.choice(cands)
            item = d[1]
    else:
        d = rng.choice(cands)
        ev = evidence(None) if evidence else None
        if ev is not None:
            _, ability, spread = ev
    if spread is None and order is not None:
        res = order(item)
        if res is not None:
            spread, it = res
            if it != item:  # (a Choice Scarf the order needs: a draw with it, if any)
                item = it
                d = rng.choice([x for x in cands if x[1] == it] or [d])
    moves = [m for m in revealed][:4]
    moves += [m for m in d[0] if m not in moves and is_move(m)
              and not (item == "assaultvest" and is_status(m))]  # fmt: skip
    moves = moves[:4]
    if len(moves) < 4:
        moves = fill(moves, item)
    return moves, item, tera or d[2] or None, ability, spread


def draw(belief, mon, team_names, rng, *, species, revealed, item, gone, tera, ruled_out, req,
         known, dmg_post, speed_obs, paradox, u, mix, dist, move_beta) -> tuple | None:  # fmt: skip
    """sample_set's draw on a belief with ``setmodel``: (moves, item, ability, tera, spread)
    for engine_state._finish_set, or None (the belief's own draw). The arguments as sample_set
    computed them (``revealed``: with the known set's and the copied moves, Illusion's out)."""
    from alpha_poke.agents import engine_state as E
    from alpha_poke.agents.belief_state import ability_probs
    from alpha_poke.agents.damage import Spread
    from alpha_poke.agents.pokeview import own_ability

    mix_p = belief_mix()
    if mix_p > 0 and rng.random() < mix_p:  # (the belief's floor: this world the belief's)
        return None
    key = query(species, team_names, revealed, None if gone else (item or req), tera)
    draws = pool(key)
    if not draws:
        return None
    item_seen = gone or item is not None
    fixed = "none" if gone else (item or req)
    spread0 = None
    if known is not None and known.nature and known.evs:  # (the player's own team: exact)
        spread0 = Spread(known.nature, tuple(known.evs))

    def pick(w: list) -> int:
        return E._index_at(w, u) if u is not None else rng.choices(range(len(w)), weights=w)[0]

    def evidence(prior: dict | None):
        if spread0 is not None or not dmg_post:
            return None
        if prior is None:  # (the item fixed: F1's ability and spread, as without)
            w = E._order_fit(mon, dmg_post, [p for *_, p in dmg_post], item_seen, fixed,
                             speed_obs, paradox)  # fmt: skip
            if sum(w) <= 0:
                return None
            _, ab, sp, _ = dmg_post[pick(w)]
            return None, ab, sp
        # F1's candidates carry the base marginal as their prior (damage_obs): swapped for the
        # pool's, the belief's raked marginal EPS_PRIOR under it
        base = E.raked(E.base_marginal(belief, species, team_names, "item", mix),
                       E.rake_factors(belief, species, "item", mix))  # fmt: skip
        bz = sum(base.values()) or 1.0
        prior = {i: (1 - EPS_PRIOR) * prior.get(i, 0.0) + EPS_PRIOR * base.get(i, 0.0) / bz
                 for i in set(prior) | set(base)}  # fmt: skip
        listed = {it for it, *_ in dmg_post}
        pr, bm = prior, base
        if E.OTHER in listed:  # (the rest's: their sums)
            rest = sorted(i for i in prior if i not in listed)
            pr = {**prior, E.OTHER: sum(prior.get(i, 0.0) for i in rest)}
            bm = {**base, E.OTHER: sum(base.get(i, 0.0) for i in rest)}
        w = [0.0 if it in ruled_out else p * pr.get(it, 0.0) / max(bm.get(it, 0.0), 1e-9)
             for it, *_, p in dmg_post]  # fmt: skip
        w = E._order_fit(mon, dmg_post, w, False, None, speed_obs, paradox)
        if sum(w) <= 0:
            return None
        it, ab, sp, _ = dmg_post[pick(w)]
        if it == E.OTHER:  # (one of the items F1 did not list, by the prior)
            rest = {i: v for i, v in prior.items()
                    if i not in listed and i not in ruled_out and v > 0}  # fmt: skip
            it = rng.choices(list(rest), weights=list(rest.values()))[0] if rest else "none"
        return it, ab, sp

    def order(it: str):
        if spread0 is not None or (speed_obs is None and not paradox):
            return None
        return E._sample_spread(mon, it, item_seen, speed_obs or [], dist, rng, paradox)

    def fill(moves: list, it: str) -> list:
        ss = belief.sets.get(species)
        weights = E.raked(E.move_weights(ss, None, dist, to_id(mon.species), move_beta, mix),
                          E.move_rake_factors(belief, species, mix))  # fmt: skip
        moves = list(moves)
        for mid in list(weights):
            if mid in moves or mid not in E._MOVES or (it == "assaultvest" and E._status(mid)):
                weights.pop(mid)
        while len(moves) < 4 and weights:
            keys, ws = zip(*weights.items(), strict=True)
            if sum(ws) <= 0:
                break
            m = rng.choices(keys, weights=ws)[0]
            moves.append(m)
            weights.pop(m)
        return moves

    out = choose(draws, rng, revealed=list(revealed), item=fixed, tera=tera, ruled_out=ruled_out,
                 is_status=E._status, is_move=lambda m: m in E._MOVES, fill=fill,
                 evidence=evidence, order=order, u=u if fixed is None else None)  # fmt: skip
    if out is None:
        return None
    moves, item, tera, ability, spread = out
    if spread is None:
        spread = spread0
    own = own_ability(mon) or (known.ability if known is not None and known.ability else None)
    ability = own or ability
    if ability is None:
        ap = ability_probs(mon)
        ability = (rng.choices(list(ap), weights=list(ap.values()))[0] if ap else None) or "none"
    return moves, item or "none", ability, tera or E._tera(mon), spread
