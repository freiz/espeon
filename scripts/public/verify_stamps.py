"""Verify the registry's OpenTimestamps proofs without a Bitcoin node.

  pip install opentimestamps-client        # (or: uv tool install opentimestamps-client)
  python scripts/public/verify_stamps.py                     # every proof in registry/registry-stamps
  python scripts/public/verify_stamps.py --snapshot 20261114

For each proof (<file>.ots) it runs `ots --no-bitcoin verify`, which checks that the proof commits
to the file's exact bytes and names the Bitcoin block whose merkle root the proof ends in; that
merkle root is then compared with the block's as a public block explorer reports it
(blockstream.info, one request per block, cached). With a local Bitcoin node, `ots verify
<file>.ots` alone does all of this. Prints one line per snapshot and a summary; exit 1 on any
proof that does not verify.
"""

import argparse
import json
import re
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
STAMPS = ROOT / "registry" / "registry-stamps"
API = "https://blockstream.info/api"
CLAIM = re.compile(r"Bitcoin block (\d+) has merkleroot ([0-9a-f]{64})")


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "espeon-verify-stamps"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode()


def merkle_root(height: int, cache: dict) -> str:
    if height not in cache:
        block = get(f"{API}/block-height/{height}").strip()
        cache[height] = json.loads(get(f"{API}/block/{block}"))["merkle_root"]
        time.sleep(0.5)
    return cache[height]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--snapshot", default="", help="one snapshot directory's name")
    a = ap.parse_args()
    snaps = (
        [STAMPS / a.snapshot] if a.snapshot else sorted(p for p in STAMPS.iterdir() if p.is_dir())
    )
    cache: dict = {}
    total = {"proofs": 0, "verified": 0, "pending": 0, "failed": 0}
    for snap in snaps:
        line = {"verified": 0, "pending": 0, "failed": 0}
        for proof in sorted(snap.glob("*.ots")):
            total["proofs"] += 1
            target = proof.with_suffix("")
            p = subprocess.run(["ots", "--no-bitcoin", "verify", "-f", str(target), str(proof)],
                               capture_output=True, text=True)  # fmt: skip
            out = p.stdout + p.stderr
            claims = CLAIM.findall(out)
            if "does not match" in out or "File does not match" in out:
                kind = "failed"
            elif not claims:
                kind = "pending" if "Pending" in out or "pending" in out else "failed"
            else:
                ok = all(merkle_root(int(h), cache) == root for h, root in claims)
                kind = "verified" if ok else "failed"
            line[kind] += 1
            total[kind] += 1
            if kind == "failed":
                print(f"  FAIL {snap.name}/{proof.name}")
        print(f"{snap.name}: {line}")
    print(json.dumps(total))
    return 1 if total["failed"] else 0


if __name__ == "__main__":
    sys.exit(main())
