# The search's final choice: LCB at the ladder budget (proposal, 2026-11-15)

**Status.** A proposal for the post-v1 "search configuration" topic ([#109](https://github.com/freiz/alpha-poke/issues/109), with [#7](https://github.com/freiz/alpha-poke/issues/7) and [#110](https://github.com/freiz/alpha-poke/issues/110)). It was revised after a review on 2026-11-15.
- The v1 agent is unchanged: LCB, constant 1, floor 10%.
- Everything here is exploratory, runs on the development pools only, and sits behind default-off switches.
- Nothing is decided until an A/B over all games says so.

## 1. The question

After the search, which root option do we play? The current rule (`lcb_index`, src/alpha_poke/agents/search_player.py:67; `greedy_choice` in the batched bots) works in two steps:
1. take the options with at least 10% of the top option's visits;
2. among them, play the best `mean − 1/√visits`.

It was turned on on 2026-11-12, after A/Bs at **1,600 iterations**. The ladder agent searches 7 s × 4 threads, about **53,000 iterations** a decision.

We want to know two things:
- whether the rule does at 53k what it did at 1,600;
- what to test instead, given what an imperfect value network can and cannot tell apart.

## 2. What we know

**The A/Bs** (doc/results.md, "What a deeper search changes"). All ran at 1,600 iterations against the most visited:

| test | result | note |
|---|---|---|
| first 600 pairs | +26 Elo [+9, +44] | partly the pairs the rule was chosen on |
| 600 new pairs | +7 [−11, +26] | the fairest single estimate |
| pooled | +17 [+4, +30] | |
| with the progress rules (r2-gen1-spall) | +12 [−6, +29] | |
| vs Foul Play | −2.3 ± 5.0 points | not run at the same time |

At 1,600 iterations LCB gives a small gain in self-play. No gain was shown against an outside agent.

**Why it helped at 1,600** (the offline study in the same section: r2-gen0a3, one world's state as all 32 worlds, 142 stable disagreements between 1,600 and 6,400 iterations).
- In 90 of the 142, the deeper search's choice was already ahead on Q at 1,600 in both searches. Its visits had not caught up with its low prior.
- A rule that looks at Q recovers part of what a deeper search finds. That reason should fade as the budget grows and the visits catch up.
- In the same study the opponent's visits had a normalised entropy above 0.8 in only 7% of the disagreements. Most disagreements were not guesses.

**What LCB does on the ladder** (`scripts/paper/lcb_profile.py`, 3,380 free decisions of the games played with LCB).
- Root iterations: median 53,504 (p10 38,912, p90 73,216).
- The recomputed rule matches the played choice in 3,341 decisions. The other 39 differ by the trace's rounding, all within 0.0005.

| rule, on the ladder's root statistics | overrides of the most visited | attack→switch | switch→attack | median mean gap | median visit ratio |
|---|---|---|---|---|---|
| **LCB as played** (c 1, floor 10%) | **17.2%** | 150 | 81 | 0.006 | 1.6 |
| best mean, floor 10%, no penalty | 28.7% | 253 | 133 | 0.004 | 2.4 |
| floor 30% | 15.6% | 125 | 72 | 0.006 | 1.5 |
| floor 50% | 11.7% | 83 | 54 | 0.005 | 1.3 |
| override only if the mean gap > 0.01 | 3.6% | 44 | 18 | 0.012 | 1.6 |
| override only if the mean gap > 0.02 | 0.4% | 1 | 1 | 0.027 | 1.8 |
| no attack→switch override | 12.8% | 0 | 81 | 0.006 | 1.5 |
| the 1,600 penalty on these means (`1/√(1,600 × share)`) | 5.4% | 35 | 24 | 0.008 | 1.2 |
| the 6,400 penalty on these means | 9.0% | 63 | 43 | 0.007 | 1.3 |

How to read it:
- On the ladder, LCB overrides about one free decision in six. The median mean gap is 0.006.
- LCB and the plain best mean agree in 87% of the decisions. The penalty still blocks about four in ten of the best mean's overrides. The gap it asks of an option ahead on mean has a median of 0.004.
- A higher floor barely changes the override rate. A margin on the mean gap changes it a lot.
- The last two rows pair the ladder's 53k-iteration means with a smaller budget's penalty. They are **not** the override rate at that budget. At 1,600 iterations the means are noisier too, and if the gaps were mostly sampling noise, gap and penalty would shrink together. The override rate at 1,600 and 6,400 is unmeasured (M0 below).

**Ladder cases** (#109's comments: games 241, 273, 282, 291 and the window's switch loops). Several losses contain attack→switch overrides on gaps below 0.01 at key turns. Game 291 had 13 overrides in 22 turns.

These cases are outcome-selected: overrides were looked for in losses, the overrides that helped were never counted, and the counterfactual is unknown. They motivate the question. They are not evidence for an answer.

**How far the value network can be trusted.**
- On human games it scores BCE about 0.55 and ECE 0.03-0.04. These are whole-game measures. Sibling options lead to similar positions, so much of the error may cancel between them. Its size at the level of siblings is unknown.
- It is pessimistic against people: their actual win share is above the value between 0.1 and 0.8.
- It misjudges long recovery loops (#58).
- The continuation gate (#58 T2: 90 positions, 16 continuations a candidate) put the top option over the second at +0.015 ± 0.030. That did not overturn the search's ranking, and it could not resolve a 0.006 difference.

## 3. What others found

This summarises the survey of 2026-11-15. The links are in the references.

| system | final rule | effect |
|---|---|---|
| Leela Zero (PR #2290, merged) | `mean − t·s/√n`, with each arm's own variance; LCB only between arms with > 10% of the top's visits | large gains at 800-1,600 visits (67-73% in self-play). At high budgets the tests are too small to tell: about 10k playouts gave 50 / 99 games (±10 points). A 23k-playout test (83-81) was reported in the threads. Its α of 1e-5 (about 4.3σ) is from the code. |
| Lc0 (PR #817, closed unmerged) | the same idea | +20 to +47 Elo at 800-900 nodes. **−1.5 ± 11 at about 6,000 nodes**, the one high-budget test with power. The PR was closed over a dependency, conflicts and a newer implementation (#1543), not over the result. |
| KataGo | `utility − 5·√(Var/ESS)`, with the arm's playout variance; floor 15% of the top's weight; exploration-forced visits pruned first | used at every budget in its recommended config; no separate Elo published |
| Chaslot et al. 2008 | max / robust / robust-max / secure child | no difference with enough simulations; max child weaker at short times |
| Coulom 2006 | — | the best mean is biased upward ("simply the most lucky move") |
| Simultaneous-move MCTS (Lanctot et al. 2013; Tak et al. 2014; Lisý et al. 2013; Bošanský et al. 2016) | DUCT(max) = each player's best mean (both papers define it so) vs DUCT(mix) = sampled by visits vs the RM / Exp3 average strategy | DUCT(max) was the worst in Goofspiel and the most exploitable; mix beat max 57.5%; max-based selection does not converge to an equilibrium |
| ISMCTS (Cowling et al. 2012) | the most visited | — |
| DeepNash; Student of Games; ReBeL | a mixed policy, low-probability actions dropped (DeepNash: < 0.03) | normalised visits best at small budgets, no consistent winner at ≥ 1,000 |
| Foul Play | visits summed over the sampled worlds; samples among the options with ≥ 75% of the top's | never uses Q for the choice |
| Gumbel MuZero | sequential halving, then `g + logits + σ(q̂)` among the equally visited finalists | gains at 2-16 simulations in training; no claim at large budgets; no simultaneous-move version |

What carries over, and what does not:

1. **LCB's measured gains are at small budgets.** At high budgets there is one null result with power (Lc0 at about 6,000 nodes). The Go tests at 10k-23k are too small to tell. LZ kept LCB and KataGo uses it at every budget. So the literature suggests the gain shrinks with the budget. It does not show a loss.
2. **An LCB built on the playouts' variance understates the uncertainty when the network errs.** Ttl, who wrote LZ's LCB, said why. A network that misevaluates a position also misevaluates nearby ones, so the playouts are correlated, not i.i.d., and the bounds come out too tight. LZ added its 10% floor for that reason. Our `1/√n` has no variance term, so its width in standard errors is unknown (M2).
3. **At simultaneous-move points, the literature warns against deterministic best-mean selection.**
   - The comparison was against sampling by visits (mix). It did not include the most visited, so it is no evidence for R0 over LCB.
   - Its relevance depends on how often our near ties are true mixed spots. By the indifference principle, all options in a mixed equilibrium's support have equal value against the opponent's mix, so max-mean picks whichever got lucky.
   - The 7% opponent-entropy figure above suggests most of our disagreements are not such spots.
   - The decoupled bias is our hypothesis (#109), and no paper isolates it. The hypothesis: a low-visit arm's mean is measured against opponent responses that were tuned against our main arm.

## 4. Diagnosis (hypotheses)

**Noise.** At 53k iterations, the standard error of the gap between the top option and a typical overriding option is about 0.003 if the playouts were independent. That assumes a per-playout standard deviation of about 0.3, which is unmeasured (M2). With it, the override gaps are a median of 2 standard errors, and three in ten are below 1.5. Correlated playouts make these counts smaller.

**Bias.** Beyond noise, a gap can carry biases that do not shrink with n:
- (a) value-network error that differs between the positions two options lead to (size unknown, see §2);
- (b) the decoupled simultaneous-move bias;
- (c) the optimizer's curse: the best of three to five near-tied means is the luckiest;
- (d) depth: a low-visit option's subtree is shallower, so its mean leans more on the raw network.

**The world draw.** The 32 sampled worlds are one draw from the belief, shared by all arms in a search. A fresh draw moves every arm's mean. Because the worlds are taken round robin, per-world batches of each arm's statistics measure this within one search (M2).

**Why this matters for the rule.** The penalty shrinks as `1/√n` and the biases do not. If the biases are of the order of the gaps, a larger budget leaves LCB acting more on bias.

The most visited option is no escape from Q. At 53k the PUCT prior term (`c·p·√N/(1+n)`) is only about 0.003-0.005, so the visits too are set by Q gaps of this size. That the prior is the more reliable signal at these margins is a hypothesis, not a finding.

Whether any of this costs strength is an A/B question.

## 5. Proposal

### 5.1 Measure first (no change to play)

**M0. The override rate at 1,600 and 6,400 iterations.**
- Take 300 ladder positions, chosen at random and clustered by game.
- Search each one once at each budget with the GPU search's settings.
- Record LCB's override rate and the kinds of override.

This replaces the inference the table above cannot make.

**M1. Stability of overrides.**
- **Sample.** 150 positions drawn at random from the window's 582 overrides, at most 3 a game. Controls: 150 near-ties that were *not* overridden, matched on the mean gap and the visit ratio.
- **Searches.** Each position is searched 4 times with fresh world draws, and 4 times with the same worlds and fresh search seeds. That separates the world draw from the noise inside a search.
- **Settings.** The ladder's: r2-gen1-spall, 32 worlds, 7 s × 4 threads, the set model and the opponent history. `review_game.py`'s defaults (16 worlds, 2 s, 2 threads, the released network) do not match, so M1 gets its own script in scripts/paper/ that calls the search player's world builder with a chosen seed. That is analysis code; the bot code stays unchanged.
- **The key statistic.** The **mean** re-searched gap `mean(LCB's option) − mean(top)` in each group, compared with the original gap. Its spread across repeats is reported too.
- **Reading.** Positions were picked because an override happened, so their gaps will shrink on a re-search by selection alone (regression to the mean). That shrinkage is the quantity measured, and the matched controls give its baseline. If the overrides' gaps fall to about 0 and the override seldom recurs, the ladder's overrides are mostly noise.
- **Cost.** About 2,400 searches × 7 s on CPU, beside E9's self-play.

**M2. Per-world batch statistics** (Rust, logging only).
- Keep each root arm's total and visits per world, which gives 32 batches.
- Report the paired gap's batch standard error (top vs each option) in the traces and eval logs.
- This gives `1/√n` a width that includes the world draw, not just an i.i.d. standard error.
- It is default-on because it is logging only. A test checks that the choice stays bit-identical.

### 5.2 Rules to test (each a default-off switch; the current LCB unchanged by default)

| id | rule | why | cost |
|---|---|---|---|
| R0 | most visited (`ALPHA_LCB=0`) | the control: ISMCTS's, Lc0's and Foul Play's rule | exists |
| R1 | current LCB | the v1 agent | exists |
| R2 | **budget-capped penalty**: `mean − c/√(share × N_eff)`, `N_eff = min(N, 1,600)` | the same penalty at every budget as at 1,600. In effect a dead zone that grows as the option's share falls (about 0.010 at shares 0.49 vs 0.29). It reproduces the penalty, not the reason LCB helped at 1,600 (visits behind the prior), which is gone at 53k. | a few lines, Python |
| R3 | **gap test with a dead zone**: override the most visited only if `Q_a − Q_top > k·SE_batch(a, top) + δ` | M2's batch standard error covers the noise and the world draw; δ stands for what M1 shows does not shrink with n | needs M2 and M1 |

k and δ are fixed from M1 and from disjoint development pairs before any A/B. Tuning and testing on the same pairs would repeat the first 600 pairs' +26 → +7.

Changes to #109's earlier list (the user, 2026-11-15):
- **(b) "No override past a visit ratio k"** is dropped. The floor rows above show a ratio limit barely acts (a 30% floor: 17.2% → 15.6%).
- **(c) "No LCB among switch options"** stays as a reading, not an arm. M1 and the A/B logs split overrides by kind. If attack→switch overrides prove less stable than the others in M1, (c) becomes an arm (12.8% overrides on the ladder's statistics).
- **(a) "Drop options known to fail"** (a hazard already at its maximum, a status move into an immune or statused target) fires too rarely for an A/B. It becomes a correctness fix: a dual unit test against Showdown first, then its trigger rate on the ladder traces, then on by default if both are clean. It is independent of R0-R3.
- **The override-run measure** (#109: consecutive overrides to a switch, and switch loops) is added to the A/B logs' summary, next to the per-decision counts.

Not proposed now; recorded for later:
- **Visit-proportional mixing** (DUCT(mix), #7). It has the best theory at simultaneous points, but it gives up expected value against people who do not exploit us and it makes A/Bs noisier. It belongs with #7's opponent-model work.
- **Shrinkage toward the root value.** Like R3's dead zone in effect, and harder to set.
- **Gumbel sequential halving.** It changes the search and the training targets, and has no simultaneous-move guarantee.
- **KataGo's uncertainty-weighted leaves.** They need a new head and retraining.
- **Solving the root's joint matrix.** Regret matching at the root already exists (`root_rm`; E8, #87), and that run is its test.

### 5.3 The A/B

**Contrasts, all against R0.** Rules that differ in few decisions cannot be told apart from each other, so each rule is measured against the most visited:
1. R1 vs R0 at 6,400 iterations: does LCB still help at a larger budget? This is the primary contrast.
2. R2 vs R0 at 6,400.
3. R3 vs R0 at 6,400, only if M1 and M2 justify R3.

The registered E4-lcb (R1 vs R0 at 1,600, 300 pairs) gives the low-budget point.

**The ladder's budget.** 6,400 is not the ladder's 53k. Its penalty is 2.9 times larger and its override rate is unknown (M0). So one more run uses the CPU player at the ladder's settings: R1 vs R0, about 500 pairs. It is declared beforehand as a trend reading, not a test. Cost: at most 20 cores, so a few games at a time; about two days. It is scheduled only if contrast 1 or M1 points to harm.

**An outside opponent.** Mirror self-play is the setting most forgiving to LCB: the opponent is exactly the one the search models, so bias (b) is least likely to show. Whichever rule leads in 1-3 also plays Foul Play (fair1000's first 300 pairs, the protocol's settings) against R0 on the same pairs, at the same time.

**Size and power.**
- Pairs come from the development pool (fair_nov2000; never fair_test or fair_confirm2).
- Each contrast gets ≥ 2,000 pairs: about ±10 Elo, and about 80% power for a true effect of +14 Elo.
- The fairest past estimate (+7) is below that. So a null here means "not told apart", and keeping v1's rule is then a default decision, not a finding.
- About 10 h of GPU per contrast at 6,400.

**Reading.**
- The family is contrasts 1-3. A contrast counts as a gain only if its Holm-adjusted p is below 0.05, with the family's α at 0.05.
- Unadjusted 95% intervals are reported as descriptive.
- Only after a gain does the user decide between two routes:
  - discuss a v1 exception: a registry entry, a new timestamp, a v8 acceptance;
  - report it in v2 as exploratory.

**The human side.** It cannot be A/B tested: that would take about 1,000 ladder games per arm for 5 points. The ladder stays descriptive: the profile above, re-run on later ladder games.

### 5.4 If we change it: the candidate and when

**The candidate: LCB with a dead zone.** Keep LCB's choice only when it is clearly ahead of the most visited; otherwise play the most visited:

```
pick = lcb_index(...)                                   # as now
if mean[pick] - mean[top] <= max(delta, k * se_batch):  # se_batch from M2; 0 until then
    pick = top
```

Why this rule:
- It keeps what LCB is for: Q-led options the visits have not caught up with.
- Below δ, the gap is not trusted. δ is the error that does not shrink with the budget: the world draw, and the value network's error between siblings. So the rule behaves the same at 1,600 and at 53k.
- It is one switch in `lcb_index` and `greedy_choice` (`ALPHA_LCB_MARGIN`, default 0 = today's rule), in Python, before M2. The `k·se_batch` term is added when M2 exists.
- On the ladder's statistics: δ 0.01 → 3.6% overrides; δ 0.02 → 0.4%.

**The measurements decide which way to go** (rules set now, before M0 and M1 run):

| M1 shows | reading | the change to A/B |
|---|---|---|
| the overrides' re-searched gap falls to about the controls' and the override recurs in under half the repeats | the ladder's overrides are mostly decided by noise or the world draw | the dead zone, with δ = the 90th percentile of the re-searched gap among the overridden positions (fixed before the A/B), against R0 and R1 |
| the gap holds (recurs in over 3/4 of the repeats, mean gap kept) | LCB acts on stable Q differences; any harm would come from bias (b)-(d), which re-searching cannot see | no dead zone; R1 vs R0 at 6,400 (contrast 1) and against Foul Play decide whether LCB stays |
| attack→switch overrides unstable, the rest stable | the decoupled-bias hypothesis gets support | (c): no LCB override from an attack to a switch, against R1 |
| in between | — | contrast 1 only |

| M0 shows | effect on the plan |
|---|---|
| the override rate at 1,600 is near the ladder's 17% | the "different regime" argument falls; R2 is dropped |
| it is well below | R2 stays as a second candidate next to the dead zone |

Whatever the A/B shows, the change reaches the v1 agent only through the route in §5.3's reading rule. It reaches v2 or a later agent through its own registry entry.

### M1's result (2026-11-15)

`scripts/paper/lcb_stability.py`; data/diag/lcb_stability/report.md.
- **Positions.** 148 overrides and 137 controls rebuilt. 8 positions (64 searches) failed to rebuild.
- **Searches.** Each position was searched 4 times over the same worlds with new seeds (layer "seed"), and 4 times over fresh world draws (layer "world"). All at the ladder's settings, with the set model on the CPU.

| group | layer | original gap | re-searched gap (mean) | sd within a position | LCB picks the option again |
|---|---|---|---|---|---|
| override | seed | 0.0067 | 0.0027 | 0.0009 | 53% |
| override | world | 0.0067 | 0.0022 | 0.0025 | 51% |
| control | seed | 0.0030 | −0.0015 | 0.0009 | 22% |
| control | world | 0.0030 | −0.0021 | 0.0022 | 24% |

- **Shrinkage.** The overrides' gap shrinks on a re-search from 0.0067 to about 0.0025, as selection predicts. It stays positive, and above the controls' (about −0.002). The difference between the groups, about 0.0045, persists.
- **Recurrence.** On fresh world draws, LCB picks the overriding option again in 51% of the searches. Per position it is bimodal: 47 positions recur in 4 of 4 draws, 41 in 0 of 4, and 60 in between.
- **Noise.** The world draw moves the gap about three times as much as the search's own noise: an sd of 0.0025 vs 0.0009.
- **Caveat: the rebuild.** The re-searched top option is the ladder's top in only 80% of the searches, in both layers. The replay rebuild is not the live position: it has no opponent history, and its worlds are built from the replay. Part of the "0 of 4" group may come from the rebuild rather than from instability.

**Reading, by §5.4's rules (set before the run): "in between".**
- The gap does not fall to the controls' level, and the recurrence (51%) is between the two thresholds (under 1/2; over 3/4).
- So the A/B is contrast 1 only (R1 vs R0 at 6,400 iterations). No dead zone is A/B tested on this evidence.
- Descriptively, about a third of the overrides are stable, about a quarter never recur, and the rest depend on the world draw. The value at stake in an override, as the search estimates it, is about 0.002-0.003 of win probability. That is no larger than one world draw's effect, and it is small next to the biases M1 cannot see ((a), (b), (d) in §4).

### D1's result (2026-11-17): LCB costs 8 points at 6,400 against a policy-only opponent

Registered in the paper repository (2026-11-17 11:20), after E6b-budget showed the search's margin over its own policy falling from 1,600 to 6,400 iterations. EI-2's GPU search at 6,400, the most visited action, against EI-2's policy, pairs 0-599:
- 81.0%, against 73.1% with LCB at 6,400: **+8.0 points [+5.0, +10.9]**;
- and 78.9% with LCB at 1,600: +2.1 [−0.8, +5.0].

By the registered rule, the drop is LCB's. This overturns the reading of M1 above: by the search's own estimates an override's stakes are small, yet in play they cost much more. The overriding options' means are biased, and a re-search reproduces the bias (§4 (a)-(d)).

Limits: post hoc, 600 pairs, a mirror against EI-2's own policy, the GPU batched search.

Next: contrast 1 of §5.3 at 6,400 on 2,000 pairs, against both a policy-only and a searching opponent. If the loss is confirmed, the candidate is the most visited action, not a refined LCB.

### 5.5 Order and cost

**A constraint.** The paper queue refuses to run unless `src/` and `rust/` equal the protocol tag (paper-protocol-v7). C1-C4 on fair_test are still to run, and E9's games run from the working tree. So every change to bot code (M2, R2, R3, the no-op filter) is written on a branch in its own worktree and merged only after the paper's registered runs. M0 and M1 are analysis scripts that call the bot code without changing it.

| step | when | where |
|---|---|---|
| M1 | now, beside E9's self-play | CPU |
| M0 | between GPU jobs | about 1 GPU hour |
| M2 and the switches | on the branch | — |
| the A/Bs | after the diagnostics queue (E9, E6b-budget; about 11-17) and after the paper's C-runs | about 30 GPU hours for contrasts 1-3 at 6,400 |

## References

- Leela Zero PR #2290 and issue #2282: https://github.com/leela-zero/leela-zero/pull/2290, https://github.com/leela-zero/leela-zero/issues/2282
- Lc0 PR #817 and issue #1552: https://github.com/LeelaChessZero/lc0/pull/817
- KataGo: cpp/search/searchresults.cpp, searchhelpers.cpp, searchexplorehelpers.cpp; docs/KataGoMethods.md; Wu 2019, arXiv:1902.10565
- Chaslot et al. 2008, "Progressive strategies for MCTS"; Coulom 2006, "Efficient selectivity and backup operators in MCTS"
- Lanctot, Lisý, Winands 2013 (Goofspiel; §3 defines DUCT(max) as the best mean); Tak, Lanctot, Winands 2014 (CIG; "the highest estimated reward max X̄"); Lisý et al. 2013 (NeurIPS, arXiv:1310.8613); Bošanský et al. 2016 (AIJ)
- Cowling, Powley, Whitehouse 2012 (ISMCTS); DeepNash, arXiv:2206.15378; Student of Games, arXiv:2112.03178; ReBeL, arXiv:2007.13544
- Danihelka et al. 2022 (Gumbel MuZero), mctx
- Foul Play fp/search/main.py; poke-engine mcts.rs
- Smith & Winkler 2006 (the optimizer's curse)
