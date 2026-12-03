# Evaluation: bots, team pools, outside bots, the ladder

How we compare two players, and how to run the comparisons. Results: [results.md](results.md).

## Paired evaluation

A match is a list of team pairs; each pair is played twice with the teams exchanged, so a pair's
score (0, ½ or 1) does not depend on which team is stronger. Scores are reported as the mean over
pairs ± a 95% confidence interval. Comparisons between two of our networks use a fixed number of
search iterations per decision (the machine's load does not change them). Outside bots get the
same nominal time setting (e.g. 1 s; ours 1 s × 4 threads); Foul Play's time is per sampled world,
so at 1 s it spends about 1.7 s per decision and the comparison favours it slightly.

Two other modes (`eval_pairs.py`): `--fixed-sides` plays each pair with fixed sides (our team
against an opponent's team), `--once` plays it once (the score card's team x opponent cells, [#59](https://github.com/freiz/alpha-poke/issues/59)).
The seat matters a little (p1 / the challenger is slightly behind, [#17](https://github.com/freiz/alpha-poke/issues/17)), so fixed-side runs
balance the seats.

```bash
ALPHA_MODEL_A=<run A> ALPHA_MODEL_B=<run B> uv run python scripts/eval/eval_pairs.py g_ma g_mb \
    --pool data/derived/teams/pools/fair1000 --pairs 300
```

## Team pools

Where the pairs come from matters: our first promotion test drew its teams the way self-play
does, and it overstated a self-play network's gain by about half.

**Active pools (2026-11-13).** The pools for new runs are in `data/derived/teams/pools/` (the
tracked ones are linked from `teams/pools/`):
- `fair_test` (the paper's test pool, built by `fairtest-watch`) and later `fair_confirm`;
- `fair_nov2000` and `fair_nov2000_rest`: P3 general and the protocol acceptance;
- `forum2025`: kept for E3-usage (the paper's registry), which runs on its first 300 pairs to bound
  the fill bias;
- `ladder_robust` (tracked): the ladder's six;
- still a script's default or a historical comparison, but not for new decisions: `fair1000` (the
  historical outside-agent runs), `teambank10k` (self-play promotion's `--pool` / `--eval-pool`),
  `offmeta200` and `random200` (`selfplay.py diag`'s `--pools`), and the tracked `wide200`
  (`eval_pairs.py`'s default), `ab600b`, `replay40`, `replay40b`, `forum_curated`,
  `ladder_robust_20261109`;
- `card_son`, `card_son4`: a private ad hoc test (from `data/derived/teams/son`), not ours to end.

Every other pool (36, the table below and the #59 run's work pools) has ended and was moved,
unchanged, to `data/derived/teams/pools/_archive/` ([#89](https://github.com/freiz/alpha-poke/issues/89)).
Its `INDEX.md` (tracked copy: [pool-archive.md](pool-archive.md)) lists each one: what it was, when
it was built, its size, where it is cited and its archive path. Archived pools are not found by name (`paths.pool`), but their games
still count wherever pools' games are excluded (`paths.pool_metas`: self-play's teams, `heldout`,
the clean pools' disjointness check).

| pool | what | built by |
|---|---|---|
| `teambank10k` | 10,000 real ladder teams (games after the training cutoff, both players ≥ 1500, a test half of the games by id); each test draws its own pairs: same month, ratings within 200, every team once. Self-play promotion's default (self-play paused) | `scripts/paper/fair_pool.py --bank 10000` |
| `fair1000` | 1,000 fixed pairs, each the two teams of one real game (same filters); the reference for comparing generations on identical teams | `scripts/paper/fair_pool.py --pairs 1000` |
| `wide200`, `wide1000` | real-game pairs drawn the way self-play draws its teams (hidden sets completed by the belief) | `scripts/selfplay.py` |
| `ab600b` | the A/B's second batch (2026-10-13): wide1000's pairs 600–999 as its pairs 0–399, then wide200's pairs 0–199 (`teams/pools/ab600b/meta.json`, checked file by file). It overlaps the wide1000 pool, not the wide1000 A/B batches: a run of N pairs plays a pool's first N (`arena.pair_schedule`), and every kept wide1000 search A/B log (`data/selfplay/diag`, 10-10 .. 11-11) stays within pairs 0–599, so wide1000 + ab600b results share no pair (only the policy-only run of 10-10, `p_ma` vs `p_mb`, played all 1,000) | copied from wide1000 / wide200 |
| `offmeta200`, `random200` | diagnostics: off-meta real games, random teams | `scripts/team_pools.py` |
| `fair_nov`, `fair_nov2000` | fair pairs from games after the set model's training data (below) | `scripts/paper/fair_pool.py` |
| `fair_test` (later `fair_confirm`) | the paper's clean test pool: a fresh crawl shard from 2026-11-14, our games out, the repeats rule, validated and frozen; held out of every training reader (below) | `fair_pool.py --crawl-only` (`fair.clean_build`) |
| `mirror_nov` (+ `_holdout`) | P1: our ladder teams against recent ladder opponents (below) | `fair_pool.py --mirror` |
| `p2_stall`, `p2_hazard`, `p2_setup`, `p2_burn` (+ `_holdout`, `p2_stall_big`) | P2: our teams against the styles we lose to | `data/selfplay/diag/plan/` scripts |
| `card_nov` | 400 recent ≥ 1500 ladder teams (since 2026-10-15; stall oversampled, then reweighted; style tags per team): the [#59](https://github.com/freiz/alpha-poke/issues/59) score card's opponents | `data/selfplay/diag/plan/build_card_pool.py` |
| `cands_nov`, `screen1`, `screen2`, `card_final`, `rr_final` | [#59](https://github.com/freiz/alpha-poke/issues/59)'s seed teams, screens, score card and round robin ([team_design.md](team_design.md)) | `scripts/team_selection/` (record: `teams/selection/2026-11/`) |

In the fair pools a side's set keeps what its game revealed; the rest is drawn from Smogon's
usage, weighted by one minus how often that part shows in a game (Leftovers almost always shows,
Heavy-Duty Boots rarely), so an unrevealed item is more likely Boots than Leftovers. They are
never drawn from the search's own belief, so the opponents are not what the networks expect.
Self-play never draws teams from these games. Code: `alpha_poke.selfplay.fair`.

Also `fair_nov` / `fair_nov2000` (built 2026-11-11: the pools' meta.json and pair files are dated 11-11 14:00 / 14:55 PST, and the set-model A/B began on them at 14:04): fair pairs from games after the set model's
training cutoff (2026-11-05), built from the crawl shard alone; the first 800 pairs rated >= 1500,
the next 1,200 >= 1300.

### The clean test pool for the paper: `fair_test` (2026-11-13)

The paper's main results (outside agents, analysis experiments) use a pool no learned or selected
component has seen. The rule:
- **Games**: official-ladder games uploaded from **2026-11-14 00:00 UTC** on (after the network's
  human data, the set model's 2026-11-05 cutoff, the belief rebuild of 2026-11-11, the [#59](https://github.com/freiz/alpha-poke/issues/59) card of
  2026-11-12 and the freeze), both sides rated >= 1500, crawled fresh (`crawl_replays.py`, unit
  `crawl-fresh`), imported as their own shard and drawn from it alone (the way `fair_nov` was).
  Our own account's games are excluded.
- **Teams**: reconstructed from real games -- revealed parts kept, the rest drawn from Smogon usage
  x (1 - reveal rate), as every fair pool.
- **Frozen components**: no belief rebuild, set model or network training on data that includes
  these games while the paper's experiments run (the crawl shard joins the training sources by
  name: the readers drop its window and the pools' ids, `alpha_poke.heldout`, below).
- **Local evaluation**: no opponent history (no state carried across games).
- `fair1000` stays as the historical comparison, its overlaps disclosed: the set model's data and
  the network's human data (the HF dump trained whole: 922 of its 992 games; "Data splits" below).
- The paper's experiment to-dos, one issue each: [label:paper](https://github.com/freiz/alpha-poke/issues?q=label%3Apaper) ([#64](https://github.com/freiz/alpha-poke/issues/64) builds this pool).

#### How `fair_test` is built ([#64](https://github.com/freiz/alpha-poke/issues/64))

`fair.clean_build` (`selfplay/fair.py`), the same code for the later disjoint `fair_confirm`:

```bash
uv run python scripts/paper/fair_pool.py --crawl-only --shard hf-crawl-20261114.parquet \
    --since 1794614400 --exclude-account --player-cap 3 --pairs 300 --name fair_test
uv run python scripts/paper/fair_pool.py --crawl-only --shard <a later shard> --after fair_test \
    --exclude-account --player-cap 3 --pairs 300 --name fair_confirm     # later, not built yet
uv run python scripts/paper/fair_pool.py --crawl-only --shard hf-crawl-20261114.parquet --check  # counts only
uv run python scripts/paper/fair_pool.py --validate fair_test   # the checks again + the manifest's hashes
```

- **Eligible**: the shard's games (that shard alone) with an official-server id (`gen9ou-`), a
  winner, uploaded in the window, both players >= 1500, not a game of self-play's teams or of any
  earlier pool, not our ladder games (by id, and by our account's name: `PS_BOT_USERNAME`, compared
  in code, never written).
- **The draw**: the eligible games by id in a random order of seed 9300; walking that order, a
  game is skipped when one of its sides' (player, team composition) is already in, or one of its
  players is in 3 pairs already (`cap_repeats`); the first 300 left whose two sides complete and
  pass the validator are the pool. Each source team instance (a side of one real game) is used
  once; different players may still bring identical teams. Unlike `fair1000` / `fair_nov`, games
  are drawn without replacement (`TeamSampler.sample` draws with replacement: fair_nov's 800 pairs
  are 470 games).
- **Fill**: as every fair pool (`fill="marginal"`), the reveal rates estimated on the eligible
  games. 2026-11-13 fix: a revealed "Embody Aspect" (Ogerpon after terastallizing) is replaced by
  the base ability (Water Absorb, ...); before it every Tera'd-Ogerpon side failed the validator,
  ~12% of the games of a dry run on fair_nov's window (1% after; fair1000 / fair_nov were built
  before the fix, without those games).
- **Manifest** (`meta.json`): the rule, the shard (name, sha256, games, upload range), the window
  and the eligible games' first / last upload, the pool games' upload range, the Smogon statistics
  file (month, sha256), the reveal-rate tables (`rates.json`, sha256), the eligible games
  (`games.parquet`, sha256), counts of each eligibility reason, excluded ids, repeats skipped,
  validator skips, the code commit, the game ids and ratings. Built in a hidden staging directory,
  checked by `validate_clean` (pairs, each source team instance once, inside the window, ratings,
  composition once, the player cap, no game of our account, disjoint from every other pool, the
  statistics file's and the shard's hashes: `validation.json`), then frozen (`MANIFEST.sha256`,
  every file's hash; `sha256sum -c MANIFEST.sha256`) and renamed into place. `fair.public_export`
  gives a public record (substitute pair ids `fair_test-000` ..., team files and hashes; no battle
  ids, names or ratings) for when the paper's data are released.
- **Kept out of training** (`alpha_poke.heldout`): every game of a pool with `"heldout": true`
  (fair_test, fair_confirm) and every game uploaded from 2026-11-14 00:00 UTC is dropped by
  `build_training_data.py` (the network), `train_set_model.py extract` (the set model),
  `analysis.tables.build` (the belief's replay tables) and `analysis.games_lite.build` (self-play's
  team source, synergy, team selection), each saying how many it dropped;
  `ALPHA_HELDOUT_WINDOW=0` takes the window's games back (after the paper, deliberately; the
  pools' own games stay out). Self-play leaves out every fair pool's games anyway (`fair.games`).
  `import_crawled_replays.py` never rewrites a held-out pool's shard, reads only finished replay
  files (the crawler writes `<id>.json.tmp` and renames) and writes the shard by a rename.
- **The automatic build**: the user unit `fairtest-watch` (`scripts/paper/fair_watch.py`, MemoryMax=8G)
  imports the crawl into `hf-crawl-20261114.parquet` every 2 hours, counts the eligible games after
  the repeats rule, builds the pool once there are 330 (300 pairs and a margin for validator
  skips) and exits. Progress: `journalctl --user -u fairtest-watch`,
  `data/derived/teams/fair_test.watch.json` (the last count). While it runs, do not run a plain
  `import_crawled_replays.py` (a shard of another date would take the newest games from it).
- **Pace**: the repeats rule keeps few games of a long window -- ladder regulars replay one team.
  On the 11-05 .. 11-09 crawl: 156 eligible games in one day kept 46, 331 in two days 104, 783 in
  four days 176. The fresh crawl (11-11 .. 11-13, before the window): 291 eligible games, 100
  kept -- about 100 eligible and 30 kept a day, fewer kept as the window grows, so 330 kept games
  take until about 2026-11-25 .. 12-01 (the watch's count says).

### Data splits: what each component saw, and the test pools ([#66](https://github.com/freiz/alpha-poke/issues/66), 2026-11-13)

Every learned or selected component, its data and window (UTC). "Checked": counted from the data
files (game ids matched); the other dates from the cited doc, commit or meta.json.

| component | data | window | source |
|---|---|---|---|
| v6arch-pp-v75 (human data) | Metamon raw replays (validation from 2026-04-23) + the HolidayOugi dump, which always trains (`--train-only hf-`, after the cutoff too); 2,347,512 games | Metamon 2022-11-24 .. 2026-05-19 (trains on < 2026-04-23 05:22, `--val-cutoff 1776921722`); HF 2024-05-17 .. 2026-10-05; built 2026-10-26 | the model card, "Training data" (with the weights, on request); `data/train/v75/meta.json`; upload times of `data/train/v75/*.parquet` (checked) |
| r2-gen0a3 | gen 0 self-play (127,959 games) + 50% v75 human data | games 2026-10-27 .. 10-30 | results.md "r2-gen0a3: the gain"; `data/selfplay/gen0/settings.json` |
| r2-gen1-spall (frozen) | from r2-gen0a3; gen 0 + gen 1 self-play (427,959 games), no human data | gen 1 games 2026-11-02 .. 11-07 | results.md "Gen 1 at 300,000 games"; the model card (with the weights, on request) |
| self-play teams | synthetic sides (Smogon usage + synergy), real-game sides, catalog sides | real games 2025-05-01 .. 2026-10-05 (`selfplay.py SINCE_DEFAULT`), every fair pool's games excluded (since ca78bf90); Smogon 2026-09; catalog and synergy windows not recorded | `data/selfplay/gen{0,1}/teams.log`; [design.md](design.md) D5, D16 |
| belief priors | 50k crawled replays + Smogon 2026-09 (gen9ou-1825) | replays 2026-07-06 .. 2026-10-04; built 2026-10-06 | [design.md](design.md) D8; `data/derived/parsed/gen9ou_games.parquet` (checked) |
| belief, 2026-11-11 rebuild | archetypes for 38 species that had none (the rest unchanged) | the crawl shard `hf-crawl-20261110` as a whole: 2026-07-22 .. 2026-11-09 (the commit message says 10-30 .. 11-09; the code reads the whole file) | 97489853; crawl upload times (checked) |
| belief, run time | ability usage and the global item fallback: the latest Smogon month | 2026-10 | `agents/belief_state.py` `_ability_usage` |
| set model `setmodel/v1.pt` | HF dump + crawl replays (326k), IPW targets (self-play reveal counts); catalog teams before 2025-06 (`--cat-frac 0.1` of each batch). Not the model of the search A/B: that was `v1-nocat.pt`, trained without the catalog teams (results.md, the set-model section) | replays before 2026-11-05 (`TEST_FROM`): HF 2024-03-19 .. 2026-10-05, crawl 2026-07-22 .. 2026-11-04; built 2026-11-11 | results.md "Predicting the opponent's sets"; `scripts/train_set_model.py`; ecf74a74 |
| move-reveal model | crawled replays + Smogon gen9ou-1500 2026-09 | built 2026-10-06; replay window not recorded | c3069dcb |
| fair pools' fill | Smogon gen9ou-1500, the latest month at build; reveal rates from the pool's own games (`rate_mons`) | fair1000: 2026-09; fair_nov / fair_nov2000: 2026-10; fair_test: in its meta.json | `selfplay/fair.py`; pool meta.json |
| opponent history | our own ladder games (off in local evaluation) | 2026-11-09 .. 2026-11-13 | `data/ladder/opponents.json` (checked) |
| team selection ([#59](https://github.com/freiz/alpha-poke/issues/59)) | seeds `cands_nov` (crawl to 2026-11-09, Smogon 2026-10); the card `card_nov`: 400 crawled >= 1500 sides | card games 2026-10-15 .. 2026-11-09; built 2026-11-12; the six chosen 2026-11-13 | pool meta.json; [team_design.md](team_design.md) |
| tuned constants | LCB: 1,500 gen 1 self-play turn starts, then A/Bs on teambank10k, fair1000's first 300 (Foul Play), fair_nov2000's first 600 (11-04 .. 11-12); lead search: forum2025 + fair1000's first 580 (11-08); 32 worlds: forum2025 (11-01); moves-left term: wide1000 / ab600b / wide600c; early stop (3 s): no A/B | | results.md, the sections named |

The test pools:

| pool | games | size, built | overlaps |
|---|---|---|---|
| `fair1000` (historical) | ladder games from 2026-04-23 05:22, both >= 1500; in fact 2026-04-23 .. 2026-10-05 | 1,000 pairs (992 games), 2026-10-30 | **the network: 922 of 992 games in v75's HF training data** (so r2-gen0a3's human half too; checked 2026-11-13); **the set model: 928 of 992**; the belief's replay tables: 737; self-play teams and the card: none; development pool (lead A/B, LCB vs Foul Play, Metamon / Foul Play runs) |
| `fair_nov` / `fair_nov2000` | the crawl shard from 2026-11-05; in fact 11-05 .. 11-09 (fair_nov2000's pairs 800+ rated >= 1300) | 800 pairs (470 games) / 2,000 pairs (1,352 games), 2026-11-11 | the network, the set model, the base belief: none; the 11-11 belief rebuild read all of them (38 added species only); the card: 37 / 49 games; development pool (set model A/B, LCB A/B, the protocol acceptance) |
| `fair_test` (the paper, [#64](https://github.com/freiz/alpha-poke/issues/64)) | ladder games uploaded from 2026-11-14 00:00, both >= 1500, a fresh crawl shard, our games excluded | 300 pairs; built by the unit `fairtest-watch` once 330 games pass the repeats rule (below) | none by construction: after every window above (network 2026-10-05, set model 11-05, belief 11-09, card 11-09, ladder pool 11-13); nothing retrained on it while the experiments run |

Gaps: the self-play catalog's and synergy statistics' windows, the move-reveal model's replay
window and the card's rating-band weights' games are not recorded; `card_nov`'s fill is usage x
reveal rates (`fair.sampler`), not the belief as `teams/selection/2026-11/README.md` says.

### Which pool answers which question (2026-11-12, the user: the goal is the ladder level)

The fair pools measure general strength: our bot on both sides, random real teams on both sides.
The ladder differs in three ways:
- we bring only our six ladder teams (`ladder_robust`; [#59](https://github.com/freiz/alpha-poke/issues/59)'s six since 2026-11-13);
- the opponents are mostly the 1500-1700 metagame (our ladder opponents: < 1600 55%, 1600-1700 33%, ≥ 1700 12%), with the stall / hazard / setup teams we lose to;
- the opponents are people with long plans, not our own bot.

A change that matters for the ladder can be diluted, or hidden, in a fair pool. So decisions for
the ladder use three pools:

| pool | what | question |
|---|---|---|
| **P1 ladder mirror** (main) | our six ladder teams x recent ladder opponents' teams: every opponent of our own ladder games (at most 5 games a player), then crawled games' sides rated >= 1500 (our opponents' median is ~1590, three in four >= 1500), weighted as the team bank; hidden parts filled as in the fair pools | is the change stronger on the ladder? |
| **P2 weakness set** (specific) | our teams x stall / hazard / setup opponent teams; a share held out from any rule or feature design; opponents may be plan-executing bots ([#58](https://github.com/freiz/alpha-poke/issues/58)) | does it fix the known weaknesses? |
| **P3 general** | `fair_nov2000` (or the fair pool of the day) | is overall strength not worse; comparable with past results |

**Adoption rule:**
- P1 not worse, a gain preferred;
- P2 not worse, an improvement preferred;
- P3 not significantly worse.

Each is reported separately; no single pooled number.

P1 is built by `scripts/paper/fair_pool.py --mirror <name> --pairs 600 --holdout-pairs 300`
(`selfplay.fair.mirror_build`): `<name>` and `<name>_holdout`, a game's side held out when
crc32(id) % 3 == 0; our teams in turn (pair k: team k mod 6); each pair played twice with the
sides swapped, as every pool. The first, `mirror_nov` (2026-11-12): crawled games since 2026-10-15.
Its own side is the pool of 2026-11-09 (now `ladder_robust_20261109`): rebuild P1 for [#59](https://github.com/freiz/alpha-poke/issues/59)'s six
before using it for ladder decisions.

**Guards:**
- P1 is rebuilt every few weeks from new ladder data (the metagame moves), with a held-out part for the final check, so we don't tune to one set of opponents.
- Paper numbers use `fair_test` (above: games after every cutoff, every component frozen) under the registry fixed before the runs (the paper repository's experiments.md); `fair1000` and `fair_nov2000` are historical comparisons (fair1000 overlaps the set model's data).

`src/alpha_poke/eval/bots.py`; the networks come from `ALPHA_MODEL_A` / `ALPHA_MODEL_B` (default:
`runner.MODEL`, v6arch-pp-v75, the human-data network; the ladder network r2-gen1-spall is set
explicitly). Per-side switches: `ALPHA_BELIEF_A`, `ALPHA_LCB_A`, `ALPHA_LEAD_SEARCH_MS_A`,
`ALPHA_OPP_MIX_A`, ... (`_B` for side B).

| bot | what |
|---|---|
| `s_ismcts_ma` / `_mb` | CPU search (32 belief worlds), `ALPHA_SEARCH_MS` per decision, `ALPHA_SEARCH_THREADS` threads |
| `g_ma` / `g_mb` | the same search, many games batched on the GPU, `ALPHA_SEARCH_ITERATIONS` per decision |
| `p_ma` / `p_mb` | the network's policy alone, no search |
| `knowledge` | a rule-based player (also the search's fallback) |
| `heuristic`, `random`, `maxpower` | poke-env's baseline players |

A run directory holding a `hybrid.json` (`agents.gpu_net.make_hybrid`) takes the policy of one
network and the value of another: the head-swap experiments (GPU bots only).

## Against Foul Play

[Foul Play](https://github.com/pmariglia/foul-play) (GPL-3.0) is installed into `external/` and
run as a separate process, never imported:

```bash
uv run python scripts/setup_foul_play.py install && uv run python scripts/setup_foul_play.py patch
uv run python scripts/fetch_smogon_stats.py --months 1   # Foul Play's set data: last month's stats
uv run python scripts/setup_foul_play.py cache
uv run python scripts/eval/vs_foulplay.py s_ismcts_ma --pairs 20 --lanes 2 --search-ms 200 --parallelism 2
```

The reported run (2026-11-18, the diagnostic FP-lcb, 71.8% ± 3.2% over 300 pairs; its job in
`scripts/paper/diag_runs.json`, every setting in `data/eval/diag/FP-lcb/versions_1.json`):
`vs_foulplay.py s_ismcts_ma --pool data/derived/teams/pools/fair1000 --fixed-pairs --pairs 300
--lanes 2 --ports 8000 8001 --search-ms 1000 --parallelism 4` with `ALPHA_MODEL_A=r2-gen1-spall
ALPHA_SEARCH_MS=1000 ALPHA_SEARCH_THREADS=4 ALPHA_LEAD_SEARCH_MS=1000` (the set model and the
moves-left term as the defaults set them; LCB, the v7 default -- since v8 add `ALPHA_LCB=1` for the
same agent). An earlier run with the same command (2026-11-13, 205 games, configuration not
recorded) gave 78.5% ± 5.6%; FP-lcb scored 69.8% on those same games.

## Against Metamon

[Metamon](https://github.com/UT-Austin-RPL/metamon)'s agents run from their own checkout
(`METAMON_DIR`, default `~/Source/metamon`) on our local servers; `scripts/eval/vs_metamon.py` writes the
teams in match order and Metamon's side takes them in file order (its `evaluate_seq.py`), so both
sides play the teams we assign, sides swapped. Kakuna (Gen 9 OU) runs on the GPU and picks its lead
with its team-preview model (`gen9ou_high_elo_v4`, argmax).

```bash
uv run python scripts/eval/vs_metamon.py s_ismcts_ma --pool data/derived/teams/pools/fair1000 \
    --fixed-pairs --pairs 300 --lanes 4 --ports 8000 8001 8002 8003 --agent Kakuna --replays
```

With the same environment as the Foul Play run: 77.8% ± 3.2% over 300 pairs (2026-11-13).

## Timing checks before v7 (2026-11-14)

The registry's CPU-contention rule for C3 / C4 (if our iterations per decision lose more than 10%
at the registered lanes, C3 runs at 2 lanes; C4 states its loss) and Foul Play's speed idle against
loaded. Development pool (fair_nov2000, `--fixed-pairs`), the registered C1 / C3 / C4 settings, one
condition at a time on an otherwise quiet machine (no eval, training, self-play or ladder process;
the diag queue waiting for its window). Machine as WSL sees it: AMD Ryzen 9 7900X, 10 cores x 2
threads = 20 logical CPUs. Outputs and per-condition load logs: `data/eval/checks/20261114/`.
Every game ended naturally; no traceback.

| condition | games / our decisions | our median iterations per decision | our median iterations / s | 1-min load (median) |
|---|---|---|---|---|
| Kakuna, 7 s x 4, 1 lane | 4 / 149 | 59,904 | 10,327 | 3.9 |
| Kakuna, 7 s x 4, 4 lanes (C3) | 8 / 311 | 43,520 (**−27%**) | 8,020 (−22%) | 14.0 |
| Foul Play, 7 s x 4, 1 lane | 2 / 53 | 53,504 | 10,317 | 5.1 |
| Foul Play, 7 s x 4, 2 lanes (C4) | 4 / 103 | 49,152 (**−8%**) | 9,378 (−9%) | 9.6 |
| Foul Play, 1 s x 4, 2 lanes (C1) | 4 / 113 | 9,664 | 9,587 | 8.0 |

Per decision includes the early stop from 3 s (the median decision took 4-5 s). **Consequence under
the registered rule: C3 runs at 2 lanes** (−27% at 4 lanes); **C4 keeps 2 lanes and states its loss
(about −8% per decision, −9% per second)**; the 1-lane samples are small (53-149 decisions), so the
losses are approximate. C3 at 2 lanes was not measured here (Kakuna's own processes add CPU load;
the Foul Play 2-lane loss is the nearest measurement).

Foul Play's iterations per world per second (from its log lines "Iterations k: N"; per second = N
divided by its search time): **idle** (against the random bot, 1 s x 4, 1 lane) median 475k (p10
428k), **loaded** (against our search at C1's 1 s x 4, 2 lanes) median 425k (p10 356k): **89% of
idle** (the historical C1-like median was 409k). At 7 s x 4 (C4's setting) its per-second rate is
lower for both lane counts (1 lane 360k, 2 lanes 341k: longer searches grow larger trees), so the
2-lane loss at 7 s is about 5%.

## On the ladder

The ladder client (not released; a registered bot account, one game at a time; the user's rule: 10-game
rounds, ≤ 100 games a day, a summary per game and per round in `data/ladder/round-*.md`). The
frozen configuration (2026-11-13, code bba1e4b1): r2-gen1-spall, 7 s × 4 threads with an early
stop after 3 s, lead searched 7 s, LCB, opponent history and the set model on (`--belief
setmodel`), progress rules / near-tie mixing / `opp_mix` off. The team per game: Thompson sampling
over `ladder_robust` (the card score as a 40-game prior, records from the pool's `records_since`).
Server record 183-38 on 2026-11-13; peak Elo 1985, Glicko 1908 ± 27, GXE 89.7; rated first on the ladder's list in some snapshots before the registered window, against opponents who opted in to play bots (see the paper's appendix H). Since
2026-11-13 19:25 UTC registered bots are hidden from the ladder list (ratings kept), so ranks come
from our 5-minute snapshots (`scripts/poll_ladder.sh`, `data/ladder/snapshots/poll`).
