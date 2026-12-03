"""A masked set model (issue #56, proposal 3, phase 1): a small transformer over a team's tokens
that predicts a mon's hidden set parts from what the team has revealed.

Tokens: per mon 8 -- its species, item, ability, tera type and 4 move slots (a set: no order
among them) -- plus a mon-slot embedding that ties a mon's tokens together (permuted at random
in training). A slot is either a known value or HIDDEN. HIDDEN covers both kinds of hidden slot
of the issue: hidden by the training procedure (a target) and never revealed in the game (no
label): the model cannot tell them apart, so with every target weighted by 1 / P(revealed |
value) the weighted loss estimates the complete-data one (Horvitz-Thompson) and the model learns
P(value | the inputs), not P(value | revealed).

Heads (read from the mon's species token):
  moves   logits over the move vocabulary; a target move is scored by a softmax over the
          species-legal moves not already known (an any-order autoregressive objective: with
          r free slots each of the r hidden true moves is a target of the same softmax)
  item, ability, tera  softmaxes (abilities masked to the species' own)

Draws (``SetModel.predict``): the item first (if hidden), then the moves one at a time, each
drawn from the softmax given the item and the moves drawn so far, then the tera type: each world
a coherent set. Marginals: the item's softmax; the moves' inclusion probabilities Rao-Blackwell-
ized over the draws (sum over the steps of P(drawn at that step | the draw so far)); the tera
type's softmax averaged over the draws.
"""

import collections
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

PAD, UNK, HIDDEN = 0, 1, 2
N_SPECIAL = 3
NEG = -1e4  # a masked logit
MONS, TOK = 6, 8  # tokens per mon: species, item, ability, tera, move x 4
T_SPECIES, T_ITEM, T_ABILITY, T_TERA, T_MOVE = 0, 1, 2, 3, 4


def to_id(s: str | None) -> str:
    return "".join(c for c in (s or "").lower() if c.isalnum())


class Table:
    """value <-> index; 0 PAD, 1 UNK (a rare value), 2 HIDDEN."""

    def __init__(self, values):
        self.values = ["<pad>", "<unk>", "<hidden>", *values]
        self.index = {v: i for i, v in enumerate(self.values)}

    def __len__(self) -> int:
        return len(self.values)

    def __call__(self, v: str) -> int:
        return self.index.get(v, UNK) if v else HIDDEN


@dataclass
class Vocab:
    species: Table
    moves: Table
    items: Table
    abilities: Table
    teras: Table

    @classmethod
    def build(cls, sides: list, catalog: list, min_count: int = 3) -> "Vocab":
        """From the replay sides (lists of mon records) and the catalog's complete sets."""
        c = {k: collections.Counter() for k in ("sp", "mv", "it", "ab", "te")}
        for mons in sides:
            for sid, moves, item, ab, te, _a, _i in mons:
                c["sp"][sid] += 1
                c["mv"].update(moves)
                c["it"][item] += 1
                c["ab"][ab] += 1
                c["te"][te] += 1
        for sets in catalog:
            for sid, t in sets.items():
                c["sp"][sid] += min_count
                c["mv"].update({m: min_count for m in t.moves})
                c["it"][t.item] += min_count
                c["te"][t.tera] += min_count

        def table(k):
            return Table(sorted(v for v, n in c[k].items() if v and n >= min_count))

        return cls(table("sp"), table("mv"), table("it"), table("ab"), table("te"))


# ---------------------------------------------------------------------------------------------
# legality


def legal_masks(vocab: Vocab) -> tuple[np.ndarray, np.ndarray]:
    """[species, moves] and [species, abilities] bool: the species' learnset / abilities (all
    allowed for a species the dex does not know)."""
    from poke_env.data import GenData

    from alpha_poke.belief.priors import legal_moves

    dex = GenData.from_gen(9).pokedex
    mv = np.zeros((len(vocab.species), len(vocab.moves)), dtype=bool)
    ab = np.zeros((len(vocab.species), len(vocab.abilities)), dtype=bool)
    for sid, i in vocab.species.index.items():
        lm = legal_moves(sid) if i >= N_SPECIAL else frozenset()
        idx = [vocab.moves.index[m] for m in lm if m in vocab.moves.index]
        if idx:
            mv[i, idx] = True
        else:
            mv[i, N_SPECIAL:] = True
        abil = {to_id(a) for a in (dex.get(sid, {}).get("abilities") or {}).values()}
        idx = [vocab.abilities.index[a] for a in abil if a in vocab.abilities.index]
        if idx:
            ab[i, idx] = True
        else:
            ab[i, N_SPECIAL:] = True
    for m in (mv, ab):
        m[:, UNK] = False
    return mv, ab


# ---------------------------------------------------------------------------------------------
# data


@dataclass
class Data:
    """Fully revealed values with their IPW weights; 0 = not revealed."""

    sp: np.ndarray  # [N, 6] species index (0: no mon)
    mv: np.ndarray  # [N, 6, 4] revealed moves (0: none)
    mvw: np.ndarray  # [N, 6, 4] their weights
    it: np.ndarray  # [N, 6]
    itw: np.ndarray
    ab: np.ndarray
    abw: np.ndarray
    te: np.ndarray
    tew: np.ndarray

    def __len__(self) -> int:
        return len(self.sp)

    def summary(self) -> str:
        pres = self.sp > 0
        return (f"{len(self)} sides, {int(pres.sum())} mons; labelled: moves {int((self.mv > 0).sum())}"
                f" (weight {self.mvw.sum():.0f}), items {int((self.it > 0).sum())} (weight "
                f"{self.itw.sum():.0f}), abilities {int((self.ab > 0).sum())}, tera "
                f"{int((self.te > 0).sum())} (weight {self.tew.sum():.0f})")  # fmt: skip

    def take(self, idx) -> "Data":
        return Data(*(getattr(self, f)[idx] for f in self.__dataclass_fields__))


def _empty(n: int) -> dict:
    z = {k: np.zeros((n, MONS), dtype=np.int32) for k in ("sp", "it", "ab", "te")}
    z.update({k: np.zeros((n, MONS), dtype=np.float32) for k in ("itw", "abw", "tew")})
    z["mv"] = np.zeros((n, MONS, 4), dtype=np.int32)
    z["mvw"] = np.zeros((n, MONS, 4), dtype=np.float32)
    return z


def encode_replays(sides: list, vocab: Vocab, rev) -> Data:
    """Replay sides -> Data: the revealed (and species-legal) values, weights 1 / P(revealed)
    (``rev``: scripts/train_set_model.Reveal); abilities weight 1."""
    from alpha_poke.belief.priors import legal_moves

    z = _empty(len(sides))
    legal: dict = {}
    for n, mons in enumerate(sides):
        for j, (sid, moves, item, ab, te, acts, ins) in enumerate(mons[:MONS]):
            z["sp"][n, j] = vocab.species(sid)
            if sid not in legal:
                legal[sid] = legal_moves(sid)
            mv = [m for m in dict.fromkeys(moves) if m in legal[sid] and m in vocab.moves.index]
            for s, m in enumerate(mv[:4]):
                z["mv"][n, j, s] = vocab.moves.index[m]
                z["mvw"][n, j, s] = 1.0 / rev.p_move(sid, m, acts)
            if item and item in vocab.items.index:
                z["it"][n, j] = vocab.items.index[item]
                z["itw"][n, j] = 1.0 / rev.p("item", item, ins)
            if ab and ab in vocab.abilities.index:
                z["ab"][n, j], z["abw"][n, j] = vocab.abilities.index[ab], 1.0
            if te and te in vocab.teras.index:
                z["te"][n, j] = vocab.teras.index[te]
                z["tew"][n, j] = 1.0 / rev.p("tera", te, ins)
    return Data(**z)


def encode_catalog(teams: list, vocab: Vocab) -> Data:
    """Complete teams ({sid: Truth}) -> Data, every value labelled, weight 1."""
    z = _empty(len(teams))
    for n, sets in enumerate(teams):
        for j, (sid, t) in enumerate(list(sets.items())[:MONS]):
            z["sp"][n, j] = vocab.species(sid)
            for s, m in enumerate(sorted(t.moves)[:4]):
                z["mv"][n, j, s] = vocab.moves(m)
                z["mvw"][n, j, s] = 1.0
            z["it"][n, j], z["itw"][n, j] = vocab.items(t.item), 1.0
            if t.tera:
                z["te"][n, j], z["tew"][n, j] = vocab.teras(t.tera), 1.0
    for k in ("mv", "it", "te"):
        z[k + "w"][z[k] <= HIDDEN] = 0.0
        z[k][z[k] <= HIDDEN] = 0
    return Data(**z)


P_ITEM_IN, P_ABILITY_IN, P_TERA_IN = 0.5, 0.5, 0.3


def make_batch(d: Data, rng: np.random.Generator) -> dict:
    """Random masks: per mon k ~ U{0..#revealed} of its revealed moves as input, the rest
    targets; each revealed item / ability / tera an input or a target. Unrevealed: HIDDEN."""
    n = len(d)
    pres = d.sp > 0
    nrev = (d.mv > 0).sum(-1)  # [n, 6]
    k = np.floor(rng.random((n, MONS)) * (nrev + 1)).astype(int)
    # a random order of each mon's revealed moves: the first k are inputs
    score = np.where(d.mv > 0, rng.random((n, MONS, 4)), 2.0)
    rank = score.argsort(-1).argsort(-1)
    m_in = (d.mv > 0) & (rank < k[..., None])
    m_tg = (d.mv > 0) & ~m_in
    # move input tokens: the known ones first, HIDDEN after (the slots are a set)
    mv_in = np.where(m_in, d.mv, 0)
    mv_in = -np.sort(-mv_in, axis=-1)
    mv_in = np.where(mv_in > 0, mv_in, HIDDEN)

    def split(v, p):
        inp = (v > 0) & (rng.random((n, MONS)) < p)
        return np.where(inp, v, HIDDEN), (v > 0) & ~inp

    it_in, it_tg = split(d.it, P_ITEM_IN)
    ab_in, ab_tg = split(d.ab, P_ABILITY_IN)
    te_in, te_tg = split(d.te, P_TERA_IN)
    tok = np.zeros((n, MONS, TOK), dtype=np.int64)
    tok[..., 0], tok[..., 1], tok[..., 2], tok[..., 3] = d.sp, it_in, ab_in, te_in
    tok[..., 4:] = mv_in
    tok[~pres] = PAD
    return {
        "tok": tok,
        "slot": np.argsort(rng.random((n, MONS)), axis=1),
        "mv_tg": np.where(m_tg, d.mv, 0), "mv_w": np.where(m_tg, d.mvw, 0.0),
        "it_tg": np.where(it_tg, d.it, 0), "it_w": np.where(it_tg, d.itw, 0.0),
        "ab_tg": np.where(ab_tg, d.ab, 0), "ab_w": np.where(ab_tg, d.abw, 0.0),
        "te_tg": np.where(te_tg, d.te, 0), "te_w": np.where(te_tg, d.tew, 0.0),
    }  # fmt: skip


def cat_batches(a: dict, b: dict) -> dict:
    return {k: np.concatenate([a[k], b[k]]) for k in a}


# ---------------------------------------------------------------------------------------------
# the model


class SetModel(nn.Module):
    def __init__(self, vocab: Vocab, d: int = 256, layers: int = 4, heads: int = 8,
                 dropout: float = 0.1):  # fmt: skip
        super().__init__()
        self.vocab = vocab
        self.cfg = {"d": d, "layers": layers, "heads": heads, "dropout": dropout}
        self.emb = nn.ModuleList([nn.Embedding(len(t), d, padding_idx=PAD) for t in (
            vocab.species, vocab.items, vocab.abilities, vocab.teras, vocab.moves)])  # fmt: skip
        self.type_emb = nn.Embedding(5, d)
        self.slot_emb = nn.Embedding(MONS, d)
        layer = nn.TransformerEncoderLayer(d, heads, 4 * d, dropout, batch_first=True,
                                           norm_first=True, activation="gelu")  # fmt: skip
        self.enc = nn.TransformerEncoder(layer, layers, enable_nested_tensor=False)
        self.norm = nn.LayerNorm(d)
        self.head_mv = nn.Sequential(nn.Linear(d, d), nn.GELU(), nn.Linear(d, d))
        self.bias_mv = nn.Parameter(torch.zeros(len(vocab.moves)))
        self.head_it = nn.Linear(d, len(vocab.items))
        self.head_ab = nn.Linear(d, len(vocab.abilities))
        self.head_te = nn.Linear(d, len(vocab.teras))
        mv, ab = legal_masks(vocab)
        self.register_buffer("legal_mv", torch.from_numpy(mv), persistent=False)
        self.register_buffer("legal_ab", torch.from_numpy(ab), persistent=False)
        types = [T_SPECIES, T_ITEM, T_ABILITY, T_TERA] + [T_MOVE] * 4
        self.register_buffer("types", torch.tensor(types), persistent=False)
        for name, n in (("special_it", len(vocab.items)), ("special_te", len(vocab.teras))):
            self.register_buffer(name, torch.arange(n) < N_SPECIAL, persistent=False)

    def forward(self, tok: torch.Tensor, slot: torch.Tensor) -> dict:
        """tok [B, 6, 8], slot [B, 6] -> per mon logits (illegal / special values at -inf)."""
        B = tok.shape[0]
        x = torch.cat([self.emb[min(t, 4)](tok[:, :, t : t + 1]) for t in range(TOK)], dim=2)
        x = x + self.type_emb(self.types)[None, None] + self.slot_emb(slot)[:, :, None]
        pad = (tok[:, :, 0] == PAD)[:, :, None].expand(B, MONS, TOK).reshape(B, MONS * TOK)
        h = self.enc(x.reshape(B, MONS * TOK, -1), src_key_padding_mask=pad)
        h = self.norm(h.reshape(B, MONS, TOK, -1)[:, :, 0])  # the species tokens
        sp = tok[:, :, 0]
        mv = self.head_mv(h) @ self.emb[4].weight.T + self.bias_mv
        mv = mv.masked_fill(~self.legal_mv[sp], NEG)
        ab = self.head_ab(h).masked_fill(~self.legal_ab[sp], NEG)
        it = self.head_it(h).masked_fill(self.special_it, NEG)
        te = self.head_te(h).masked_fill(self.special_te, NEG)
        return {"mv": mv, "it": it, "ab": ab, "te": te}

    # -- training

    def losses(self, b: dict) -> dict:
        out = self(b["tok"], b["slot"])
        res = {}
        # moves: the softmax over the legal moves not already known (inputs)
        known = torch.zeros_like(out["mv"], dtype=torch.bool)
        known.scatter_(-1, b["tok"][:, :, 4:], True)
        known[..., :N_SPECIAL] = True
        # (a target the masks rule out -- an ability copied by Trace, a move the learnsets lack
        # -- is dropped: no loss, no weight)
        lg = out["mv"].float()
        lp = F.log_softmax(lg.masked_fill(known, NEG), -1)
        ok = (b["mv_tg"] > 0) & (lg.gather(-1, b["mv_tg"]) > NEG / 2)
        nll = torch.where(ok, -lp.gather(-1, b["mv_tg"]), 0.0)
        w = b["mv_w"] * ok
        res["mv"] = ((nll * w).sum(), w.sum())
        for k in ("it", "ab", "te"):
            lg = out[k].float()
            lp = F.log_softmax(lg, -1)
            tg = b[k + "_tg"][..., None]
            ok = (tg[..., 0] > 0) & (lg.gather(-1, tg)[..., 0] > NEG / 2)
            nll = torch.where(ok, -lp.gather(-1, tg)[..., 0], 0.0)
            w = b[k + "_w"] * ok
            res[k] = ((nll * w).sum(), w.sum())
        return res

    # -- inference

    @torch.no_grad()
    def predict(self, queries: list, n_worlds: int = 32, n_draws: int = 64, seed: int = 0,
                batch: int = 64, temp: tuple = (1.0, 1.0, 1.0)) -> list[dict]:  # fmt: skip
        """queries: (sid, team species ids, revealed move ids, revealed item id or None[, known tera
        type or None]) -> (a known tera type is an input: the moves are drawn given it -- 2026-11-11,
        a terastallized Zarude's pool filtered by tera after the draw lost its Knock Off) ->
        per query {moves: {m: P(in set)}, item: {i: P} | None, tera: {t: P}, worlds: [(moves,
        item, tera)]}. ``temp``: the (moves, item, tera) sampling temperatures (below 1: the
        draws sharpened toward the likeliest values); the marginals are the sampler's own."""
        t_mv, t_it, t_te = temp
        self.eval()
        dev = next(self.parameters()).device
        gen = torch.Generator(device=dev).manual_seed(seed)
        V = self.vocab
        out = []
        D = max(n_worlds, n_draws)
        for b0 in range(0, len(queries), batch):
            qs = queries[b0 : b0 + batch]
            Q = len(qs)
            tok = np.zeros((Q, MONS, TOK), dtype=np.int64)
            free = np.zeros(Q, dtype=int)
            known_te = np.full(Q, -1, dtype=np.int64)
            for i, q in enumerate(qs):
                sid, team, moves, item = q[:4]
                tera = q[4] if len(q) > 4 else None
                team = [sid] + [s for s in dict.fromkeys(team) if s != sid][: MONS - 1]
                for j, s in enumerate(team):
                    tok[i, j, 0] = V.species(s)
                    tok[i, j, 1:] = HIDDEN
                known = [V.moves.index[m] for m in moves if m in V.moves.index][:4]
                tok[i, 0, 4 : 4 + len(known)] = known
                free[i] = 4 - len(known)
                if item:
                    tok[i, 0, 1] = V.items(item)
                if tera:
                    tok[i, 0, 3] = known_te[i] = V.teras(tera)
            tok_t = torch.from_numpy(tok).to(dev)
            slot = torch.arange(MONS, device=dev).expand(Q, MONS)
            first = self(tok_t, slot)
            p_item = F.softmax(first["it"][:, 0].float().masked_fill(self.special_it, -1e30)
                               / t_it, -1)  # fmt: skip
            # D draws per query
            t = tok_t.repeat_interleave(D, 0)  # [Q*D, 6, 8]
            sl = slot.repeat_interleave(D, 0)
            hid = torch.tensor([it is None for *_, it in qs], device=dev).repeat_interleave(D)
            if hid.any():
                draw = torch.multinomial(p_item.repeat_interleave(D, 0)[hid], 1, generator=gen)
                t[hid, 0, 1] = draw[:, 0]
            incl = torch.zeros(Q * D, len(V.moves), device=dev)
            free_t = torch.from_numpy(free).to(dev).repeat_interleave(D)
            nk = 4 - free_t  # known moves so far
            for _ in range(int(free.max()) if len(free) else 0):
                act = free_t > 0
                lg = self(t, sl)["mv"][:, 0].float()
                kn = torch.zeros_like(lg, dtype=torch.bool)
                kn.scatter_(-1, t[:, 0, 4:], True)
                kn[:, :N_SPECIAL] = True
                lg = lg.masked_fill(kn | (lg <= NEG / 2), -1e30)
                p = F.softmax(lg / t_mv, -1)
                p = torch.where((lg > -1e29).any(-1, keepdim=True), p, torch.zeros_like(p))
                incl += p * act[:, None]
                ok = act & (p.sum(-1) > 0)
                if ok.any():
                    m = torch.multinomial(p[ok], 1, generator=gen)[:, 0]
                    rows = ok.nonzero()[:, 0]
                    t[rows, 0, 4 + nk[rows]] = m
                nk = nk + ok.long()
                free_t = free_t - act.long()
            p_tera = F.softmax(self(t, sl)["te"][:, 0].float().masked_fill(self.special_te, -1e30)
                               / t_te, -1)  # fmt: skip
            tera_draw = torch.multinomial(p_tera, 1, generator=gen)[:, 0]
            kt = torch.from_numpy(known_te).to(dev).repeat_interleave(D)
            tera_draw = torch.where(kt >= 0, kt, tera_draw)  # (a known tera type: itself)
            incl = incl.view(Q, D, -1).mean(1).cpu().numpy()
            pt = p_tera.view(Q, D, -1).mean(1).cpu().numpy()
            pi = p_item.cpu().numpy()
            tt = t.view(Q, D, MONS, TOK)[:, :n_worlds, 0].cpu().numpy()
            td = tera_draw.view(Q, D)[:, :n_worlds].cpu().numpy()
            for i, q in enumerate(qs):
                moves, item = q[2], q[3]
                mvd = {V.moves.values[j]: float(incl[i, j]) for j in np.nonzero(incl[i] > 1e-7)[0]}
                for m in moves:
                    mvd.pop(m, None)
                itd = None
                if item is None:
                    itd = {V.items.values[j]: float(pi[i, j]) for j in np.nonzero(pi[i] > 1e-7)[0]}
                ted = {V.teras.values[j]: float(pt[i, j]) for j in np.nonzero(pt[i] > 1e-7)[0]}
                worlds = []
                for w in range(n_worlds):
                    ms = tuple(sorted(V.moves.values[x] for x in tt[i, w, 4:] if x >= N_SPECIAL))
                    it = item or V.items.values[tt[i, w, 1]]
                    worlds.append((ms, it if it[0] != "<" else "none", V.teras.values[td[i, w]]))
                out.append({"moves": mvd, "item": itd, "tera": ted, "worlds": worlds})
        return out

    # -- io

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        torch.save({"cfg": self.cfg, "vocab": {k: getattr(self.vocab, k).values[N_SPECIAL:]
                    for k in ("species", "moves", "items", "abilities", "teras")},
                    "state": self.state_dict()}, path)  # fmt: skip

    @classmethod
    def load(cls, path: Path, device: str = "cpu") -> "SetModel":
        ck = torch.load(path, map_location=device, weights_only=False)
        vocab = Vocab(**{k: Table(v) for k, v in ck["vocab"].items()})
        m = cls(vocab, **ck["cfg"])
        m.load_state_dict(ck["state"])
        return m.to(device).eval()


# ---------------------------------------------------------------------------------------------
# fit


def _to(b: dict, device: str) -> dict:
    out = {}
    for k, v in b.items():
        t = torch.from_numpy(np.ascontiguousarray(v))
        out[k] = (t.long() if v.dtype.kind in "iu" else t.float()).to(device, non_blocking=True)
    return out


def evaluate(model: SetModel, d: Data, seed: int, device: str, batch: int = 1024) -> dict:
    model.eval()
    rng = np.random.default_rng(seed)
    tot = collections.defaultdict(lambda: [0.0, 0.0])
    with torch.no_grad():
        for i in range(0, len(d), batch):
            b = _to(make_batch(d.take(np.arange(i, min(i + batch, len(d)))), rng), device)
            for k, (s, w) in model.losses(b).items():
                tot[k][0] += float(s)
                tot[k][1] += float(w)
    model.train()
    return {k: s / max(w, 1e-9) for k, (s, w) in tot.items()}
