# Experiment registry (fixed 2026-11-13, before any run on fair_test)

**To-dos as GitHub issues** (code repository, label `paper`; close each when its result is in
results.md): [P1 fair_test #64](https://github.com/freiz/alpha-poke/issues/64) · [P2 oracle mode #65](https://github.com/freiz/alpha-poke/issues/65) · [P3 data-split table #66](https://github.com/freiz/alpha-poke/issues/66) · [P4 ladder reporting #67](https://github.com/freiz/alpha-poke/issues/67) · [C1 #68](https://github.com/freiz/alpha-poke/issues/68) · [C2 #69](https://github.com/freiz/alpha-poke/issues/69) · [C3 #70](https://github.com/freiz/alpha-poke/issues/70) · [C4 #71](https://github.com/freiz/alpha-poke/issues/71) · [C5 #72](https://github.com/freiz/alpha-poke/issues/72) · [C6 #73](https://github.com/freiz/alpha-poke/issues/73) · [C7/C8 #74](https://github.com/freiz/alpha-poke/issues/74) · [C9 #79](https://github.com/freiz/alpha-poke/issues/79) · [E2 #75](https://github.com/freiz/alpha-poke/issues/75) · [E3 #76](https://github.com/freiz/alpha-poke/issues/76) · [E4 #77](https://github.com/freiz/alpha-poke/issues/77) · [E7-r2 #80](https://github.com/freiz/alpha-poke/issues/80) · [E6b #81](https://github.com/freiz/alpha-poke/issues/81) · [E6a #82](https://github.com/freiz/alpha-poke/issues/82) · [E6c #83](https://github.com/freiz/alpha-poke/issues/83) (cut) · [E7-r1 #84](https://github.com/freiz/alpha-poke/issues/84) (cut) · [E6d #85](https://github.com/freiz/alpha-poke/issues/85) (cut) · [E3-ext #86](https://github.com/freiz/alpha-poke/issues/86) · [E8 #87](https://github.com/freiz/alpha-poke/issues/87) · [E6b-budget #92](https://github.com/freiz/alpha-poke/issues/92) · [E10 #93](https://github.com/freiz/alpha-poke/issues/93) · [E9 #90](https://github.com/freiz/alpha-poke/issues/90) · [L1 #88](https://github.com/freiz/alpha-poke/issues/88). All: [label:paper](https://github.com/freiz/alpha-poke/issues?q=label%3Apaper);
umbrella: [#55](https://github.com/freiz/alpha-poke/issues/55).

The paper's experiments, fixed before they run (the second review's request): the comparisons,
the sample sizes, the stopping rules, the pool and its construction, the handling of failures,
and which results confirm and which only explore. Changing an entry after its results are seen
is recorded here with a date; a branch chosen after seeing results needs new confirmation data
(a fresh pool), not fair_test again.

## The pool: `fair_test`

- Games: official-ladder Gen 9 OU games uploaded from **2026-11-14 00:00 UTC**, both sides rated
  >= 1500, crawled fresh (unit `crawl-fresh`), imported as their own shard and drawn from it
  alone; our own account's games excluded. 300 pairs (one game = one pair: its two sides),
  drawn by `fair.clean_build`'s sampler (`alpha_poke.selfplay.fair`) with seed 9300 from every eligible game; the pool's meta.json
  is the manifest (game ids, ratings, the fill's statistics). Subsets are prefixes (`--pairs N`
  with `--fixed-pairs` plays pairs 0..N-1); since 2026-11-14 C3 and C4 play all 300 pairs (before:
  C3 the first 150, C4 the first 100; dated entry); C4 in two pre-declared parts, pairs 0-149 for
  the preprint's v1 and 150-299 after it (dated entry, "C4 in two parts").
- Repeats (2026-11-13, before the build): a (player, team composition) at most once in the pool,
  a player in at most 3 pairs; the rest of the eligible games are skipped (counted in meta.json).
- A second, disjoint pool `fair_confirm` (later games, the same rules) is kept for any branch
  chosen after seeing fair_test's results (e.g. opp_mix as a v2 configuration); fair_test is
  never reused for that.
  (2026-11-14, dated entry: fair_confirm is now played for C6-C9 and pooled with fair_test; a
  third pool, fair_confirm2, takes this role.)
- The main configuration stays the frozen one (opp_mix lambda = 0), the ladder too (the user,
  2026-11-13).
- Team construction: revealed parts kept; the rest drawn from Smogon usage x (1 - reveal rate),
  `fill="marginal"` (`alpha_poke.selfplay.fair`); the usage file and the reveal rates are recorded
  in the pool's meta.json (the month of Smogon statistics; the reveal rates estimated on the
  shard's own games, as fair pools do). Teams failing the local validator are skipped at build
  time (logged).
- Frozen: no belief rebuild, set model or network training on data including these games while
  the experiments run.

## Configurations

| name | what | used for |
|---|---|---|
| **reference (offline)** | the frozen configuration with the opponent history off (no state across games): r2-gen1-spall, 32 worlds, the moves-left term, LCB, the set model, lead searched | outside agents, all analysis experiments |
| **deployment** | the reference + the opponent history, 7 s x 4 threads, early stop from 3 s | the ladder only |

**The lead (team preview)** (2026-11-13, sixth review): the comparisons with outside agents
(C1-C4, E2) search the lead at the move budget (`ALPHA_LEAD_SEARCH_MS` = 1,000 / 7,000, as the
ladder does); the GPU analysis experiments (C5-C9, E3, E4) use **the rule's lead on both sides**
(no `ALPHA_LEAD_SEARCH_MS_A/B`), so the comparison isolates the move decisions; E4's lead item
is the one place the two are compared. Each run's resolved environment shows which.

The opponent history has no controlled evaluation (it needs a time-ordered evaluation with repeat
players); the paper says so and claims nothing for it beyond the ladder's case studies.

## Common rules

- **Unit and CI** (replicates per pair and pooled pools: the 2026-11-14 entry): the team pair (each played twice, sides swapped); the paired mean with a
  normal-approximation 95% CI over pairs (the arena's `ci95_paired`); a pair bootstrap as a
  check. Each source team instance is used once (different players may still bring identical teams); players may repeat across pairs (not
  modelled; noted). Elo differences reported as "protocol-equivalent".
- **Decision rule**: effect sizes with their own intervals; no omnibus "all succeeded". For the
  strength comparisons (C1-C4) "an advantage" means the 95% lower bound above 50%. No
  multiple-comparison correction is applied to the reported intervals; any statement about
  several comparisons at once uses Holm's correction. Planning precision (pair SD ~0.335):
  300 pairs ~ ±3.8 points (~ ±27 Elo near 50%), 150 ~ ±5.4, 100 ~ ±6.6 -- C4 can show a clear
  advantage, not that more budget changes nothing.
- **"No gain detected"** (C5-C9, E2-E4, fixed before the runs): when the 95% interval contains
  50%, the result is written as "no difference detected: +x points [lo, hi]; differences larger
  than max(|lo|, |hi|) points are unlikely under this protocol" -- never "no effect" or "equal";
  no equivalence margin is claimed.
- **Failures**, classified before scoring:
  - infrastructure (server, connection, the host process, the outside agent's harness): the
    game is replayed (`--resume`, up to twice); still failing: the pair is left out and counted;
  - agent failures: no legal decision -- an exception or crash in the agent, or exceeding the
    hard per-decision limit that ends the game (the server's timer or the arena's search
    timeout; the search budget of 1 s / 7 s is not a time limit): the game is **lost by that
    agent**; each agent's failure rate reported, and a sensitivity estimate without those pairs;
  - a heuristic fallback that returns a legal action is **not** a failure: the game is scored by
    its actual result; each side's fallback rate reported, and a sensitivity estimate that leaves
    out every **pair** in which either game had one (whole pairs, to keep the side swap). The
    boundary: an exception followed by a legal fallback action = a fallback; an exception after
    which the game hangs or is lost on the timer = an agent failure. Fallbacks are observable for
    our agent only; the outside agents' harnesses do not report theirs, so for them only agent
    failures (crashes, timer losses) are counted, and the paper says so. Failure classes found
    by pattern (the harness's error list) are a heuristic: every failure's log is kept for a
    manual check, and the counts reported are after that check;
  - the turn cap (300 turns) or the game's wall-clock cap (**7,200 s for every configuration**,
    1 s and 7 s alike: `ALPHA_GAME_TIMEOUT=7200` set explicitly in every command -- the arena's
    default is 1,200 s): scored 0.5 as a **protocol draw**, reported apart from natural draws,
    with a sensitivity estimate leaving out the pairs with a protocol draw.
- **Logging and resume** (an acceptance criterion before any run on fair_test): every game's
  record carries its end reason (natural end, turn cap, wall-clock cap, infrastructure failure,
  agent failure) and its attempt number; `--resume` replays retryable failures (infrastructure,
  up to twice) and keeps every attempt in the raw log; the harvester takes exactly one result per
  game by the rules above.
- **Protocol acceptance** (a gate before the queue starts on fair_test): on development data
  (fair_nov2000), for each run type -- the effective configuration logged (resolved environment
  and bot parameters), a forced infrastructure failure retried, a forced agent failure scored as
  a loss, the harvester's final scoring checked. The pool's own validation (player cap,
  composition dedupe, the window, no game of ours, the statistics files' versions) passes and
  its manifest is frozen (hashes).
- **Internal vs public records**: the internal manifests and logs (local data/) keep real game
  ids; anything published uses stable substitute ids per pair, the pair mapping and the fields
  needed for scoring, never real battle ids or names. The review bundle is internal.
- **Stopping and sample size**: the pairs are fixed in advance (300; C3 and C4 too since 2026-11-14,
  before the first 150 and 100; C4's two parts, 0-149 and 150-299, are fixed in advance too and the
  second is played whatever the first shows); a pair left out after exhausted retries is not replaced; the effective number of pairs and
  every exclusion's reason are reported. No early stop on interim results.
- **Reported for every comparison**: decision latency (median, p90), threads, hardware, and the
  search size actually done (iterations per decision; network evaluations where they differ).
- **Versions** (recorded in each run's meta and here before the run): our code's commit, the
  model and set-model hashes, the belief file's hash, Showdown's commit, poke-engine's patch
  version, Foul Play's commit with its Smogon statistics month and its team-dataset snapshot,
  Metamon's commit and checkpoint with its settings (sampling temperature 1.0, the pure-PyTorch
  attention: the FlashAttention package if it installs here, else the pure-PyTorch stand-in
  with a check against it -- decided before C2, see the dated entry; the team-preview checkpoint).
- **The code under test**: the protocol code (arena, external harness, harvester, pool builder,
  oracle) committed and tagged (`paper-protocol-v1`) before the acceptance run; the acceptance
  runs on that tag and its hash is recorded here; a later fix needs a new tag and a dated entry.

## Confirmatory comparisons (on fair_test)

| # | question | A | B | budget | pairs |
|---|---|---|---|---|---|
| C1 | strength against Foul Play | reference, 1 s x 4 | Foul Play 1 s x 4 (its time per batch of sampled worlds (4 on 4 processes, 8 early in a game)) | equal nominal time | 300 |
| C2 | strength against Metamon | reference, 1 s x 4 | Kakuna (GPU, its team-preview model) | ours as stated | 300 |
| C3 | strength at the deployment budget against Metamon | reference, 7 s x 4 | Kakuna | ours as stated | 300 (2026-11-14; was 150) |
| C4 | the deployment setting vs Foul Play at 7 s per batch of sampled worlds | reference, 7 s x 4 (early stop from 3 s) | Foul Play 7 s x 4 (its time per batch of sampled worlds (4 on 4 processes, 8 early in a game)) | nominal 7 s each; the measured latencies (median, p90) of both sides reported | 300 in two parts: 0-149 for v1, 150-299 after (2026-11-14; was 100) |
| C5 | what search adds over the network's own policy | reference search, 1,600 iterations, the rule's lead | policy only (`p_mb`, `ALPHA_POLICY_WORLDS_B=32`, `ALPHA_POLICY_TAU_B=0`): the mean prior over 32 worlds drawn from **the same belief distribution** (setmodel, rating input unknown on both sides, the rule's lead), a true **argmax** (ties broken by the option's name) | -- | 300 x k=2 (2026-11-14) |
| C6 | does sharing statistics across worlds pay, at the same world count | reference: one tree over 32 worlds, 1,600 iterations | `ALPHA_DETERMINIZE_B=32`: the same 32 worlds' distribution, one tree per world, 50 iterations each, root statistics merged (visits summed, means weighted); the same LCB final choice and batched search | equal iterations (the actual iterations and network evaluations measured, below) | 300 x k=4 + fair_confirm 300 x k=4 (2026-11-14) |
| C7 | the value of true sets for this agent | oracle (the worlds' hidden parts = the true sets, reveal bits unchanged) | reference | 1,600 iterations | 300 x k=4 + fair_confirm 300 x k=4 (2026-11-14) |
| C8 | ... true moves only | oracle moves only | reference | 1,600 iterations | 300 x k=4 + fair_confirm 300 x k=4 (2026-11-14) |
| C9 | does the expert-iteration gain hold on held-out data | reference (r2-gen1-spall) | the same configuration with the human-data network v6arch-pp-v75 (`ALPHA_MODEL_B`) | 1,600 iterations, the rule's lead on both sides | 300 x k=4 + fair_confirm 300 x k=4 (2026-11-14) |
| C10 | what learned guidance buys inside the same search | the reference: the network's priors and value (`s_ismcts_ma`), 1 s x 4 | the same search with the simulator's handcrafted evaluation and no learned priors (`s_ismcts`), 1 s x 4 | equal time (both sides' iterations reported: the handcrafted search runs many more); the rule's lead on both | 300 x k=2 (2026-11-14) |
| C11 | C6 at a larger budget (2026-11-14) | reference: one tree over 32 worlds, 6,400 iterations | `ALPHA_DETERMINIZE_B=32`: 32 trees, 200 iterations each, merged as C6's | equal iterations (measured as C6's) | 300 x k=2 |

C5-C9 on the GPU batched search at 1,600 iterations (budget stated); C3 / C4 check the key
strength results at the deployment budget. "Same 32 worlds" means the same sampling distribution
and count at each decision, not the same samples: the games' trajectories diverge.

**Budget accounting for C6**: "1,600 iterations" counts descents; terminal leaves and cache hits
may give the two schemes different numbers of network evaluations. Measured on 200 decisions
sampled from C6's own games (rebuilt offline, both schemes): iterations, network evaluations,
wall-clock; reported with C6.

**The oracle (C7 / C8), defined**:
- C7: every world's opposing sets set to the true ones (moves, item, ability, tera type, nature
  and spread) from the pool's teams; the reveal bits unchanged (the network sees revealed parts
  as revealed, unrevealed parts filled -- now with the truth).
- C8: only the moves set to the true ones; item, ability, tera, spread keep the belief's draw
  (no resampling, even when the combination is unusual): a local intervention -- its effect is
  not an additive "moves' share" of C7's.
- PP of a replaced move as the state construction sets any move: full, minus the uses seen.
- Applied to every decision, the lead search at team preview included.
- The worlds serve both sides in the tree: a gain can come from our valuation and from the
  opponent's modelled replies alike; the interpretation covers both.

## Exploratory (reported as such; not confirmation)

| # | question | design |
|---|---|---|
| E1 | the opponent model: prediction | log score of the opponent's actual action, the prior vs the search's opponent statistics vs mixtures; ladder people (done, 311 decisions), Metamon (done, 260), Foul Play (running, fair1000 replays) |
| E2 | the opponent model: play | opp_mix 0.5 vs 0 (lambda fixed before the first run) against Metamon (done on fair1000: +7.0 ± 4.0), our own bot, Foul Play (**E2-self and E2-foulplay cut 2026-11-14, not run**; E2-metamon stays); on fair_test an **exploratory re-test** (not confirmation), the interaction (the difference of effects across opponents) estimated directly |
| E5 | Foul Play's own scheme | `ALPHA_DETERMINIZE_B=8`: 8 worlds, 200 iterations each, vs the reference -- two complete search schemes, not attributed to sharing |
| E3 | predictor x world count | the set model vs the belief at 8 and 32 worlds, equal total budget; record whether the true key moves are in the worlds, their probability mass, whether the root action changes; conclusion at most "consistent with the coverage hypothesis". **Extended 2026-11-13, revised the same day before any run** (dated entry): `E3-usage` (a usage-only belief vs the reference; fair_test 300 after the registered runs + forum2025's first 300 pairs, the gap = the fill bias's size), `E3-n4-6400` (4 vs 32 worlds at 6,400 iterations), `E3-n4` / `E3-n8` (at 1,600; expected nulls), `E3-n8-6400` (cut first); 300 pairs of fair_test each **2026-11-14: E3-w8, E3-n4 and E3-n8 cut, not run; E3-usage held (its belief not built); E3-n4-6400 in the run file.** |
| E4 | second-tier components | LCB vs most visited, lead search vs rule, the network vs the handcrafted leaf (the policy prior kept / both off named "learned guidance"), each 300 pairs; the budget curve 400 / 1,600 / 6,400 (300 pairs each) and 25,600 (the first 100 pairs, its precision named) **2026-11-14: the 25,600 point cut, not run; the learned-guidance arm is C10 (#96).** |
| E7-r2 | training seeds, round 2 (2026-11-13, revised before any run) | r2-gen1-spall + 3 new seeds of its recipe, each vs r2-gen0a3: offline fit (7,500 held-out positions), policy-only play (1,000 pairs), search (fair_nov2000 pairs 0-599, shared); the pooled gain (about ±10 Elo) and the seed spread τ; priority 1 |
| E6b | the improvement operator's margin per generation (2026-11-13, revised) | each network's search (1,600 iterations) vs its own policy (C5's B), fair_nov2000: 1,200 pairs for v6arch-pp-v75 and r2-gen1-spall, 600 for r2-gen0a3; last − first against the registered ~30 Elo shrink; priority 2 |
| E6a | data quantity (2026-11-13, revised) | from r2-gen0a3, r2-gen1-spall's recipe on 25% / 50% of the games, 50% steps-matched; 100% = E7-r2's four; offline fit and policy-only (1,000 pairs) primary, search (600 pairs) for the 50% arm only, as a check against a large loss; priority 3 |
| E6c | the human-data share (2026-11-13, revised; **cut 2026-11-14, not run**) | 0% (r2-gen1-spall), 0% at 28,381 steps (steps control), 25%, 50% (r2-gen1a2): offline human CE / ECE vs self-play KL, policy-only (1,000 pairs), search 600 pairs for r2-gen1a2 only; priority 4 |
| E7-r1 | training seeds, round 1 (2026-11-13, revised; **cut 2026-11-14, not run**) | 3 more seeds of r2-gen0a3's recipe, vs v6arch-pp-v75: offline fit + policy-only (1,000 pairs); search only if time remains; priority 5 |
| E6d | deeper targets (2026-11-13; **cut 2026-11-14, not run**) | the reanalyse test extended; its design and cost registered in a dated entry before it runs; priority 6 |
| E6b-budget | the operator's margin at 400 and 6,400 iterations (2026-11-14) | E6b's design (each network's search vs its own policy) for v6arch-pp-v75, r2-gen0a3, r2-gen1-spall at 400 (1,200 pairs each) and 6,400 iterations (600 each), fair_nov2000; the shrink per budget; descriptive across budgets; priority 4 **2026-11-14: the 400-iteration arms cut, not run; 6,400 only.** |
| E10 | network capacity (2026-11-14) | the `large` size (1,975,592 parameters, 2.66x; trunk 3.7x) through SL -> EI-1 -> EI-2 at unchanged hyperparameters: offline fit next to the medium chain, policy-only (1,000 pairs) and search (600 pairs) vs r2-gen1-spall, the wall clock per search; priority 5 |
| E9 | a third round, for report only (2026-11-14) | gen 2 grown to ~128,000 games by r2-gen1-spall; a candidate from r2-gen1-spall with its recipe on rounds 2 + 3 (~428,000 games, as round 2's); vs r2-gen1-spall: 2,000 search pairs, 1,000 policy-only, the offline fit; the deployed network unchanged; priority 6 |
| E8 | regret matching at the root (2026-11-13, revised; **play arm cut 2026-11-14**) | RM+ root, γ = 0.1, untuned: primary the log score of the opponent's actual action on E1's decision sets (CPU: 311 ladder, 260 Metamon decisions); play on fair_test 300 only if slack, by the template; no second γ on fair_test |
| E11 | the attribution against an outside agent (2026-11-14) | each variant vs Kakuna on fair_test, 300 pairs, k = 1: at 1,600 iterations the reference, policy only, SL's network with the search, 32 determinized trees; at 1 s x 4 the handcrafted leaf (read against C2); paired differences from the block's reference; held until a one-pair smoke |
| E12 | C7 at 6,400 iterations (2026-11-14) | oracle vs reference, both 6,400 iterations, 300 pairs, k = 1; held until a one-pair smoke |
| E13 | Foul Play at its author's parallelism (2026-11-14; last in the queue) | Foul Play 7 s x 8 vs ours 7 s x 4, one lane, the first 50 pairs (100 if C4 < 62%, a new tag); the lower bound vs 50% and the paired difference from C4; **only if C4's 150-pair 95% lower bound is below 60%** (else registered, not run); held until a one-pair smoke |
| E14 | Kakuna vs Foul Play, a calibration of the harness (2026-11-14; last) | 1 s, fair_test, both seats, against the public ordering; held: needs a runner for two outside agents (v8) |
| L1 | the ladder by opponent rating and by encounter (2026-11-13, revised; no games) | ≥ 1700 / ≥ 1800 bands; first vs repeat encounters; the win rate by encounter number only for opponents with ≥ 5 games (substitute ids); counts with Wilson intervals; descriptive, no causal reading of the encounter trend |

## Existing results used as they are (with their settings stated)

- Expert iteration: v6arch-pp-v75 -> r2-gen0a3 -> r2-gen1-spall (+46 Elo [+33, +60] over 1,009
  pairs; the last round +12 [+2, +21] over 2,000), the later attempts without a detected gain;
  the reanalyse test. Fixed checkpoints and training attempts only: no training seeds (E7-r2,
  2026-11-13, adds seeds for the second round on fair_nov2000; the claim then follows E7-r2's
  registered reading). A third round (E9, 2026-11-14) is trained for report only; the deployed
  network stays r2-gen1-spall whatever it shows.
  The whole gain (+46) is re-tested on fair_test by C9 (added 2026-11-13, before any run); the
  last step (+12) is not re-run (300 pairs cannot resolve it; ~ ±27 Elo) and is reported as a
  development result. It was not a sequential test: the comparison was extended from 720 to 2,000
  pairs after a first look, with the criterion (pooled lower bound above 50%) fixed before the added
  pairs were played, and the same games also chose the checkpoint; under the loop's own rule for an
  undecided test (lower bound >= 51%) it would not have been promoted (appendix C).
- The set model's search A/B: +2 Elo [−12, +15] (1,013 pairs): no gain detected; no equivalence
  claimed (no equivalence margin was set).
- Engine fidelity (+16.5 Elo for the new engine; state-construction fixes +43 Elo), their settings.
- fair1000 (1,000 pairs from 992 distinct games: 8 games drawn twice): Metamon 77.8% ± 3.2%, Foul Play
  78.5% ± 5.6%: historical, overlap disclosed.
- **Stopped runs, disclosed as such**: the +46 Elo comparison stopped at 1,009 of its planned
  2,000 pairs (two pools pooled); the set model's search A/B stopped for futility at 1,013 of
  2,000; Foul Play on fair1000 stopped at 205 of 600 games (the first 300 pairs) and **not resumed** (superseded by C1;
  reported only as historical, with its count).

## Schedule (2026-11-13)

- fair_test ready ~2026-11-25 .. 12-01 (measured 2026-11-13 on the fresh crawl: 291 eligible
  games in 3 days, 100 left after the repeats rule; the watch unit `fairtest-watch` builds it at
  330 eligible games after the rule). The earlier estimate (11-16/17) ignored the repeats rule.
- While waiting: the protocol acceptance on fair_nov2000, the oracle mode, the writing.
- Before that: the oracle mode (C7 / C8); the data-split table; the ladder reporting items.
- Then C1-C9 in this order, one run at a time (memory); E2-E4 between them.
- Experiments by end of November; the draft in parallel.
- **The diagnostics** (2026-11-13, revised the same day before any run; dated entry below): on
  fair_nov2000, GPU nights only (the queue starts a job only between 20:00 and 09:00 Pacific, and
  only if its estimated end falls before 09:00), CPU work and the ladder by day. Order (2026-11-14
  entries): **E7-r2 -> E6b -> E10 -> E9 -> E6a -> E6b-budget** (E10 and E9 moved ahead of E6a and
  E6b-budget by the second entry of the day; E9's games are played outside the queue, at night,
  after E10, and the queue passes over its training and evaluations until the conversion exists;
  E6a and E6b-budget are cut first if the nights run short); E6c, E7-r1, E6d and E8's play arm
  cut. A ladder round takes precedence (the queue
  waits while data/ladder/RUNNING exists or a scripts/ladder.py process runs, and its games yield
  per game); the protocol acceptance takes precedence; once fair_test's meta.json exists,
  fair_test's registered queue goes first and no new diagnostic starts while `paper-queue` runs (a
  job already running finishes; paper-queue waits for it). E3's new arms and E8's play arm run on
  fair_test after the registered runs; E8's primary readout is CPU work on E1's decision sets
  (its play arm cut 2026-11-14).
  L1 is an analysis of the ladder logs (no games), any time. The unit: `diag-queue` (code
  repository, scripts/diag_queue.py over scripts/diag_runs.json; outputs in data/eval/diag/).
- **The queue** (2026-11-13): systemd user unit `paper-queue` (`scripts/paper_queue.py --pool
  data/derived/teams/pools/fair_test`, MemoryMax 36G), waiting for the pool's meta.json and the
  protocol acceptance (`data/eval/acceptance/passed.json`); it validates and hashes the pool, then
  plays `scripts/paper_runs.json` one run at a time, in its order (2026-11-14, the last entry of the
  day): one replicate each of **C5, C7, C8, C9, C6** (GPU batched, no outside process: a fault in the
  shared code shows early and cheaply), then **C2, C1, C3, C4** (the strength; they gate the
  preprint's v1), **C10** (`E4-leaf`, `E4-leaf-r2`), the remaining replicates and C11, the
  exploratory runs (E2-metamon, E11, E12, E3, E5, E4), E13 and E14 last; dropped first if short:
  the exploratory runs from the end, then C11-r2, then the fourth replicates. fair_confirm's runs
  (C6-C9 x 4) in a second instance once that pool exists (2026-11-14 entry). One heavy run at a time (it waits while another
  evaluation runs, and, per game, while a ladder session is active: data/ladder/RUNNING or a
  scripts/ladder.py process); before each run the code must equal the protocol tag and the frozen
  files their first hashes, else it stops. Each run: data/eval/paper/<id>/ (log, versions per
  invocation, resolved players), resumed after an interruption (`--resume`). Check:
  `systemctl --user status paper-queue`, data/eval/paper/queue.log, a result:
  `scripts/paper_results.py <log>`.

## The pre-registered ladder window (registered 2026-11-14 00:24 UTC, before its first game)

A deployment measurement on the official ladder, reported as its own row, apart from the whole
history and from the 2026-11-13 frozen period. Decided by the user on 2026-11-13: no rating reset,
300 games or the end date, whichever comes first.

- **Configuration** (nothing changes during the window): code `bba1e4b1` (run from a git worktree
  at that commit), network r2-gen1-spall (weights 65f8e9055df4), set model `v1.pt` (sha256
  ba44549ecc5ea91a...), belief `belief_model.pkl` (sha256 59b67e4ecbc51157...), 7 s x 4 threads,
  early stop from 3 s, lead searched 7 s, LCB, moves-left 0.005,0.03,0.5,0, opponent history on
  (it keeps learning from the window's games, as deployed), the #59 pool `ladder_robust` with
  Thompson sampling (prior 40 games, records since 2026-11-13 00:00, continuing), replays uploaded.
- **Start**: the first game started after this entry is pushed. **Stop**: after 300 games or at
  2026-11-30 23:59 PST, whichever comes first. Never stopped, paused or extended because of
  results or rating.
- **Schedule**: rounds of 10 games by day (PST), at most 100 games a day (the scheduler's cap).
  While a ladder game runs, no other heavy job runs on the machine (the paper's queue waits), so
  the search's iterations are not cut by contention.
- **Counting**: every rated game that starts counts, with its result as the server records it
  (forfeits, disconnections and timer losses included); the end reason of each is reported. A
  game that the server voids (no result) is listed, not counted.
- **A serious bug** (a crash that loses games, an illegal or impossible action, a rules or
  inference error that changes decisions), found in the per-round review, stops the window: it is
  reported up to that game with the reason, and a fixed configuration needs a new window,
  never merged with this one.
- **Reported**: games, record, score with a 95% interval, rating at start (inherited) and end, the
  highest rating and rank seen in our snapshots (with times; bots are hidden from the ladder list
  since 2026-11-13 19:25 UTC, so ranks are implied by rating), distinct opponents and the share of
  repeat games, opponents' rating bands, games per team, end reasons, the hours played; and L1's
  items (added 2026-11-13, see the dated entry; reporting only): the win rate by opponent rating
  band (>= 1700, >= 1800), first vs repeat encounters, the win rate by encounter number per
  opponent.

- **Amended 2026-11-14 (the user; revised the same day after an independent review, before the
  next game and before this amendment was pushed)**, after 14 of the window's games (11-3). The
  original Stop line, verbatim: "**Stop**: after 300 games or at 2026-11-30 23:59 PST, whichever
  comes first. Never stopped, paused or extended because of results or rating." **New stop**: the
  window ends at the **earlier** of (a) the account's **300th rated game in total** (all its rated
  games since it was created, the window's included; 235 when this was written) and (b)
  **2026-11-16 23:59 PST**. Nothing else ends it: no trigger tied to the queue, no stop between
  rounds by choice; the serious-bug rule above still applies. The reason is machine time only: the
  single machine is needed for the registered runs. The existing rule stays: paper-queue waits
  while a ladder game runs.
  - **Reported in separate rows**: the 14 games before this amendment, the games after it, and the
    combined window; the amendment's timestamp and the record at that time (11-3) are quoted with
    the original rule in the paper's appendix.
  - **Three layers, each labelled by its registration status**: (1) the whole history (the
    account's 300 games; one network throughout, EI-2; before the freeze the budget went from 3 s
    to 7 s and the team pool, its Thompson choice and the code changed); (2) the frozen period
    since bba1e4b1 (not pre-registered); (3) the registered window.
  - **The window's readings**: the win rate by opponent rating band (primary; L1's bands); GXE and
    an Elo performance rating against the opted-in opponents with an interval clustered by
    opponent (secondary); the end reason of every game, with disconnections and losses to a bug
    marked. No peak or rank as a headline: the window's rating is inherited, so its end rating
    mostly reflects the history; peaks and implied ranks only in the appendix, with their times.
  - **The ladder claim, narrowed**: the frozen agent, against opponents who opted in to play bots,
    held about its rating over N games with the stated record; it does not rank the agent among
    people and is not a second measurement of strength at the precision of C1-C4, on which the
    strength claim rests.
  - **After the window ends**: no ladder session before the preprint's v1 cut (2026-12-03; the
    dated entry of the same day, "the release plan"); the diagnostics queue's nights-only rule is
    lifted while the machine is otherwise free (paper-queue keeps priority).

## Changes after this date

- 2026-11-13 (corrections to this registry's text, no change to any run; a review of the draft):
  - **E4's row and the queue line are stale**: the arm "the network's priors kept, the leaf value
    handcrafted" was dropped (entry below), and the "both off" leaf item is C10 (run as `E4-leaf`).
    E4 is: LCB vs most visited, lead searched vs the rule's lead, the budget curve. In the queue
    line, "E4 (LCB, lead, leaf, ...)" means LCB, lead and C10, then the budget curve.
  - **The development pool's low-rated pairs**: "Pairs 600+ include sides rated 1,300-1,499" is
    wrong. The first pair with a side below 1500 is at index 800 (fair_nov2000's meta.json, checked
    2026-11-13): none in pairs 0..799, 167 in the first 1,000, 344 in the first 1,200 (so 833 and
    856 with both sides >= 1500, as stated). Only the policy-only runs (pairs 0..999) and E6b's two
    1,200-pair endpoints reach them; every search arm on pairs 0..599 has both sides >= 1500.
  - **Figure numbers** in the draft: the analysis experiments are Figure 4, the belief and world
    curves Figure 5, expert iteration Figure 6 (outline.md and scripts/plots/ei_gains.py corrected).
    In "Multiplicity" above, "every arm appears in Figure 4" means the expert-iteration figures:
    Figure 6 and appendix C's diagnostics figure.
  - **The plateau** (the user, options A+C): the paper says that the returns of expert iteration
    fell within two rounds, not that they stopped. No network was trained after r2-gen1-spall;
    gen 2 (round 3) was paused at 32,666 games and never trained; r2-clean and v6arch-pp-v76-heal
    are side checks, not further rounds. A possible exploratory round-3 check (a continuation of
    r2-gen1-spall on 128k round-3 games against r2-gen1-spall, 2,000 pairs) is **not registered**;
    the user decides later, and the deployed network stays r2-gen1-spall regardless.

- 2026-11-13 (the user, before any run on fair_test): E4's arm "the network's priors kept, the
  leaf value handcrafted" is dropped. It was never in scripts/paper_runs.json; C10 already measures
  learned guidance as a whole (priors and value together), and splitting it into its two parts is
  a second-order question not worth a new protocol tag. E4 keeps its other items.

- 2026-11-13 (the user, before any run on fair_test): **C10 added, confirmatory**: E4's item "the
  network vs the handcrafted leaf, both off" (learned priors and value together vs the simulator's
  handcrafted evaluation in the same search, 1 s x 4 on both sides, the rule's lead on both, 300
  pairs) is promoted to a confirmatory comparison, so that the paper's question "what do learned
  guidance and search each contribute" has one confirmatory comparison per half (C5 for search,
  C10 for learned guidance). It runs as the existing run `E4-leaf` in scripts/paper_runs.json
  (unchanged, so no new protocol tag); E4 keeps its other items. Decision rule and reporting as
  for C1-C9; the iterations per decision of both sides are reported, since the handcrafted search
  does many more at equal time.

- 2026-11-13 (before any run on fair_test): tag paper-protocol-v6 (c344faac) = v5 plus the pool
  archive's support (an archived pool's games stay excluded wherever pools' games are excluded;
  paths.pool_metas) and a comment in eval/bots.py; no behaviour change while no pool is archived.
  The acceptance's configs step runs on v6; its earlier steps (gate, infra, agent) passed on v3 and
  the change does not touch them.

- 2026-11-13 (wording only, before any run on fair_test; a review of the draft): Foul Play's time described
  as per batch of sampled worlds (4 on 4 processes, 8 early in a game) in C1 and C4, not per world;
  the script that asserts Metamon's flash kernel named as our wrapper
  (local_scripts/evaluate_seq.py in the Metamon checkout). Nothing in the runs changes.

- 2026-11-13 (the user): the reference's single GPU tree keeps its batch granularity (about 1,611
  iterations per decision at a nominal 1,600) so that its results stay comparable with every earlier
  GPU result; the actual iterations of every arm are reported. Only the determinized arms (C6, E5)
  were made exact per tree (paper-protocol-v5).

- 2026-11-13 (the user, before any run on fair_test): **C6's and E5's budgets exact per tree.**
  Each determinized tree stops at exactly iterations / trees (C6: 32 x 50, E5: 8 x 200) --
  `BatchSearch(limit=...)`, the batcher's `exact` searches; the reference's single tree unchanged
  (bit-identical; it ends at ~1,611 of 1,600 by the same 8-leaf granularity, left as it is).
  Tag `paper-protocol-v5` (088c2892); the queue's code guard and the acceptance's configuration
  step on v5 (its other steps passed on v3; v5 changes only the determinized path). Measured on the
  smoke run's replays (20 decisions; median / mean per decision):

  | scheme | iterations | network evaluations |
  |---|---|---|
  | reference, 1 tree x 1,600 | 1,609.5 / 1,611.2 | 3,280 / 2,868 |
  | C6 32 x 50, before | 1,956 / 1,970 | 3,952 / 3,577 |
  | C6 32 x 50, exact | 1,600 / 1,600 | 3,264 / 2,948 |
  | E5 8 x 200, before | 1,701.5 / 1,710 | 3,401 / 2,991 |
  | E5 8 x 200, exact | 1,600 / 1,600 | 3,216 / 2,824 |

  The network evaluations still differ (terminal leaves, cache hits): measured and reported with
  C6, not equalized (C6's 200 decisions: `scripts/c6_budget.py`).

- 2026-11-13 (the protocol's implementation, before any run on fair_test):
  - **Tags.** `paper-protocol-v1` (2cf7ea47) never accepted (its acceptance check read a one-pair
    score as missing); `-v2` (e4cdefca) the cut-short listing with a hang flag (no decision of either
    side for 10 min before a cut-short end), the game's wall clock logged; `-v3` (0c464235) the
    user's decisions below, every hold released; `-v4` (8dcee4ae) the ladder yield (waits only,
    scoring unchanged). The acceptance on fair_nov2000: gate, both infrastructure replays and the three
    forced agent failures passed on v3; its per-run configuration step was paused by the ladder
    window and completes on v4 between rounds (result in the next entry).
  - **The GPU bots' moves-left term** is set per side (`ALPHA_ML_A/_B` in paper_runs.json's "gpu"
    layer): the batched bots do not read `ALPHA_ML`, so the issues' earlier commands would have run
    the GPU reference without it. The resolved batcher settings are logged per lane.
  - **Foul Play's statistics**: the cache refreshed to 2026-10 (gen9ou-0 chaos), sha256
    b077ff170ed3799ab2a744efab82ffd0a670c2866f810ae916d75b7d51b904dd (2026-09's was 32a96239...); the
    smoke pair that crashed on 2026-09's (Roaring Moon) replayed: both games natural.
  - **Metamon's attention**: flash_attn 2.8.3+cu130torch2.14 (cp310, manylinux), the prebuilt wheel
    https://github.com/mjun0812/flash-attention-prebuild-wheels/releases/download/v0.10.0/flash_attn-2.8.3%2Bcu130torch2.14-cp310-cp310-manylinux_2_24_x86_64.manylinux_2_28_x86_64.whl,
    sha256 df988d420ebe7eece55dfcc637d8e53ec5b98734359f2cd25e7a2c38505a80ec, installed in Metamon's
    own venv (a dry run first: nothing else changed); C2, C3 and E2-Metamon pass `--attention flash`
    (our wrapper local_scripts/evaluate_seq.py in the Metamon checkout, not Metamon's own script,
    asserts the real kernel; the stand-in is never applied) and record
    it in their versions. Kakuna with flash vs the stand-in at the same 121 decisions of 4 games:
    max |dp| 0.0071, mean 0.00017, the same argmax at every decision. The historical fair1000
    Metamon number ran with the pure-PyTorch attention stand-in.
  - **C6's budget accounting**: every batched decision logs its iterations, network evaluations
    (the rows the search sent to the GPU) and wall clock, both schemes, all of C6's games; the
    offline paired measurement on 200 decisions rebuilt from C6's replays: `scripts/c6_budget.py`
    (C6 runs with `--replays`). **Found in the smoke test (to decide before C6 runs)**: the
    determinized scheme does more search than the reference -- 32 trees x 50 iterations end at ~1,950
    iterations and ~3,910 network evaluations per decision against the reference's ~1,612 / ~3,280
    (+21%; each small tree overshoots its 50 by the batcher's 8-leaf granularity; the same offline);
    E5's 8 x 200 at ~1,697 (+5%). "Equal iterations" holds only nominally.
  - **E3**: its play runs are queued (A the set model, B the belief without it); the per-decision
    coverage records are an offline analysis of the runs' replays, not built yet.
  - **Silent hangs**: a hang without an exception or the timer ends at the wall-clock cap as a
    protocol draw; every cut-short game is listed for the manual check with where to look, and
    flagged when no decision was made for 10 min before its end.
  - **The data-split table** (code repository, doc/evaluation.md): fair1000 also overlaps the
    network's human training data (v6arch-pp-v75 trained the HF dump whole: 922 of its 992 games),
    not only the set model's (928).

- 2026-11-14 00:24 UTC (the user, 2026-11-13): the pre-registered ladder window added (section
  above), before its first game.

- 2026-11-13 (the user, before any run on fair_test):
  - **Foul Play's statistics month: 2026-10** (gen9ou-0 chaos), the month Foul Play itself loads
    when run now (the previous month). The cache built 2026-10-05 held 2026-09, which lacks Roaring
    Moon (back in OU since the 2026-11 tiers) and crashed Foul Play against it. The cache is
    refreshed once, its file hash recorded in every Foul Play run's versions, and frozen for all
    runs. The historical fair1000 run (205 games) used 2026-09.
  - **Metamon's attention**: try the third-party prebuilt flash_attn wheel matching Metamon's
    torch 2.14 / CUDA 13 (mjun0812/flash-attention-prebuild-wheels; no official wheel matches, no
    nvcc on the machine), installed in Metamon's own environment only. If Kakuna runs with it, C2,
    C3 and E2-Metamon use it, and its action distributions are compared with the pure-PyTorch
    stand-in on about 50 logged positions (reported, to qualify the historical runs). If the wheel
    does not work, the question comes back to the user (a self-built kernel or the stand-in).
  - **E4's open settings**: the lead item -- A searches the lead for 1 s on the CPU (as C1),
    B uses the rule's lead; the leaf item -- the network vs the handcrafted leaf at 1 s x 4 on both
    sides, the rule's lead on both; the budget curve -- each step (400, 6,400, 25,600 iterations)
    against the reference at 1,600 iterations.

- 2026-11-13 (the user, before any run): C9 added -- r2-gen1-spall vs v6arch-pp-v75 on fair_test,
  300 pairs, 1,600 iterations, the reference configuration on both sides except the network
  (the original +46 run differs: forum2025 + fair1000, stopped at 1,009 pairs).

- 2026-11-13 (sixth review, an independent agent, before any run): the lead per experiment
  family stated; `ALPHA_GAME_TIMEOUT=7200` explicit in every command; the protocol code tagged
  before the acceptance run; the fallback / failure boundary and the outside agents'
  unobservable fallbacks; protocol-draw sensitivity; the "no gain detected" template; outside
  agents' settings among the versions; C4 renamed (time per world, measured latency); E4's
  25,600 step on 100 pairs; the stopped runs disclosed, Foul Play's fair1000 run not resumed.

- 2026-11-13 (fifth review, before any run): the fallback sensitivity leaves out whole pairs; the
  pairs fixed in advance, excluded ones not replaced, the effective count reported.

- 2026-11-13 (fourth review, before any run on fair_test): fallbacks scored by the actual
  result (rate and sensitivity reported), agent failures defined by the hard decision limit, not
  the search budget; logging / resume and protocol acceptance made gates; repeats wording
  "source team instance"; internal vs public records.

- 2026-11-13 (third review, before any run on fair_test): C5's policy made a true argmax with 32
  worlds stated; C6 changed to the same world count (32 trees x 50 iterations) to isolate shared
  statistics, Foul Play's 8 x 200 moved to E5; failures classified (agent failures lost, protocol
  draws apart, a 7,200 s cap for all); sampling, CI method, decision rule and versions added; the
  oracle defined.

- 2026-11-13 (the user, before any run on fair_test): **the paper is a study; new exploratory
  experiments E6, E7, E8, L1 and E3 extended.** All are exploratory (reported as such, the common
  rules and the "no gain detected" template apply), each with its reading fixed here.
  **Revised after an independent review, before any run (2026-11-13; the user approved the
  review's redesign).** The first version of this entry is commit cc25c6c of this file. Why: its
  600-pair search runs (±18 Elo per arm, ±25 for a difference of two) could not resolve the effects
  E6a, E6c and E7 ask about (the whole second round gained +12); the small effects are now read
  offline (KL differences to about ±0.001 on 7,500 held-out positions) and by policy-only play
  (1,000 pairs in about 10-15 min), the search arms kept as checks. E7's Cochran's Q on shared
  pairs became a pair x model two-way analysis with the between-seed SD τ; its reading "the
  plateau starts after round one" was removed (a null at ±10 Elo cannot show it). E6b's endpoints
  went to 1,200 pairs to resolve the ~30 Elo shrink the existing gains predict. E6a got a
  steps-matched arm and E6c a steps control (the steps moved with the data size and the human
  share). E8's primary readout moved to E1's decision sets (no γ tuned on fair_test). E3-usage got
  a forum2025 arm to bound the fill bias. L1's encounter trend is limited to opponents with ≥ 5
  games and read descriptively.
  - **The pool for E6 and E7: fair_nov2000** (games 2026-11-05 .. 11-09), not fair_test and not
    fair_confirm; search arms on pairs 0..599 (both sides >= 1500), E6b's two endpoints on pairs
    0..1,199, policy-only play on pairs 0..999; the same pairs for every run of a kind, so
    differences between runs are paired over pairs. Pairs 600+ include sides rated 1,300-1,499
    (856 of the first 1,200 pairs have both sides >= 1500, 833 of the first 1,000), and pairs are
    not all distinct games (pairs 0..599 come from 400 games, 0..999 from 660, 0..1,199 from 825):
    the CI is over pairs (the common rule), a CI clustered by game reported as a check. Why this
    pool (dates checked against the code repository's evaluation.md, "Data splits"):
    - none of its games was seen by the networks' human data (HF dump to 2026-10-05, Metamon
      replays trained to 2026-04-23), by self-play's team source (real games to 2026-10-05, fair
      pools' games excluded), by the set model (replays before 2026-11-05) or by the base belief
      (replays 2026-07-06 .. 10-04);
    - the 2026-11-11 belief rebuild read them for 38 species' archetypes; both arms of every run
      share the belief, so it cancels within a comparison;
    - the pool was used before for the set model's and LCB's A/Bs (LCB's adoption read its first
      600 pairs, so the reference configuration was partly chosen on it; both arms share it), and
      the team-selection card holds 37 / 49 of its games (our ladder teams play no part here);
      these diagnostics choose nothing for deployment, so reusing it selects nothing.
  - **Rounds, named**: round 1 = r2-gen0a3 from v6arch-pp-v75 (gen 0's 127,959 games, 50% human
    data, seed 0, 8,473 steps); round 2 = r2-gen1-spall from r2-gen0a3 (gen 0's and gen 1's
    427,959 games, no human data, **seed 1**, 14,210 steps, 37.5 min). Every search evaluation is
    the reference configuration on both sides (32 worlds, the moves-left term per side, LCB, the set
    model, the rule's lead, rating input unknown), 1,600 iterations, `ALPHA_MODEL_A/_B` the only
    difference unless stated. **Policy-only play** is C5's B on both sides (`p_ma` / `p_mb`: the
    mean prior over 32 worlds of the same belief, a true argmax, rating unknown, the rule's lead).
    The original +12 ran without LCB and the set model; E6 / E7 do not re-test it, they ask other
    questions.
  - **The offline fit** (code repository, scripts/diag_fit.py): the reanalyse test's 7,500
    held-out gen 1 positions (doc/results.md "Reanalyse", 2026-11-05: 4,128 games, every one in
    train_pv's self-play validation split, `game % 1000 < 50`, so outside every fine-tune's
    training rows, the E6a subsets included), each with its stored target (gen 1's search), the
    re-searches by r2-gen0a3 at 1,600 and 6,400 iterations and the game's result. Per network:
    KL(stored target ‖ prior), top-1 agreement, KL to the 1,600 and 6,400 re-searches, value BCE,
    KL(r2-gen0a3 ‖ prior) (policy change); differences paired over positions with 95% CIs (a CI
    clustered by game as a check). Human CE and value ECE from each training's last validation (the
    fixed human validation set; aggregates, no CI). Checked: r2-gen0a3's KL to the 1,600 / 6,400
    re-searches 0.2491 / 0.3925 by this path, 0.249 / 0.392 in results.md.
  - **Fine-tunes** (no new self-play games; the training data are never copied: every arm reads
    the existing r2-sp0 / r2-sp1 shards through train_pv's filters). Each reports its seed, rows
    (kept positions, policy targets), passes, steps, LR, wall time and a data hash (the shards'
    names and sizes with the filter), from its own log. All: r2-gen1-spall's flags (LR 4e-4,
    batch 4,096, warmup 0.2, 50 positions per game, value targets once, `--sp-stream`), only the
    listed differences:

    | arm | run | init | self-play data (`--selfplay`) | human share | passes | steps (expected) | seed |
    |---|---|---|---|---|---|---|---|
    | E7-r2 seeds | diag-e7r2-s2, -s3, -s4 | r2-gen0a3 | r2-sp1, r2-sp0 | 0% | 3 | 14,210 | 2, 3, 4 |
    | E6a 25% | diag-e6a-25 | r2-gen0a3 | r2-sp1:0.25, r2-sp0:0.25 | 0% | 3 | ~3,550 | 1 |
    | E6a 50% | diag-e6a-50 | r2-gen0a3 | r2-sp1:0.5, r2-sp0:0.5 | 0% | 3 | ~7,100 | 1 |
    | E6a 50% steps-matched | diag-e6a-50s | r2-gen0a3 | r2-sp1:0.5, r2-sp0:0.5 | 0% | 6 | ~14,210 | 1 |
    | E6c 0% steps control | diag-e6c-0s | r2-gen0a3 | r2-sp1, r2-sp0 | 0% | 6 | ~28,420 (r2-gen1a2: 28,381) | 1 |
    | E6c 25% | diag-e6c-h25 | r2-gen0a3 | r2-sp1, r2-sp0 | 25% (`--sp-frac 0.75`) | 3 | ~18,900 | 1 |
    | E7-r1 seeds | diag-e7r1-s1, -s2, -s3 | v6arch-pp-v75 | r2-sp0 | 50% | 3 | 8,473 | 1, 2, 3 |

    `--sp-stream` needs whole passes, so the steps controls run 6 passes (the policy targets seen 6
    times, the value targets once, as the recipe's value schedule does); their actual steps are
    reported. **What the seed controls** (train_pv.py): which 50 positions of a longer game are
    kept, the order of chunks and rows in each pass and the pass each value target goes to, the
    human batches' draws (E6c, E7-r1) and the rating-input dropout masks. Not the initialization:
    every arm warm-starts from its parent's exported weights with no new heads. Not the subsets: E6a's
    are fixed by the game-id hash (`(game // 1000) % 1000 < 250 / 500`; nested, the 25% inside
    the 50%; independent of the validation digits), not by a seed as the first version said.
    **The subsets' composition** (training games; each set's 5% validation games excluded): 25%:
    30,161 gen 0 + 71,154 gen 1 = 101,315; 50%: 60,851 + 142,797 = 203,648; 100%: 121,471 +
    285,015 = 406,486 (gen 0 a 30% share in each).
  - **E7-r2, training seeds, round 2** (priority 1; about 7.5 GPU hours). r2-gen1-spall and three
    new seeds of its recipe (seeds 2, 3, 4), each vs r2-gen0a3: the offline fit, policy-only play
    (pairs 0..999) and search (pairs 0..599, the same for all four).
    - Estimates: the pooled gain (per pair, the mean of the four models' scores; CI over pairs,
      about ±10 Elo assuming ρ ≤ 0.05; the ICC from the 600 x 4 table reported); the seed effect
      by a pair x model two-way analysis (F on 3 and 1,797 df; a within-pair permutation of the
      model labels as a check) with the between-seed SD τ and its CI. A spread below about 15 Elo
      is not detectable (the F test's power is 0.55 at τ = 15 Elo, 0.72 at 20).
    - Reading, fixed now: the pooled lower bound above 50%: the second round gains under its
      recipe, averaged over trainings; "robust to the training seed" only if τ's upper bound is
      below the pooled gain. If the pooled interval contains 50%: the "no gain detected" template,
      and "+12 [+2, +21] is not confirmed at ±10 Elo" -- never "the plateau starts after round
      one". A significant seed effect: single-run comparisons of expert-iteration steps are
      unreliable at this scale, reported alongside. The offline and policy-only readouts give the
      same estimates (pooled, spread) on their own scales, reported beside the search's.
    - The deployed network stays r2-gen1-spall in every case; no seed replaces it.
  - **E6b, the improvement operator's margin per generation** (priority 2; ~4 GPU hours). Each
    network's search (1,600 iterations) vs its own policy (C5's B), rating unknown on both sides:
    v6arch-pp-v75 and r2-gen1-spall on pairs 0..1,199, r2-gen0a3 on pairs 0..599. Reported: the
    three margins with CIs; last − first (r2-gen1-spall's margin minus v6arch-pp-v75's, paired
    over the 1,200 pairs) against the **registered prediction of a ~30 Elo shrink** (from the
    existing gains: the policy gained +38 / +26 per round, the search +20 / +12). An interval below
    0 = a shrink detected (whether −30 lies inside it is reported); an interval containing 0 = "no
    shrink detected" by the template. Confounds stated: the value head moves too (the margin is
    the search's gain over its own network's policy, not the search's strength), and v6arch-pp-v75's
    policy is held at "unknown" (it was stronger at 1800 / 1800 in an earlier test).
  - **E6a, data quantity** (priority 3; ~2.5 GPU hours). 25%, 50%, 50% steps-matched and 100%
    (= E7-r2's four models). The offline fit and the policy-only curve (1,000 pairs vs r2-gen0a3)
    are primary: both still rising from 50% to 100% = not saturated on the data under this recipe;
    both flat = saturated (search strength unresolved either way); otherwise reported as it is.
    "Rising" = the 100% point (the four seeds' mean) above the 50% point with the 95% interval
    excluding 0 and the step larger than the four seeds' own range on that readout; "flat" = the
    interval contains 0. The steps-matched arm separates data from steps. The search arm (600
    pairs, the 50% model only) is a check against a large loss: "The search-play curve at 600
    pairs can show only a step larger than about 25 Elo between adjacent points, larger than the
    whole round's gain."
  - **E6c, the human-data share** (priority 4; ~4 GPU hours). 0% (r2-gen1-spall), 0% at 28,381
    steps (the steps control: r2-gen1a2's step count without human data), 25% and 50% (r2-gen1a2:
    all 427,959 games, 50% human, 28,381 steps, seed 1; only a 120-pair promotion test so far).
    Readouts: offline human CE / ECE against self-play KL (the trade-off), policy-only play (1,000
    pairs vs r2-gen0a3), and r2-gen1a2's search arm (600 pairs vs r2-gen0a3). One seed per point:
    a trend is read at most as "consistent with" a human-share effect, and a step within E7-r2's
    seed spread on that readout is not attributed to the share.
  - **E7-r1, training seeds, round 1** (priority 5; 1.7 GPU hours, +5.6 for search). Three more
    seeds of r2-gen0a3's recipe (seeds 1, 2, 3; 127,959 gen 0 games, 50% human, from
    v6arch-pp-v75); with r2-gen0a3 four models, each vs v6arch-pp-v75: the offline fit and
    policy-only play (pairs 0..999), read as E7-r2 on those two readouts; search (pairs 0..599)
    only if time remains. (r2-gen0a3 was attempt 3 of the loop; attempts 1 and 2 had less data, so
    they are not seeds.)
  - **E6d, deeper targets** (priority 6, cut first). The reanalyse test extended (more positions,
    or 32 worlds instead of one world's state, positions possibly from gen 2's untrained games).
    Cost: the 2026-11-05 run searched 157,500 positions at 1,600 and 6,400 iterations in about 4 h
    (file times), trained in minutes, then a 420-pair policy comparison; 6+ GPU hours. Its design,
    cost and reading are fixed in a dated entry before it runs.
  - **E3 extended: the belief and world curves** (fair_test, 300 pairs each, the rule's lead).
    What E3 already has: E3-w8 (set model vs base belief, both at 8 worlds) and E3-w32 (the same
    at 32: the reference vs the base belief); C7 is the oracle against the reference. Added, in
    fair_test priority order after the registered queue:
    1. `E3-usage` (2 GPU hours): a usage-only belief vs the reference, on fair_test's 300 pairs
       and on forum2025's first 300 pairs (real teams, no fill). Each opposing Pokémon's
       unrevealed moves, item, ability and Tera type drawn from Smogon's marginals for the species
       (the run-time month, 2026-10), consistent with the revealed parts; the most common spread;
       no team prior, archetypes, in-battle update or set model. This belief is not built yet: a
       default-off switch, its exact definition and commit recorded in a dated entry before it
       runs. Threat: fair_test's unrevealed parts are filled from Smogon usage x (1 - reveal rate),
       so this arm's belief sits closer to the pool's fill than to real teams; the forum2025 −
       fair_test gap is reported as the fill bias's size. Read by the template.
    2. `E3-n4-6400` (4 GPU hours): the reference at 4 worlds vs at 32, 6,400 iterations on both
       sides -- where the development signal is (results.md "4 belief worlds against 32";
       r2-gen0a3, forum2025: −35 [−60, −10] at 6,400, stopped at 288 of 420 pairs by decision;
       −4 [−25, +17] at 1,600). 300 pairs: power about 0.78 for a 35 Elo loss. Template.
    3. `E3-n4`, `E3-n8` (2 GPU hours): 4 and 8 vs 32 worlds at 1,600 iterations (a decision's
       iterations shared by its worlds): curve points, expected nulls, read as "consistent with".
    4. E8 (below).
    5. `E3-n8-6400` (4 GPU hours): 8 vs 32 at 6,400; cut first.
    The conclusion about hedging stays at most "consistent with".
  - **E8, regret matching at the root** (1 GPU hour if played). The switch exists (9c8feddf,
    2026-10-31, default off): both sides' root actions drawn from RM+'s strategy mixed with the
    priors at γ = 0.1 (the value its matrix-game unit tests use; **not tuned**), regrets updated
    from each sampled value; below the root, decoupled PUCT as before. Batched GPU search only
    (`bsearch.rs`; `ALPHA_ROOT_RM_A/_B` on `g_ma` / `g_mb`). The final choice stays pure (LCB over
    the root's visits, which now follow RM+'s draws); the average strategy is accumulated, not
    played. So E8 tests regret-matching root selection, not playing an equilibrium mix.
    - Primary (CPU, no games): on E1's decision sets (311 ladder decisions, 260 Metamon decisions)
      the log score of the opponent's actual action under the root's opponent statistics with RM+
      vs with PUCT, the difference paired over decisions with a CI (clustered by game).
    - Play (only if fair_test has slack, after E3-n4/n8): the reference with
      `ALPHA_ROOT_RM_A=0.1` vs the reference, 300 pairs, 1,600 iterations, read by the template.
      No second γ on fair_test: a tuned value would need fair_confirm.
  - **L1, the ladder (no games; any time).** Win rate by opponent rating band (≥ 1700, ≥ 1800);
    first vs repeat encounters; the win rate by encounter number only for opponents with ≥ 5
    games (substitute ids); for the account's history and for the pre-registered window
    separately (the window's row at its end, nothing in the window changes). Counts with Wilson
    95% intervals; descriptive. No causal reading of the encounter trend: who rematches is
    self-selected, and the opponent-history feature learns from repeats.
  - **Sample sizes and why** (planning SD per pair 0.32, from four runs, not re-estimated; the
    pair-common share of variance ρ ≤ 0.05; Elo near 50% = 695 x points).
    - *Precision of each arm, stated in advance (95% half-widths):* a 600-pair arm ±2.6 points
      (±18 Elo); a difference of two 600-pair arms ±25 Elo; 300 pairs (fair_test) ±25 Elo; a
      1,000-pair policy-only arm ±14 Elo, a difference of two ±19.5, the 50% arm against the four
      seeds' pooled 100% ±16; E7's pooled gain (4 x 600) about ±10 Elo; a 1,200-pair E6b endpoint
      ±13 Elo, last − first ±18; the offline KL differences about ±0.001 (the round's own offline
      step, r2-gen0a3 -> r2-gen1-spall: KL to the stored target −0.027).
    - *The smallest effect that would change each entry's reading, and the pairs it would need
      (80% power, two-sided 5%):* E7-r2: the +12 itself -- power 0.69 at 600 pairs x 4 models,
      80% at about 775; a seed spread τ of 10 Elo -- power 0.32 at 600 pairs per model, 0.64 at
      1,800. E6b: the predicted 30 Elo shrink -- power 0.91 at 1,200 pairs per endpoint; a 20 Elo
      shrink would need about 1,940. E6a / E6c: a 10 Elo policy-only step -- power 0.24 at 1,000
      pairs, about 5,000 needed; offline, a KL step of about 0.003. E3-n4-6400: the dev −35 --
      power 0.78 at 300 pairs.
    - *Why search arms are 600-1,200 pairs and not 2,000:* 2,000 search pairs cost one GPU night
      (a 600-pair run took about 1.4 h), and the effects these entries hinge on (a few Elo between
      seeds or data sizes) would still not be resolved by search play; the readouts that resolve
      them are offline (minutes) and policy-only (about 10-15 min per 1,000 pairs). The search arms
      are checks against large losses and the pooled E7 estimate; E6b's endpoints get 1,200 because
      its predicted effect (30 Elo) is the one a search-play size can reach.
  - **Multiplicity**: the exploratory block's intervals are uncorrected; any statement across E6 /
    E7 arms uses Holm; every arm appears in Figure 4.
  - **Budget**: about 20 GPU hours on fair_nov2000 for E7-r2, E6b, E6a, E6c and E7-r1's offline
    and policy-only parts (+5.6 for E7-r1's search, 6+ for E6d); on fair_test after the registered
    queue: E3-usage 2, E3-n4-6400 4, E3-n4 / E3-n8 2, E8 1, E3-n8-6400 4. The ladder and
    fair_test's registered runs take precedence (schedule above).
  - New IDs: E6a, E6b, E6c, E6d, E7-r2, E7-r1, E8, L1; E3-usage, E3-n4, E3-n8, E3-n4-6400,
    E3-n8-6400. Their issues: #80 (E7-r2), #81 (E6b), #82 (E6a), #83 (E6c), #84 (E7-r1), #85 (E6d),
    #86 (E3-ext), #87 (E8), #88 (L1); the to-do line at the top links them.

- 2026-11-14 (the user, before any run of these; E7-r2 was running, no E6 result seen):
  **the diagnostics re-prioritized on an independent review's advice.** The review's points: two
  rounds of expert iteration are two points, not a curve; a 742k-parameter network leaves
  "the network is too small" as an open explanation of the small second-round gain; E6b at one
  budget cannot say whether a deeper search keeps a margin the policy does not absorb. Budget moved
  from breadth (E6c, E7-r1, E6d, E8's play) to those three questions.
  - **Cut, registered and not run** (reported as such, with this reason: "budget moved to E6b's
    budget axis, E10 and E9 on an independent review's advice"): E6c (#83), E7-r1 (#84), E6d
    (#85), and E8's play arm on fair_test (#87). E8's primary readout (CPU, E1's decision sets)
    stays. E6a stays as registered. E6a's offline fit now covers its own models only (the
    combined E6a / E6c fit job became E6a's).
  - **Holm's family** (the exploratory block's statements across entries): E7-r2, E6b, E6a,
    E6b-budget, E10 and E9 -- every arm's p of 50%, every contrast's p, E7-r2's pooled p and its
    seed F test's p (diag_analysis.py, entry `holm`). An interim Holm is computed when the first
    five are in and the final one after E9; only the final is quoted across entries.
  - **E6b-budget, the operator's margin at other budgets** (#92; priority 4, after E6a; ~11 GPU
    hours, estimated). E6b's design unchanged but for the search's iterations: each of
    v6arch-pp-v75, r2-gen0a3 and r2-gen1-spall, its search vs its own policy (C5's B), at **400
    iterations on pairs 0..1,199** and at **6,400 iterations on pairs 0..599** of fair_nov2000
    (`ALPHA_SEARCH_ITERATIONS` per job; the policy side does not search). Readouts: the six margins
    with CIs; per budget the contrasts last − first, round 1, round 2 (paired over the budget's
    pairs), beside E6b's at 1,600. Reading, fixed now: the shrink read per budget exactly as E6b's
    (an interval below 0 = a shrink detected; containing 0 = "no shrink detected"); whether the
    shrink is smaller at 6,400 than at 1,600 is **descriptive** (the two contrasts and their
    difference shown, no test: the 6,400 contrast is on 600 pairs, ±25 Elo, and the comparison
    across budgets is not paired by design). Precision: a 400-iteration arm ±13 Elo, its last −
    first ±18; a 6,400-iteration arm ±18, its last − first ±25 (power about 0.65 for a 30 Elo
    shrink). Confounds as E6b's; also the moves-left term and LCB were tuned at 1,600.
  - **E10, network capacity** (#93; priority 5; ~12.5 GPU hours, estimated). train_pv's `large`
    size, d_model 192, 4 layers, 6 heads, SwiGLU with **d_ff 384** (the preset's width; the
    medium network runs SwiGLU at d_ff 171): **1,975,592 parameters against 741,866 (2.66x), the
    trunk 1,483,264 against 397,506 (3.7x)**. Through the same recipe chain, every hyperparameter
    unchanged, no tuning:
    1. a 300-step smoke run of the SL recipe (GPU memory at batch 4,096 on the 12 GB card and the
       step time; not reported as a result). If it fails, E10 is reported as not run: the batch is
       not changed (that would change the recipe);
    2. SL from scratch: v6arch-pp-v75's recorded flags (6 epochs, LR 2e-3, warmup 0.02, the best
       checkpoint exported; checked against train_pv's parser), seed 0 -> `diag-e10-sl`;
    3. EI-1's fine-tune (r2-gen0a3's: gen 0's games, 50% human data, 8,473 steps, LR 4e-4, the
       last checkpoint), seed 0 -> `diag-e10-ei1`;
    4. EI-2's fine-tune (r2-gen1-spall's: gens 0 and 1, no human data, 3 passes), seed 1 ->
       `diag-e10-ei2`.
    Readouts: (a) the offline fit (the 7,500 held-out positions, the metrics of the 2026-11-13
    entry) of all three large networks beside the medium chain, differences paired over positions:
    large SL − SL, large EI-1 − EI-1, large EI-2 − EI-2; human CE and value ECE from the last
    validation; (b) policy-only play, large EI-2 vs r2-gen1-spall, pairs 0..999 (±14 Elo); (c)
    search, the same two, 1,600 iterations both, pairs 0..599 (±18 Elo), and the wall clock of a
    1,600-iteration search for each network (200 decisions from (c)'s replays, one search at a time
    on an idle GPU, as C6's accounting does); a slower large network is compared at equal
    iterations only, its time cost stated. **Reading, fixed now**: "capacity was limiting" only if
    large EI-2's KL to the stored targets is lower than r2-gen1-spall's by more than the second
    round's own offline step (0.027) **and** (b) or (c) has its lower bound above 50%; "the limit
    is not capacity at this size" if the large-EI-2 − EI-2 KL interval lies within ±0.009 (a third
    of a round's step) and (b) and (c) contain 50%; otherwise reported as it is, by the template.
    Value overfitting (seen in Large network G, results.md 2026-10-11: 2.3x compute, the value
    overfit, a 400-pair match 49.8% ± 2.9% on the old lineage) is reported as found. Prior
    evidence stated with the result: G is the only earlier capacity test, on another lineage.
  - **E9, a third round, for report only** (#90; priority 6; ~6 GPU hours of games, ~2.5 h of
    conversion (CPU), ~7 GPU hours of training and evaluation, estimated). The deployed network
    stays r2-gen1-spall whatever E9 shows (the user, 2026-11-13).
    - Games: gen 2 (r2-gen1-spall's self-play, round 2's settings: 1,600 / 400 iterations, a
      quarter full searches, 16 worlds in the fast ones) grown from 32,666 games to **128,000**
      (round 1's promoted size): 78,000 more team pairs drawn as the loop does (seed 52,000,
      appended to the 50,000 drawn on 2026-11-08), then the missing games played, at night only,
      outside the queue (`selfplay.py teams / run / convert`, not `iterate`: no automatic training,
      promotion test or change of the current network). The 32,666 games played on 2026-11-08 ..
      11-09 are kept; the code of each part is recorded (a moving code base, stated).
    - Training: from r2-gen1-spall, its recipe (train_flags, 3 passes, seed 1), on **rounds 2 and
      3** (r2-sp1's ~300,000 + r2-sp2's ~128,000 games, no human data) -> `diag-e9-r3`. Why this
      data: the same volume as round 2's (r2-sp0 + r2-sp1, 427,959 games), so the same number of
      steps (~14,210); the round then differs from round 2 in the data's source (a newer network's
      games replace the oldest round's), not in its size. Fixed before the games are played.
    - Evaluation: `diag-e9-r3` vs r2-gen1-spall, **2,000 search pairs** (pairs 0..1,999 of
      fair_nov2000, 1,600 iterations, the reference configuration, about ±10 Elo); policy-only on
      pairs 0..999 (±14); the offline fit (the same 7,500 gen 1 positions: a fixed yardstick, not
      round 3's own targets).
    - Reading (issue #90), fixed now: the search interval's lower bound above 0 Elo = round 3 still
      gains at round 1's data volume; an interval containing 0 = "no gain detected at that volume"
      by the template. It replaces §6.3's "no third round trained"; it does not re-open the choice
      of the deployed network.
  - **Order and budget**: E7-r2 -> E6b -> E6a -> E6b-budget -> E10 -> E9 on GPU nights
    (fair_nov2000; the queue's rules unchanged; E9's training waits for the converted games,
    `data/train/r2-sp2/convert.json`). Removed: about 18 GPU hours (E6c ~4, E7-r1 ~7.3 with its
    search, E6d 6+, E8's play ~1); added: about 37 (E6b-budget ~11, E10 ~12.5, E9 ~13 with its
    games). Expected end: about 6 GPU nights from 2026-11-14, before fair_test (~11-25); once
    fair_test's registered queue runs it goes first (a diagnostic already running finishes).
  - Code: scripts/diag_queue.py (a from-scratch flag set `sl_flags`, per-job `extra` flags,
    `needs_path`; tests), scripts/diag_runs.json. No guarded file changed (paper-protocol-v6).
  - New IDs: E6b-budget (#92), E10 (#93), E9 (#90).

- 2026-11-14 (the user, before any run on fair_test or fair_confirm; an independent review's point
  on precision): **replicates per pair, a wording rule for small effects, fair_confirm pooled for
  C6-C9, and C11 (C6 at 6,400 iterations)**. Issues #94 (C11), #95 (fair_confirm, fair_confirm2).
  - **Why**: 300 pairs give about ±27 Elo, while the effects C6 and C8 may have are of the size of
    the development gains (+12 to +20). Most of a pair's variance is the games' own chance, not the
    pair: on the same 300 pairs of the earlier Foul Play pool, the pair scores of seven of our
    networks (seven runs, each vs Foul Play at 200 ms x 1) covary by on average about 6% of the
    pair variance (pairwise −3% to +15%), and two Kakuna runs on the same 300 pairs by 9% (the
    analysis script kept with the code repository's evaluation notes). A cross-model covariance
    shows only the part of the pair effect that the models share, so the share for one comparison
    played twice may be higher; the plan below assumes up to 20%.
  - **Replicates** (k = the number of times each pair is played, each time both games, sides
    swapped, with fresh randomness): **k = 4 for C6, C7, C8, C9; k = 2 for C5 and C10; k = 1 for
    C1-C4** (their expected effects are large, and the 7 s runs are the costliest). The replicates
    are independent games: Showdown seeds each battle from its own cryptographic generator when no
    seed is given (vendor/pokemon-showdown/sim/prng.ts); our bots draw their search seeds from
    Python's unseeded global generator (src/alpha_poke/eval/bots.py); the policy-only player's
    worlds are keyed by the battle's tag, unique per game. Only what is deterministic in the
    agents repeats (the rule's lead from the same two teams, often the first turns): that is part
    of the pair's effect, not a copy of a game. Each replicate is a run of its own,
    `<id>-r<i>` in scripts/paper_runs.json, the same configuration on the same pairs.
  - **Estimate and interval with replicates**: the unit of inference stays the pair (for pooled
    pools, the (pool, pair)); a pair's score = the mean of its scores over the replicates that
    scored it (each replicate harvested by the common rules; a pair excluded in one replicate keeps
    the others, a pair scored in none is left out and counted); the estimate = the mean over pairs,
    its 95% interval the normal approximation over pairs with the pair bootstrap as a check -- the
    common rules' method applied to the pair means (scripts/paper_results.py `pooled`, `--group`).
    The between-pair share ρ = s_b² / (s_b² + s_w²) from the pairs scored in every replicate (s_w²
    the mean within-pair variance over replicates, s_b² = var(pair means) − s_w²/k, at least 0) is
    reported with each such comparison. Expected precision (pair SD 0.335, ρ 0.06-0.20): 300 pairs
    with k = 4 about ±15-17 Elo, k = 2 about ±20; 600 pairs (with fair_confirm) with k = 4 about
    ±11-12.
  - **The replicate check** (before reading any replicated comparison): the share of games (pair,
    game) whose coarse signature -- turns, result, both sides' decision counts, both leads --
    equals another replicate's of the same pair and game. Identical games share a signature, so
    the share bounds the share of identical games from above. Above 1%: stop, compare those games'
    replays (every replicated run keeps its replays: `--replays` added to C5 and C7-C9, logging
    only, as C6 already did) and find the cause before any result is read.
  - **Wording rule for small effects** (every confirmatory comparison and the exploratory
    templates; it refines "No gain detected" above, nothing else changes): a component is said to
    "buy little" or to have "no material effect" only if the 95% upper bound of its effect is
    below **20 Elo** (about 2.9 points near 50%); otherwise an interval containing 0 reads "no
    difference detected; effects above <the bound> excluded". 20 Elo is about the smallest gain
    the paper discusses as a gain (round 2's +12 [+2, +21], the set model's +2 [−12, +15]). No
    equivalence test is claimed beyond this rule.
  - **fair_confirm pooled for C6-C9**: fair_confirm (registered 2026-11-13 as the second disjoint
    pool: later games, the same rules, 300 pairs) is played for C6, C7, C8, C9 with the same k = 4.
    The **registered primary estimate of these four = fair_test and fair_confirm pooled (600
    pairs)**, by the rule above; fair_test alone is reported beside it. fair_confirm is built only
    after fair_test, with fair_test's games excluded (no game can be drawn into both); at the
    measured rate (the schedule: about 100 eligible games in 3 days after the repeats rule) it is
    ready about ten days after fair_test, around 2026-12-05 .. 12-11. Its runs: a second queue
    instance on the same tag (`paper_queue.py --pool .../fair_confirm --out data/eval/paper_confirm
    --only C6 C6-r2 .. C9-r4`). Since fair_confirm no longer stays unused until fair_test's results
    are in, **a third pool, fair_confirm2** (the same rules, games after fair_confirm's), takes its
    earlier role: any branch chosen after seeing fair_test's results (e.g. opp_mix as a v2
    configuration; a tuned γ for E8) is tested there. Where earlier entries say fair_confirm for
    that purpose, read fair_confirm2.
  - **C11, C6 at a larger budget** (confirmatory; #94): the reference's one tree over 32 worlds at
    **6,400 iterations** vs `ALPHA_DETERMINIZE_B=32` at the same total, **200 iterations per
    tree** (the player gives each tree iters // worlds; no code change), equal iterations, the
    same LCB final choice, replays kept; **300 pairs of fair_test, k = 2** (runs C11, C11-r2).
    Why: at 1,600 iterations each determinized tree gets 50, close to playing the policy, so C6
    alone could be read as a weak baseline; C11 asks the same question where each tree searches.
    Not on fair_confirm: one replicate costs about four of C6's; it is reported at its own
    precision (about ±20 Elo). Decision rule and reporting as C6's, with the budget accounting
    (iterations, network evaluations) measured as C6's. The acceptance played both parts
    (E4-budget-6400 and C6 / E5) but not their combination, so C11 is held in the queue until a
    one-pair smoke of its resolved configuration on fair_nov2000 runs clean; the result of that
    pair is not used.
  - **Multiplicity**: as the common rules: intervals uncorrected; any statement over several
    confirmatory comparisons uses Holm over C1-C11 (C11 joins the family).
  - **Budget** (estimates from the development runs: 300 search pairs at 1,600 iterations ~50 GPU
    minutes, C5's policy side half that): on fair_test, C6-C9's three extra replicates ~10 h,
    C5's ~0.5 h, C11 with its replicate ~7 h, C10's second replicate ~6 h of CPU; on fair_confirm,
    C6-C9 x 4 ~13 h. About 30 GPU hours and 6 CPU hours in all. The paper queue has no night
    window: fair_test's runs end about two days later than planned (early December); fair_confirm's
    runs follow its build (mid-December). The diagnostics queue still yields to the paper queue.
  - Code (protocol v7, entry below; code commit dfee2dc6): scripts/paper_runs.json (the replicate runs, C11
    with its hold, `--replays` on C5, C7-C9); scripts/paper_results.py (`pair_scores` in the
    harvest, `pooled`, the replicate check, `--group`), with a test.

- 2026-11-14 (before any run on fair_test): **protocol v7** (tag pending: created after the harness fixes of
  the same day, which land in the same version) = v6 plus the
  replicate runs and C11 in scripts/paper_runs.json and the pooled harvest in
  scripts/paper_results.py (entry above), and the outside-agent harness fixes of the entry below
  (src/alpha_poke/eval/external.py; the paper_results additions). The arena, the bots and the
  queue are unchanged. The acceptance passed on v6 (data/eval/acceptance/20261113-1607.md); for
  the replicates alone it would not be re-run (it played one pair of every configuration they use),
  but the harness fixes change how games against an outside agent are dealt, ended and logged, so
  its outside-agent parts are re-run on v7 before the queue starts (entry below). C11's new
  combination gets its one-pair smoke before it is released (above).

- 2026-11-14 (the user, before any run on fair_test; Fable's framing review: the agent's strength
  at the deployment budget is now a headline result): **C3 and C4 play all 300 pairs** (were the
  first 150 and the first 100). Why: the 7 s runs carried the deployment claim at the lowest
  precision (100 pairs about ±6.6 points); at 300 pairs they have C1 / C2's (about ±3.8). Cost,
  estimated from the acceptance's C4 pair (data/eval/acceptance/20261113-1607/configs/C4: two games
  back to back on one lane, 16 and 27 turns in 333 and 476 s, about 19 s a turn) and the historical
  1 s runs (Foul Play: 38.3 turns a game; Kakuna: 600 games in 1.6 h on four lanes at 1 s): C4
  about 12 minutes a game, 600 games on two lanes about 60 h (2.5 days); C3 about 8 h. Both sides
  of C4 search on the CPU (ours: CPU search and CPU network inference on 4 threads; Foul Play: 4
  processes), C3's Kakuna on the GPU without a time limit. The order of the queue is unchanged (C4
  last of the registered runs); fair_test's runs end about two more days later. Holm's family is
  unchanged (C1-C11). scripts/paper_runs.json: C3 and C4 "pairs" 300.

- 2026-11-14 (the user, before any run of these; E7-r2 running, no E6 result seen; Fable's
  framing review): **the diagnostics' order: E7-r2 -> E6b -> E10 -> E9 -> E6a -> E6b-budget**
  (was E6a and E6b-budget before E10 and E9). Why: expert iteration is now a sub-finding of the
  strength's attribution; E10 (the network's size) answers the most obvious objection to it and E9
  turns two rounds into three, while E6a and E6b-budget refine it. E6a and E6b-budget are the first
  cut if the nights run short; a cut entry leaves the Holm family of the diagnostics (stated with
  the interim and final values). The queue passes over a job whose needs_path is missing (E9's
  training waits for round 3's conversion) and plays the next ready one, so E9's self-play does not
  hold E6a up. scripts/diag_runs.json reordered (no job changed). The running diag-queue process
  loaded the earlier code (E10's from-scratch training and needs_path are new): it is restarted
  between jobs, by day, before E10.

- 2026-11-14 (before any run on fair_test; an independent review of the evaluation harness:
  no bug that could explain the historical results, a few that could bias a result or misreport
  it): **the outside-agent harness** (src/alpha_poke/eval/external.py, scripts/paper_results.py;
  tests/test_external_harness.py, tests/test_paper_results.py). Part of protocol v7.
  - **Seat**: the challenger now follows the schedule (eval.arena.pair_schedule: alternating within
    a pair) for outside agents too. Before, the seat was the lane's parity, the same for both games
    of a pair, and a resume re-dealt the lanes: the historical Kakuna run on fair1000 played 448
    games as the challenger and 152 as the challenged side, in different segments of the run, so
    its seat difference (76.6% vs 81.6%) is not interpretable (appendix F corrected). The outside
    agent's role is fixed per process, so each game goes to a lane that serves its seat
    (`lane_plan`), and a lane that serves both seats restarts the opponent at the switch.
    paper_results reports the seat split per run (games and A's score per seat, descriptive).
  - **An opponent process that exits after its game had ended**: the game keeps its own result
    (the battle's finished state checked; before, it was scored as the opponent's agent failure,
    a win for A whatever the result; it never happened in the historical runs: 0 failed rows). The
    lane still restarts the opponent for the next game.
  - **Foul Play's latency**: its output lines are timestamped when read (no change to its code or
    settings: the lines were logged anyway; Python's logging flushes each record), and
    paper_results reports its own decision seconds (from "Searching for a move" to "Choice:",
    median and p90), as C4's registered "both sides' measured latencies" require. Our side's
    latency as before. Before, Foul Play's time could only be bounded by the turn interval.
  - **The failure classes made visible**: paper_results counts every attempt that did not end
    naturally by class and side, including how many the opponent-exit classifier (the harness
    error words in the log's tail) called infrastructure and how many the opponent's agent failure.
    The classifier itself is unchanged; the registered manual check of every cut-short game
    stands, now with these counts beside it.
  - Disclosures the review asked for (Foul Play as our development opponent, the fill shares, the
    versions and patches, our agent's fallback against an outside agent's crash, the CPU load) go
    into the paper's setup; they change no rule.
  - **The acceptance on v7**: the steps that play an outside agent are re-run on the v7 tag before
    the queue starts: infra (its Foul Play part), agent (ours raising against Foul Play; Foul Play
    killed in a started game) and the configs of the outside-agent runs (C1-C4, E2-metamon,
    E2-foulplay; one pair each). The configs step of scripts/paper_acceptance.py replays every
    registered run (no subset option): a full re-run is about 8-9 h, mostly GPU.

- 2026-11-14 (the user, after an independent review of the whole plan; before any run on fair_test
  and before any run of the entries below): **the plan's last revision before v7: the queue's
  order, the CPU contention rule, tightened reading rules, cuts, the attribution anchored to an
  outside agent, two sensitivity / calibration runs, and the release plan.** The review's point of
  method, adopted: a defect named concretely is fixed; a run added only to prove the absence of a
  defect is placed last (Group 2 below). Issues #96-#104.
  - **The test-pool queue's order** (scripts/paper_runs.json; replaces the order of the entries
    above): (1) one replicate each of C5, C7, C8, C9, C6 (the GPU runs with no outside process: a
    fault in the shared code shows early and cheaply); (2) **C2, C1, C3, C4** (the strength: they
    gate the preprint, below, so nothing else runs before them); (3) C10 (runs `E4-leaf`,
    `E4-leaf-r2`; #96); (4) the remaining replicates of C5-C9 (round by round: the second of each,
    then the third, then the fourth) and C11 with its replicate; (5) the exploratory runs:
    E2-metamon, E11, E12, E3-w32, E3-n4-6400, E3-usage (held), E5, E4-lcb, E4-lead, E4-budget-400,
    E4-budget-6400; (6) last, E13 and E14 (Group 2). **Dropped first** if time runs short: the
    exploratory runs from the end, then C11-r2, then the fourth replicates of C6-C9. Before, the
    strength runs and the costliest one (C4) came last and C10 sat behind exploratory runs.
  - **CPU contention in C3 / C4** (#102). The deployment budget is a time budget, and C3 (four
    lanes, 4 search threads each, Kakuna on the GPU) and C4 (two lanes, 4 threads + 4 Foul Play
    processes each) keep about 16 threads busy on 20 logical CPUs, while the ladder plays alone.
    Before C3 / C4, on fair_nov2000, a few pairs each: our iterations per decision at one lane
    against the registered lanes (C3's four against Kakuna, C4's two against Foul Play), and Foul
    Play's iterations per second idle against loaded. **Rule, fixed now**: if our iterations per
    decision drop by more than 10% at the registered lanes, C3 runs at two lanes (its time about
    doubles), and C4's loss is stated with its result (two lanes are already its minimum for the
    schedule; one lane would double 60 h). The measured losses are reported with C3 / C4.
  - **Reading rules tightened** (all fixed before any of these runs):
    - *E9*: the interval is read against 0 as registered, and the report states **whether +12 Elo
      (round 2's gain) lies inside it**: E9's power against a gain of round 2's size is about 0.65,
      so a null is never read as "returns fell further" -- only "no gain detected at this volume".
    - *fair_confirm's pooling, a fallback date*: if fair_confirm is not built by **2026-12-20**,
      the primary estimate of C6-C9 is fair_test alone (k = 4); otherwise the pooled one, as
      registered. Either way the per-pool estimates and their difference are reported. (Without a
      date, waiting for the second pool would be an optional stop.)
    - *The 20 Elo rule's rationale* (entry above) cited round 2's +12 as "a gain the paper
      discusses": +12 is below the threshold, so the rule reads: 20 Elo is about the smallest
      effect the paper would call material; round 2's +12 is reported as measured, never as
      material by this rule. A "buys little" sentence can come only from the pooled C6-C9 (about
      ±11-12 Elo) and the set model's historical null; a 300-pair run (about ±20-27) can support it
      only if its estimate is at or below 0.
    - *Holm*: the family is C1-C11, each with its registered primary estimate (pooled where pooled,
      the fallback above where it applies). The abstract's and the findings' thesis sentences use
      the Holm-adjusted decisions; single intervals stay uncorrected, as the common rules say.
    - *E10*: the offline fit (a) is the primary readout and its KL criterion a necessary condition
      for either reading; of the play arms, **the search arm (c) is the one the reading uses** ((b),
      policy-only, is reported as support): "capacity was limiting" = the KL criterion and (c)'s
      lower bound above 50%; "the limit is not capacity at this size" = the KL interval within
      ±0.009 and (c) containing 50%. As E6c's clause, a difference within E7-r2's seed spread on
      that readout is not attributed to the size (E10 has one seed per network). Scope: the large
      network fits the same targets, generated by the medium networks' searches; the reading is
      "capacity does not (or does) limit fitting these targets", not capacity inside the loop.
      Compared at equal iterations; at a time budget a 2.66x network searches less, stated.
    - *The replicate check*: the coarse signature (entry above) bounds identical games from above
      but can coincide by chance; the check now compares **exact battle logs** from the kept
      replays (the protocol's play lines, without time, room, chat or account names;
      scripts/paper_results.py `battle_log`, `exact_duplicates`). Above **0.5%** of a run's
      replicate games identical to another replicate's: stop and find the cause before reading
      it. The rule's lead repeats the first lines by design; a whole game cannot, short of a seed
      fault. The coarse share is reported beside it.
  - **Cut before any run** (registered and not run, reason: "low value for the two contributions
    or below the precision any reading needs; an independent review of the whole plan"): E2-self
    and E2-foulplay (the opponent model is out of the main text; E2-metamon stays); E3-n4, E3-n8
    (expected nulls at ±27 Elo) and E3-w8 (E3-w32, E3-usage and E3-n4-6400 stay; E3-n8-6400 stays
    last, as registered [cut: the 2026-11-14 morning entry]); E4-budget-25600 (100 pairs, about ±46 Elo); E6b-budget's 400-iteration
    arms (the question is whether a deeper search keeps a margin; the 6,400 arms stay, about 9 GPU
    hours). Their runs and jobs are removed from the run files, and E6b-budget's analysis keeps its
    6,400 contrasts only.
  - **E9's cost corrected**: gen 2's own logs give about 4,100 games an hour, so the 95,000 games
    still to play take about 23 h (two full nights), with conversion (~2.5 h CPU), training and
    evaluation (~7 GPU h): about three nights, as #90 says (the entry above said ~6 GPU hours of
    games).
  - **Paired budget contrasts** (analysis only, no new games): C3 − C2 and C4 − C1 on the same
    pairs, per-pair differences of our score with the normal interval and the pair bootstrap
    (`scripts/paper_results.py --diff`): what the deployment budget adds against each opponent.
  - **E11, the attribution anchored to an outside agent** (exploratory; #97). Every attribution run
    (C5-C11) is the agent against an ablated self, and on development data internal Elo did not
    always carry over to an outside opponent (results.md, "Not transitive"). Each variant against
    Kakuna on fair_test's 300 pairs, k = 1, Kakuna as in C2: a GPU block at 1,600 iterations and
    the rule's lead, as C5-C9 -- `E11-ref` (the reference), `E11-pol` (policy only, C5's B),
    `E11-sl` (SL's network with the search, C9's B), `E11-det` (32 determinized trees, C6's B) --
    and `E11-leaf` (the handcrafted leaf, C10's B, 1 s x 4 on the CPU), read against C2 on the same
    pairs (the GPU bots have no determinized mode on the CPU and the handcrafted bot no GPU mode,
    hence two blocks). Readout: each variant's score against Kakuna and its paired difference from
    its block's reference (`--diff`), by the template. The GPU bots against Kakuna were not part of
    the acceptance: held until a one-pair smoke on fair_nov2000.
  - **E12, C7 at 6,400 iterations** (exploratory; #98): the oracle against the reference, both at
    6,400 iterations, 300 pairs, k = 1, replays kept. The thesis on better beliefs rests on C7 / C8
    at 1,600 iterations; this tests it at a budget closer to deployment. Held for its one-pair
    smoke (the combination was not in the acceptance).
  - **Group 2, last in the queue, no deadline**:
    - *E13, Foul Play at its author's parallelism* (#99). Its author advises about 7 s per move
      with diminishing returns beyond parallelism 8 (self-reported, a Smogon thread; the code
      repository's doc/research_foul_play.md 159-161; parallelism also sets its number of sampled
      worlds, doubled early in a game). C4 keeps 7 s x 4 (equal CPU cores; disclosed with the
      advice). E13: Foul Play 7 s x 8 against ours at 7 s x 4, one lane, **the first 50 pairs**
      (about 20 h; 12 busy threads); **100 pairs if C4 lands below 62%** (rule fixed now; the
      extension takes a new protocol tag). Read: the lower bound against 50% and the paired
      difference from C4 on the same pairs. Held for its one-pair smoke. **Condition** (the user,
      2026-11-14, below): run only if C4's 150-pair 95% lower bound is below 60%.
    - *E14, Kakuna against Foul Play in the same harness* (#100): 1 s, fair_test, both seats; a
      calibration of the harness against the public ordering (Foul Play won the PokéAgent Gen 9 OU
      track). It needs a runner for two outside agents, not built: held ("needs v8").
  - **Foul Play's species check as a hold** (#68): C1, C4 and E13 are held until every species in
    fair_test is checked against Foul Play's frozen 2026-10 statistics (a missing species crashes
    it, scored as its loss [such pairs are now excluded and reported separately: the 2026-11-14
    morning entry]). The check takes minutes once fair_test exists and runs while the
    queue plays the smoke replicates (about 4 h), so C1 keeps its place; if it is not released in
    time, the queue plays the next ready run and C1 / C4 run as soon as they are released.
  - **E3-usage and E3-n4-6400 enter the run file** (registered 2026-11-13, not there before):
    E3-n4-6400 (4 against 32 worlds, both at 6,400) held for its one-pair smoke; E3-usage held
    ("needs v8": the usage-only belief switch is not built).
  - **Holds and the code guard**: releasing a hold (a smoke run clean) edits the run file; the
    queue's code guard now ignores the runs' "hold" fields when it compares
    scripts/paper_runs.json with the tag (scripts/paper_queue.py `without_holds`), so a release
    needs no new tag; each release is logged in git and in a dated line here. Every other change to
    the run file still stops the queue. The acceptance's configs step skips runs held as
    "needs v8" (their code does not exist).
  - **The release plan, a reporting rule fixed before any run** (the user, 2026-11-14): the
    preprint's **v1 (early December)** reports the system, C1-C4 on fair_test, the ladder window's
    registered report, the development results labelled as such, and **every registered run
    completed by the cut date 2026-12-03** [the cut and "completed" refined: the 2026-11-14
    morning entry] -- no selection: a run not finished by then is listed as
    in progress, with nothing of its partial result. Everything else goes into **v2**, with no
    deadline: the diagnostics, the remaining attribution runs, E9 / E10, Group 2. C1-C4 gate v1,
    so nothing but the shared-code smoke runs before them (the order above).
  - **The ladder window and the machine** (the user, 2026-11-14; a dated amendment in that section,
    revised after the independent review): the window ends at the earlier of the account's 300th
    rated game in total or 2026-11-16 23:59 PST (machine time; no queue trigger); the pre- and
    post-amendment games reported apart; three labelled layers; the ladder claim narrowed; after
    it, no ladder before the v1 cut and the diagnostics by day too. Made after 14 window games
    (11-3).
  - **Budget and dates** (estimates; no deadline for the exploratory part): fair_test ready about
    2026-11-22 .. 11-25 (the crawl: 19 usable games in the first 8.5 h). The confirmatory block:
    the smoke replicates ~4 h, C2 ~1.6 h, C1 ~10 h, C3 ~8 h (16 h at two lanes), C4 ~60 h, C10 ~12
    h CPU, the other replicates and C11 ~17 h: about 113 h, ending about 2026-11-28 .. 12-01, before
    the v1 cut (with C4 in two parts, about 30 h of C4 move after the confirmatory block). Exploratory: E2-metamon ~1.6 h, E11 ~8 h, E12 ~3.3 h, E3 / E4 / E5 survivors ~10 h,
    E13 ~20 h: about 45 h more (E14 held). fair_confirm about 2026-12-05 .. 12-11, its runs ~13 h.
    The diagnostics (E7-r2 running, E6b, E10, E9 with its three nights of games, E6a, E6b-budget at
    6,400): about 47 queue hours plus E9's games; they yield to the paper queue and run by day too
    once the ladder window ends (below). Removed by this entry: about 26 GPU hours (E2-self and
    E2-foulplay ~16 h incl. CPU, E3-w8, E3-n4 / n8 ~3 h, E4-budget-25600 ~5 h, E6b-budget's 400
    arms ~2.3 h); added: about 31 (E11 ~8, E12 ~3.3, E3-n4-6400 ~3.3 now in the file, E13 ~20, its
    smoke runs).
  - **C4 in two parts and E13's condition** (the user, 2026-11-14, after a review of the single
    machine's compute; before any run). C4 (about 60 h for 300 pairs) gates v1. It is now played
    in two pre-declared parts of the same run and log: **pairs 0-149 before the v1 cut** (v1
    reports these 150: about ±5.4 points, ±38 Elo) and **pairs 150-299 afterwards** (run C4-ext,
    after the confirmatory block and before the exploratory runs). The second part is played
    whatever the first shows, and v2 reports all 300, replacing v1's reading; both readings are
    reported with the part they rest on. Holm in v1 uses C4's 150-pair estimate, in v2 the 300.
    The C4 - C1 contrast is read on C4's pairs. Implementation: the queue continues C4's log
    (paper_queue `extends`: the same directory, `--pairs 300`, the fixed pairs being a prefix, so
    only pairs 150-299 are played); its hold is released with C4's species hold and never before
    C4 is done; the acceptance checks it statically against C4 (equal apart from id, pairs, hold).
    **E13 runs only if C4's 150-pair 95% lower bound is below 60%** (the sensitivity matters only
    if C4 is close); otherwise it is reported as registered and not run (condition not met); its
    50 / 100-pair rule is unchanged.
  - Code (protocol v7, with the entries above; tag pending): scripts/paper_runs.json (the order,
    E11-E14, E12, E3-n4-6400, E3-usage, the cuts, C10's issue); scripts/paper_results.py
    (`battle_log`, `exact_duplicates`, `difference`, `--diff`, the exact check in `pooled`);
    scripts/paper_queue.py (`without_holds` in the guard; `extends` for C4-ext); src/alpha_poke/selfplay/fair.py (the
    pool builder restores the logging level it disabled: #91, a test isolation fault, no change to
    any pool); scripts/paper_acceptance.py (skips "needs v8" runs; not guarded);
    scripts/diag_runs.json (E6b-budget's 400 arms removed). So the v7 entry's "the arena, the bots and
    the queue are unchanged" now holds for the arena and the bots only; the acceptance's
    outside-agent parts are re-run on v7 as that entry says. Tests: tests/test_paper_results.py,
    tests/test_paper_queue_guard.py, tests/test_fair_clean.py, tests/test_diag_analysis.py.
  - New IDs: E11 (#97), E12 (#98), E13 (#99), E14 (#100); C10's own issue #96; the v7 checklist
    #101; CPU contention #102; the release checklist #103; the night rule #104.
- 2026-11-14 morning (the user, before any run on fair_test or fair_confirm and before the
  ladder window ends; after four strict reviews of the paper and one of the plan; no result of any
  registered run exists; the diagnostics on fair_nov2000 are not registered runs):
  - **Reporting at the v1 cut** (refines the release plan above). The cut is the later of
    2026-12-03 and the day C1-C4 (C4's first 150 pairs) are complete, **at most 2026-12-20**,
    decided by the queue's progress only, never by a result. A comparison counts as finished when
    every registered replicate of it on the test pool is done; an unfinished one is listed as in
    progress with nothing of its partial result, including the first replicates played early as
    the shared-code check (their results are not analysed or looked at before their comparison is
    complete; the queue's log reports only that they ran). If the fourth replicates are dropped
    under the registered drop order, C6-C9 are reported at three. If C4's first 150 pairs are not
    done by 2026-12-20, v1 reports C4 as in progress and says why. Every finished comparison is
    reported whatever its result.
  - **Decision hierarchy and Holm** (refines the common rules' multiplicity): a statement about one
    comparison calls it a difference when its 95% interval excludes 50%; statements that combine
    several confirmatory comparisons (the abstract, the summary, the conclusion) use Holm-adjusted
    decisions. In v1, Holm runs over all eleven confirmatory comparisons (C1-C11), the unfinished
    ones counted as not rejected, so that no v1 decision can flip merely because the family grew;
    v2 reruns Holm over C1-C11 with each comparison's primary estimate (pooled where pooled; C4's
    300 pairs).
  - **GPU search runs at 4 processes x 12 lanes** (technical, before any run; code f776e90f).
    The 02:17 diagnostic of 2026-11-14 (E7r2-search-spall, g_ma vs g_mb, 600 pairs, 12 processes x
    12 lanes = 144 concurrent searches) hung from its first game: 455 search timeouts, 21 natural
    endings in 223 rows, GPU memory full (11.5 GB of 12). An exact rerun played no game in 12
    minutes; at 4 processes the same command played 151 natural games in 10 minutes with no search
    failure (4.9 GB, 95% GPU), and the full diagnostic then finished 1,196 natural games and 4 at
    the turn cap in 75 minutes. The run is archived (data/eval/diag/_failed/) and was rerun. Every
    GPU search run in scripts/paper_runs.json and diag_runs.json now uses 4 processes; policy-only
    runs keep 12. The one-pair configs of the acceptance could not show this, so **the v7
    acceptance adds a full-load check**: each GPU search family (g vs g at 1,600; g vs p; 6,400
    iterations) played about 10 minutes at the registered concurrency on fair_nov2000, requiring no
    search failure and only natural endings (or the turn cap).
  - **E3-n8-6400 cut** before any run (the review of the whole plan kept E3-usage, E3-w32 and
    E3-n4-6400 only; the earlier line "E3-n8-6400 stays last, as registered" is superseded; it was
    never in the run file).
  - **The ladder's bands with an opponent-clustered interval**, added to the registered primary
    (the Wilson intervals stay): most window opponents had met the bot before, so games are not
    independent. The two bot-named accounts (22 games of the first 235, all before the freeze) are
    reported apart; no other opponent is known to be a bot (the accounts that left the top-500
    list when bots were hidden were not our opponents; bots below the list's floor cannot be
    identified that way).
  - **Foul Play's missing species** (replaces "scored as its loss" in the species-hold entry
    above for this case): before C1, C4, E13 and E15's Foul Play half, every species of the run's
    pool is checked against Foul Play's frozen 2026-10 statistics. **Pairs containing a species
    absent from them are excluded from the primary estimate and reported separately** (their count
    and result: `scripts/paper_results.py --exclude-pairs`, the list filed with the run). A crash on
    such a species is caused by the statistics we froze, not by Foul Play's play. Any other crash
    of Foul Play stays its agent failure, as registered.
  - **L2, the ladder-implied consistency check** (reporting only, appendix F; #107).
    `scripts/gxe_consistency.py`: Showdown's GXE is Glicko's expected score against a reference
    player rated 1500 ± 130 (fitted on the account's 132 server triples; validated out of sample on
    1,175 public top-500 snapshot rows, maximum error 0.05 points). The published GXE of Kakuna
    (71%) and the self-reported GXE of Foul Play (80%; its 1879 peak Elo is not used: an Elo peak)
    are inverted to Glicko at RD 40 (RD 25 and 60 as sensitivity). **Our rating: the account's
    Glicko and RD after the last game of the registered window** (the window's minimum and maximum
    as sensitivity; never the peak). The implied expected score is reported with a 95% range from
    our RD and an assumed sd of 30 for the other agent, next to **C3 (Kakuna) and C4 (Foul Play)**,
    the 7 s runs matching the ladder's budget, with C2 and C1 as secondary. Both comparisons are
    reported whatever they show. Reading: "consistent" if the registered run's 95% interval
    overlaps the implied range, "not consistent" otherwise; neither reading changes a strength
    claim, which rests on C1-C4. Caveats stated: different periods, teams (their sample teams, our
    pool), opponents (ours opted in to bots), and transitivity of ladder ratings.
  - **E15, C1 / C2's settings on the forum teams** (exploratory; #105). Both halves, Kakuna
    (`E15-kakuna`, C2's settings) and Foul Play (`E15-foulplay`, C1's settings), on forum2025's
    first 300 pairs (complete teams posted by players: no fill), k = 1. **Bias, stated**: these
    teams were used in development (32 worlds and the searched lead were chosen on them; EI-2's
    adoption used 420 of its first 720 pairs on them) and may be in our self-play catalog and the
    set model's training teams, so single win rates favour us and are not read. **Primary reading:
    the difference-in-differences** (ours vs Kakuna on forum teams − C2) − (ours vs Foul Play on
    forum teams − C1): whether the fill handicaps the policy without search more than the search
    agent. It assumes our memorisation advantage acts alike against both opponents (untestable;
    stated). Minimum detectable effect about 7 points (four independent estimates of about ±3.6
    each); a null reads "no difference detected; effects above the interval's bound excluded".
    Option A, forum teams first posted after 2026-11-07, was checked and is infeasible: the team
    catalog ends at 2026-10-04 and recent months added 5-14 complete teams each. Placement: right
    after the confirmatory block (after C4-ext), before the other exploratory runs; time-budgeted,
    so it runs alone; it enters v1 only if finished by the cut, under the reporting rule above.
    E15-foulplay is held for the species check of forum2025 (the rule above). Implementation: a run
    may name its own pool (`pool` in scripts/paper_runs.json; paper_queue `pool_of`, checked and
    its meta hash kept like the queue's).
  - **E16, PastaMittens on Gen 9 OU** (exploratory, optional, v2, last in the queue; #106).
    PastaMittens is Metamon's maintained Kakuna-family ensemble; the family was the first Metamon
    agent to reach #1 on the human ladder (the format is not stated in Metamon's repository; likely
    Gen1 OU, to be verified). At C2's settings, 150 pairs. Held ("needs v8") until its setup is
    checked (its registration in our Metamon wrapper, the member checkpoints, the inference cost,
    Gen 9 OU support) and a one-pair smoke runs clean. **Kakuna stays the primary baseline**: its
    authors list it as "the best public metamon model"; KakunaEnsemble is marked a prototype in the
    repository (`metamon/rl/pretrained.py`), and the ensembles are an experimental deployment
    strategy there.
  - **E13 and the Foul Play claims**: E13's condition is unchanged. Every claim of C1 / C4 is
    worded "Foul Play at four processes (4 sampled worlds, 8 early in a game)"; its author's own
    words on parallelism (he names no number, "more is generally better", a guess of little gain
    beyond about eight sampled battles without data, about 7 s per decision, four cores of at least
    a mid-tier CPU enough for his results) are quoted beside it.
  - **E11's handcrafted arm's lead**: `E11-leaf` searches its lead for 1 s
    (`ALPHA_LEAD_SEARCH_MS=1000`), as its comparator C2 does; C10's handcrafted side uses the
    heuristic lead (no lead search), and E11's GPU block uses the heuristic lead as C5-C9 do. Each
    E11 variant is read only against its own block's reference, so the comparisons stay like for
    like.
  - Code (protocol v7, with the entries above; tag pending): scripts/paper_queue.py (`pool_of`, a
    run's own pool), scripts/paper_results.py (`harvest_excluding`, `--exclude-pairs`),
    scripts/paper_runs.json (E15-kakuna, E15-foulplay, E16 held; the species holds of C1 / C4
    reworded), tests/test_paper_queue_guard.py, tests/test_paper_results.py.
  - New IDs: E15 (#105), E16 (#106), L2 (#107).

- **2026-11-14, before the ladder window ends: which opponents count as bots.** The morning
  entry's "two bot-named accounts" is replaced by Showdown's public user group: an opponent is a
  registered bot when its public profile (`users/<id>.json`, field `group`) says group 10, the
  group of our own registered bot. Checked on 2026-11-14 for all 106 opponents of the first 235
  games (counts only, no names written): 3 registered bots, 55 games (43-12), including the two most
  frequent opponents; 6 of them in the frozen period (4-2), none in the window so far. The two
  bot-named accounts are ordinary users (22 games, 18-4, all before the freeze); 3 accounts no
  longer have a profile (6 games). The group is read once more at the window's end for the
  window's opponents; groups are as of the reading date, not of the game. Games against registered
  bots are reported apart in every ladder row; the profile-less accounts are reported as unknown.
  Reason: the morning entry used names, which the public group field shows to be wrong.

- **2026-11-14, before the next ladder game (the account's 236th): replays no longer uploaded.**
  From the next game on, the window runs without `--upload-replays`: no replay goes to Showdown's
  public replay server; every game's replay and our traces are still saved locally as before
  (data/ladder/<date>/replays, traces). Nothing in the agent's code (bba1e4b1) or play changes; only
  the launch flag. Reason (the user): opponents studying the bot's public replays during the window
  could affect the measurement, and the opponents' privacy. The replays already uploaded (games
  1-235) stay public: /hidereplay works only in a live battle room. Decided without looking at any
  game after the amendment of 2026-11-14 (none has been played since).

- **2026-11-14, the CPU contention rule applied (before any run on the test pools; issue #102,
  code repo c93ebe67, doc/evaluation.md "Timing checks before v7").** Our iterations per decision at
  7 s x 4 threads on the development pool: against Kakuna 59,904 at 1 lane, 43,520 at C3's 4 lanes
  (-27%); against Foul Play 53,504 at 1 lane, 49,152 at C4's 2 lanes (-8%). By the registered rule
  (more than 10% lost -> 2 lanes), **C3 runs at 2 lanes** (ports 8000-8001); C4 keeps 2 lanes and
  states its loss of about 8%. C3's own iterations per decision at 2 lanes are measured during C3
  and reported with it (no extra run). Foul Play's speed under C1's load: 425k against 475k
  iterations per world per second idle (89%); at 7 s, 341k at 2 lanes against 360k at 1 (-5%).

- **2026-11-14, corrections (before the ladder window ends and before any run on the test pools).**
  (a) Bot opponents (correcting the entry of ac77364): of the two bot-named accounts, one is in the
  registered-bot group (group 10; 21 games, 17-4) and is one of the three registered bots already
  counted; the other is an ordinary user (group 1; 1 game, 1-0). So: 3 registered bots, 55 of the
  first 235 games (43-12), 6 in the frozen period (4-2), none in the window so far; plus 1 bot-named
  ordinary user, 1 game. The account that replayed a line against us move for move is the registered
  bot. Recomputed from data/ladder/*/games.jsonl and the group file of 2026-11-14 (counts only).
  (b) E15's precision (correcting the morning entry): four independent estimates of about +-3.8
  points (SD 0.335, 300 pairs) give the difference of differences a 95% half-width of about +-7.6
  points; 80% power only for effects of about 11 points. A null therefore excludes only large
  differences; the reading is otherwise unchanged. The difference is computed on the pairs kept in
  both of E15's halves (after the missing-species exclusion).

- **2026-11-14, protocol v7 accepted (before any run on the test pools).** Tag paper-protocol-v7 =
  code commit 36cfcc9a. The partial acceptance (on top of v6's full pass of 2026-11-13; report
  data/eval/acceptance/20261114-0930.md, passed.json) re-ran gate, infra, agent, the new full-load
  check and the configs of the outside-agent runs and the new run types (C1-C4, C4-ext, E2-metamon,
  E13, E15, C11, E11, E12, E3-n4-6400). Two rules of the acceptance script (not part of the guarded
  protocol code) were corrected after its first pass flagged them, before any run: (1) the load
  check judges only searching sides' fallbacks -- the policy-only player falls back in about 1% of
  games under light load too (E7-r2's policy runs: 17-25 games per 2,000; issue #108), so its
  fallbacks are recorded, not judged; (2) the configs' expected values now cover the GPU runs at
  6,400 iterations and E11's GPU and policy variants against Kakuna, as registered. The configs
  were judged on the games played earlier the same day under the same tag. Results: load C7 167
  games, C5 257, C11 42, all natural, 0 search fallbacks; all 16 configs as registered.

- **2026-11-14 16:25 PST, a descriptive reading added to the window report (during the window, after
  39 of its games were seen; no test, no change to the primary or secondary readings).** Beside the
  registered readings, the window report states the win rate in **first meetings only** (each
  opponent's first game against the account, ever) and the win rate with each opponent weighted
  once. Reason: repeat opponents are common (the three most-met accounts played 60 of the first 260
  games), and the agent uses an opponent's sets revealed in earlier games (the opponent history,
  part of the frozen configuration; human players scout the same way). Over the account's games
  against opponents >= 1500 so far: all 80.9% (169-40), first meetings 73.3% (55-20), each opponent
  once 79.2%; so the repeat-opponent share is stated, not hidden. The opponent-clustered interval
  stays the registered one. (Timestamped with the next registry snapshot.)

- **2026-11-14 16:45 PST, the fill made verifiable (before fair_test is built; no result seen).** So
  that nobody need take on trust that the hidden parts of the opponents' sets were not chosen with
  knowledge of our agent: (1) right after fair_test (and each later pool) is built and validated,
  before its first game, its manifest -- the SHA-256 of every completed team, the Smogon usage
  file's name and SHA-256, the reveal-rate table, the seed, the code commit -- is timestamped with
  OpenTimestamps like the registry; (2) the release publishes the game ids, the fill code, the seed
  and the usage file's source, and a script that rebuilds the pool from those public inputs and
  compares the hashes; (3) the paper states that the fill reads only Smogon's public statistics and
  each game's revealed parts (the search's belief and the set model are not used: `fill="marginal"`
  in `alpha_poke.selfplay.fair`), and that E15's forum teams test the main result without our fill.

- **2026-11-14 18:45 PST, operational: the diagnostics' night window starts at 18:30 (was 20:00).**
  The window only keeps GPU jobs off the ladder's hours (CPU contention changes the ladder search's
  iterations); the day's ladder rounds end by 18:30. No run, pool, setting or reading changes;
  scripts/diag_runs.json differs from the 2026-11-14 stamped copy in this field only.

- **2026-11-15 02:25 PST, operational: E10-train-sl held until a long enough window.** Its ~330
  min do not fit before tonight's window ends at 09:00, and the queue waits on the next job in
  order rather than skipping it; to keep the GPU busy, E10-train-sl is held (scripts/diag_runs.json
  "hold") and E6a runs first. The hold is released once the ladder window ends and the night limit
  is lifted. No run, pool, setting or reading changes; only the order of execution.

- **2026-11-15 09:10 PST, the test pool's representativeness (before fair_test is built; no result
  seen).** The draw is unchanged: each (player, team composition) once, each player in at most three
  pairs, so fair_test samples the distinct teams in use at >= 1500 rather than the ladder's
  game-weighted matchup frequencies (the ladder window gives the game-weighted view). Added before
  the build (an independent review of the sampling, Fable, 2026-11-15; the user agreed):
  (1) **Sensitivity analysis (not confirmatory).** Each eligible game skipped by the repeats rule is
  assigned to the kept pair that blocked it (the kept game holding the same (player, composition);
  the first such kept game in the draw's order); a pair's weight is 1 + its assigned games. For
  C1-C4: the weighted score, a pair-clustered bootstrap interval and Kish's effective sample size.
  Reading: if the weighted point estimate lies inside the unweighted 95% interval with the same
  sign, one sentence in the appendix; otherwise both numbers are given in the main text and the
  claim is limited to "distinct teams". The confirmatory result is always the unweighted one.
  (2) **Description table.** Species usage and team style (stall / balance / offense by the walls
  count, weather) for the pool, all eligible games and the month's Smogon >= 1500 usage; and the
  share of eligible games whose (player, composition) the pool covers. Footnote: when a game is
  skipped its other, fresh side is lost too, so teams that often meet very active players are
  slightly under-represented.
  (3) **Collection fallback.** If fewer than 330 games pass the repeats rule by 2026-11-26, the
  crawl window is extended, or the pool is built once 300 valid pairs exist; the repeats rule is
  never relaxed. (Timestamped with the next registry snapshot.)

- **2026-11-15 10:35 PST, operational: the ladder window ended (300 rated games, 248-52 on the
  server); the diagnostics' night limit is lifted** (scripts/diag_runs.json "window": null) and
  E10-train-sl's hold released, as planned in the entries of 2026-11-14 18:45 and 2026-11-15 02:25.
  No run, pool, setting or reading changes. The window-end snapshot is registry-stamps/20261115.

- **2026-11-15 11:50 PST, operational: E9's games by day as well as by night.** The night limit
  is gone (entry above), so gen 2's missing games start as soon as E10's last job ends (expected
  about 20:30 PST today) and run without a break: about 23 h of games, then the conversion
  (~2.5 h CPU). The steps are the registered ones, run by `scripts/paper/e9_selfplay.sh` (code
  repository ce15ec62): `selfplay.py teams --gen 2 --n 78000 --seed 52000 --append`, `run --gen 2`
  (the loop's settings: 10 processes x 24 lanes, r2-gen1-spall from state.json), `convert --gen 2`;
  the code at the start is logged in data/selfplay/gen2/e9.out. E6b-budget's three runs are held
  in the queue until the conversion ends, so the order stays the registered E10 -> E9 ->
  E6b-budget (E9's training and evaluations then run first, being earlier in the queue). No run,
  pool, setting or reading changes.
  Amended 13:30 PST: a measurement for the post-v1 search study (M1 of the code repository's
  doc/design-final-choice.md) runs on the CPU beside E10 (E10's training about 5-10% slower for
  about two hours); E9's start is unchanged.

- **2026-11-15 14:30 PST, operational: E10's EI-1 fine-tune restarted after a job-configuration
  error.** The queue's job added `--steps 8473` to r2-gen0a3's flags. r2-gen0a3's recorded command
  (code repository data/selfplay/gen0/train.log) has no `--steps`: its 8,473 steps follow from
  `--sp-stream` with 3 passes, and train_pv refuses `--steps` together with `--sp-stream`. The run
  failed at that check after loading the data, before any training step. The flag was removed, so
  the job is now r2-gen0a3's command with the large size and the large SL as its start, as
  registered. The jobs that depend on it were reset and re-queued. E9's games start only after
  every E10 job has ended. No run, pool, setting or reading changes.

- **2026-11-16 19:35 PST, design: E9b, round 3 with the newest games' share of round 2 (exploratory;
  registered before E9's training, with no E9 result seen).** Why: in E9 the newest games (r2-sp2,
  ~128,000) are about 30% of the data and r2-sp1's 300,000 (on which r2-gen1-spall already trained
  3 passes) about 70%. Round 2's training had the opposite split: the newest games (r2-sp1) were
  70%. E9 matches round 2's volume but not this share. If E9 shows no gain, "diminishing returns" and
  "the new games diluted" cannot be told apart. E9 is unchanged.
  - Training: from r2-gen1-spall, E9's recipe (train_flags, 3 passes, seed 1), on all of r2-sp2
    plus r2-sp1 filtered by game hash to keep 0.183 (about 54,900 games). The newest games are then
    70% of about 182,900 games, round 2's share. The volume is about 43% of E9's, so the steps are
    about 6,100, from the same passes. E6a found no detected difference in play between a half and
    all of a round's games (search −6 Elo [−27, +15]). -> `diag-e9b-r3`.
  - Evaluation, as E9: the offline fit (the same 7,500 positions); policy-only, pairs 0..999 of
    fair_nov2000; search, pairs 0..1,999, 1,600 iterations; all against r2-gen1-spall. A paired
    contrast E9b − E9 on the same pairs, descriptive.
  - Reading, fixed now:
    - each arm by E9's template;
    - E9b's search gain with its lower bound above 0 while E9's interval contains 0 = support for
      dilution;
    - both intervals containing 0 = no gain detected under either data mix (diminishing returns
      more credible);
    - E9 above 0 = dilution not needed as an explanation (E9b reported as it is).
  - Exploratory and reported unadjusted, outside the diagnostics' Holm family (added after that
    family was fixed; adding it would change the other entries' adjustment).
  - Queue: after E6b-budget (code repository scripts/diag_runs.json, jobs E9b-*); about 0.5 GPU
    hour of training and ~6 hours of evaluation. Not needed for v1.

- **2026-11-16 20:25 PST, operational: E10's wall-clock readout (c), with three departures.** E10's
  search arm saved no replays, so the decisions come from the development pool's smoke games
  (data/eval/diag/E10-wallclock/replays, the C6, E3 and E5 smoke runs on fair_nov2000). Eight games
  could be rebuilt, giving 193 decisions, not 200. The measurement ran on an otherwise idle GPU
  while E9's conversion used the CPU.
  - Result: r2-gen1-spall and the large EI-2 took the same time per 1,600-iteration GPU search,
    median 0.455 s each (paired difference −0.5 ms, s.d. 45 ms; ratio of totals 0.999).
  - The departures affect both networks alike, so the paired comparison stands.
  - The ladder's CPU search was not timed.

- **2026-11-17 11:20 PST, design: D1 and D2, why the search's margin over a policy-only opponent
  fell at 6,400 iterations (exploratory; motivated by E6b-budget's descriptive cross-budget result,
  so post hoc by construction; registered before any run).** E6b-budget found each generation's
  margin over its own policy 4-6 points smaller at 6,400 than at 1,600 on the same pairs (EI-2:
  78.9% -> 73.1%), while 4x the search beat 1,600 in search-vs-search play. Two candidate causes are
  tested, each against EI-2's own policy (p_mb, as in E6b), pairs 0..599 of fair_nov2000:
  - **D1, the final choice (GPU batched search, as E6bB-6400-spall):** EI-2's search at 6,400 with
    the most visited action (`ALPHA_LCB_A=0`) instead of LCB. Compared on the same pairs with
    E6bB-6400-spall (LCB, 73.1%) and E6b-spall (1,600, LCB, 78.9% on these pairs).
  - **D2, the opponent model (CPU SearchPlayer, the ladder's implementation, at fixed iterations:
    32 worlds, 4 threads, no early stop, LCB on, the rule's lead):** a 2 x 2 of {1,600, 6,400}
    iterations x {opp_mix 0, 0.5}. The batched GPU search has no opp_mix switch, and adding one
    would change guarded code.
  - Reading, fixed now (each difference paired on the same pairs, 95% interval, unadjusted):
    - D2 opp_mix 0: is the drop from 1,600 to 6,400 reproduced in the CPU search? If not, it is
      specific to the GPU batched search (reported as such).
    - **Explanation "the opponent model"** is supported if the opp_mix 0.5 − 0 difference is larger
      at 6,400 than at 1,600 (the interaction's interval excludes 0), or if 6,400 with opp_mix 0.5
      is not below 1,600 with opp_mix 0 (the drop removed).
    - **Explanation "the final choice"** is supported if D1 (most visited, 6,400) is above
      E6bB-6400-spall by an interval excluding 0, and not below E6b-spall's 1,600 level.
    - Neither = the cause is elsewhere (e.g. deeper search leaning more on the value's errors),
      not tested here.
    - Resolution: about ±2.4 points per arm, ±3.4 per difference, ±4.8 for the interaction.
      Effects of the drop's size (~6 points) are resolved; small interactions are not.
  - Outside the diagnostics' Holm family; not used for v1; reported in v2 or a later note. Queue:
    after E9b (code repository scripts/diag_runs.json, jobs D1, D2-*); about 3 h GPU (D1) and
    7 h mostly CPU (D2).

- **2026-11-17 11:45 PST, design: D3, the same budgets against SL's policy (exploratory; added
  before any D run).** D1 and D2 face EI-2's own policy, whose prior is exactly the search's model
  of its opponent. D3 checks whether the drop from 1,600 to 6,400 also appears against an opponent
  the search does not model exactly, and the most human-like one available: SL, trained on human
  games only. GPU batched search, as E6b. EI-2's search (LCB, as deployed) at 1,600 and at 6,400
  iterations against SL's policy alone (p_mb, as E6b's policy side), pairs 0..599 of fair_nov2000.
  - Reading, fixed now: the paired difference 6,400 − 1,600 with its 95% interval (unadjusted).
    Below 0 = the drop holds against a human-trained policy. Containing 0 = not detected there,
    which would point to the mirror setting.
  - Resolution about ±3.4 points.
  - A follow-up with opp_mix against SL is added only if D2 supports the opponent-model
    explanation, with its own dated entry before it runs.
  - Outside the Holm family; not used for v1. Queue: after D2 (jobs D3-*); about 3 GPU hours.

- **2026-11-17 18:10 PST, design: L1, confirming D1 on fresh pairs, with a searching opponent too
  (exploratory; registered before any L1 run).** D1 (post hoc, 600 pairs, a mirror against EI-2's
  own policy) found the most visited action 8.0 points [5.0, 10.9] above LCB at 6,400 iterations.
  L1 repeats it on pairs it has not used and adds the side the earlier tests left open. GPU batched
  search, EI-2 on every side, 6,400 iterations; the development pool's remainder fair_nov2000_rest
  (fair_nov2000's pairs 600-1,999, renumbered from 0; D1 and E6b-budget used pairs 0-599).
  - **L1-pol-mv / L1-pol-lcb:** EI-2's search with the most visited action / with LCB, each against
    EI-2's policy alone (as E6b), rest pairs 0..1,399.
  - **L1-h2h:** the most visited action (side A) against LCB (side B), both searching at 6,400,
    rest pairs 0..999.
  - Reading, fixed now (paired, 95% interval, unadjusted):
    - **Confirmed against a policy-only opponent** if L1-pol-mv − L1-pol-lcb has its interval
      above 0.
    - **Against a searching opponent:** L1-h2h's score is reported. "No detected cost" if its
      interval contains 50% or lies above it; "a trade-off" if it lies below 50%.
    - Only both together (confirmed, and no detected cost) make the most visited action the
      candidate final choice for v2. v1 keeps LCB (the user, 2026-11-14 and 2026-11-17); a formal
      upgrade goes through fair_confirm2 with its own registry entry.
  - Resolution: about ±2.3 points for the policy contrast (1,400 pairs), about ±14 Elo for the
    head-to-head (1,000 pairs).
  - Outside the Holm family. Queue: after D3 (code repository scripts/diag_runs.json, jobs L1-*;
    the queue now lets a job name its pool). About 17 GPU hours; it runs before fair_test exists
    and yields to the paper queue.

- **2026-11-17 18:40 PST, decision rule: the final choice of the agent evaluated on the test pool,
  fixed by L1 (the user; registered before any L1 run and before fair_test exists).** The goal is
  the better algorithm, not only an unquestioned record. The test-pool runs (C1-C11 and the E-runs
  on fair_test) have not started, so their agent's final choice can still be fixed from development
  evidence alone. Rule:
  - **If L1 confirms** (L1-pol-mv − L1-pol-lcb has its 95% interval above 0) **and L1-h2h shows no
    detected cost** (the most visited side's interval contains 50% or lies above it), every
    registered run on the test pool uses the most visited action. The code default switches
    (`LCB_DEFAULT` 1 -> 0; `ALPHA_LCB=1` keeps LCB available). A new protocol tag
    (paper-protocol-v8) and a re-run of the protocol acceptance follow, both before the test pool's
    first game, each with its own dated entry.
  - **Otherwise** (not confirmed, or a cost against the searching opponent), the test-pool agent
    keeps LCB, and L1 is reported as the final choice's trade-off.
  - Either way:
    - the ladder section reports the ladder agent as it played (LCB, bba1e4b1);
    - the paper states the change, if any, and L1 as its reason;
    - E4-lcb (LCB against the most visited action on the test pool) runs as registered and measures
      the difference on the test pool itself.
  - This revises the 2026-11-14 decision "v1 keeps LCB" for the test-pool runs only, and only
    under the rule above.

- **2026-11-17 18:55 PST, operational: L1 runs before D2's remaining arms and D3.** L1 decides the
  test-pool agent's final choice under the 18:40 rule, so it goes first; D2 and D3 only explain the
  budget effect. D2's first arm (1,600, opp_mix 0), already running, finishes first. No run, pool,
  setting or reading changes; every arm runs at fixed iterations, so the order affects only when
  results arrive.

- **2026-11-17 18:03 PST, correction: the stated times of five entries of 2026-11-17.** I wrote these entries'
  times as estimates, and each is later than the entry actually was. The git commits and the
  OpenTimestamps proofs give the times; the entries' contents are unchanged.
  - "11:20, design: D1 and D2": committed 11:03 (e0f67db).
  - "11:45, design: D3": committed 11:20 (4804e39).
  - "18:10, design: L1": committed 17:50 (1082954).
  - "18:40, decision rule": committed 17:57 (5d1bc9b).
  - "18:55, operational: L1 ahead": committed 18:02 (6e5dc35).

  Every stated time is later than the true one, so each "registered before any run" holds with a
  wider margin. D1 started at 15:40 and L1 has not started. From now on an entry's time is taken
  from the clock when it is written.

- **2026-11-17 18:28 PST, design: L2, LCB with a dead zone, and the decision rule extended to it (the user;
  registered before any L1 or L2 run and before the test pool exists).** The user wants to try LCB
  with an additional check before falling back to the most visited action. The candidate is DZ:
  LCB's choice is played only if its mean leads the most visited option's by more than δ, otherwise
  the most visited option is played (`ALPHA_LCB_MARGIN`, off by default; code repository
  4b88b9cd). **δ = 0.013**, fixed by the rule the design document set in advance (doc/
  design-final-choice.md §5.4): the 90th percentile of the re-searched gap of the window's LCB
  overrides in M1 (592 searches, fresh world draws).
  - **L2-pol-dz:** EI-2's search at 6,400 with DZ against EI-2's policy, fair_nov2000_rest pairs
    0..1,399. These are the same pairs as L1's two policy arms, so DZ − MV and DZ − LCB are paired.
  - **L2-h2h:** DZ (side A) against the most visited action (side B), both at 6,400, rest pairs
    0..999.
  - **The decision rule (2026-11-17 17:57) is extended:**
    1. Step 1 is L1, as registered.
    2. If step 1 gives the most visited action, DZ replaces it only if both hold: DZ − MV against
       the policy has its interval above 0, and L2-h2h's interval contains 50% or lies above it.
       Otherwise the most visited action stays: the simpler rule wins unless DZ is detectably
       better.
    3. If step 1 keeps LCB, LCB stays and DZ is reported only: no head-to-head against LCB is run.
  - Outside the Holm family. Queue: right after L1 (jobs L2-*), about 13 GPU hours.

- **2026-11-17 18:30 PST, design change before any L2 run: DZ's δ = 0.007, not 0.013 (the user: neither too
  tight nor too loose, or DZ degenerates).** At δ = 0.013, DZ overrides the most visited action in
  about 1.2% of decisions at 6,400 iterations and 1.6% at the ladder's budget, against LCB's 9.0%
  and 17.2%. These are the ladder's free decisions' root statistics re-scored by the rule
  (scripts/paper/lcb_profile.py's rules; no game outcome used). That makes DZ nearly the most
  visited action, so L2 could not tell them apart at its resolution (about ±2.3 points). The entry
  of 18:28 checked only that its δ filtered noisy overrides, not where δ left the override rate.
  - **New principle:** DZ halves LCB's override rate at the tested budget, the midpoint between the
    most visited action (0%) and LCB (9.0%). By bisection on the same statistics, **δ = 0.0070**:
    4.3% at 6,400, and 6.1% at the ladder's budget.
  - Everything else in L2 and in the extended decision rule stays as registered at 18:28.

- **2026-11-17 18:43 PST, design: FP, the final-choice candidates against Foul Play on the development pool
  (exploratory; registered unconditionally, before any L1 or L2 result, so that running it does not
  depend on them).** L1 and L2 face only EI-2 itself: its policy, or its search. FP measures each
  candidate against an outside, searching agent, the one C1 and C4 face.
  - **Setup:** C1's settings (vs_foulplay.py, fixed pairs, 2 lanes, ports 8000-8001, 1,000 ms per
    decision, Foul Play's parallelism 4; EI-2 with the set model, 4 threads, the lead searched
    1 s). The pool is fair1000's first 300 pairs: a development pool. The network trained on most
    of its games, which is the same for every arm, so the paired differences stand.
  - **Arms:** FP-lcb (LCB, the v7 agent), FP-mv (the most visited action, `ALPHA_LCB=0`) and
    FP-dz (DZ, `ALPHA_LCB_MARGIN=0.007`). They are run fresh with one code version, not by
    resuming the 205-game run of 2026-11-13, which had no recorded configuration.
  - **Its role in the decision rule, a veto:** the candidate the rule picks from L1 and L2 (the most
    visited action or DZ) is not adopted if its paired difference from FP-lcb has its 95% interval
    below 0. LCB then stays. Otherwise FP is only reported. Its resolution is about ±4-5 points, so
    it can only catch a clear cost.
  - Both sides' searches are timed, so FP runs on an otherwise idle machine: right after L2, before
    D2's remaining arms (about 10 hours). Outside the Holm family.

- **2026-11-17 19:26 PST, design change before any FP run: FP runs only the arms the veto needs (the user).**
  A one-pair smoke showed about 150 s a pair, so each 300-pair arm takes 10-13 hours, and the three
  arms 30-38. The veto concerns only the candidate the rule picks, so:
  - **FP-lcb runs unconditionally**, the external baseline.
  - **FP-mv runs only if L1 and L2 pick the most visited action; FP-dz only if they pick DZ.** The
    pick is made mechanically by the registered rule from L1 and L2 alone, before FP-lcb ends.
  - If the rule keeps LCB, only FP-lcb runs, and it is reported as the baseline.
  - Everything else in FP (settings, pool, the veto) stays as registered at 18:43.

- **2026-11-18 10:06 PST, result: L1 decides step 1 of the decision rule (applied mechanically; no
  design change).** From `data/eval/diag/analysis/L1.json` (the code repository), written by the
  L1-analysis job at 09:56:
  - L1-pol-mv − L1-pol-lcb, paired on the rest pairs 0-1,399: **+6.2 points [+4.2, +8.2]** (most
    visited 77.7%, LCB 71.6%; interval clustered by team pair, the same). Above 0.
  - L1-h2h, the most visited action's score against LCB (1,000 pairs): **50.2% [48.2, 52.1]**.
    Contains 50%.
  - Both conditions hold: **the candidate is the most visited action.** L2 now decides between it
    and DZ (step 2); then FP's veto. Nothing else changes.

- **2026-11-18 21:08 PST, result: L2 decides step 2 of the decision rule (applied mechanically; no
  design change).** From `data/eval/diag/analysis/L2.json` (the code repository), written by the
  L2-analysis job at 21:08:
  - L2-pol-dz − L1-pol-mv, paired on the rest pairs 0-1,399: **−4.7 points [−6.6, −2.7]** (DZ
    73.1%, most visited 77.7%; interval clustered by team pair). Not above 0: DZ does not replace the
    most visited action, whatever the head to head.
  - Reported: L2-h2h, DZ's score against the most visited action (1,000 pairs), 49.4% [47.5, 51.3];
    DZ − LCB against the policy, +1.5 [−0.5, +3.6].
  - **The pick is the most visited action.** Per the 19:26 entry, FP-mv is released (code commit
    66c86205) and FP-dz stays held; FP-analysis needs FP-lcb and FP-mv. FP's veto decides next.

- **2026-11-19 13:19 PST, result: FP's veto does not fire; the decision rule adopts the most visited
  action (protocol v8).** From `data/eval/diag/analysis/FP.json` (the code repository), written by
  the FP-analysis job at 13:08:
  - FP-lcb 71.8% [68.7, 75.0], FP-mv 75.5% [72.4, 78.6] against Foul Play (300 pairs each, 600
    games; FP-mv's one infrastructure failure, pair 56 game 0, a team mismatch, was replayed by the
    queue's resume as the arena's rule says).
  - FP-mv − FP-lcb, paired: **+3.7 points [−0.7, +8.0]**. Not below 0: no veto.
  - **Step 5 applies.** Code commit b5c5c8e6: `LCB_DEFAULT` 1 → 0 (the most visited action is the
    default final choice of the search player and the batched bots; `ALPHA_LCB=1` /
    `ALPHA_LCB_A=1` gives LCB). Runs registered with LCB keep it by an explicit setting, so they run
    as registered: D2's remaining arms (`ALPHA_LCB=1`), D3 (`ALPHA_LCB_A=1`) and E4-lcb (A pinned
    to LCB, B the most visited). D2-1600-om0.5, running since 13:08, started on the earlier code,
    whose default was LCB: the same setting.
  - Still to do under step 5, all before the test pool's first game: the protocol acceptance on
    the v8 code, the tag paper-protocol-v8 on the accepted commit, and the paper's method,
    tab:tuned, appendix F and limitations. The ladder stays reported as played (LCB).
  - A note on FP-lcb (no change to any rule): on the 205 games the unrecorded run of 2026-11-13
    played (fair1000 pairs 0-102), it scored 78.5%; FP-lcb, the same agent and the settings that
    run's command lists, scored 69.8% on those same games (72.9% on the other 395). About two
    standard errors; that run's configuration was not recorded, which is why FP re-ran it. FP-lcb's
    600 games replace it wherever it is cited.

- **2026-11-19 14:30 PST, design (before v8 is tagged and before any test-pool run; the user's
  decisions): E3-usage cut; E14 built into v8.**
  - **E3-usage is cut** (registered 2026-11-13, held "needs v8": its usage-only belief switch was
    never built). It overlaps E3-w32 (the set model against the base belief). Recorded as cut in
    the run tables; no result exists or will.
  - **E14 gets its runner in v8** (registered 2026-11-14: Kakuna against Foul Play, 1 s, fair_test,
    both seats, a calibration of the harness against the public ordering). The design, fixed now:
    - Kakuna is side A with C2's settings (GPU, its team-preview lead by argmax, the flash
      attention), Foul Play side B with C1's (1 s, parallelism 4); fair_test's 300 pairs, the
      paired schedule (each pair's teams exchanged, the challenger alternating within a pair),
      2 lanes, one game at a time per lane, as in C1 / C2.
    - Neither side is our bot, so the result comes from the server: a dedicated local Showdown
      copy at the same commit as the others, with `logchallenges` on so that it saves every
      battle's log (players, winner, turns, both teams), on its own port. Each game's row takes
      the winner, the turns and the team check (both teams' species against the schedule's) from
      that log; nothing is read from either agent's own output.
    - The scoring rules are C1's: a game at or past the 300-turn cap is a draw; a game whose
      teams differ from the schedule's, or that never finished (a process exit, no finished game
      within the game timeout), is an infrastructure failure, replayed by the resume up to the
      arena's limit (a crash of either agent counts as infrastructure here, not as a loss, since
      the log alone cannot tell an agent's failure from the harness's; reported). Foul Play's
      species check (#68) applies as for C1.
    - E14 stays last in the queue and exploratory; it is read only as the ordering of the two
      outside agents in our harness. A one-pair smoke on the development pool before release, as
      the other new run types.

- **2026-11-19 14:52 PST, E14's runner built (code commit 4f17c249; v8 not yet tagged; no
  test-pool run).** As designed at 14:30: `eval.outside_pair` with `scripts/vs_outside.py`, the
  logging server (`scripts/start_showdown.sh` with `SHOWDOWN_LOGGED=1`, a copy of the same
  Showdown commit 965a535 on port 8010, `logchallenges` on), paper-queue kind `outside`; E14's run
  entry now holds for the v8 acceptance's one-pair configs game and the species check. E3-usage
  removed from the run file (cut). A one-pair smoke on fair1000 before the acceptance: 2 games,
  seats and teams as scheduled (team check passed both), Kakuna on the real flash attention, and
  the server's winners agree with Foul Play's own log. Exploratory; no result used.

- **2026-11-19 19:41 PST, a harness fix in v8 (the user's decision; code commit 606b475a; v8 not
  yet tagged; no test-pool run).** The arena's lanes (`eval_pairs.py`: C5-C11, E3-E5, E12, the
  GPU runs) kept one pair of players for all their games. A player whose login failed (a
  handshake timeout under load, seen at the start of D2-6400-om0, its resume and D2-6400-om0.5)
  never played, and every later game of its lane timed out after the 2-hour game timeout as an
  infrastructure failure: the run could not finish without a manual restart. Now both players
  must be logged in before each game (within 120 s), and a lane whose players are not, or whose
  game timed out without starting, gets new players for the games left. A game that started is
  scored exactly as before; the unstarted games stay infrastructure failures, replayed by the
  resume as the arena's rule says. The outside-agent lanes (eval.external) already restarted
  this way.

- **2026-11-19 21:09 PST, design: D4, opp_mix against SL's policy (the follow-up the 11:45 entry of
  2026-11-17 allows once D2 supports the opponent-model explanation; registered before any D4 run
  and before D-analysis; the user's decision).** D2 (computed from its logs, the analysis job runs
  after D3): at 6,400 iterations opp_mix 0.5 − 0 was +5.8 points [+2.9, +8.7], and 6,400 with
  opp_mix 0.5 was +3.8 [+1.0, +6.6] over 1,600 with opp_mix 0: the drop removed, so the
  explanation is supported by the registered rule. But D2's opponent is EI-2's own policy, the
  very model opp_mix mixes in, so its gain is an upper bound.
  - **D4:** D2's CPU setting (SearchPlayer at fixed iterations, 32 worlds, 4 threads, no early
    stop, LCB on as D2, the rule's lead) at 6,400 iterations, EI-2's search with opp_mix 0 and 0.5
    against SL's policy alone (p_mb, as D3), fair_nov2000 pairs 0..599. The opponent is not the
    model opp_mix mixes in (EI-2's prior).
  - Reading, fixed now: the paired difference opp_mix 0.5 − 0 with its 95% interval (unadjusted).
    Above 0 = opp_mix helps against an opponent it does not model exactly; containing 0 = not
    detected there; below 0 = it costs. About ±3.4 points.
  - Outside the Holm family; not used for v1 or v8 (opp_mix stays off in the protocol); reported
    with D1-D3 and in issue #7. Queue: after D-analysis (jobs D4-*), about 7 CPU hours.

- **2026-11-20 06:16 PST, v8's first acceptance pass did not pass; the tag moved before any
  accepted run (no test-pool run).** The pass on f06037c0 (04:19-06:12, report
  data/eval/acceptance/20261120-0419.md in the code repository) passed gate, infra, agent and load,
  and 43 of its 44 configs, among them C1-C5 resolving to the most visited action (lcb 0), E4-lcb's
  side A to LCB (lcb 1) and E14's two games. It failed E4-leaf-r2 on an acceptance rule (a
  replicate was judged as a GPU run; its resolved settings equal E4-leaf's). Reviewing it, I found
  the paper queue's guard list missing E14's runner and the logging server's setup. Code commit
  2af035d8: both added to the guard list (and the runner to the heavy jobs), and the acceptance
  judges a replicate by its base run's rules. Tag paper-protocol-v8 moved to 2af035d8; the full
  acceptance runs again on it, nothing reused from the first pass.

- **2026-11-20 08:28 PST, v8's second acceptance passed; then the scripts' move, and the tag moved
  once more before any test-pool run (the user's request).** The full acceptance on 2af035d8
  (06:16-08:18, report data/eval/acceptance/20261120-0616.md) passed every step. Then, so that the
  registered runs' records carry the final paths from the start, the paper-only scripts moved to
  `scripts/paper/` (paper_queue, paper_results, paper_runs.json, paper_acceptance, diag_queue,
  diag_runs.json, diag_analysis, diag_fit, fair_pool, fair_watch, gxe_consistency,
  ladder_window_analysis) and the evaluation tools to `scripts/eval/` (eval_pairs,
  eval_pairs_opponent, vs_foulplay, vs_metamon, vs_outside). Code commit 7d387185: paths, the
  scripts' roots and loaders, the guard and heavy lists, the restart script, tests and docs; no
  behaviour change (1,935 tests pass; every moved script starts). Tag paper-protocol-v8 moved to
  7d387185, and the full acceptance runs a third time on it. Entries before this one cite the old
  paths (`scripts/<name>`).

- **2026-11-20 10:27 PST, protocol v8 accepted (before any run on the test pools).** Tag
  paper-protocol-v8 = code commit 7d387185. The full acceptance on it (08:28-10:27, report
  data/eval/acceptance/20261120-0828.md, passed.json) passed every step: gate, infra (local and
  Foul Play), agent (ours, ours against Foul Play, Foul Play's crash), the full-load checks (C7,
  C5, C11: every game natural, no search fallback) and the configs of all 44 playable registered
  runs (E16 optional, not built), among them C1-C5 resolving to the most visited action (lcb 0),
  E4-lcb's side A to LCB (lcb 1), E14's two games scored from the logging server, and E4-leaf-r2
  judged as E4-leaf. The paper queue runs on paper-protocol-v8 from 10:27 and waits for fair_test.
  v8 is final for the registered runs (the user, 2026-11-17: once the final version is fixed, it is
  not changed).

- **2026-11-20 10:48 PST, holds released and two development-pool diagnostics registered (before
  any test-pool run; the user's decisions).**
  - **Smoke holds released.** C11, C11-r2, E11-ref, E11-pol, E11-sl, E11-det, E11-leaf, E12 and
    E3-n4-6400 were held for a one-pair smoke of their resolved configuration on the development
    pool; the v8 acceptance's configs step (report data/eval/acceptance/20261120-0828.md) played
    each, all ok. Released. E13 and E14 keep their other holds (Foul Play's species check, and
    E13's condition on C4), their smoke part done.
  - **E6b-mv (exploratory, development pool):** E6b's design at 1,600 iterations (each network's
    GPU search against its own policy, fair_nov2000 pairs 0-599) with protocol v8's final choice,
    the most visited action, for SL, EI-1 and EI-2. Reading, fixed now: the same contrasts as
    E6b's (round 1, round 2, last − first), each with its 95% interval, beside E6b's (LCB) on the
    same pairs; and each network's most visited − LCB difference. It checks that the generational
    shrink of the search's margin does not depend on the final-choice rule. About 3 GPU hours.
  - **FP-om (exploratory, development pool):** FP's design (C1's settings against Foul Play,
    fair1000 pairs 0-299) with the v8 agent and opp_mix 0.5 (`ALPHA_OPP_MIX_A=0.5`), paired with
    FP-mv (the most visited action, opp_mix 0, same pairs). Reading, fixed now: FP-om − FP-mv with
    its 95% interval; above 0 = opp_mix helps against an outside agent at 1 s (D4: +5.1 against
    SL's policy at 6,400 iterations). FP-mv ran on code before v8's tag with the same agent
    settings; the difference in code (the arena's login recovery, E14's runner) does not touch a
    started game. About 9 hours, timed: runs alone.
  - Both outside the Holm family; neither changes v8 (opp_mix stays off); reported as v2 evidence
    and future work (issues #92, #7). Queue order: E6b-mv, then FP-om.

- **2026-11-20 11:14 PST, design: V8, the expert-iteration diagnostics' search arms again with protocol v8's
  final choice (exploratory, development pool; the user's decision, "更干净，我们也有时间"; before
  any of their runs and before any test-pool run).** The diagnostics' search arms ran with LCB,
  the default until v8. Their policy-only arms have no final choice and stand as they are; the
  final-choice tests (D1, L1, L2, FP) and the opp_mix diagnostics (D2-D4, LCB pinned) compare
  rules and stand as registered.
  - **Arms, each as its original (bots, models, pool, pairs, iterations) with the most visited
    action, the v8 default:** E6b's three (SL, EI-1, EI-2 against their own policy, 1,600
    iterations; 1,200 / 600 / 1,200 pairs) and E6b-budget's three (6,400 iterations, 600 pairs
    each); E7-r2's four search arms (EI-2 seeds 1-4 against EI-1); E10's search arm; E6a's
    search arm (50% data); E9's and E9b's search arms (2,000 pairs each).
  - **E6b-mv (registered at 10:48, not run) is replaced by the E6b arms here**, at E6b's own pair
    counts instead of 600.
  - **Reading, fixed now:** every arm and every contrast its original entry registered, computed
    on the v8 arms, reported beside the LCB numbers on the same pairs; and each arm's v8 − LCB
    paired difference. Nothing is read as a test of a hypothesis that the original entries did
    not register. The paper reports the v8 numbers in the main text and the LCB ones in the
    appendix.
  - **Order:** E6b, E6b-budget, E7-r2, E10, E6a, E9, E9b, then FP-om (10:48). About 36 GPU hours
    plus FP-om's 9. If fair_test is built first, the diagnostics queue pauses and the registered
    test-pool runs go first; the rest of V8 runs after them.
  - Outside the Holm family (the diagnostics' Holm family stays as it was computed on the
    registered runs).

- **2026-11-20 11:37 PST, Foul Play's species check implemented and applied to forum2025; E15-foulplay released
  (before fair_test exists and before any test-pool run).** The rule (2026-11-14 morning, #68):
  pairs with a species absent from Foul Play's frozen 2026-10 statistics are set apart, reported
  separately. Implementation, fixed now (code commit da3d2293, scripts/paper/fp_species_check.py):
  - The statistics are Foul Play's gen9ou chaos stats cache (external/foul-play/fp/data/
    smogon_stats_cache/gen9ou-0.json, sha256 b077ff17...); names compare as Showdown ids.
  - **A forme counts as known when it or its base species is in them** (Keldeo-Resolute,
    Maushold-Four, Sinistcha-Masterpiece, Polteageist-Antique, Greninja-Bond and the like are keyed
    by the base species). Evidence: FP-lcb's and FP-mv's 1,200 games on fair1000's first 300 pairs,
    which hold such formes (Keldeo-Resolute in pairs 1, 6, 12, ...), had no Foul Play failure. With
    exact names only, fair1000 would set apart 57 pairs, none of which ever failed; with the base
    rule, none.
  - Its output is paper_results.py's --exclude-pairs file (data/eval/paper/fp_species_<pool>.json,
    with the pool's meta hash and the statistics' hash).
  - **forum2025 (E15-foulplay):** 4 pairs set apart, 36, 53, 185 and 197 (Cranidos, Girafarig and
    Spoink in 36 / 53; Raboot in 185 / 197), all within E15's first 300 pairs. E15-foulplay's hold is
    released; its primary estimate excludes them, their games are reported beside it.
  - fair_test gets the same check as soon as it is built; C1, C4, C4-ext, E13 and E14 stay held
    until then.

- **2026-11-20 12:34 PST, order change before any test-pool run (the user's decision): V8 and FP-om finish first.**
  The 11:14 entry let the test-pool runs go first if fair_test were built before V8 ended. Now the
  diagnostics queue finishes V8 and FP-om first, and the paper queue (paper-protocol-v8) starts
  after them; fair_test's collection and build go on meanwhile (crawl and watch services), and
  its manifest is timestamped as soon as it is built, before the pool's first game, as
  registered. No run, pool or reading changes; only when the test-pool runs start.

- **2026-11-21 07:21 PST, design: W1, wasteful actions under the two final choices (exploratory, development
  pool; the user's decision).** The LCB final choice was first adopted after odd actions were seen
  with the most visited one (a recovery move at full HP, a hazard already at its limit). L1 showed
  LCB weaker; whether it had reduced those actions was never measured.
  - **Runs:** L1's design with replays kept: EI-2's GPU search at 6,400 iterations against EI-2's
    policy, fair_nov2000_rest pairs 0-599, once with the most visited action (W1-mv, the v8
    default) and once with LCB (W1-lcb, `ALPHA_LCB_A=1`). About 2 h each.
  - **Measures, fixed now, side A's decisions from the replays:** (a) a recovery move (Recover,
    Roost, Slack Off, Soft-Boiled, Milk Drink, Moonlight, Morning Sun, Synthesis, Shore Up, Rest)
    used at full HP; (b) a hazard move when the opposing side is at its limit (Stealth Rock or
    Sticky Web already up, Spikes at 3 layers, Toxic Spikes at 2); (c) a status move (Toxic,
    Will-O-Wisp, Thunder Wave, Spore, Sleep Powder, Hypnosis, Yawn, Glare, Nuzzle excepted) into a
    target already statused. Each as a rate per 1,000 of side A's move decisions, with a 95%
    interval clustered by pair; the paired difference most visited − LCB. Descriptive: it informs
    v2 (dropping actions known to fail) and is read as no test.
  - Outside the Holm family; not used for v8. Queue: after FP-om.

- **2026-11-21 18:45 PST, the test pool's rating floor: both sides >= 1400 (was 1500), before fair_test is
  built (the user's decision; no fair_test result exists and no team of the new games was seen).**
  - **Why:** collection is too slow for the 11-26 date. On 2026-11-21 at 1500, 993 games were
    eligible but only 241-246 passed the repeats rule (need 330): 675 were repeated
    compositions. Eight eligible games came in over the last 8 h. The pool only needs teams
    people actually use; in mirrored pairs the replay's own play never enters the test, and
    1400-1499 players mostly bring ordinary teams (the user's judgment). A lower floor adds
    distinct compositions, which is what the repeats rule keeps. 1300 was not chosen: odd teams
    become common lower down. Seen before the decision: only the crawl index's counts by rating
    (1142 listed games at 1400-1499 since 11-14, not downloaded) and the watcher's counts above.
  - **What changes:** fair_test's eligibility is both sides rated >= 1400 (`fair_watch.py
    --min-rating 1400`, passed to `fair.clean_candidates` / `clean_build`; recorded in the
    pool's meta.json rule). fair_confirm, which follows fair_test's rules, uses the same floor.
    The crawl downloads games listed at >= 1400 (`crawl_fresh_loop.sh`), with a one-off backfill
    from 2026-11-14.
  - **Unchanged:** the window (from 2026-11-14 00:00 UTC), the repeats rule (each (player,
    composition) once, a player in at most 3 pairs), the seed 9300, the 330-game build trigger and
    300 pairs, the fill (Smogon 2026-10 >= 1500 statistics), every run, budget and reading rule, and
    the 11-26 collection fallback.
  - **Added, descriptive (not confirmatory):** the description table gives the share of pairs
    with both sides >= 1500; for C1-C4, the score on that subset is reported beside the primary
    estimate (pair-clustered 95% interval). The confirmatory result stays the one on all pairs.
  - **Paper:** the test pool is described as >= 1400, the development pools' 1500 stated beside it,
    in the data section, the splits table and the departures table.

- **2026-11-21 18:54 PST, a quality check of fair_test after its build, before its first game (the user's request;
  fixed before the build).** Script `scripts/paper/pool_quality.py` (code repository), run on the
  built pool; its report is kept beside the manifest.
  - **Defects (a build error):** for each side, the team file's six species equal the replay's
    team preview; every move, item, ability and Tera type the replay reveals for that side is in
    the team file; Showdown's validator passes (as in the build); `fair.validate_clean` passes.
    A defect is a bug: the code is fixed and the whole pool rebuilt by the same rule and seed, its
    new manifest timestamped, with a dated entry. Pairs are never dropped or swapped by hand.
  - **Descriptive (reported; every pair kept):** game length in turns (games over by turn 3
    counted); the share of each side's moves, items, abilities and Tera types revealed rather than
    filled; the ratings (the share of pairs with both sides >= 1500); species under 1% usage in
    Smogon's 2026-10 >= 1500 statistics; the same six species in more than one pair; Foul Play's
    species check (registered 2026-11-20). These are real ladder teams and stay.
  - **Anything else that looks wrong but is not a defect:** a dated entry and the user's decision
    before any run on fair_test; any change applies as a rule to the whole pool, never to chosen
    pairs.

- **2026-11-21 20:55 PST, fair_test built and checked, before its first game.** Built 2026-11-22 04:50:34 UTC
  (code be491458), floor >= 1400: 2,882 shard games, 2,123 eligible, 543 after the repeats rule
  (1,412 repeated compositions, 168 over the player cap), 300 pairs drawn (9 skipped as invalid);
  `fair.validate_clean` passes. Its manifest is timestamped in registry-stamps/20261121d.
  - **Quality check** (entry above; report `data/eval/paper/pool_quality_fair_test.json`): **no
    defect** -- every side's species, formes sent in and revealed moves, items, abilities and Tera
    types are in its team file. Notes only: 44 Ogerpon Tera abilities, 7 Sticky Barbs.
    Descriptive: 3 games over by turn 3 (median 22 turns); a side's moves revealed: median 42%;
    the lower-rated side in the 1400s in 181 pairs, 1500s 78, 1600s 37, >= 1700 4 (both sides >=
    1500: **119 pairs**; among the 2,123 eligible games the 1400s are 49%: the repeats rule drops
    more of the higher-rated games, whose players and teams repeat more); 178 pairs hold a species
    under 1% usage at >= 1500 (Cloyster 24 sides); 34 compositions in more than one pair, the most
    common one (Cloyster, Dragonite, Hatterene, Iron Treads, Ninetales-Alola, Ogerpon-Wellspring)
    in 9 pairs, by different players.
  - **Foul Play's species check** (`data/eval/paper/fp_species_fair_test.json`): no pair set apart.

- **2026-11-21 21:13 PST, correction (an independent review, Fable): FP's interval.** The diagnostics' analysis
  clustered every run by the default pool's (fair_nov2000's) source games; FP-lcb, FP-mv, FP-dz and
  FP-om ran on fair1000, whose 300 pairs come from 300 games. FP-mv − FP-lcb is **+3.7 points
  [−0.8, +8.2]**, not [−0.7, +8.0] (the 2026-11-19 entry, which used the wrongly clustered
  interval); not below 0, so the veto check's outcome and protocol v8 are unchanged. FP-om: −3.0
  [−7.7, +1.7], as first reported. The runs on fair_nov2000_rest (L1, L2, W1) are unaffected: its
  manifest lists the same source games as fair_nov2000's. The analysis now clusters each run by
  its own pool (code 2bc554d5).

- **2026-11-21 21:22 PST, the readings of V8, FP-om and D2 / D4 after an independent review (Fable) and the
  user's agreement; no run changes.**
  - **Analyses added to scripts/paper/diag_runs.json** (descriptive, computed before only by hand):
    V8's E6a search 100% (four seeds) − 50% (+0.0 points [−2.9, +3.0]), all three networks'
    6,400 − 1,600 (+0.7 [−1.0, +2.3]), 1,600's last − first on pairs 0-599 (−6.2 [−9.1, −3.2]) and
    the shrink's budget difference (+0.6 [−3.6, +4.9]); D2's interaction (+3.2 [−0.8, +7.3]). The
    cross-budget contrasts stay descriptive, as E6b-budget's registration says; their p values
    are not read.
  - **Readings revised:** E6b-budget's drop from 1,600 to 6,400 was the LCB final choice's (about
    7 points at 6,400 against 1 to 2.5 at 1,600); with the most visited action no generation's
    margin differs between the budgets, and the generational shrink holds at both (−85 Elo at
    1,600, −69 at 6,400). D2's "two contributing causes" is withdrawn: the CPU drop at opp_mix 0 was
    not resolved and V8 shows none, so opp_mix is a separate gain measured with LCB against policy
    opponents, not an explanation of a drop. D4's "may carry to people" is withdrawn after FP-om
    (no gain against Foul Play under v8). opp_mix stays off.
  - **Paper:** the main text and appendix C use the V8 numbers for every search arm (LCB's in the
    run table and one sentence); appendix G's opponent model gets D2 / D4 / FP-om as development
    evidence with what they do not identify.

- **2026-11-21 21:40 PST, holds released for the test pool (before its first game).** Foul Play's species check
  of fair_test is filed (data/eval/paper/fp_species_fair_test.json, snapshot 20261121e): no pair
  set apart, so the runs against Foul Play use all 300 pairs. C1's, C4's and E14's holds are
  released (code 519511cf; the code guard: the working tree equals paper-protocol-v8 apart from the
  holds). C4-ext stays held until C4 is done; E13 keeps its condition on C4's 150-pair lower
  bound; E16 stays held. The paper queue starts on fair_test (tag paper-protocol-v8) once W1, the
  last diagnostic, is done, so that no diagnostic is left waiting behind it.

- **2026-11-22 07:11 PST, the manual check of C1's first failure (the user's decision, applying the registered
  rule).** Pair 35 game 0: Foul Play exited at its first request, before turn 1 ("Could not find
  keldeoresolute in team_dict"): its team holds Keldeo with Secret Sword, which Showdown turns into
  Keldeo-Resolute at the battle's start, and Foul Play's own team loading (fp/battle/state.py) does
  not match the forme. The harness's classifier called it infrastructure (an exit before turn 1).
  By the registered rule ("any other crash of Foul Play stays its agent failure"; failure classes
  by pattern are a heuristic, the counts after the manual check), it is **Foul Play's agent
  failure: the game is lost by Foul Play**, and the registered sensitivity estimate without
  agent-failure pairs is reported beside it. fair_test holds two such sides (pairs 35 b and 194 a,
  Keldeo with Secret Sword under its base name; sides named Keldeo-Resolute load fine), so at most
  two games in each run against Foul Play (C1, C4, E13, E14). The protocol's code stays frozen:
  the classification is applied at analysis by scripts/paper/manual_checks.py, which writes a
  checked copy of the log (the original kept) from data/eval/paper/manual_checks.json.

- **2026-11-22 13:50 PST, design: E17, the policy alone against Foul Play (exploratory; the user's request,
  before any such game).** The network's policy without search (`p_ma`, E11-pol's settings: the
  mean prior over 32 worlds of the reference belief, argmax, `ALPHA_POLICY_WORLDS_A=32`,
  `ALPHA_POLICY_TAU_A=0`) against Foul Play with C1's settings (1,000 ms, parallelism 4), fair_test
  pairs 0-299, k = 1, Foul Play's species check and manual checks as C1's. With E11-pol (the same
  policy against Kakuna) it measures what the network alone (741,866 parameters; Kakuna has about
  142M) does against each outside agent, read beside C1 and C2: the search's contribution against
  that opponent, and the ranking's (non-)transitivity with E14. Reading: the score with its 95%
  interval; E17 − C1 and E11-pol − C2 on the same pairs (paper_results.py --diff), descriptive.
  Outside the Holm family. It is not added to paper_runs.json (the queue's frozen file under
  paper-protocol-v8): it runs after the paper queue, with the same tagged code, alone on the
  machine (scripts/eval/vs_foulplay.py p_ma --fixed-pairs --lanes 2 --ports 8000 8001 --search-ms
  1000 --parallelism 4 --replays --pool data/derived/teams/pools/fair_test --pairs 300, with
  ALPHA_GAME_TIMEOUT=7200), its versions recorded as the queue's runs are. Earlier evidence
  (2026-11-01, wide200, older networks): the policy alone scored 44% against Foul Play at 200 ms.

- **2026-11-22 15:38 PST, a departure from the reporting rule: the first replicates' scores were looked at
  (disclosed; found by an independent review).** The rule of 2026-11-14 morning ("Reporting at the
  v1 cut") says the first replicates played early as the shared-code check are not analysed or
  looked at before their comparison is complete; only their end reasons and failure counts. On
  2026-11-22 the assistant that runs the queue computed each one's score as it finished and
  reported it to the author: C5 (replicate 1 of 2) at 01:58 PST, C7 (1 of 4) at 02:33, C8 (1 of 4)
  at 03:08, C9 (1 of 4) at 03:49, C6 (1 of 4) at 04:23; the scores went into the code repository's
  doc/results.md, issues #72, #73, #74, #79, and the paper's draft (from 14:37). Only the author and
  the assistant saw them. **Nothing in the protocol changed after the look:** no run, replicate,
  pool, setting, order, stopping rule or analysis of C5-C9 (or of any other run); the queue went on
  as registered. The paper's wording was drafted from them and is withdrawn: until each comparison
  is complete, the paper lists C5-C9 as in progress with nothing of their partial results, as
  registered, and the departures table records this look. The final estimates are computed as
  registered, from all replicates. A guard now stops the scoring of an unfinished comparison
  (scripts/paper/harvest.py in the code repository). C1 and C2 (one replicate each) are finished
  comparisons and stand.

- **2026-11-22 15:42 PST, design: E18, one shared tree against a tree per world at equal time (exploratory; the
  user's decision after an independent review, before any such game).** C6 compares the two at equal
  iterations; the review's main objection is that the separate trees take less time per decision.
  E18 gives them the shared tree's time. Its motivation is a health figure of C6's first replicate,
  the decision latency (median 0.39 s for 32 trees of 50 iterations against 3.97 s for the shared
  tree), not its score.
  - **Design:** C6's (g_ma, the shared tree at 1,600 iterations, against g_mb with
    `ALPHA_DETERMINIZE_B=32`), with side B's total iterations `ALPHA_SEARCH_ITERATIONS_B=X`
    (X/32 per tree), fair_test pairs 0-299, k = 1.
  - **X, fixed before the run on the development pool only:** X = 16,000 (500 per tree, the ratio of
    those latencies). A calibration of 20 pairs of fair_nov2000 measures both sides' median latency
    under the run's load; if B's is not within 15% of A's, X is scaled by A's / B's, rounded to a
    multiple of 1,600, and measured once more; that X is used whatever the second measurement shows.
    The calibration's scores are not computed.
  - **Reading:** the shared tree's score with its 95% interval, both sides' measured latency and
    iterations; descriptive, outside the Holm family; read beside C6 (equal iterations) once both are
    complete. After the paper queue, with E17, alone on the machine, the same tagged code.

- **2026-11-22 15:50 PST, an added descriptive analysis: intervals with pairs clustered by player (an independent
  review's suggestion; added after C1 and C2 were scored, so it is reported as a sensitivity check
  and changes no reading).** A player can appear in up to three pairs of the test pool. For every
  finished comparison, beside the registered interval, a bootstrap over clusters of pairs that
  share a player (the connected components of the pairs-share-a-player graph; 10,000 resamples,
  seed 0) gives a second 95% interval. Reported in the appendix with the registered one; the
  registered interval stays the primary.

- **2026-11-22 16:10 PST, an added sensitivity analysis for the comparisons whose first replicate was looked at
  (the user's decision; before any of their later replicates has run).** For C5, C6, C7, C8 and
  C9, beside the registered estimate from all replicates, an estimate from the replicates that
  nobody saw before their comparison was complete is reported: C5 from its second replicate, C6-C9
  from replicates 2-4 (and, where it is played, fair_confirm's), pooled the same way. It is
  descriptive and changes no reading; if the two estimates differ by more than their intervals
  allow, the paper says so. No run is repeated or replaced.

- **2026-11-22 16:41 PST, two readings made precise (an independent review's points; before any affected game).**
  - **The unseen-replicate estimate for C5-C9** (entry of 2026-11-22 above): both estimates are
    reported with the number of replicates and, where played, the second pool's contribution;
    whether they disagree is judged by their paired difference over the same pairs (with the same
    pool and pair weights), not by the overlap of two intervals. Both use the same teams and the
    all-replicate estimate contains the unseen replicates, so this difference isolates the early
    replicate's influence. Descriptive.
  - **E17 and E11-pol's references:** E11-pol minus Espeon's fixed-budget score against Kakuna (both
    with the heuristic lead) isolates adding the fixed-budget move search under a common lead;
    E17 minus C1 and E11-pol minus C2 compare the policy with the timed search, its searched lead
    included. All three are reported as the policy's score minus the reference's, descriptive.

- **2026-11-22 18:50 PST, correction: the weighted sensitivity estimate's tie-break (after C1 and C2 were scored;
  no reading changes).** The first implementation of the entry of 2026-11-15 09:10 assigned a game
  blocked on both sides to the holder of the game's first side, not to "the first such kept game in
  the draw's order". Corrected in the code repository's `scripts/paper/sensitivity.py` (commit
  4645e557): C1 74.4% [70.2, 78.5] became 75.3% [70.9, 79.5], C2 84.8% [80.9, 88.5] became 84.8%
  [80.8, 88.7]; assigned games 1,130 became 1,205, Kish's n 156 became 139. Both points stay inside
  the unweighted intervals, so the registered reading is unchanged. A reading the entry did not spell
  out, made with this correction: a game skipped only for the player cap (or with one player on
  both sides) blocks no kept pair and is not assigned. The first figures appeared only in a draft
  of the paper and its review.

- **2026-11-24 01:07 PST, an inadvertent view of a partial count during C4 (disclosed; no reading changes).**
  While checking why C4's lane 0 had been idle since 23:50 (its Foul Play process was waiting for a
  challenge after a game ended at the turn cap), the last lines of Foul Play's own lane-0 log were
  printed in full. Foul Play writes a running win/loss count for its lane after each game, so its
  count over that lane's games so far was seen. It was not written down, not computed further and
  not used: C4's design, stopping, adjudication and reading are unchanged, and C4 is scored only
  once complete, as registered. From now on outside agents' logs are read only through filters that
  drop result lines. The idle lane is left to the harness's registered recovery (a game not ended
  within GAME_TIMEOUT = 7,200 s is an infrastructure failure, the lane restarts with fresh accounts
  and the match is replayed).

- **2026-11-24 06:07 PST, a stated caveat for E3-w32's reading (before E3 is played; no design change).** The test
  pool's hidden parts are drawn from usage statistics slot by slot, close to the base belief's own
  fallback, while the set model proposes coherent sets; the comparison may therefore favor the base
  belief by an unknown amount. E3-w32 is reported as registered (exploratory, k = 1), with this
  caveat beside it; a difference in either direction is read with it. Raised in a consultation on
  the paper's framing; the set model stays a component, not a contribution.

- **2026-11-24 06:35 PST, a conjecture recorded before C4 is complete (exploratory; no design change; either outcome
  is reported).** C3 − C2 was −6.7 points [−10.6, −2.8]: against Kakuna, Espeon at 7 s scored lower
  than at 1 s. The author's conjecture: the search models the opponent inside its tree as a
  PUCT searcher guided by our network, so a deeper search prepares for an opponent that "thinks"
  more levels ahead than Kakuna, which samples from its policy without search, and over-prepares
  against it; against Foul Play, itself a searcher, that assumption fits better, so the extra time
  should not cost score there. **Prediction:** the registered contrast C4 − C1 (on C4's pairs) is
  not markedly negative, and higher than C3 − C2. **Reading (descriptive, no correction, outside
  every primary decision):** on the pairs both contrasts share (C4's first 150), the paired
  difference (C4 − C1) − (C3 − C2) with its 95% interval; the conjecture is "consistent" if that
  interval lies above 0, "not supported" if it includes 0 or lies below. A consistent result does
  not establish the mechanism: Foul Play also gains time from 1 s to 7 s, and C3 and C4 differ from
  C2 and C1 in lanes and in the early stop. A test of the mechanism would vary the opponent model
  inside the search (registered separately if run). No score of C4 has been computed or seen
  before this entry (the inadvertent view of 2026-11-24 01:0x is disclosed above).

- **2026-11-24 07:22 PST, C4's first part done; the readings it triggers (as registered).** C4 (pairs 0-149) is
  complete: 69.3% [64.5, 74.2] against Foul Play at 7 s; one Foul Play failure after the registered
  manual check (the Keldeo-Resolute crash, as in C1), two protocol draws at the turn cap.
  (1) E13's condition -- "E13 runs only if C4's 150-pair 95% lower bound is below 60%" -- is not
  met (64.5%): E13 is not run and is reported as registered. (2) C4-ext's hold is released, as
  registered ("once C4 is done, never before"); it runs in the registered order. (3) The conjecture
  of snapshot 20261124c: (C4 − C1) − (C3 − C2) on pairs 0-149 is +3.0 points [−4.8, +10.8]; by its
  registered reading the conjecture is not supported (the interval includes 0). It stays an
  exploratory note.

- **2026-11-24 07:38 PST, E19 registered: Espeon at 7 s against Espeon at 1 s (exploratory; not in v1; guidance for
  the ladder's budget).** Motivated by C3 − C2 (−6.7 points against Kakuna) and C4 − C1 (−3.3
  [−8.9, +2.2] against Foul Play): does more time help Espeon against itself? Design: the reference
  configuration on both sides (EI-2, set model, 32 worlds, most visited action, searched lead),
  the timed CPU search on four threads, side A at 7 s (with its early stop from 3 s) and side B at
  1 s, two lanes as in C1 and C4, PYTHONHASHSEED 0. Pool: the development pool fair_nov2000, pairs
  0-299, not the test pool (a run designed after test-pool results; its purpose is the ladder's
  setting, not a paper claim). When: after the paper queue, E17 and E18, so that no v1 run waits for
  it. Code: a per-side search-time setting is added after the queue (default off, behaviour
  bit-identical when unset); the commit is recorded with the run. **Reading (descriptive):** side
  A's score over the pairs with its 95% interval, both sides' median and p90 latency and
  iterations; no decision rule, no correction; it informs, and does not decide, the ladder's
  budget. A 3 s arm may be added later by a dated entry before it runs.

- **2026-11-24 20:23 PST, C10's replicate check without replays (a registration oversight; disclosed; before C10's
  score is computed or seen).** The entry that made the check exact says every replicated run keeps
  its replays (`--replays` added to C5 and C7-C9; C6, C11 and the outside-agent runs had it), but
  C10's two runs (E4-leaf, E4-leaf-r2) were registered and played without `--replays`; no other
  replicated run lacks them. The exact check therefore cannot be run on C10. What was done instead,
  with no score, win count or per-side result looked at: (1) the coarse check as first registered
  (turns, result, both sides' decision counts, both leads; threshold 1%): 10 of 1,200 games (5 game
  pairs) share a signature, 0.83%, below its threshold. Since the coarse share only bounds the exact
  share from above, it does not by itself show the exact share below 0.5%. (2) For those 5 game pairs
  (12-36 turns), the logged iteration counts of side A's first five decisions differ between the
  replicates at every decision: the searches were not repeats. Both sides use a timed four-thread
  search, which a seed does not determine. The rule's lead is shared by design. Our reading:
  no sign of a seed fault, and C10 is read as registered, with this check and the oversight stated
  beside it (appendix F's departures table). harvest.py gets an explicit coarse-only path, used
  only for runs registered without replays (C10 alone).

- **2026-11-25 04:16 PST, the sensitivity analyses applied to the variant comparisons too (descriptive; a
  scope note, after some of them were scored).** The weighted estimate (entry of 2026-11-15 09:10)
  and the 1500+ subset (entry of 2026-11-21 18:45) were registered for C1-C4. From C10 on
  (2026-11-24 20:40) the same analyses were computed for every finished variant comparison as well
  (C10, C5, C7, C8, C9, then C6 and C11), each with its replicates pooled as harvest.py pools them,
  and reported for every one whatever it shows. For these comparisons they are additions, not
  registered analyses, and the paper marks them so. The reading rule of 2026-11-15 ("outside the
  unweighted interval: both numbers in the main text, the claim limited to distinct teams") binds
  C1-C4; for the variants, a weighted point outside the interval is stated beside the result in
  the main text, by analogy, and changes no decision. C6's weighted point, 70.7% [68.4, 73.0], lies
  just outside its unweighted interval [71.0, 74.7]; C6 is the first such case.

- **2026-11-25 04:17 PST, correction of a time in the entry above (no other change).** "From C10 on (2026-11-24
  20:40)" was an estimate; the file time of C10's sensitivity output is 2026-11-24 20:27:53 PST,
  C5's 20:48:17 (data/eval/paper/sensitivity/).

- **2026-11-27 13:02 PST, E3's coverage records defined (the user's decision to build them, 2026-11-27 10:5x; after
  E3-w32's play result, 50.0% [46.5, 53.5], was seen; descriptive, conclusion at most "consistent with").**
  The registered records ("whether the true key moves are in the worlds, their probability mass,
  whether the root action changes") were never specified; this fixes them before any is computed.
  - **Decisions:** from E3-w32's replays (both views, A*.html and B*.html), one turn-start decision
    per view and game, drawn by `train.positions.positions_from_replay` (per_game 1, rng seeded by
    the game's index), 1,200 at most; a replay the converter cannot read is skipped and counted.
  - **Worlds:** for each decision, 32 worlds rebuilt offline with each belief -- the set model (A's)
    and the base belief (B's) -- from the spectator's log, as scripts/c6_budget.py does (an
    approximation of the game's own worlds). The truth: the opponent's team file in fair_test (the
    team whose species match the opponent's preview).
  - **Records per decision and belief**, over the opponent's Pokémon: (1) the true moves not yet
    used in the log before the decision ("unrevealed"); (2) "key moves": the unrevealed true moves
    the opponent uses later in the game; for each set, coverage = the share present in at least one
    world, mass = the mean share of worlds holding each; the same for the item and the Tera type
    (unrevealed ones). (3) The root action: each belief's 32 worlds searched once by the batched GPU
    search (EI-2, 1,600 iterations, seed fixed), the most visited action compared between the two
    beliefs: the share of decisions where it differs.
  - **Reading:** paired differences (set model − base belief) with 95% intervals clustered by game;
    descriptive. Run after the paper queue, alone on the machine. Not done: an oracle search on the
    true sets (C7 / E12 measure that in play).
  - Code: scripts/paper/e3_coverage.py (new, not guarded); its commit recorded with the output.

- **2026-11-27 13:02 PST, correction of a time in the entry above (no other change).** "2026-11-27 10:5x" was not
  taken from a record. The user's decision came before 10:57:29 PST: the two-hour wait started right
  after it ended at 12:57:29 (its output); the message itself has no timestamp in our records.

- **2026-11-27 13:05 PST, the exact replicate check's replay lookup was wrong; the check is recomputed (found while
  building E3's coverage records; before the recomputation).** paper_results.py's `battle_log` finds a
  game's replay by its battle id alone and takes the first file. Battle ids repeat across a run's
  Showdown servers (eval_pairs with four processes): C5's log has 495 distinct ids in 600 rows, the
  later replicates and C11 302 (C1 599 in 604). So the registered exact check (identical battle logs
  across replicates, limit 0.5%) compared, for many games, another game's log, and checked some games
  twice and others not at all: its reported counts (e.g. 0 identical of 1,200 for C11) do not hold
  as computed. Scores are unaffected (they come from the log rows); the coarse check (signatures
  from the rows, an upper bound on identical games) is unaffected.
  - **Recomputation:** scripts/paper/replicate_check.py (new, not guarded) matches each replay to its
    row by the battle id and the teams (the row's two team files cover the replay's team preview,
    team a on p1 exactly when A challenges -- true for all 200 games checked in each of C7 and
    E3-w32; scripts/paper/replay_map.py), then applies the registered check unchanged (the same
    play-line comparison, per pair and game, over the scored games). For C5, C6, C7, C8, C9 and
    C11 (C10 had no replays: its coarse check stands). The registered rule applies to the result: a
    comparison above 0.5% is not read until the cause is found; the paper reports the corrected
    counts and this departure (appendix F). paper_results.py itself is fixed after the queue.

- **2026-11-27 13:08 PST, E3's coverage records: two implementation details (before the full run).** (1) The
  decision draw is over both players' decisions and then filtered to the view's player, so the seed
  is the view's index x 100 + k, k = 0, 1, ... until the view's player has a decision (at most 12);
  the same seed for both beliefs. (2) Replays are matched to their rows by scripts/paper/replay_map.py
  (battle ids repeat; the entry above). Dry runs on 8 and 2 views (no reading) checked the code; the
  full run is after the paper queue, as registered.

- **2026-11-28 00:05 PST, E18's calibration measured; X fixed at 46,400 (before any E18 game on the test pool; the
  calibration's scores not computed).** As registered (2026-11-22 15:42): C6's design with side B's
  total iterations X = 16,000 (500 per tree), 20 pairs of fair_nov2000, eval_pairs with 4 processes
  as in C6 (2026-11-27 23:52 - 11-28 00:03, code at paper-protocol-v8, run by a second paper_queue
  instance from scripts/paper/post_runs.json, output data/eval/paper/post/E18-cal/). 40 games, all
  natural. Median decision latency (p90): A, the shared tree at 1,600 iterations, 13.0 s (24.7 s);
  B, 32 trees, 16,000 iterations in all, 4.47 s (14.7 s). B's is not within 15% of A's (ratio 0.34),
  so X is scaled by A's / B's (13.014 / 4.472 = 2.91): 46,566, rounded to a multiple of 1,600:
  **X = 46,400** (1,450 per tree). Both sides share the GPU, so A's latency depends on B's load
  (C6's first replicate: 3.97 s against 0.39 s); the rule is applied as written. The second
  measurement (E18-cal2, the same 20 pairs, X = 46,400) is recorded and, as registered, X is used
  whatever it shows. Order after the paper queue: E17 (started 2026-11-28 00:03), E18-cal2, E18
  (fair_test pairs 0-299, k = 1, `ALPHA_DETERMINIZE_B=32`, `ALPHA_SEARCH_ITERATIONS_B=46400`).

- **2026-11-28 18:06 PST, E18: what happened during the run, and a rerun rule fixed before its score is computed
  (the user's decision; no E18 score, win count or per-side result has been computed or seen).**
  - **E18-cal2** (2026-11-28 07:29-08:14, the same 20 pairs, X = 46,400): median latency (p90) A
    32.7 s (88.3 s), B 30.7 s (82.0 s), ratio 0.94; X = 46,400 used as registered. E18 started
    08:14.
  - **During the run** (rows so far, ends only): the decisions ran much slower than in the
    calibration (a game's median decision about 76 s with 48 games at once), so the 7,200 s
    wall-clock cap ended about 3% of games (protocol draws, as registered; their matchups are also
    long in C6). A harness defect showed: after a wall-clock cap the arena records the game but does
    not end it on the server, so the lane's players keep playing it (its result is never used); the
    lane's next challenge then waits and is logged as an infrastructure failure after 7,200 s (with
    no battle or at turn 0), after which the lane gets new players. Ten such rows so far; replayed by
    the queue as registered. The orphaned games end at the 300-turn cap; none was ended by hand.
    Three scored games had one decision each of side A on the heuristic after a 120 s search
    timeout (15:00-16:40, the busiest hours); reported with the registered fallback sensitivity.
    The defect is fixed in src/alpha_poke/eval/arena.py after the run (a new tag; before E19).
  - **Rerun rule (fixed now, before the score):** E18 is read as registered (the score with its 95%
    interval, both sides' measured latency). If the registered estimate and either sensitivity
    estimate (without the protocol-draw pairs; without the fallback pairs) disagree in reading --
    one interval excludes 50% and the other does not, or the point estimates lie on opposite sides
    of 50% -- E18 is rerun in full with the fixed harness under a new dated entry, and both runs
    are reported. Otherwise it is not rerun. Rerunning only the capped games is rejected: it would
    replace long games with fresh draws, biased toward short ones.

- **2026-11-28 22:01 PST, E18 complete: the result, the rerun rule applied, an unplanned look, the paper's
  treatment (the user's decision).**
  - **Run:** 2026-11-28 08:14-21:58, three invocations of the post queue. The second (the 14
    infrastructure rows' replays, from 21:00) was cut short by a restart of the machine about 21:20
    after 2 of its games had finished; the queue resumed at 21:28 (`--resume`, the third and last
    invocation) and replayed the remaining 12. Ends: 583 natural, 17 wall-clock caps (protocol
    draws; no hang by the harvest's idle check), 14 infrastructure rows all replayed, no agent
    failure, 3 games with one side-A fallback decision each.
  - **Result (registered reading):** the shared tree 51.9% ± 3.6% (48.3%-55.5%; +13 Elo [-12,
    +39]), 300 pairs. Measured latency, median (p90): A 74.0 s (93.2 s) at 1,601 iterations; B 69.2
    s (84.9 s) at 46,400. Sensitivity: without the fallback pairs 52.0% ± 3.6% (297); without the
    protocol-draw pairs 51.7% ± 3.7% (287). Clustered by player (2026-11-22 15:50) 48.3%-55.5%.
  - **Rerun rule (2026-11-28 18:06) applied:** all three intervals contain 50% and all three point
    estimates lie above it; the readings agree, so E18 is not rerun.
  - **An unplanned look (disclosed):** about 21:35, while the 12 replays ran, a health check of
    E18's stdout.log showed the SUMMARY line eval_pairs prints at the end of an invocation, i.e. the
    first invocation's partial score (586 games). Nothing was decided after it: the replays ran
    unattended under the queue's registered retry, and the rerun rule had been fixed at 18:06. Such
    checks now filter that line out.
  - **Reporting (the user's decision, 2026-11-28):** E18 is reported in the code repository's
    results (doc/results.md) and here; the paper's main text does not report it (too fine-grained
    for the text). Appendix F lists it among the exploratory additions and appendix G defines it.

- **2026-11-28 22:16 PST, E8's primary readout: the implementation details, fixed before any E8 number is
  computed; and E1's scoring corrected.**
  - **E1's rows** (2026-11-13, data/selfplay/diag/opp_predict*.jsonl) were written by scratch
    scripts recovered today from the session record (opp_predict.py and its Kakuna / Foul Play
    variants): our turn-start decisions rebuilt with `train.positions.positions_from_replay` (32
    worlds, our team known from the ladder record or the pool, the set model, on the ladder the
    opponent's history), the opponent's action at the next decision's history step, up to 8
    decisions per ladder game (40 games) and 6 per Kakuna / Foul Play game (seeded); the prior
    averaged over the worlds (`alpha_search.root_priors` on the swapped worlds); the search the
    CPU ISMCTS at 1 s x 4 threads, ratings 0. The scripts scored each distribution after a smoothing
    q = p (1 - 0.001) + 0.001 / n (n the options named by the prior or the search), which the rows
    do not store (n); E1's summary of 2026-11-28 (`scripts/paper/e1_opp_predict.py`) scores the
    stored probabilities unsmoothed, so its figures differ from issue #7's in the third decimal.
    The unsmoothed figures are the ones reported.
  - **E8's decisions:** E1's ladder (311) and Kakuna (260) rows, as registered (Foul Play's rows are
    not part of E8). Each is rebuilt by the same procedure and today's code (the worlds are drawn
    again; the 11-13 worlds are not stored) and matched to its row by game and turn; a row whose
    decision cannot be rebuilt is reported as missing, not replaced.
  - **E8's searches:** the batched GPU search (`selfplay.batcher.Batcher`, r2-gen1-spall, the
    moves-left term as `ml_for`, no root noise, ratings 0, 32 worlds in one tree), 1,600
    iterations, once with `root_rm = 0` (PUCT) and once with `root_rm = 0.1` (RM+), the same
    seed per decision. The opponent's statistics: the root's opponent visits (`opp_visits`,
    switches included, as `progress_rules.opponent_root_options`) normalized.
  - **E8's score:** per decision, the log probability of the actual action under each arm's
    statistics, unsmoothed as E1's summary; an action with no visits in an arm gets the floor
    0.5 / N (N that arm's total opponent visits) so the log is finite, the same rule for both arms.
    The readout: the mean difference RM+ - PUCT per decision, with a 95% interval from a bootstrap
    over games (10,000 resamples, seed 0), per opponent set; each arm's mean beside E1's prior.
    Exploratory, descriptive; prediction only.

- **2026-11-28 23:51 PST, v1's reporting of E18 and C4, the test pool's description table, and a look by a
  reviewer (the user's decisions after the independent review of round 4).**
  - **E18:** reported in v1. Appendix G gives its result (the registered reading, both
    sensitivity estimates, both sides' latency) and §6.3's statement that the shared tree's margin
    holds at equal iterations adds that at equal time no margin was detected, with a pointer. This
    replaces the 2026-11-28 22:01 entry's "the paper's main text does not report it"; the release
    rule of 2026-11-14 ("every registered run completed by the cut ... no selection") applies.
  - **C4:** v1 reports both readings, each with the pairs it rests on: the registered v1 reading on
    pairs 0-149 (Holm in v1 uses it, as registered) and the full 300 pairs (C4-ext completed before
    the cut), C4 - C1 on each. Wording that the contrast "cannot be distinguished from zero" is
    limited to the 150-pair reading.
  - **The test pool's description table** (registered 2026-11-15 09:10, item 2; never built): built
    now for v1 from the pool's records and the usage statistics; descriptive, no games.
  - **A look outside the rules (disclosed):** the round-4 reviewer computed E15's two single scores
    on the forum teams from the logs, which E15's design says are "not read". They were redacted
    from the report before it reached the drafting; the main session saw them while redacting. They
    are not in the paper and nothing depends on them.

- **2026-11-29 21:14 PST, v1's reporting after the independent review of round 7 (the user's decisions and the
  assistant's, as delegated).**
  - **The unseen-replicate comparison (2026-11-22 16:41):** reported as registered, in appendix F's
    tab:sensitivity-variants: all - unseen as a paired difference over the same 300 pairs, in points
    (C5 +1.7 [-0.4, +3.8], C6 -0.6 [-1.5, +0.4], C7 -0.8 [-1.6, +0.1], C8 -0.2 [-1.2, +0.8], C9
    +0.2 [-0.8, +1.2]; scripts/paper/unseen_replicates.py). It had been left out of the draft.
  - **The highest rank (the window's report, 2026-11-13; the amendment of 2026-11-14):** reported
    in appendix H only, with its times and conditions: the account was first on the list in 34 of
    the 5-minute snapshots, 2026-11-11 17:15 to 2026-11-13 19:20 UTC, before the window and before
    bots were hidden; a draft had left it out by choice.
  - **L1's encounter trend (registered 2026-11-13):** computed on 2026-11-29 for the first time
    (descriptive, Wilson intervals; appendix H, tab:encounters); it had not been computed before.
  - **The decision example (§6.2, fig:decision):** a hand-chosen illustration from a
    development-pool run; its counts (47 of 240 decisions where the search's most visited action is
    not the policy's top prior) come from a descriptive analysis made on 2026-11-29, after every
    run, which no entry registered; labelled so in the caption and listed in appendix F.
  - **D3 (2026-11-17 11:45, "not used for v1"):** stays out of v1, as registered.
  - **Kakuna's sampling temperature:** stays 1.0, as registered (Metamon's default); no argmax run.
  - **The v1 cut:** on or after 2026-12-03, as registered.

- **2026-11-30 07:03 PST, a rating scale for the ladder result (descriptive, after every run; the author's decision
  after the first-reader test of 2026-11-30).**
  - From the 5-minute polls of the public top-500 list already kept for the window (862 lists,
    2026-11-14 08:00 to 2026-11-17 08:00 UTC, after bots were hidden): the median Elo of the list's
    500th, 100th, 10th and first account (1630, 1734, 1846, 1949) and the median 100th- and
    500th-highest GXE (83.0, 64.8). Reported in §2 as a scale only, with the statement that the
    list's ratings were earned against everyone and ours only against players who chose to play
    bots; appendix H gives the numbers. No rank of the account is read from it; the window's
    registered readings are unchanged.

- **2026-11-30 11:04 PST, three descriptive computations after an outside review (after every run; the author's
  decision).** None changes a registered reading; each is labelled as made after every run in the paper
  and listed in appendix F's departures.
  - **Roaring Moon split** (appendix F, tab:sensitivity; one sentence in §7): C1-C4, E14 and E17 on
    the 196 test-pool pairs where neither team holds Roaring Moon and on the other 104 (of C4's first
    150 pairs, 99 and 51), with paper_results.py's estimator and --exclude-pairs. Without it: C1
    74.7 [70.9, 78.6], C2 84.7 [81.3, 88.1], C3 78.8 [75.1, 82.6], C4 (150) 67.7 [61.8, 73.5], C4
    (300) 68.9 [64.6, 73.2], E14 (Kakuna's score) 43.6 [38.9, 48.3], E17 48.9 [44.3, 53.4]. With it:
    74.0, 88.0, 79.8, 72.5, 72.1, 35.6, 51.9.
  - **Foul Play's 60 s rule** (appendix G): the rule drops the early-game doubling of its sampled
    worlds (8 to 4) at 60 s or less. Counted from the replays' timer broadcasts and its INFO log's
    sample counts: never reached in C1; in C4, 8 games (all in the first 150 pairs), 47 decisions
    sampled 4 instead of 8 (0.2% of its decisions); no game lost on the timer.
  - **The diagnostics' Holm family with the reruns substituted**: the registered family (LCB, 29
    tests, data/eval/diag/analysis/holm.json) is quoted in appendix C (E7-r2 pooled search p 0.011,
    E10-search -36 p 0.002, E9-pol p 0.004); with the v8 reruns' p-values in place of the search
    arms (not registered): E10-search-v8 p 0.39, E7-r2 pooled v8 p 0.13, E9-pol p 0.004.
  - Also reported now, as registered (2026-11-14): E15's four set-apart pairs (36, 53, 185, 197),
    3 of 8 games, 37.5%.

- **2026-11-30 12:00 PST, the protocol-draw and fallback estimates, computed late (after every run; outside review
  round 2).** The rules (2026-11-14) require, for every comparison, an estimate without the pairs
  with a protocol draw and one without the pairs with a heuristic fallback; for most runs they were
  not computed or reported before. Computed now with paper_results.py (single logs) and, for the
  replicated comparisons, the same pair means over replicates with the union of such pairs across
  replicates left out (it reproduces each registered pooled estimate). Every estimate moves by at
  most 0.2 points: C4 (150) 69.5 [64.5, 74.4] on 149 pairs; C5 without pair 112 (protocol draws)
  75.9 [73.4, 78.5], without pair 244 (its one fallback game) 75.8 [73.2, 78.3]; C6 72.8, C7 75.9,
  C8 66.8, C9 55.2, C10 (handcrafted side) 27.1, C11 63.8; E17 50.0 [46.3, 53.7] on 299; the
  exploratory runs on the test pool within 0.1 points. E18's are in appendix G as before. Reported in
  appendix F's rules paragraph and listed in its departures.

- **2026-12-03 13:36 PST, the v1 cut (by the queue's progress, as registered; no result involved).** Under
  "Reporting at the v1 cut" (2026-11-14) the cut is the later of 2026-12-03 and the day C1-C4 (C4's
  first 150 pairs) were complete. C4's first 150 pairs were complete on 2026-11-24 07:20, so the cut
  is 2026-12-03. At the cut every comparison the paper reports as finished has all its registered
  replicates on the test pool done; the runs not played (E13, its registered condition not met, and
  the arms cut before any run) are listed as such in the paper. fair_confirm, the second test pool,
  is not built: v1 reports C6-C9 as interim fair_test estimates, and their primary estimate follows
  the fallback date above (2026-12-20). No paper run is played between this entry and the v1
  submission (both queues hold).
