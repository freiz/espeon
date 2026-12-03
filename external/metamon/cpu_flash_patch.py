"""CPU stand-in for amago's FlashAttention (flash_attn needs CUDA).

Kakuna / Superkazam / Kadabra gin configs bind
``TformerTrajEncoder.attention_type = FlashAttention`` with a sliding window
(e.g. ``window_size=(96, 0)``). This patch keeps the class (so the bf16 k/v cache
that amago allocates for FlashAttention stays the same) and replaces its forward
with plain PyTorch that applies flash_attn's window semantics: query i attends to
keys j with i - left <= j <= i + right (left/right = -1 means unbounded), causal.
Scores are computed in fp32 from bf16-rounded q/k/v (flash casts qkv to bf16);
the output is returned in bf16 like flash_attn.

Import this module before building the agent:  import cpu_flash_patch; cpu_flash_patch.apply()
"""

import math

import torch
import amago.nets.transformer as T

_APPLIED = False


def _window_mask(q_pos, k_pos, causal, window_size):
    """True where attention is allowed. q_pos: (..., Lq, 1); k_pos: (..., 1, Lk)."""
    left, right = window_size
    allowed = torch.ones(torch.broadcast_shapes(q_pos.shape, k_pos.shape), dtype=torch.bool, device=q_pos.device)
    if causal:
        allowed &= k_pos <= q_pos
    if left >= 0:
        allowed &= k_pos >= q_pos - left
    if right >= 0 and not causal:
        allowed &= k_pos <= q_pos + right
    return allowed


def _forward(self, qkv, key_cache=None, val_cache=None, cache_seqlens=None):
    qkv = qkv.to(torch.bfloat16)
    if key_cache is None or val_cache is None or cache_seqlens is None:
        q, k, v = (t.float() for t in torch.unbind(qkv, dim=2))  # (B, L, H, E)
        B, L, H, E = q.shape
        scores = torch.einsum("blhe,bshe->bhls", q, k) / math.sqrt(E)
        pos = torch.arange(L, device=q.device)
        allowed = _window_mask(pos[:, None], pos[None, :], self.causal, self.window_size)
        scores = scores.masked_fill(~allowed, -torch.inf)
        A = torch.softmax(scores, dim=-1)
        if self.training and self.dropout > 0:
            A = torch.nn.functional.dropout(A, p=self.dropout)
        out = torch.einsum("bhls,bshd->blhd", A, v.float())
        return out.to(torch.bfloat16)
    assert not self.training
    q, k, v = torch.unbind(qkv, dim=2)  # q: (B, 1, H, E)
    assert q.shape[1] == 1
    B = q.shape[0]
    idx = torch.arange(B, device=q.device)
    seqlens = cache_seqlens.long()
    key_cache[idx, seqlens] = k[:, 0].to(key_cache.dtype)
    val_cache[idx, seqlens] = v[:, 0].to(val_cache.dtype)
    max_len = int(seqlens.max().item()) + 1
    kc = torch.nan_to_num(key_cache[:, :max_len].float())  # (B, S, H, E)
    vc = torch.nan_to_num(val_cache[:, :max_len].float())
    E = q.shape[-1]
    scores = torch.einsum("bhe,bshe->bhs", q[:, 0].float(), kc) / math.sqrt(E)
    k_pos = torch.arange(max_len, device=q.device)[None, None, :]  # (1, 1, S)
    q_pos = seqlens[:, None, None]  # (B, 1, 1)
    allowed = _window_mask(q_pos, k_pos, True, self.window_size)  # (B, 1, S)
    scores = scores.masked_fill(~allowed, -torch.inf)
    A = torch.softmax(scores, dim=-1)
    out = torch.einsum("bhs,bshd->bhd", A, vc).unsqueeze(1)
    return out.to(torch.bfloat16)


def apply():
    global _APPLIED
    if _APPLIED:
        return
    if T.flash_attn is not None and torch.cuda.is_available():
        return  # real flash_attn available: leave it alone
    # gin wraps FlashAttention.__init__ (that is how window_size gets injected),
    # so keep it: only satisfy its `flash_attn is not None` assert, swap forward.
    T.flash_attn = "cpu-stand-in"
    T.FlashAttention.forward = torch.compiler.disable(_forward)
    _APPLIED = True
