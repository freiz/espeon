<p align="center"><img src="doc/images/logo/logo-512.png" width="200" alt="Espeon foresaw an attack! (hand-drawn logo)"></p>

# Espeon

Code, test teams, the scored result of every game and the experiment registry for the paper *Espeon: Search with
Learned Guidance under Hidden Information in Competitive Pokémon* (arXiv link to follow).

Espeon plays Gen 9 OverUsed singles on Pokémon Showdown. At each decision it samples 32 complete
guesses of the opponent's hidden sets, searches all of them in one shared tree (information-set
MCTS on a patched [poke-engine](https://github.com/pmariglia/poke-engine)), and is guided by a
small policy-value network. This repository holds what a reader needs to check the paper's
test-pool results, play other agents on the same teams, and test a simulator against Showdown.

## Responsible release

This release follows pkmn.ai's [Responsible Release guidelines](https://pkmn.ai/release/), which
pkmn.ai says it produced working with Smogon and Pokémon Showdown (as read on 2026-11-29; the page
has no date and says the policy is expected to change). In line with them, the training code,
the client for the public server, the research pipeline for teams against one opponent, the game-review tool and the trained weights are
withheld. The
weights are available on request for non-commercial research use, under terms that rule out live assistance in
games against people. What is withheld and what is released is our own reading of the
guidelines, not a review or endorsement by pkmn.ai, Smogon or Pokémon Showdown.

The guidelines also discourage sharing Pokémon Showdown integration. The harness here plays games
only on local Showdown servers that it starts itself: its connection helper
(`alpha_poke.servers.local_server`) refuses any host that is not the local machine, and there is
no client for the public server. The private repository's helpers for the official server
(in `servers.py`, called only by its withheld client) were left out of this copy, and the
export checks that the released code names no public-server host or websocket URL. The code can
download public replays from replay.pokemonshowdown.com, for example to check the test pool's
teams against their source games.

Certain aspects of this project have been redacted before release to preserve competitive
integrity in accordance with the community's [Responsible Release policy](https://pkmn.ai/release).

## Fair play

Espeon is for research and for evaluation on local servers. Do not use it, or anything built
from it, on the public ladder or to assist a player during a game against people: not on the
ladder, not in tournaments, not anywhere else. For the paper, our agent played the official
ladder only from a registered bot account, against players who had opted in to games with bots,
following Showdown's
[bot policy](https://www.smogon.com/forums/threads/initial-policy-on-bots.3789528/). The code here
connects only to local servers.

If you see this project misused, please open an issue or tell the server's staff.

## What is here

| path | what |
|---|---|
| `src/alpha_poke/` | the agent: belief over hidden sets, state construction, the search player, the network's code, the evaluation harness (`eval/`), the test pool's builder (`selfplay/fair.py`), the differential tests (`enginecheck/`) |
| `rust/alpha_search/` | the search (ISMCTS, batched network evaluation) as a Python extension |
| `rust/patches/` | poke-engine 0.0.48 with our patches, and its Python binding |
| `scripts/eval/` | the paired evaluation on local servers: our agents, Foul Play, Kakuna |
| `scripts/paper/` | the scripts behind the paper's numbers (`harvest.py`, `paper_results.py`, `sensitivity.py`, ...) |
| `scripts/team_selection/`, `teams/selection/` | the team selection of appendix D and its record |
| `scripts/public/` | the release's own checks: the headline numbers, the test pool, the timestamps, the sensitivity analyses from released files |
| `scripts/difftest.py`, `scripts/check_*.py` | the simulator's differential tests against Showdown |
| `data/derived/teams/pools/fair_test/` | the test pool: 300 pairs of completed teams and their manifest |
| `data/derived/teams/pools/forum2025/` | the forum teams' pool of E15, with its `meta.json` |
| `teams/pools/ladder_robust/` | the six teams our agent played on the ladder, chosen by the team selection (`meta.json`, `index.json`) |
| `data/eval/paper/` | the scored logs of the registered runs (45 run directories) and the registered analyses' outputs |
| `registry/` | the experiment registry, its operational record and its timestamped snapshots |
| `external/` | our patch to Foul Play and our wrapper around Metamon's evaluation |
| `tests/` | the unit tests that need no withheld part (81 test files, plus helpers) |

The Python package is still called `alpha_poke`, the project's working name. The registry, the
logs and the protocol tags record `alpha_poke` module and script paths, so renaming it would break
the match with the code the experiments ran.

This tree was exported from commit `09f0384df7f5` of the working repository. That repository
is not public, so the commit hashes the run logs record (each invocation's `*.versions.json`) do
not resolve here. All 35 of them descend from the tag `paper-protocol-v8` and hold the same files
as that tag in the code a run's result depends on (`src/`, `rust/`, `scripts/eval/`,
`scripts/start_showdown.sh`, `scripts/paper/paper_queue.py` and `paper_results.py`; the run file
`paper_runs.json` changed between runs: holds released, runs added), which the paper queue's
guard checked at the start of every run. The exported
commit differs from the tag in two of those files. One is on the playing path, so the exported
harness is not exactly the one the runs used: `src/alpha_poke/eval/arena.py`, where a game cut
short by the wall-clock cap is now forfeited on the server and its lane renewed (a harness fix
made after the paper queue and E18, whose capped games had kept playing on the server and blocked
their lanes' next challenges; issue #125). The other scores the logs:
`scripts/paper/paper_results.py`, whose exact-replicate check now finds each kept replay by its
battle id and the teams (#124); the release's transform below also has it read Foul Play's
decision times from the released extract.

## What is not here, and why

Following the guidelines above, these are not released:

- the training code: the networks' supervised training and self-play fine-tuning, the set
  model's training loop, self-play generation (the loop that plays and records a generation), the
  training-data build and its conversion scripts; and the self-play data;
- the client for the public server (the ladder bot and its account handling), the ladder records
  and the tools built on them (the per-opponent database's builder, the ladder analyses). Of the
  ladder games only the aggregates in the paper are published; the other side of each game is a
  person, so no replay, per-game log, player name or battle identifier of a ladder game is
  released;
- the client for challenge games on the public server, and a research pipeline for teams against
  one opponent, from the agent's early development (never used on the ladder);
- the game-review tool;
- every network's weights, the set model and the belief's priors. Playing Espeon needs them: they
  are available on request for non-commercial research use, under terms that rule out live assistance in games
  against people;
- the crawled replays the networks were trained on (neither source dataset states a license; the
  tests' fixtures hold none of their games or positions, see Licenses), the development pools and
  the test pool's candidate table (`games.parquet`: every eligible game, with its players' names
  and ratings). The development pools are available on request for research use. (The pool's
  manifest, `meta.json`, is released unchanged, since its hash was timestamped: it lists each
  source game's public replay ID and both players' ratings in that game, as the public replay
  shows them, without names.)

The code that imports a withheld module is left out with it, and so are the tests that need a
withheld part. Library code that the agent, the harness or the tests import stays, although
self-play also used it: the network's definition and loader (`train/model.py`, `train/load.py`),
the batched network evaluation (`selfplay/batcher.py`), `SelfPlayPlayer` (`selfplay/player.py`),
the player class of the GPU-search agents `g_ma` / `g_mb` that play C5-C9, C11 and most
exploratory runs, which self-play used with its own options (playout cap randomization, root
noise, moves sampled from the visits, a record of each decision's search as a training target)
and which `eval/bots.py` builds with all of them off (every decision a full search, no noise, the
most visited move, nothing recorded), the team
sampling the test pool's builder uses (`selfplay/teams.py`, `pools.py`, `synergy.py`), the set
model's network with its loss (`belief/setmodel.py`), and the rebuild of a replay's positions
(`train/positions.py`), which the state construction, the differential tests and their tests
share. A few files are exported with a part left out (`scripts/release/export_espeon.py`'s
transform in the working repository): the set model's training loop (`belief/setmodel.py`'s
`fit`), the per-opponent database's builder from ladder records (`agents/opponents.py`; its
reader stays, for a switch that is off in every registered run), the official server's helpers
and the challenge-accept helpers of the challenge client (`servers.py`), `eval/bots.py`'s
import of the self-play loop (the default network's path is written in its place) and its policy
bot `pol`, used only by the pipeline for teams against one opponent (no registered run used it), and the passages of the documents and comments about those two withheld
tools; `scripts/paper/paper_results.py` reads Foul Play's decision times from the released
extract when its lane logs are absent (below). The tiny randomly initialized network the search's tests use is built by
`conftest.py` at the start of a test run (seed 0, checked against the hash of the file the tests
were written with), since the release ships no weights file. Four tests inside released test files
need a withheld part (the training-data pipeline's scripts, a development pool); `conftest.py`
deselects them by name and lists them, with the reason, in the header of every test run.

A few pieces of withheld tools remain because released code imports them. `servers.load_env`
reads `.env`: the test pool's builder takes our account's name from it to leave our own games out
of the candidates. `coach/replays.py` and `coach/team.py` are two modules of the review tool that
the pool builder, E3's coverage script and the set library import. The harness keeps a pause for
the working machine's ladder sessions (`eval/arena.py`'s `ALPHA_YIELD_LADDER`, which the paper
queue sets, and so every run's `*.meta.json` records): before each game it waits while a ladder
session runs on the same machine (a flag file under `data/ladder/`, or a process running
`scripts/ladder.py`); it plays nothing itself, and the paper queue's code, which a run's result
depends on, calls it. The documents and comments still name scripts that are not here (for
example `scripts/train_pv.py`, `scripts/selfplay.py`, `scripts/ladder.py`,
`scripts/crawl_replays.py`): they are withheld.

## Install

Linux or WSL2 with [uv](https://docs.astral.sh/uv/), a Rust toolchain (CI uses 1.95.0), Node.js
22 or later on the `PATH` and git. A CUDA GPU is optional.

```bash
git clone https://github.com/freiz/espeon && cd espeon
uv sync --all-groups                  # all groups: a plain `uv sync` leaves out torch
./scripts/start_showdown.sh --setup   # Showdown at its pinned commit, under vendor/
```

`uv sync` builds both Rust extensions with maturin from their path sources in `pyproject.toml`:
the search (`rust/alpha_search`) and poke-engine's Python binding, built from our patched engine
(`rust/patches/poke-engine-py-0.0.48`, with `--features poke-engine/terastallization
--no-default-features`). The checks CI runs:

```bash
scripts/lint.sh                       # ruff, rustfmt, clippy
(cd rust/alpha_search && cargo test)
(cd rust/patches/poke-engine-0.0.48 && cargo test --lib --no-default-features --features terastallization)
uv run pytest -n 4                    # the unit tests, on the repository's fixtures only (~16 GB at -n 4)
```

## Quickstart

Two rule-based bots (poke-env's heuristic player against its max-base-power player) on the first
two pairs of the test pool, each pair played twice with the teams exchanged. It needs no weights:

```bash
./scripts/start_showdown.sh 8000 &    # a local server (leave it running)
uv run python scripts/eval/eval_pairs.py heuristic max_bp --pool data/derived/teams/pools/fair_test \
    --pairs 2 --procs 1 --lanes 2 --ports 8000 --log-dir data/eval/quickstart
```

The search itself also runs without the learned models: `s_ismcts` is the same search with a
handcrafted leaf evaluation and no network. Its belief over the opponent's sets is then built from
the tests' small replay sample, a toy stand-in for the belief priors (which are on request):

```bash
uv run python scripts/public/fixture_data.py data/fixture-data
ALPHA_DATA=$PWD/data/fixture-data uv run python scripts/eval/eval_pairs.py s_ismcts heuristic \
    --pool $PWD/data/derived/teams/pools/fair_test --pairs 1 --procs 1 --lanes 2 --ports 8000 \
    --log-dir data/eval/quickstart
```

The same harness (`scripts/eval/eval_pairs.py`, `vs_foulplay.py`, `vs_metamon.py`,
`vs_outside.py`) plays any of its agents on a pool's pairs, on local servers only. Each run writes
a log with one row per game and its end reason.

Foul Play (GPL-3.0) runs as its own process from `external/foul-play/`, at the commit the
registered runs used, with our patch (local login, no downloads during a game, and the decision
log the runs kept):

```bash
UV_NO_CONFIG=1 uv run python scripts/setup_foul_play.py install   # pinned commit, own venv, engine
git -C external/foul-play apply ../foul-play-patch/alpha-poke-local.patch
uv run python scripts/public/fetch_usage_month.py               # Smogon's October 2026 usage statistics
uv run python scripts/setup_foul_play.py cache --month 2026-10   # one-time download of Foul Play's set data
uv run python scripts/eval/vs_foulplay.py heuristic --pool data/derived/teams/pools/fair_test \
    --fixed-pairs --pairs 1 --lanes 1 --ports 8000 --log-dir data/eval/quickstart
```

(`UV_NO_CONFIG=1` keeps this project's build settings for poke-engine out of Foul Play's own
environment: Foul Play builds poke-engine from PyPI, unpatched, with the flags the script
passes; without it the flags are passed twice and the build fails. `git -C external/foul-play
diff HEAD` then has the SHA-256, of its text with the ends stripped,
that every Foul Play run recorded in its `*.versions.json`.) `setup_foul_play.py cache --month 2026-10` gives
Foul Play the usage statistics of October 2026, the month the registered runs used, from `data/raw/smogon/` (fetched by the line before it); without `--month` it takes the previous calendar month. Kakuna runs
from a Metamon checkout through `external/metamon/evaluate_seq.py` and `cpu_flash_patch.py`
(see their headers); its weights come from Metamon's authors.

## Playing Espeon (with the weights)

The weights, the set model and the belief's priors are on request (see above). Put the files you
receive at these paths, which `.gitignore` keeps out of git:

```
data/train/v75/runs/r2-gen1-spall/{best.safetensors,best.pt,config.json}   # the EI-2 network
data/derived/setmodel/{v1.pt,reveal_rates.json}                             # the set model
data/derived/belief/{belief_model.pkl,reveal_model.pkl}                     # the belief's priors
```

The agents also read Smogon's usage statistics of October 2026, the month the registered runs
used (the script checks the file the test pool was filled from against the pool's manifest):

```bash
uv run python scripts/public/fetch_usage_month.py
```

Espeon (the shared tree over 32 sampled worlds, the set-model belief, 1 s per decision) against
the heuristic bot on three pairs of the test pool:

```bash
PYTHONHASHSEED=0 ALPHA_MODEL_A=data/train/v75/runs/r2-gen1-spall ALPHA_BELIEF=setmodel \
ALPHA_SETMODEL=data/derived/setmodel/v1.pt ALPHA_ML=0.005,0.03,0.5,0 ALPHA_SEARCH_MS=1000 \
ALPHA_SEARCH_THREADS=4 ALPHA_LEAD_SEARCH_MS=1000 \
uv run python scripts/eval/eval_pairs.py s_ismcts_ma heuristic --pool data/derived/teams/pools/fair_test \
    --pairs 3 --procs 1 --lanes 2 --ports 8000 --log-dir data/eval/espeon
```

The registered runs' exact settings are in each run's `*.players.jsonl` and `*.meta.json`.

## Checking the paper's numbers

The run directories under `data/eval/paper/` hold, for every registered run, the game log (one
row per game attempt, with its end reason and attempt number, the decision latencies and search
sizes), the resolved configuration of each lane (`*.players.jsonl`), the versions of each
invocation (`*.versions.json`, `versions_<n>.json`: code commit, model and data hashes, Showdown
and Foul Play commits) and the run's arguments (`*.meta.json`). Teams appear only as pair numbers
of their pool (`pair007_a`); the games were played on local servers, whose battle numbers are not
Showdown's.

```bash
uv run python scripts/public/check_headline.py     # section 6's headline numbers, recomputed
uv run python scripts/paper/harvest.py C1          # one comparison, by the registered rule
uv run python scripts/public/sensitivity_public.py C6 --compare   # weighted, 1500+, clustered
```

E17 and E18 ran after the paper queue, in a second queue with its own run file
(`scripts/paper/post_runs.json`) and run directories (`data/eval/paper/post/`); the same scripts
read them with that queue's files. E17's scored log is its manual check,
`data/eval/paper/checked/E17.jsonl` (Foul Play's two crashed games counted as its losses), which
`harvest.py` reads for it:

```bash
uv run python scripts/paper/harvest.py E17 --runs scripts/paper/post_runs.json --out data/eval/paper/post
uv run python scripts/paper/harvest.py E18 --runs scripts/paper/post_runs.json --out data/eval/paper/post
uv run python scripts/public/sensitivity_public.py E18 --runs scripts/paper/post_runs.json \
    --out data/eval/paper/post --compare
```

`check_headline.py` recomputes C1 to C4, C6, C9, E17 and E18 (by harvest's rule), the weighted
estimates of C6, C11 and E18, Holm's correction over C1-C11 (`scripts/paper/holm.py`) and Foul
Play's own decision times, and compares them with the values the paper prints, showing the command
behind each.

What differs from the working repository, and how each is handled:

- A replicated comparison (C5 to C9, C11) is scored only after its exact-replicate check, which
  reads each game's replay; the replays are not in this release (they are available on request for research use). Where no log has its replays,
  `harvest.py` reads the check as it was recorded from them, `data/eval/paper/replicate_check.json`
  (`scripts/paper/replicate_check.py`; 0 identical games in every comparison), provided it names
  the same replicates and the same number of scored games, and prints it in place of
  `paper_results.py`'s own check (which finds no replay here).
- Foul Play's decision times come from its own lane logs, timestamped line by line by the harness;
  those logs are not released (they also print its sampled sets and its running record).
  `data/eval/paper/opponent_decisions.json.gz` holds, per lane log, the seconds from each
  "Searching for a move" to its "Choice" line (`scripts/paper/opponent_times.py`, checked against
  the logs for every released run); `paper_results.py` reads it when a log is absent.
- `scripts/paper/sensitivity.py` reads the pool's candidate table, which is not released;
  `scripts/public/sensitivity_public.py` does the same computation from
  `data/eval/paper/sensitivity/fair_test_pairs.json` (each pair's weight, whether both players
  were rated 1500 or more, and an anonymous component identifier: pairs that share a player share
  it; for the first 150 pairs also the identifier in those pairs' own graph, for C4's 150-pair
  reading) and compares with the released outputs in `data/eval/paper/sensitivity/` (C10 is the
  run `E4-leaf`; `C4-300` is C4 on all 300 pairs).
- C6's budget accounting and E3's coverage records were computed offline from the games' replays
  with the weights; their rows are released, and the scripts recompute the summaries from them:
  `scripts/c6_budget.py --summarize data/eval/paper/c6_budget.jsonl`,
  `scripts/paper/e3_coverage.py --summarize data/eval/paper/e3_coverage.jsonl`.
- `scripts/paper/unseen_replicates.py` gives, for C5-C9, the all-replicate estimate minus the
  estimate from the replicates nobody saw early, per pair (the registry's reading of
  2026-11-22).

The team selection of appendix D is recomputed from its record (`teams/selection/2026-11/`) and
compared with the files written at the time; the archetype tags are labels that follow the current
tagger, so a tag may differ while every number matches:

```bash
uv run python scripts/team_selection/reproduce.py
```

## Checking the test pool

`data/derived/teams/pools/fair_test/meta.json` is the pool's manifest: the source games' public
replay IDs with their players' ratings, the crawl shard's name and hash, the usage-statistics file's name and hash, the frozen
reveal rates (`rates.json`), the seed and the code commit. Its `MANIFEST.sha256` was timestamped
in the registry before the pool's first game (`registry/registry-stamps/20261121d/`).

```bash
uv run python scripts/public/check_test_pool.py                # hashes, registry copy, public record
uv run python scripts/public/check_test_pool.py --replays 300  # and every pair's source game (~10 min)
```

The first checks every file against `MANIFEST.sha256` (`games.parquet`, the candidate table with
the eligible games' player names and ratings, is listed but not released), that the manifest and `meta.json` are the
timestamped copies, and the public record `data/eval/paper/fair_test_public.json` (a substitute
identifier per pair with its team files' hashes). With `--replays` it downloads each pair's source
game from replay.pokemonshowdown.com, two seconds apart, and checks that the team has the game's
six species and keeps every part the game revealed (pair `k` is the `k`-th game; `_a` is its
player 1, `_b` its player 2). The pool cannot be redrawn from this release, since the candidate
table is not in it.

## The registry and its timestamps

`registry/experiments.md` is the registry of experiments with every dated change;
`registry/records.md` is the operational record the paper points to. Each directory in
`registry/registry-stamps/` is a snapshot: the files as they were, a `MANIFEST.txt` with their
SHA-256, and an [OpenTimestamps](https://opentimestamps.org/) proof (`*.ots`) for each stamped
file, anchored in Bitcoin. The proofs, not the times typed in the entries, are the evidence of
when an entry existed. The files are copied byte for byte.

Links in `registry/` and in the run logs to "issue #N" (or to
`github.com/freiz/alpha-poke/issues/N`) point to the private development tracker of the working
repository. It is not public, so those links do not resolve; the entries are kept as they were
stamped.

```bash
uv tool install opentimestamps-client        # or: pip install opentimestamps-client
python3 scripts/public/verify_stamps.py      # every proof; or --snapshot 20261114
cd registry/registry-stamps/20261114 && sha256sum -c --ignore-missing MANIFEST.txt
```

(A `MANIFEST.txt` line naming `code@<tag>:<path>` is a file of the code repository at that tag,
not a file of the snapshot, so `sha256sum` reports those lines as unreadable.)

`verify_stamps.py` runs `ots --no-bitcoin verify` on each proof (the proof commits to the file's
bytes) and compares the Bitcoin block's merkle root it ends in with a public block explorer's;
with a local Bitcoin node, `ots verify <file>.ots` does both.

## Testing a simulator against Showdown

The differential tests (`doc/difftest.md`) play battles in Showdown (scripted scenarios, one set
per mechanism, and random games), run the same steps through the state construction and the
patched engine, and compare them with Showdown's states; the corpora and their baselines are in `tests/fixtures/difftest/`. The fast corpus,
on the fixture data (its belief check builds a belief from the fixtures' replay sample):

```bash
uv run python scripts/public/fixture_data.py data/fixture-data
ALPHA_DATA=$PWD/data/fixture-data uv run python scripts/difftest.py --corpus fast --procs 2 \
    --out $PWD/data/eval/difftest.json
```

## Licenses

- Our code: MIT (`LICENSE`). Our patches to poke-engine (`rust/patches/`) are MIT, as poke-engine
  is (its `LICENSE` is kept there).
- `external/foul-play-patch/alpha-poke-local.patch`: GPL-3.0, as Foul Play is
  (`external/foul-play-patch/LICENSE`).
  Foul Play runs as a separate process and is never imported.
- `external/metamon/`: our wrapper around Metamon's evaluation, MIT as Metamon is
  (`external/metamon/LICENSE`). Kakuna's weights are fetched from Metamon's authors, not here.
- The evaluation logs (`data/eval/`), the registry and its timestamp proofs (`registry/`): CC BY
  4.0 (`LICENSE-DATA.md`).
- The team data (`teams/`, `data/derived/teams/`, and the team sets of the engine's
  differential tests in `tests/fixtures/`) comes from Smogon forum posts, public Showdown replays
  and Smogon's usage statistics, and stays under its sources' terms; so does the trimmed month of
  Smogon's usage statistics in `tests/fixtures/data/raw/smogon/`. The game logs, the replay table
  and the training positions in `tests/fixtures/` come from our own games: our agents playing
  each other on local servers in evaluation runs on the development pools (no human games, no
  self-play).
- Pokémon and Espeon are trademarks of Nintendo, Creatures Inc., GAME FREAK inc. and The Pokémon
  Company; this project is not affiliated with or endorsed by them. The logo is hand-drawn fan art.
