"""Offline harness for set models (issue #56, phase 0; #40's check): predict an opposing mon's
hidden set parts from what it revealed, on complete teams people built (the catalog's: every
move, item and tera type known, the ones a game never shows too).

Data: ``teams.catalog.load(dedup=True)``, complete teams only, one team per near-duplicate family
(families weighted equally). Split (no family on both sides; the library and later models train
on ``train`` only, every predictor is scored on ``test``):

  time    (default) test = families first posted from --cutoff on, train = the earlier ones
  family  test = families with crc32(family) % 5 == 0, train = the rest
  loo     test = every family; the library leaves the query's own family out (#40's setup: not
          for a model that trains once)

The belief was built from replays and Smogon's usage, not from these teams: every split is
held out for it.

Queries: every test mon, with k = 0, 1, 2, 3 of its moves revealed (one random subset per k,
fixed seed), its item hidden or revealed (the second axis). A predictor answers each with its
per-slot distributions and N_WORLDS joint draws (``Prediction``).

Metrics (means over queries; the interval: a bootstrap over test teams, SE):

  moves  share   the true unseen moves' share of a drawn world, averaged over the 32 worlds
                 (#40's "share": |true unseen & world's moves| / |true unseen|)
         none    P(a true unseen move is in none of the 32 worlds)
         nll     -log P(true unseen move is in the set), the predictor's marginal (sums to the
                 4 - k free slots over the moves), floored at 1e-6; mean over the true unseen moves
         set     the share of worlds whose 4 moves are exactly the true ones
  item   (item hidden only) nll / top-1 of the marginal, share of worlds with the true item,
         none (in none of the 32 worlds)
  tera   the same, every query (mons whose export names a tera type)

Predictors (``Predictor``: Query -> Prediction):

  belief   the search's draw: ``engine_state.sample_set`` (move_beta 1, as SearchPlayer), the
           team names the 6 species' ``BeliefModel.display``, world j drawn with
           random.Random(f"{seed}/{qid}/{j}"). Its marginals are the sampler's own probabilities
           (``belief_marginals``: the archetype posterior on the revealed moves / item, each
           archetype's item / tera weights as sample_set mixes them, and its move inclusion
           probabilities -- sample_set's draw without replacement, a Gumbel top-r -- Rao-
           Blackwellized over RB_SAMPLES draws, the Assault Vest's status-move exclusion mixed in
           by the archetype's P(Assault Vest)); tests/test_eval_set_model.py checks them against
           sample_set's own frequencies.
  library  #40's: the train split's complete sets of the species that contain every revealed
           move (and the revealed item, when it is): N of them. Smoothed toward the belief with
           weight ALPHA: P(x) = (n_x + ALPHA * P_belief(x)) / (N + ALPHA) for every slot (n_x:
           matching sets with x); world j a uniform matching set with probability N / (N + ALPHA),
           else the belief's world j (the draws' marginals are the smoothed ones).
  fused    (--fused) the live sampler with the belief's ``library`` switch on (engine_state.
           _fused_set: the slots fused at agents/set_library's alphas, coherently), its library
           the train split's sets (set_library.use; split loo: without the query's family). Its
           marginals are the sampler's own (``fused_marginals``, checked against its frequencies
           in tests/test_eval_set_model.py).

  PYTHONHASHSEED=0 is set by the script itself (the sampler's draws depend on set order).
  systemd-run --user --scope -q -p MemoryMax=16G uv run python scripts/eval_set_model.py \\
      [--split time --cutoff 2025-06] [--teams N] [--workers 4] [--out rows.jsonl]
"""

import argparse
import collections
import json
import math
import os
import random
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass

import numpy as np

N_WORLDS = 32
NLL_FLOOR = 1e-6
ALPHA = 4.0  # the library's smoothing weight (#40: alpha 1 and 16 within 0.01 of 4)
RB_SAMPLES = 2048  # Gumbel draws per archetype for the belief's move inclusion probabilities
MOVE_BETA = 1.0  # SearchPlayer's default (ALPHA_MOVE_BETA)
KS = (0, 1, 2, 3)


# ---------------------------------------------------------------------------------------------
# the interface


@dataclass(frozen=True)
class Query:
    qid: str
    sid: str  # the mon's species id (poke-env)
    team: tuple[str, ...]  # the six species ids of its team
    moves: tuple[str, ...]  # revealed move ids
    item: str | None  # the revealed item id (None: hidden)


@dataclass(frozen=True)
class World:
    moves: tuple[str, ...]
    item: str
    tera: str


@dataclass
class Prediction:
    moves: dict[str, float]  # unrevealed move -> P(in the set); sums to the free slots
    item: dict[str, float] | None  # item -> P (None when the item is revealed)
    tera: dict[str, float]
    worlds: list[World]


@dataclass(frozen=True)
class Truth:
    moves: frozenset
    item: str
    tera: str  # "" when the export names none


class Predictor:
    """A set model under test: ``predict(query, n, seed)`` -> per-slot distributions and n joint
    draws (world j's randomness from ``seed`` and j alone)."""

    name = "?"

    def predict(self, q: Query, n: int, seed: str) -> Prediction:
        raise NotImplementedError


# ---------------------------------------------------------------------------------------------
# the belief


def inclusion(w: np.ndarray, r: int, rng: np.random.Generator, samples: int = RB_SAMPLES):
    """P(each key is among r draws without replacement, by weight) -- successive sampling, as
    sample_set's moves (a Gumbel top-r) -- Rao-Blackwellized: per sampled perturbation of the
    others, the key's chance to beat their r-th largest exactly (so a tiny weight gets its tiny
    probability, not 0). Unbiased; sums to min(r, #positive) in expectation."""
    w = np.asarray(w, dtype=float)
    out = np.zeros(len(w))
    pos = w > 0
    m = int(pos.sum())
    if r <= 0 or m == 0:
        return out
    if m <= r:
        out[pos] = 1.0
        return out
    lw = np.log(w[pos])
    g = rng.gumbel(size=(samples, m)) + lw
    part = -np.partition(-g, [r - 1, r], axis=1)
    t_r, t_r1 = part[:, r - 1 : r], part[:, r : r + 1]
    thr = np.where(g >= t_r, t_r1, t_r)  # the r-th largest of the others
    out[pos] = (-np.expm1(-np.exp(lw - thr))).mean(axis=0)
    return out


def _norm(d: dict) -> dict:
    t = sum(d.values())
    return {k: v / t for k, v in d.items()} if t > 0 else {}


def belief_marginals(belief, mon, names: tuple, rng: np.random.Generator,
                     move_beta: float = MOVE_BETA) -> tuple[dict, dict | None, dict]:  # fmt: skip
    """(moves, item, tera): the marginals ``sample_set(belief, mon, names, rng, move_beta)``
    draws from, as it draws them with nothing but revealed moves / item (no known set, damage,
    speed or stratum). Item None when the item is revealed."""
    from alpha_poke.agents.belief_state import _preview_name
    from alpha_poke.agents.engine_state import (
        _MOVES,
        _prior,
        _status,
        _tera,
        arch_mix,
        base_marginal,
        item_marginal,
        move_rake_factors,
        move_weights,
        rake_factors,
        raked,
        required_item,
    )
    from alpha_poke.agents.pokeview import own_moves
    from alpha_poke.analysis.roles import to_id

    species = _preview_name(mon, names)
    dist = _prior(belief, species, names)
    revealed = [m for m in own_moves(mon) if m in _MOVES][:4]
    ss = belief.sets.get(species)
    has = ss is not None and bool(ss.params)
    item = mon.item if mon.item not in (None, "unknown_item") else None
    if has:
        mnames = {to_id(n): n for n in ss.vocab["move"]}
        iname = next((n for n in ss.vocab["item"] if to_id(n) == item), None) if item else None
        post = np.asarray(ss.posterior(item=iname, moves=[mnames.get(m, m) for m in revealed]),
                          dtype=float)  # fmt: skip
        post = post / post.sum()
        ks: list = list(range(len(post)))
    else:
        post, ks = np.ones(1), [None]
    # the item, per archetype
    req = required_item(mon)
    no_vest = ("assaultvest",) if any(map(_status, revealed)) else ()
    if item is not None or req:
        item_k = [{item or req: 1.0}] * len(ks)
        item_marg = None if item is not None else {req: 1.0}
    else:
        item_marg, parts = item_marginal(belief, ss if has else None, species, names,
                                         post if has else None, no_vest)  # fmt: skip
        item_k = [q for _, q in parts]
        if not item_marg:
            item_marg, item_k = {"none": 1.0}, [{"none": 1.0}] * len(ks)
    # the tera type, per archetype
    base_t = base_marginal(belief, species, names, "tera")
    c_t = rake_factors(belief, species, "tera")
    tera: dict = collections.defaultdict(float)
    # the moves, per archetype (an Assault Vest drawn: no status move)
    moves: dict = collections.defaultdict(float)
    r = 4 - len(revealed)
    sid = to_id(mon.species)
    c_m = move_rake_factors(belief, species)
    for p, k, iq in zip(post, ks, item_k, strict=True):
        if p <= 1e-12:
            continue
        fb = arch_mix(ss, k, "tera", base_t) if k is not None and ss.vocab.get("tera") else base_t
        tq = _norm(raked(fb, c_t)) or {_tera(mon): 1.0}
        for t, v in tq.items():
            tera[t] += p * v
        w = raked(move_weights(ss if has else None, k, dist, sid, move_beta), c_m)
        w = {m: v for m, v in w.items() if m not in revealed and m in _MOVES}
        keys = list(w)
        wv = np.array([w[m] for m in keys])
        pav = iq.get("assaultvest", 0.0)
        incl = inclusion(wv, r, rng)
        if pav > 0:
            stat = np.array([_status(m) for m in keys])
            if stat.any():
                incl = (1 - pav) * incl + pav * inclusion(np.where(stat, 0.0, wv), r, rng)
        for m, v in zip(keys, incl, strict=True):
            if v > 0:
                moves[m] += p * v
    return dict(moves), item_marg, dict(tera)


class BeliefPredictor(Predictor):
    name = "belief"

    def __init__(self, belief, move_beta: float = MOVE_BETA):
        self.belief, self.move_beta = belief, move_beta

    def mon(self, q: Query):
        from poke_env.battle import Pokemon

        mon = Pokemon(species=q.sid, gen=9)
        for m in q.moves:
            mon._add_move(m)
        if q.item is not None:
            mon.item = q.item
        return mon

    def predict(self, q: Query, n: int, seed: str) -> Prediction:
        from alpha_poke.agents.engine_state import sample_set

        names = tuple(self.belief.display(s) for s in q.team)
        mon = self.mon(q)
        worlds = []
        for j in range(n):
            s = sample_set(self.belief, mon, names, random.Random(f"{seed}/{j}"), self.move_beta)
            worlds.append(World(tuple(s.moves), s.item or "none", s.tera or ""))
        rng = np.random.default_rng(zlib.crc32(seed.encode()))
        moves, item, tera = belief_marginals(self.belief, mon, names, rng, self.move_beta)
        return Prediction(moves, item, tera, worlds)


# ---------------------------------------------------------------------------------------------
# the library (#40)


class LibraryPredictor(Predictor):
    name = "library"

    def __init__(self, base: Predictor, sets: dict, alpha: float = ALPHA):
        """``sets``: species id -> [(family, Truth)] of the train split's complete sets."""
        self.base, self.sets, self.alpha = base, sets, alpha
        self.leave_out: str | None = None  # (split loo: the query's own family)

    def predict(self, q: Query, n: int, seed: str, base: Prediction | None = None) -> Prediction:
        bp = base or self.base.predict(q, n, seed)
        shown = set(q.moves)
        lib = [t for f, t in self.sets.get(q.sid, ()) if f != self.leave_out and shown <= t.moves
               and (q.item is None or t.item == q.item)]  # fmt: skip
        z = len(lib) + self.alpha
        lam = len(lib) / z if z > 0 else 0.0

        def smooth(d: dict | None, values) -> dict | None:
            if d is None:
                return None
            out = collections.defaultdict(float, {k: (1 - lam) * v for k, v in d.items()})
            for v in values:
                for x in v:
                    out[x] += 1 / z
            return dict(out)

        moves = smooth(bp.moves, [t.moves - shown for t in lib])
        item = smooth(bp.item, [(t.item,) for t in lib])
        tera = smooth(bp.tera, [(t.tera,) for t in lib if t.tera])
        worlds = []
        for j in range(n):
            rng = random.Random(f"lib/{seed}/{j}")
            if lib and rng.random() < lam:
                t = rng.choice(lib)
                worlds.append(World(tuple(sorted(t.moves)), t.item, t.tera))
            else:
                worlds.append(bp.worlds[j])
        return Prediction(moves, item, tera, worlds)


# ---------------------------------------------------------------------------------------------
# the belief fused with the library: the live sampler (issue #56)


def lib_index(sets: dict, leave_out: str | None = None) -> dict:
    """``sets`` (species id -> [(family, Truth)]) -> set_library's index (no ability known:
    none contradicts)."""
    from alpha_poke.agents.set_library import LibSet

    return {sid: [LibSet(tuple(sorted(t.moves)), t.item, "", t.tera) for f, t in v if f != leave_out]
            for sid, v in sets.items()}  # fmt: skip


def fused_marginals(belief, mon, names: tuple, rng: np.random.Generator,
                    move_beta: float = MOVE_BETA) -> tuple[dict, dict | None, dict]:  # fmt: skip
    """(moves, item, tera): the marginals ``sample_set`` draws from on a belief with ``library``
    (engine_state._fused_set, with nothing but revealed moves / item): one uniform L of the N
    fitting sets and one uniform U per world, slot s L's iff U < lambda_s; else the belief's,
    given what came from L (the archetype given L's item, or given L's moves). No library set
    fits: the belief's (``belief_marginals``)."""
    from alpha_poke.agents import set_library as sl
    from alpha_poke.agents.belief_state import _preview_name
    from alpha_poke.agents.engine_state import (
        _MOVES,
        _moves_posterior,
        _prior,
        _status,
        _tera,
        arch_mix,
        base_marginal,
        fused_weights,
        item_marginal,
        move_rake_factors,
        move_weights,
        rake_factors,
        raked,
        required_item,
    )
    from alpha_poke.agents.pokeview import own_moves
    from alpha_poke.analysis.roles import to_id

    species = _preview_name(mon, names)
    sid = to_id(mon.species)
    revealed = [m for m in own_moves(mon) if m in _MOVES][:4]
    item = mon.item if mon.item not in (None, "unknown_item") else None
    req = required_item(mon)
    no_vest = ("assaultvest",) if any(map(_status, revealed)) else ()
    lib = sl.pool(sid, revealed, item or req, None, None, no_vest)
    if not lib:
        return belief_marginals(belief, mon, names, rng, move_beta)
    dist = _prior(belief, species, names)
    ss = belief.sets.get(species)
    has = ss is not None and bool(ss.params)
    if has:
        mnames = {to_id(n): n for n in ss.vocab["move"]}
        iname = next((n for n in ss.vocab["item"] if to_id(n) == item), None) if item else None
        post = np.asarray(ss.posterior(item=iname, moves=[mnames.get(m, m) for m in revealed]),
                          dtype=float)  # fmt: skip
        post = post / post.sum()
        ks: list = list(range(len(post)))
    else:
        post, ks = np.ones(1), [None]
    fixed = item is not None or bool(req)
    if (item or req) == "assaultvest":
        lib = tuple(s for s in lib if not any(map(_status, s.moves)))
    n = len(lib)
    tsets = [s for s in lib if s.tera]
    lam_i, lam_m, lam_t = fused_weights(n, len(revealed), len(tsets))
    lo, hi = min(lam_i, lam_m), max(lam_i, lam_m)
    nk = len(ks)
    stat_l = [any(map(_status, s.moves)) for s in lib]
    post_l = [_moves_posterior(belief, ss, species, s.moves) if has else np.ones(1) for s in lib]
    # the archetype weights of the belief's moves, (k, holds an Assault Vest) -> weight; of the
    # belief's tera type, k -> weight
    belief_mv = np.zeros((nk, 2))
    belief_t = np.zeros(nk)
    if fixed:
        x = item or req
        item_marg = None if item is not None else {req: 1.0}
        belief_mv[:, int(x == "assaultvest")] = (1 - lam_m) * post
        belief_t = (1 - lam_t) * post
    else:
        marg, parts = item_marginal(belief, ss if has else None, species, names,
                                    post if has else None, no_vest)  # fmt: skip
        pk = np.asarray([p for p, _ in parts]) if has else np.ones(1)
        qs = [q for _, q in parts][:nk]
        q_av = np.asarray([q.get("assaultvest", 0.0) for q in qs])

        def k_given(x: str) -> np.ndarray:
            g = pk * np.asarray([q.get(x, 0.0) for q in qs])
            return g / g.sum() if g.sum() > 0 else pk / pk.sum()

        k_lib = np.zeros(nk)  # (the archetype given a library set's item, L uniform)
        item_marg = collections.defaultdict(float)
        for s in lib:
            kx = k_given(s.item)
            k_lib += kx / n
            item_marg[s.item] += lam_i / n
            # (lambda_m <= U < lambda_i: the belief's moves given L's item)
            belief_mv[:, int(s.item == "assaultvest")] += max(0.0, lam_i - lam_m) / n * kx
        k_b = np.mean(post_l, axis=0)  # (lambda_i <= U < lambda_m: the archetype given L's moves)
        if lam_m > lam_i:
            for pl, st in zip(post_l, stat_l, strict=True):
                for i, q in enumerate(qs):
                    if st and "assaultvest" in q:
                        q = {x: v for x, v in q.items() if x != "assaultvest"}
                    z = sum(q.values()) or 1.0
                    for x, v in q.items():
                        item_marg[x] += (lam_m - lam_i) / n * pl[i] * v / z
        for i, q in enumerate(qs):  # (U >= both: the belief's draw)
            for x, v in q.items():
                item_marg[x] += (1 - hi) * pk[i] * v
        item_marg = dict(item_marg)
        belief_mv[:, 0] += (1 - hi) * pk * (1 - q_av)
        belief_mv[:, 1] += (1 - hi) * pk * q_av
        belief_t = (max(0.0, lo - lam_t) * k_lib
                    + (max(0.0, lam_i - max(lam_m, lam_t)) if lam_i > lam_m else 0.0) * k_lib
                    + (max(0.0, lam_m - max(lam_i, lam_t)) if lam_m > lam_i else 0.0) * k_b
                    + (1 - max(hi, lam_t)) * pk)  # fmt: skip
    # the library's moves (U < lambda_m) and tera types (U < lambda_t), L uniform
    moves: dict = collections.defaultdict(float)
    tera: dict = collections.defaultdict(float)
    uni_t = collections.Counter(s.tera for s in tsets)
    for s in lib:
        for m in s.moves:
            if m not in revealed:
                moves[m] += lam_m / n
        if s.tera:
            tera[s.tera] += lam_t / n
        else:
            for t, c in uni_t.items():
                tera[t] += lam_t / n * c / len(tsets)
    # the belief's
    r = 4 - len(revealed)
    c_m = move_rake_factors(belief, species)
    base_t = base_marginal(belief, species, names, "tera")
    c_t = rake_factors(belief, species, "tera")
    for i, k in enumerate(ks):
        if belief_t[i] > 0:
            arch = k is not None and ss.vocab.get("tera")
            fb = arch_mix(ss, k, "tera", base_t) if arch else base_t
            tq = _norm(raked(fb, c_t)) or {_tera(mon): 1.0}
            for t, v in tq.items():
                tera[t] += belief_t[i] * v
        wk, wav = belief_mv[i]
        if wk + wav <= 1e-12:
            continue
        w = raked(move_weights(ss if has else None, k, dist, sid, move_beta), c_m)
        w = {m: v for m, v in w.items() if m not in revealed and m in _MOVES}
        keys = list(w)
        wv = np.array([w[m] for m in keys])
        incl = wk * inclusion(wv, r, rng)
        if wav > 0:
            stat = np.array([_status(m) for m in keys])
            incl = incl + wav * inclusion(np.where(stat, 0.0, wv), r, rng)
        for m, v in zip(keys, incl, strict=True):
            if v > 0:
                moves[m] += v
    return dict(moves), item_marg, dict(tera)


class FusedPredictor(BeliefPredictor):
    """The live sampler on a belief with ``library`` (its own copy: the belief row stays off)."""

    name = "fused"

    def __init__(self, belief, move_beta: float = MOVE_BETA):
        import copy

        b = copy.copy(belief)
        b.library = True
        super().__init__(b, move_beta)

    def predict(self, q: Query, n: int, seed: str) -> Prediction:
        from alpha_poke.agents.engine_state import sample_set

        names = tuple(self.belief.display(s) for s in q.team)
        mon = self.mon(q)
        worlds = []
        for j in range(n):
            s = sample_set(self.belief, mon, names, random.Random(f"{seed}/{j}"), self.move_beta)
            worlds.append(World(tuple(s.moves), s.item or "none", s.tera or ""))
        rng = np.random.default_rng(zlib.crc32(seed.encode()))
        moves, item, tera = fused_marginals(self.belief, mon, names, rng, self.move_beta)
        return Prediction(moves, item, tera, worlds)


# ---------------------------------------------------------------------------------------------
# the masked set model (#56 phase 1: alpha_poke.belief.setmodel, scripts/train_set_model.py)


class SetModelPredictor(Predictor):
    """The masked set model's draws and marginals; batched on the GPU (``predict_many``)."""

    _cache: dict = {}

    def __init__(self, path: str, name: str = "setmodel", device: str = "cuda",
                 n_draws: int = 64, seed: int = 0, temp: tuple = (1.0, 1.0, 1.0)):  # fmt: skip
        from alpha_poke.belief.setmodel import SetModel

        if (path, device) not in self._cache:
            self._cache[(path, device)] = SetModel.load(path, device)
        self.model = self._cache[(path, device)]
        self.name, self.n_draws, self.seed, self.temp = name, n_draws, seed, temp

    def predict_many(self, qs: list[Query], n: int) -> list[Prediction]:
        raw = self.model.predict([(q.sid, q.team, q.moves, q.item) for q in qs], n_worlds=n,
                                 n_draws=self.n_draws, seed=self.seed, temp=self.temp)  # fmt: skip
        return [Prediction(r["moves"], r["item"], r["tera"], [World(*w) for w in r["worlds"]])
                for r in raw]  # fmt: skip

    def predict(self, q: Query, n: int, seed: str) -> Prediction:
        return self.predict_many([q], n)[0]


def load_setmodels(specs: list[str], device: str = "cuda") -> list[SetModelPredictor]:
    """``NAME=PATH[@T_MOVES[,T_ITEM[,T_TERA]]]`` (a bare PATH: named by its file stem; the
    sampling temperatures default to 1) -> predictors."""
    out = []
    for s in specs:
        name, _, path = s.rpartition("=") if "=" in s else ("", "", s)
        path, _, t = path.partition("@")
        temp = [float(x) for x in t.split(",")] if t else []
        temp += [1.0] * (3 - len(temp))
        out.append(SetModelPredictor(path, name or os.path.splitext(os.path.basename(path))[0],
                                     device, temp=tuple(temp)))  # fmt: skip
    return out


# ---------------------------------------------------------------------------------------------
# scoring


def _nll(p: float) -> float:
    return -math.log(max(p, NLL_FLOOR))


def score(q: Query, truth: Truth, pred: Prediction) -> dict:
    """One query's metrics (see the module doc); item ones only with the item hidden, tera ones
    only when the truth names one."""
    out: dict = {}
    free = truth.moves - set(q.moves)
    if free:
        ws = [set(w.moves) for w in pred.worlds]
        out["mv_share"] = float(np.mean([len(free & w) / len(free) for w in ws]))
        out["mv_none"] = float(np.mean([not any(m in w for w in ws) for m in free]))
        out["mv_nll"] = float(np.mean([_nll(pred.moves.get(m, 0.0)) for m in free]))
        out["mv_set"] = float(np.mean([w == set(truth.moves) for w in ws]))
    for attr, dist in (("item", pred.item), ("tera", pred.tera)):
        val = getattr(truth, attr)
        if dist is None or not val:
            continue
        drawn = [getattr(w, attr) for w in pred.worlds]
        out[f"{attr}_nll"] = _nll(dist.get(val, 0.0) / (sum(dist.values()) or 1.0))
        out[f"{attr}_top1"] = float(bool(dist) and max(dist, key=dist.get) == val)
        out[f"{attr}_share"] = float(np.mean([d == val for d in drawn]))
        out[f"{attr}_none"] = float(val not in drawn)
    return out


# ---------------------------------------------------------------------------------------------
# data


def load_teams() -> list[dict]:
    """The catalog's complete teams, one per family: {id, family, date, sets: {sid: Truth}}."""
    from alpha_poke.coach.team import parse_team
    from alpha_poke.teams import catalog

    out = []
    for e in catalog.load(dedup=True):
        if not e.complete:
            continue
        sets = {}
        for sid, k in parse_team(e.text).items():
            if len(k.moves) != 4:
                continue
            sets[sid] = Truth(frozenset(k.moves), k.item or "none", (k.tera or "").lower())
        if len(sets) == 6:
            out.append({"id": e.id, "family": e.family or e.id, "date": e.date, "sets": sets})
    return out


def split(teams: list[dict], how: str, cutoff: str) -> tuple[list, list]:
    if how == "time":
        return [t for t in teams if t["date"][:7] < cutoff], [
            t for t in teams if t["date"][:7] >= cutoff
        ]
    if how == "family":
        test = [t for t in teams if zlib.crc32(t["family"].encode()) % 5 == 0]
        return [t for t in teams if zlib.crc32(t["family"].encode()) % 5 != 0], test
    if how == "loo":
        return teams, teams
    raise ValueError(how)


def queries(team: dict, seed: int) -> list[tuple[Query, Truth]]:
    """Per mon: k = 0..3 moves revealed (one random subset each), item hidden / revealed."""
    out = []
    team_ids = tuple(team["sets"])
    for sid, truth in team["sets"].items():
        rng = random.Random(f"{seed}/{team['id']}/{sid}")
        moves = sorted(truth.moves)
        for k in KS:
            shown = tuple(rng.sample(moves, k))
            for item in (None, truth.item):
                qid = f"{seed}/{team['id']}/{sid}/{k}/{int(item is not None)}"
                out.append((Query(qid, sid, team_ids, shown, item), truth))
    return out


# ---------------------------------------------------------------------------------------------
# the run

_W: dict = {}


def _init(train_sets: dict, loo: bool, fused: bool = False) -> None:
    from alpha_poke.agents import set_library
    from alpha_poke.agents.belief_state import BeliefModel

    belief = BeliefPredictor(BeliefModel.load())
    _W["preds"] = [belief, LibraryPredictor(belief, train_sets)]
    _W["loo"] = loo
    _W["fused"] = FusedPredictor(belief.belief) if fused else None
    _W["train"] = train_sets
    if fused and not loo:  # (the live sampler's library: the train split's sets)
        set_library.use(lib_index(train_sets))


def _run(job: tuple) -> list[dict]:
    ti, team, seed = job
    belief, library = _W["preds"]
    library.leave_out = team["family"] if _W["loo"] else None
    fused = _W.get("fused")
    if fused is not None and _W["loo"]:
        from alpha_poke.agents import set_library

        set_library.use(lib_index(_W["train"], team["family"]))
    rows = []
    for q, truth in queries(team, seed):
        base = belief.predict(q, N_WORLDS, q.qid)
        lib = library.predict(q, N_WORLDS, q.qid, base=base)
        preds = [("belief", base), ("library", lib)]
        if fused is not None:
            preds.append(("fused", fused.predict(q, N_WORLDS, q.qid)))
        for name, pred in preds:
            row = {"pred": name, "team": ti, "sid": q.sid, "k": len(q.moves),
                   "item_shown": q.item is not None}  # fmt: skip
            row.update(score(q, truth, pred))
            rows.append(row)
    return rows


METRICS = (
    ("mv_share", "moves: share"),
    ("mv_none", "moves: none"),
    ("mv_nll", "moves: NLL"),
    ("mv_set", "moves: set"),
    ("item_nll", "item: NLL"),
    ("item_top1", "item: top-1"),
    ("item_share", "item: share"),
    ("item_none", "item: none"),
    ("tera_nll", "tera: NLL"),
    ("tera_top1", "tera: top-1"),
    ("tera_share", "tera: share"),
    ("tera_none", "tera: none"),
)


def boot(values: np.ndarray, teams: np.ndarray, n_teams: int, b: int = 400) -> tuple[float, float]:
    """(mean, SE): the SE by a bootstrap over teams (a team's queries resampled together)."""
    s = np.bincount(teams, weights=values, minlength=n_teams)
    c = np.bincount(teams, minlength=n_teams).astype(float)
    rng = np.random.default_rng(0)
    idx = rng.integers(0, n_teams, size=(b, n_teams))
    means = s[idx].sum(1) / np.maximum(c[idx].sum(1), 1)
    return float(s.sum() / max(c.sum(), 1)), float(means.std())


def report(rows: list[dict], n_teams: int) -> None:
    import pandas as pd

    df = pd.DataFrame(rows)
    print(f"\nmean ± SE (bootstrap over {n_teams} test teams); rows = queries")
    for item_shown in (False, True):
        sub = df[df.item_shown == item_shown]
        print(f"\n== item {'revealed' if item_shown else 'hidden'} ==")
        groups = [(f"k={k}", sub.k == k) for k in KS] + [("all", sub.k >= 0)]
        print(f"{'':22}" + "".join(f"{g:>17}" for g, _ in groups))
        n = [int(((sub.pred == "belief") & m).sum()) for _, m in groups]
        print(f"{'queries':22}" + "".join(f"{x:>17,}" for x in n))
        preds = list(dict.fromkeys(df.pred))
        for col, label in METRICS:
            if col not in sub or (item_shown and col.startswith("item")):
                continue
            for pred in preds:
                cells = []
                for _, m in groups:
                    d = sub[(sub.pred == pred) & m & sub[col].notna()]
                    mu, se = boot(d[col].to_numpy(), d.team.to_numpy(), n_teams)
                    cells.append(f"{mu:8.3f} ± {se:5.3f}" if len(d) else f"{'':>16}")
                print(f"{label + ' ' + pred[:3]:22}" + "".join(f"{c:>17}" for c in cells))
            # the paired differences vs the belief (rows in the same query order per predictor)
            a = sub[sub.pred == "belief"].reset_index(drop=True)
            for other in preds[1:]:
                b = sub[sub.pred == other].reset_index(drop=True)
                cells = []
                for g, _ in groups:
                    ma = (a.k == int(g[2:])) if g != "all" else (a.k >= 0)
                    ok = ma & a[col].notna() & b[col].notna()
                    d = (b[col] - a[col])[ok].to_numpy()
                    mu, se = boot(d, a.team[ok].to_numpy(), n_teams)
                    cells.append(f"{mu:+8.3f} ± {se:5.3f}" if ok.any() else f"{'':>16}")
                print(f"{'  ' + other[:3] + ' - bel':22}" + "".join(f"{c:>17}" for c in cells))
    # the species where the belief's share is lowest (2-3 moves seen, item hidden)
    sub = df[(~df.item_shown) & (df.k >= 2)]
    piv = sub.pivot_table(index="sid", columns="pred", values="mv_share", aggfunc=["mean", "count"])
    piv = piv[piv[("count", "belief")] >= 16]
    piv.columns = [f"{a}_{b}" for a, b in piv.columns]
    piv = piv.sort_values("mean_belief")
    preds = list(dict.fromkeys(df.pred))
    print("\nlowest belief share, k = 2-3, item hidden (species with >= 8 mons):")
    print(f"{'species':24} {'mons':>5}" + "".join(f" {p[:9]:>9}" for p in preds))
    for sid, r in piv.head(15).iterrows():
        cells = "".join(f" {r['mean_' + p]:9.3f}" for p in preds)
        print(f"{sid:24} {int(r.count_belief) // 2:5}{cells}")


def main() -> None:
    if os.environ.get("PYTHONHASHSEED") != "0":  # (sampling depends on set order)
        os.execve(
            sys.executable, [sys.executable, *sys.argv], {**os.environ, "PYTHONHASHSEED": "0"}
        )
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=("time", "family", "loo"), default="time")
    ap.add_argument("--cutoff", default="2025-06", help="time split: test from this month on")
    ap.add_argument("--teams", type=int, default=0, help="the first N test teams only (0: all)")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--out", help="per-query rows -> this jsonl")
    ap.add_argument("--setmodel", action="append", default=[],
                    help="a masked set model to score too: NAME=PATH[@T] (#56 phase 1)")  # fmt: skip
    ap.add_argument("--device", default="cuda")
    ap.add_argument("--fused", action="store_true",
                    help="score the live sampler with the belief's library switch on (#56)")  # fmt: skip
    a = ap.parse_args()
    workers = max(1, min(a.workers, 4))  # (a ladder bot shares the machine)

    t0 = time.time()
    teams = load_teams()
    train, test = split(teams, a.split, a.cutoff)
    if a.teams:
        test = random.Random(a.seed).sample(test, min(a.teams, len(test)))
    train_sets: dict = collections.defaultdict(list)
    for t in train:
        for sid, truth in t["sets"].items():
            train_sets[sid].append((t["family"], truth))
    n_q = len(test) * 6 * len(KS) * 2
    print(f"catalog: {len(teams)} complete teams (one per family); split {a.split}"
          + (f" (cutoff {a.cutoff})" if a.split == "time" else "")
          + f": train {len(train)} teams, test {len(test)} teams / {len(test) * 6} mons / "
          f"{n_q} queries ({n_q // len(KS)} per k); {N_WORLDS} worlds; workers {workers}")  # fmt: skip
    jobs = [(i, t, a.seed) for i, t in enumerate(test)]
    rows: list = []
    with ProcessPoolExecutor(workers, initializer=_init,
                             initargs=(dict(train_sets), a.split == "loo", a.fused)) as ex:  # fmt: skip
        for i, r in enumerate(ex.map(_run, jobs, chunksize=4)):
            rows.extend(r)
            if (i + 1) % 100 == 0:
                print(f"  {i + 1}/{len(jobs)} teams, {time.time() - t0:.0f} s", flush=True)
    for p in load_setmodels(a.setmodel, a.device):
        qs = [(ti, q, truth) for ti, t in enumerate(test) for q, truth in queries(t, a.seed)]
        for (ti, q, truth), pred in zip(qs, p.predict_many([q for _, q, _ in qs], N_WORLDS),
                                        strict=True):  # fmt: skip
            row = {"pred": p.name, "team": ti, "sid": q.sid, "k": len(q.moves),
                   "item_shown": q.item is not None}  # fmt: skip
            row.update(score(q, truth, pred))
            rows.append(row)
        print(f"  {p.name}: {time.time() - t0:.0f} s", flush=True)
    print(f"done in {time.time() - t0:.0f} s")
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    report(rows, len(test))


if __name__ == "__main__":
    main()
