"""Release-only test setup (not in the code the experiments ran): the search and network tests use
a tiny randomly initialized network (tests/fixtures/tiny_net: TransformerPV with the released
inputs and heads, d 32 x 1 layer, seed 0). The release ships no weights file, so the network is
built here once per test session, in a subprocess (no alpha_poke import in pytest's own process
before tests/conftest.py sets ALPHA_DATA), and checked against the hash of the fixture the tests
were written with. The file is git-ignored.

A few tests of the working repository need a withheld part inside an otherwise released test file;
they are deselected here, by name, with the reason (listed in the test run's header and in the
README), instead of editing the test files the experiments' code was tested with."""

import hashlib
import subprocess
import sys
from pathlib import Path

TINY = Path(__file__).resolve().parent / "tests" / "fixtures" / "tiny_net"
SHA256 = "74e90e5efc1a1367b26cf82bd7c8ff110d408ac43e4258be06951522017e7783"
BUILD = r"""
import json, sys
from pathlib import Path
import torch
from safetensors.torch import save_file
from alpha_poke.train.model import TransformerPV

out = Path(sys.argv[1])
cfg = json.loads((out / "config.json").read_text())
torch.manual_seed(0)
model = TransformerPV(cfg["dims"], **cfg["size"], history=cfg["history"], mtp=cfg["mtp"],
                      feats=tuple(cfg["feats"]), aux_heads=tuple(cfg["aux_heads"]),
                      arch=cfg["arch_opts"])
model.residual = torch.nn.Parameter(torch.tensor([0.714, 0.078]))
state = {k.removeprefix("emb."): v.float().contiguous() for k, v in model.state_dict().items()}
save_file(state | {"residual": model.residual.detach().clone()}, out / "best.safetensors.tmp")
(out / "best.safetensors.tmp").replace(out / "best.safetensors")
"""


# test id -> the withheld part it needs
LEFT_OUT = {
    "tests/test_fair_clean.py::test_archived_pools_still_count":
        "scripts/import_crawled_replays.py (the crawl's import, training data pipeline)",
    "tests/test_fair_clean.py::test_training_and_import_readers":
        "scripts/build_training_data.py and import_crawled_replays.py (training data pipeline)",
    "tests/test_fair_clean.py::test_a_clean_pool_end_to_end":
        "scripts/import_crawled_replays.py (the crawl's import, training data pipeline)",
    "tests/test_teams.py::test_team_pool_yields_packed_six_mon_teams":
        "the default team pool, replay40, a development pool (on request)",
}  # fmt: skip


def pytest_report_header(config):
    return [f"release: {len(LEFT_OUT)} tests left out, each needs a withheld part:"] + [
        f"  {k}: {v}" for k, v in LEFT_OUT.items()
    ]


def pytest_collection_modifyitems(config, items):
    out = [it for it in items if it.nodeid in LEFT_OUT]
    if out:
        config.hook.pytest_deselected(items=out)
        items[:] = [it for it in items if it.nodeid not in LEFT_OUT]


def pytest_configure(config):
    if hasattr(config, "workerinput"):  # (pytest-xdist workers: the controller built it)
        return
    net = TINY / "best.safetensors"
    if not net.exists():
        subprocess.run([sys.executable, "-c", BUILD, str(TINY)], check=True)
    got = hashlib.sha256(net.read_bytes()).hexdigest()
    if got != SHA256:
        raise RuntimeError(
            f"{net}: sha256 {got[:12]}..., not the tests' fixture ({SHA256[:12]}...)"
        )
