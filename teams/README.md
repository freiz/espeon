# Team data

Tracked, curated team data; everything generated goes to `data/derived/teams/` (git-ignored).
The repository's MIT license does not cover this data: it comes from Smogon forum posts and ladder
games and stays under its sources' terms.
A pool by name: `alpha_poke.paths.pool(name)` looks here first, then in the generated pools.

| file / pool | what | used by |
|---|---|---|
| `catalog.jsonl` | 1,783 legal Gen 9 OU teams (1,766 complete), deduplicated: 1,176 from the Smogon forum (sample teams, teams of the week, the tournament bazaar, Rate My Team) and 607 only from archived PokéPastes labelled gen9ou (source `wayback`: no forum behind them, for variety; `Entry.vetted` leaves them out of the teams for people and the coach's metagame); each with its sources (thread, post, paste; no poster names) | `scripts/teams.py build`; self-play's catalog sides, team design |
| `pools/ladder_robust` | 6 teams for games against people: [#59](https://github.com/freiz/alpha-poke/issues/59)'s score card and round robin (2026-11-13; `meta.json`: each team's card score, the Thompson prior, and `records_since`) | the ladder client (not released) |
| `selection/2026-11` | the record of [#59](https://github.com/freiz/alpha-poke/issues/59)'s team selection (seeds, the card's 400 opponents, every game's result, the agents' variants, the reports; scrubbed; its README) | `scripts/team_selection/` (`reproduce.py`) |
| `pools/forum_curated` | the 162 legal, complete teams of the council-picked forum sources | evaluations, team design |

(The release's copy: only the pools in this table are released; the development pools are
available on request.)

A pool is a directory of Showdown-export team files (`team_*.txt`, or `pair<k>_a.txt` /
`pair<k>_b.txt` for fixed pairs) with `meta.json` (how it was made) and, for team pools,
`index.json` (file -> species).
