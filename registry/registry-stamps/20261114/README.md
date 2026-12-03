# Registry snapshot of 2026-11-14

Taken before any run on the test pools, after protocol v7 was accepted. `MANIFEST.txt` lists the
commits and the SHA-256 of each file here and of the guarded harness files at the protocol tag.
Each file has an OpenTimestamps proof (`*.ots`), anchored in Bitcoin, which shows the file existed
in this exact form no later than the anchoring block.

Verify (with the OpenTimestamps client): `ots verify experiments.md.ots` (and likewise for the other
files). Later amendments are dated entries in `experiments.md` with their own snapshots.
