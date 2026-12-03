"""`python -m metamon.rl.evaluate` for alpha-poke's paired evaluation (2026-11-12):

- the teams are taken in the order of their file names (000.gen9ou_team, 001, ...), not drawn at
  random: alpha-poke writes one file per match, in the match order, so both sides play the teams
  it assigns (pairs with the teams exchanged);
- the attention: amago's FlashAttention with the real flash_attn (installed 2026-11-13: the
  prebuilt flash_attn 2.8.3+cu130torch2.14 wheel, the user's decision); METAMON_ATTENTION=flash
  (alpha-poke's runs) requires it and never applies the pure-PyTorch stand-in, which is applied
  otherwise only when flash_attn is missing (cpu_flash_patch; its runs before 2026-11-13).

Same flags as metamon.rl.evaluate; --team_set names a directory under METAMON_CACHE_DIR/teams.
"""

from argparse import ArgumentParser

import os

if os.environ.get("METAMON_ATTENTION") == "flash":
    import amago.nets.transformer as _T
    import torch

    assert _T.flash_attn is not None and torch.cuda.is_available(), "flash_attn / CUDA missing"
    print(f"attention: flash_attn {_T.flash_attn.__version__}", flush=True)
else:
    import cpu_flash_patch

    cpu_flash_patch.apply()

if os.environ.get("METAMON_ATTN_COMPARE"):  # (the flash vs stand-in comparison, 2026-11-13)
    import compare_attention  # noqa: F401

import metamon.env.wrappers as W  # noqa: E402
from metamon.rl.evaluate.__main__ import _run_default_evaluation, add_cli  # noqa: E402

_next = {}


def _yield_in_order(self) -> str:
    files = sorted(self.team_files)
    i = _next.get(id(self), 0)
    _next[id(self)] = i + 1
    file = files[i % len(files)]
    self._most_recent_team_file = file
    with open(file) as f:
        return self.join_team(self.parse_showdown_team(f.read()))


W.TeamSet.yield_team = _yield_in_order

if __name__ == "__main__":
    parser = ArgumentParser(description="metamon.rl.evaluate, teams in file order")
    add_cli(parser)
    _run_default_evaluation(parser.parse_args())
