# The ladder team selection of 2026-11 (issue [#59](https://github.com/freiz/alpha-poke/issues/59))

The record of the selection that chose `teams/pools/ladder_robust` (2026-11-12 / 13; the method:
`doc/team_design.md`, "The pool in use: issue [#59](https://github.com/freiz/alpha-poke/issues/59)"). Everything here comes from the local pools
and game logs through `scripts/team_selection/export.py`, scrubbed: no game ids, player names,
nicknames or timestamps; forum teams without authors or titles (README "Data, licenses"). The
computations are `alpha_poke.teams.selection`; the steps are `scripts/team_selection/`.

```
seeds (43) -> screen 1 (60 games each) -> screen 2 (31 teams, 100 more) -> builder + critic agents
(24 variants, 14 accepted) -> variant tests -> full score card (20 teams x 400 opponents)
-> round robin (top 10, 40 games a pairing) -> the six (the user's choice)
```

All games: our bot on both sides (the r2-gen1-spall network, the batched search at 400 iterations; the round robin at 1,600), one game per cell
(`eval_pairs.py --fixed-sides --once`; the round robin: each pair twice, the teams exchanged).

## Files

| file | what | made by |
|---|---|---|
| `seeds.json` | the 43 seed teams (`cands_nov`): file id (`team_000` ...), seed id, source category (`forum`, `ladder_top`, `top_player`, `earlier`, `current`), its date where there is one (forum: the post's; top player: the last game; earlier: the stage-2 run's; current: the pool's), the provenance without names or titles (forum: catalog id in `teams/catalog.jsonl` and thread kinds; ladder compositions: games, players, mean rating, win rate, margin; top players: max rating, wins / games), the cheap metrics (`alpha_poke.teams.seed_metrics`) and the export; the threats the metrics used and the measures' checks | `seeds.py` -> `finalize_seeds.py` -> `export.py seeds` |
| `seed_tags.json` | each seed's style and features (`selection.team_tags`: `teams.archetypes` with the shipped style model, + burn) | `tags.py` |
| `card_opponents.json.gz` | the score card's 400 opponents (`card_nov`: recent >= 1500 ladder sides since 2026-10-15, completed by the belief; stall oversampled to 80, burn to 30): index, rating, tags, stratum, natural weight (each stratum back to its natural share), species, export; the pool's sampling meta (natural shares, sides seen) | `build_card_pool.py` -> `export.py card` |
| `games.csv.gz` | every game of every stage (17,406): `stage, pair, game, team, opp, group, a_won, turns` -- `team` the candidate's id (bot A's team), `opp` the card opponent's index (the round robin: bot B's team), `group` a variant test's group (`target`, `target:<id>`, `general`), `a_won` 1 / 0 (no draws or errors in this run) | eval logs -> `export.py games` |
| `variants.jsonl`, `variants.md` | the registry: every proposed variant (24) -- seed, target, target tag / species, edit, the builder's reasoning, the export, validity, the critic's verdict / addresses-target / better-overall / plausibility / problems, accepted by the rule or not, the agents' turns and cost, its tags, its test results | `agent_variants.py` -> `registry.py` |
| `agents.jsonl.gz` | the agents' raw outputs (`<seed>.json`) and `claude -p` logs (the final JSON message: result text, turns, cost, the commands it was denied; session ids removed) of the pilot (`agent_pilot`) and round 1 (`agent_round1`) | `export.py agents` |
| `results.json` | the variant tests: per variant its target and general groups (score, games, mean paired difference vs the seed, 95% half-width) | `vtest_report.py` |
| `stages.json` | each candidate's path: screen 1 / screen 2 pass or cut, agents accepted / rejected, variant test pass / fail, in the card (two variants of cut seeds kept by the user) | `stages.py` |
| `seeds.md` | the seeds' table: source, tags, screen score, stage | `seeds_table.py` |
| `rank_card.json`, `rank_card.md` | the full card as written on 2026-11-13 00:48: per team and weighting (`mix`, `1700`) the weighted overall and SE, raw and shrunk tag scores, the worst tag, score(0) and score(0.15), vetoes; families; overlaps (>= 4 members); the tag weights | `rank_card.py` |
| `rr_final.md`, `rr_final.json` | the round robin: scores, games, Bradley-Terry strengths and Elo, head to head | `rr_report.py` |
| `final_six.json` | the six chosen (`teams/pools/ladder_robust`) with their card and round-robin results and exports | `export.py six` |

The stages in `games.csv.gz`: `screen1` (43 x 60), `screen2` (31 x 100), `vtest1` (the agents'
pilot: four seeds, groups `target` / `general`), `vtest_team_<seed>` (the pipeline's tests),
`card6` (the then-current six's full card; their names mapped to the seeds', `selection.CARD6_NAMES`),
`card_final` (the card's remaining cells), `rr_final`. A card team's 400 cells come from all the
card-type stages (a cell played twice: its mean).

## Reproduce

```bash
.venv/bin/python scripts/team_selection/reproduce.py      # stages, results, rank_card, rr_final
```

recomputes the cuts, the variant tests, the card and the round robin from `games.csv.gz`,
`card_opponents.json.gz`, `seeds.json` and `variants.jsonl` with the current code. Every number
matches the files above (`tests/test_team_selection.py` checks it too). One label differs:
`rank_card.json`'s `tags` give team_033's style as "bulky offense", the current tagger "balance"
(`seed_tags.json` was rebuilt after the fix of `archetypes.from_export` for gender marks; no score
depends on it).

What cannot be redone from the repository: the seeds and the card opponents (they need the local
replay crawl), the agents (not deterministic) and the games (they need the network and hours of
GPU). The pools rebuilt from this record by `screen_pairs.py`, `card_pairs.py`,
`card_final_pairs.py`, `rr_pairs.py` and `vtest_pairs.py --pilot` are the ones played, pair for
pair; `vtest_pairs.py <seed>` now seeds its random picks with crc32(seed): the run used
`hash(seed)` under a random `PYTHONHASHSEED`, so three seeds' target groups (team_028, team_029,
team_036: more than 60 candidates) and every test's cell order differ from what was played (the
played cells are the ones here).
