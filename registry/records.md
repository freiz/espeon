# Operational record of the paper's evaluation

These passages were part of the paper's evaluation appendix until 2026-11-14, when the appendix was
split into "Protocol and pools", "Runs and results" and "The ladder". No claim in the paper depends
on them, so they moved here, and the paper points to this file as "the operational record". The
text is kept as it stood in the paper, converted from LaTeX; nothing was dropped. Dated changes to
the experiments stay in the registry, experiments.md.

## Protocol code tags (paper-protocol-v1 to v7)

The protocol code (arena, harness for the outside agents, harvester, pool builder, oracle and queue)
was tagged before the acceptance runs. `paper-protocol-v1` (2cf7ea47) was never accepted, because
its acceptance check read a one-pair score as missing. v2 (e4cdefca) lists every game cut short for
the manual check, flagged when neither side decided for 10 minutes before the end. v3 (0c464235)
records the decisions on the outside agents' settings. v4 (8dcee4ae) makes the runs wait while a
ladder game is played; scoring is unchanged. v5 (088c2892) stops each tree of the determinized
schemes (C6, E5) at exactly its share of the iterations and leaves the reference configuration's
search unchanged. v6 (c344faac) adds support for archived pools, with no change in behaviour. v7
(code commit 36cfcc9a, per the registry's entry of 2026-11-14) adds the replicate runs and C11 to the run
list, the harvest that pools replicates and pools, the GPU search evaluations at four processes,
and four fixes from an independent review of the outside-agent harness: the challenger's seat
follows the schedule, an outside agent that exits after its game had ended no longer loses it,
Foul Play's decision times are measured, and the failure classes are counted; its parts of the
acceptance check that play an outside agent are re-run on v7. On v3, every step of the acceptance
check passed on the development pool except the per-run configuration check, which passed on v6
(2026-11-13). A queue plays the registered runs one at a time in the order given below; a second
queue plays C6-C9 on the second test pool.

## The queue's order

The test pool's queue plays, in this order: one replicate each of C5, C7, C8, C9 and C6 (a cheap
check of the shared code); C2, C1, C3 and C4's first 150 pairs; C10; the remaining replicates and
C11; C4's second 150 pairs; E15; the other exploratory runs; E13, E14 and E16 last. The second test
pool's runs follow when it is built.

## If time runs short

If time runs short, the exploratory runs are dropped from the end of the queue first, then C11's
second replicate, then the fourth replicates of C6-C9. (The paper states at the v1 cut which of
these, if any, were applied.)

## Lanes before C3 and C4

Before C3 and C4 we measured our search's iterations per decision at one lane and at the registered
number of lanes; the registered lanes lost more than 10% against Kakuna, so C3 runs at two lanes,
and C4 reports its loss (machine load, below). The paper keeps this decision in "Runs and results",
"Machine load".

## Machine load

Source: the code repository's doc/evaluation.md, "Timing checks before v7" (2026-11-14, commit
c93ebe67; development pool, one condition at a time); historical:
data/eval/external/20261113-035538_s_ismcts_ma_vs_foulplay1000x4/opponent_lane*.log. The paper keeps
the -27% and -8% losses and the lane decision; the whole paragraph as it stood follows.

The runs against Foul Play play two games at once (two lanes), each with our four search threads
and Foul Play's four processes, so up to 16 busy threads on 10 cores with 20 hardware threads. The
runs against Kakuna at 1 s play four games at once, our four threads per game and one Kakuna
process on the GPU per game; C3, at 7 s, plays two. In E11's GPU runs our search and Kakuna share
the GPU. No thread is pinned or reniced, and both sides decide at the same time. Kakuna has no time
limit, so the load can slow only our side there. Before the registered runs we measured our search's
iterations per decision at 7 s x 4 on the development pool, one lane against the registered
number. Against Kakuna, four lanes gave a median of 43,520 iterations per decision against 59,904
at one lane (-27%, 311 and 149 decisions); against Foul Play, two lanes gave 49,152 against
53,504 (-8%, 103 and 53 decisions). The registered rule (more than 10% lost) therefore put C3
at two lanes, and C4 keeps two and reports its loss; the one-lane samples are small, and C3's
iterations at two lanes are measured during C3 itself. Foul Play's own search, in iterations per
world per second from its logs, ran at a median of 475k on an otherwise idle machine and 425k under
C1's load at 1 s (89%), and at 360k against 341k at 7 s (one and two lanes, -5%); in the
historical run it reached 409k. The queue starts no other evaluation, self-play or training while a
run plays, and a ladder game pauses it between games.

## Kakuna's FlashAttention wheel

Kakuna's attention layers need the FlashAttention package, for which no official build matches
Metamon's PyTorch and CUDA versions; the registered runs use a third-party prebuilt wheel, installed
in Metamon's environment only, and our wrapper script in the Metamon checkout
(`local_scripts/evaluate_seq.py`) asserts that the real kernel runs; it also makes Kakuna take its
teams in the pool's order instead of sampling them, and nothing else. The script is not part of any
repository and is in the supplementary material. On the same 121 decisions of 4 games, the wheel
and a plain PyTorch stand-in gave action probabilities that differed by at most 0.0071 (mean
0.00017), with the same most likely action at every decision. The historical run on the earlier
ladder pool used the stand-in. (The wheel's version and hash are in the paper's versions table:
flash_attn 2.8.3, prebuilt for CUDA 13.0 and PyTorch 2.14, wheel sha256 df988d42...)

## The per-pair spread: later measurements

The paper keeps the origin of the planning spread (0.335, from one match of 100 pairs on
2026-10-08). Later measurements agree with it in kind: about 60% of the pairs split one game each,
the team decides about 22% of a single game's variance, and the better team of a pair wins about
70% of the games between equal agents. Swapping the sides removes the team's share from a
comparison, but the split pairs then say almost nothing about the agents, which is why hundreds of
pairs are needed. A control variate for luck (critical hits, misses, full paralysis) explained only
5.3% of the variance and was not adopted. As a check on where the noise comes from, we also
compared two runs pair by pair; this narrowed an interval only from +-5.1 to +-4.9 points.

## The ladder: commits and the worktree

From the paragraph on the ladder's rating figure. The games ran on 21 distinct commits (the code
moved by 81 commits from the first to the freeze), three of them (games 124-126) from a tree with
uncommitted changes, until it was frozen at bba1e4b1, whose period begins with the six teams of the
deployed pool. The window's games ran from a git worktree at the same commit: the worktree rebuilt
the search engine from the same source, so its binary hash differs, and the set model's path, not
set explicitly there, resolved to the same file (sha256 ba44549e..., the registered one).

## Files that differ between the protocol tag and the C1 / C2 commits (added 2026-11-22)

`git diff --name-only 7d387185 f2dc6975` (C1; bbdf8f66, C2, differs from it only in doc/results.md's lines):

- doc/results.md
- scripts/paper/crawl_fresh_loop.sh
- scripts/paper/diag_analysis.py
- scripts/paper/diag_queue.py
- scripts/paper/diag_runs.json
- scripts/paper/fair_watch.py
- scripts/paper/fp_species_check.py
- scripts/paper/paper_runs.json
- scripts/paper/pool_quality.py
- scripts/paper/restart_services.sh
- scripts/paper/w1_wasteful.py
- tests/test_fp_species_check.py
- tests/test_pool_quality.py
- tests/test_w1_wasteful.py
