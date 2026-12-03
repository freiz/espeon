# Registry snapshot 2026-11-15 (the ladder window's end)

Taken right after the account's 300th rated game (2026-11-15 10:23 PST), the end of the
pre-registered ladder window.

- account-window-end.json: the bot account's public Showdown profile at that moment (gen9ou
  Elo 1920.0, GXE 90.6, Glicko 1927 +- 25, W-L 248-52 = 300 games). The account stays idle
  until v1; Showdown lowers an idle account's Elo and widens its Glicko deviation (GXE falls),
  so the live page will show lower values later; W-L does not change.
- ladder-hashes.txt: sha256 of the local ladder logs (games.jsonl per day) and one digest each for
  the 300 local replays and the 300 decision traces; the files stay local (they hold player names).
- experiments.md, paper_runs.json, diag_runs.json: the registry and run files as of this moment,
  including the dated entries added since the 2026-11-14 snapshot (all before any run on the
  test pool).
- MANIFEST.txt: their sha256; the .ots files are OpenTimestamps proofs (run `ots upgrade` once
  anchored in Bitcoin).
