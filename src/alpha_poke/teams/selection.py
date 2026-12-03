"""The ladder team selection of issue #59 (2026-11; doc/team_design.md, "The pool in use"): the
pure computations shared by scripts/team_selection/, kept here so that the scripts and the tests
use one copy and the published results (teams/selection/2026-11/) can be recomputed.

  seeds -> screen 1 / screen 2 (cut rules) -> builder + critic agents (weakness rule, acceptance
  rule) -> variant tests (paired differences) -> score card (opponent weights, per-tag empirical
  Bayes, score(eps), vetoes, families) -> round robin (Bradley-Terry) -> the six

The functions reproduce the scripts the selection was run with (data/selfplay/diag/teams/,
2026-11-12 / 13) bit for bit; two rules were applied outside a script then and are written out
here: the screen-2 cut (it reproduces the run's survivors, stages.json) and the builder's weakness
rule (its prompt). Change one only with a new selection run.
"""

from __future__ import annotations

import collections
import math
import re

# --- the score card's opponents ---------------------------------------------------------------

# our ladder opponents' rating bands (the mixture the card is weighted to), and within a band the
# stall share seen in high-rated replays; burn teams and the rest (in the card pool's natural
# proportions) fill the band
BANDS = {"<1600": 0.553, "1600-1700": 0.332, ">=1700": 0.116}
STALL_SHARE = {"<1600": 0.04, "1600-1700": 0.08, ">=1700": 0.15}
BURN_SHARE = 0.045
# the tags scored per team (teams.archetypes' styles and features + burn)
TAGS = ["balance", "hyper offense", "bulky offense", "hazard stack", "volt-turn", "screens", "stall",
        "sun", "rain", "sand", "snow", "trick room", "webs", "burn"]  # fmt: skip

# a team is a burn team with >= 1.5 burn sources: Will-O-Wisp 1, the moves that may burn 0.5
BURN_MOVES = {"scald", "lavaplume", "sacredfire", "steameruption", "matchagotcha"}
BURN_TEAM = 1.5


def rating_band(rating: float) -> str:
    return "<1600" if rating < 1600 else "1600-1700" if rating < 1700 else ">=1700"


def stratum(tags) -> str:
    """The card pool's sampling stratum of an opponent's tags."""
    return "stall" if "stall" in tags else "burn" if "burn" in tags else "other"


def burn_score(text: str) -> float:
    """Burn sources of a Showdown export: Will-O-Wisp 1 per member, else a burning move 0.5."""
    s = 0.0
    for block in text.strip().split("\n\n"):
        mv = {
            re.sub(r"[^a-z0-9]", "", ln[2:].lower())
            for ln in block.splitlines()
            if ln.startswith("- ")
        }
        s += 1.0 if "willowisp" in mv else (0.5 if mv & BURN_MOVES else 0.0)
    return s


_STYLE_MODEL = None


def team_tags(text: str, model: dict | None = None) -> dict:
    """{"style", "features"} of an export: teams.archetypes with the shipped style model (the
    review app's metagame knowledge), + "burn" (burn_score >= 1.5) among the features. The same
    tags for our candidates and the card's opponents."""
    global _STYLE_MODEL
    import gzip
    import json

    from alpha_poke import paths
    from alpha_poke.teams import archetypes as A

    if model is None:
        if _STYLE_MODEL is None:
            src = paths.ROOT / "src/alpha_poke/coach/meta_knowledge.json.gz"
            with gzip.open(src, "rt", encoding="utf-8") as f:
                _STYLE_MODEL = json.load(f)["archetypes"]["model"]
        model = _STYLE_MODEL
    t = A.tags(A.from_export(text), model)
    feats = list(t["features"]) + (["burn"] if burn_score(text) >= BURN_TEAM else [])
    return {"style": t["style"], "features": feats}


def card_weights(opponents: list[dict], mode: str = "mix") -> list[float]:
    """Each card opponent's weight (summing to 1): its rating band's share of the mixture
    (``mode`` "mix"; "1700": the >= 1700 band alone), split within the band into stall /
    burn / the rest at their target shares, equally among the band's opponents of that stratum.
    ``opponents``: dicts with "rating" and "stratum"."""
    groups = collections.Counter((rating_band(o["rating"]), o["stratum"]) for o in opponents)
    w = []
    for o in opponents:
        b = rating_band(o["rating"])
        bw = (1.0 if b == ">=1700" else 0.0) if mode == "1700" else BANDS[b]
        sh = {
            "stall": STALL_SHARE[b],
            "burn": BURN_SHARE,
            "other": 1 - STALL_SHARE[b] - BURN_SHARE,
        }[o["stratum"]]
        w.append(bw * sh / groups[(b, o["stratum"])])
    z = sum(w)
    return [x / z for x in w]


def weighted_score(xs: list[tuple[float, float]]) -> tuple[float, float]:
    """(mean, standard error) of (score, weight) pairs: the weighted mean and the binomial SE
    sqrt(sum (w / W)^2 * p (1 - p))."""
    w = sum(c for _, c in xs)
    ov = sum(s * c for s, c in xs) / w
    return ov, math.sqrt(sum((c / w) ** 2 for _, c in xs) * ov * (1 - ov))


# --- empirical Bayes per tag ------------------------------------------------------------------


def shrink(devs: list[float], noise: list[float]) -> list[float]:
    """Empirical Bayes: deviations d_i (a team's tag score minus its overall) with noise variances
    v_i, shrunk toward their mean m by k_i = tau^2 / (tau^2 + v_i), tau^2 the between-team
    variance by the method of moments (sample variance of d minus the mean noise, >= 0)."""
    mean_d = sum(devs) / len(devs)
    tau2 = max(
        0.0, sum((d - mean_d) ** 2 for d in devs) / max(1, len(devs) - 1) - sum(noise) / len(noise)
    )
    out = []
    for d, v in zip(devs, noise, strict=True):
        k = tau2 / (tau2 + v) if tau2 + v > 0 else 0.0
        out.append(mean_d + k * (d - mean_d))
    return out


def shrink_tags(
    raw: dict[str, tuple[float, dict[str, tuple[float, int]]]], tags=TAGS
) -> dict[str, dict[str, float]]:
    """Per team and tag, the tag score shrunk toward the team's overall. ``raw``: team ->
    (overall, {tag: (unweighted mean score, games)}); noise of a deviation = p (1 - p) / n with
    p the team's overall (floor 1e-4)."""
    out = {t: {} for t in raw}
    for g in tags:
        devs = [(raw[t][1][g][0] - raw[t][0], raw[t][1][g][1], t) for t in raw if g in raw[t][1]]
        if not devs:
            continue
        noise = [max(1e-4, (raw[t][0] * (1 - raw[t][0])) / n) for _, n, t in devs]
        for (_, _, t), s in zip(devs, shrink([d for d, _, _ in devs], noise), strict=True):
            out[t][g] = raw[t][0] + s
    return out


# --- the score card ---------------------------------------------------------------------------

EPS = 0.15  # score(eps) = (1 - eps) x expected + eps x the worst tag
WORST_MIN_SHARE, WORST_MIN_GAMES = 0.05, 20  # tags the worst one is taken from


def worst_tag(
    shrunk: dict[str, float], share: dict[str, float], games: dict[str, int], overall: float
):
    """(tag, shrunk score) of the worst tag with >= 5% weight and >= 20 games; (None, overall)
    when none qualifies. Ties: the first in TAGS order."""
    considered = {
        g: v
        for g, v in shrunk.items()
        if share[g] >= WORST_MIN_SHARE and games.get(g, 0) >= WORST_MIN_GAMES
    }
    return min(considered.items(), key=lambda kv: kv[1]) if considered else (None, overall)


def vetoes(shrunk: dict[str, float], share: dict[str, float]) -> list[str]:
    """Tags that veto a team: one with >= 10% weight below 50%, one with 5-10% below 40%."""
    out = []
    for g, v in shrunk.items():
        if (share[g] >= 0.10 and v < 0.50) or (0.05 <= share[g] < 0.10 and v < 0.40):
            out.append(g)
    return out


def card_score(overall: float, worst: float, eps: float = EPS) -> float:
    return (1 - eps) * overall + eps * worst


def score_card(
    cells: dict[tuple[str, int], float], opponents: list[dict], teams: list[str], mode: str = "mix"
) -> dict:
    """The card of ``teams`` (rank_card.json's "mix" / "1700" entry): ``cells`` (team, opponent
    index) -> score (a cell's games averaged); ``opponents``: the card's (rating, stratum, tags).
    Per team: the weighted overall and its SE, games, per-tag raw and shrunk scores, the worst
    tag, score(0) and score(0.15), vetoes."""
    w = card_weights(opponents, mode)
    share = {g: sum(w[j] for j, o in enumerate(opponents) if g in o["tags"]) for g in TAGS}
    raw = {}
    for t in teams:
        js = [j for j in range(len(opponents)) if (t, j) in cells]
        W = sum(w[j] for j in js)
        ov = sum(w[j] * cells[(t, j)] for j in js) / W
        se = math.sqrt(sum((w[j] / W) ** 2 for j in js) * ov * (1 - ov))
        tg = {}
        for g in TAGS:
            jj = [j for j in js if g in opponents[j]["tags"]]
            if jj:
                tg[g] = (sum(cells[(t, j)] for j in jj) / len(jj), len(jj))
        raw[t] = (ov, se, len(js), tg)
    shrunk = shrink_tags({t: (raw[t][0], raw[t][3]) for t in teams})
    res = {}
    for t in teams:
        ov, se, n, tg = raw[t]
        worst = worst_tag(shrunk[t], share, {g: v[1] for g, v in tg.items()}, ov)
        res[t] = {"overall": round(ov, 4), "se": round(se, 4), "n": n, "worst_tag": worst[0], "worst": round(worst[1], 4),
                  "score_eps0": round(ov, 4), "score_eps15": round(card_score(ov, worst[1]), 4), "veto": vetoes(shrunk[t], share),
                  "tags_raw": {g: [round(v[0], 3), v[1]] for g, v in tg.items()},
                  "tags_shrunk": {g: round(v, 3) for g, v in shrunk[t].items()}}  # fmt: skip
    return {"share": {g: round(v, 3) for g, v in share.items()}, "teams": res}


def family(team: str) -> str:
    """A seed and its variants form a family: team_007_1 -> team_007."""
    p = team.split("_")
    return p[0] + "_" + p[1]


def overlaps(species: dict[str, set], k: int = 4) -> list[tuple[str, str, int]]:
    """Pairs of teams of different families sharing >= ``k`` species (``species`` in team order)."""
    teams = list(species)
    return [(a, b, len(species[a] & species[b])) for i, a in enumerate(teams) for b in teams[i + 1 :]
            if len(species[a] & species[b]) >= k and family(a) != family(b)]  # fmt: skip


# --- the screens ------------------------------------------------------------------------------

SCREEN1_CUT = 0.575  # screen 1: cut below (the current pool's teams always go on)
SCREEN2_RANK = 6  # screen 2: cut if score + 1 SE < the score of the 6th


def screen1_keep(overall: dict[str, float], current=(), cut: float = SCREEN1_CUT) -> list[str]:
    return sorted(t for t in overall if overall[t] >= cut or t in current)


def screen2_keep(stats: dict[str, tuple[float, float]], rank: int = SCREEN2_RANK) -> list[str]:
    """``stats``: team -> (weighted score, SE) over both screens. Kept: score + SE >= the
    ``rank``-th best score."""
    ref = sorted((ov for ov, _ in stats.values()), reverse=True)[rank - 1]
    return sorted(t for t, (ov, se) in stats.items() if ov + se >= ref)


# --- the agents -------------------------------------------------------------------------------

# the builder's rule (its prompt): an opponent type is a weakness with >= 30 games and a score at
# least 15 points below the team's overall (else only an unanswered top threat counts)
WEAKNESS_MIN_GAMES = 30
WEAKNESS_GAP = 0.15


def is_weakness(score: float, games: int, overall: float) -> bool:
    return games >= WEAKNESS_MIN_GAMES and score <= overall - WEAKNESS_GAP + 1e-12


MIN_PLAUSIBILITY = 3


def critic_accepts(critic: dict) -> bool:
    """The rule (the user, 2026-11-12): the critic accepts, the variant addresses its target, is
    better overall, plausibility >= 3 of 5 and no high-severity problem."""
    high = any(
        isinstance(q, dict) and q.get("severity") == "high" for q in critic.get("problems") or []
    )
    return (critic.get("verdict") == "accept" and bool(critic.get("addresses_target")) and bool(critic.get("better_overall"))
            and (critic.get("plausibility") or 0) >= MIN_PLAUSIBILITY and not high)  # fmt: skip


# --- the variant tests ------------------------------------------------------------------------


def paired_stat(
    score: dict[tuple[str, str, int], tuple[float, float]],
    team: str,
    seed: str,
    group: str,
    weighted: bool,
) -> dict | None:
    """A variant test's group: ``score`` (team, group, opponent) -> (score, weight). The team's
    score in the group (weighted or not), its games, and against the seed on the same opponents
    the mean paired difference and its 95% half-width (1.96 SE; None with fewer than 2 pairs)."""
    xs = [(s, w) for (t, g, _), (s, w) in score.items() if t == team and g == group]
    if not xs:
        return None
    W = sum(w if weighted else 1 for _, w in xs)
    m = sum(s * (w if weighted else 1) for s, w in xs) / W
    d = [s - score[(seed, group, j)][0] for (t, g, j), (s, _) in score.items()
         if t == team and g == group and (seed, group, j) in score] if team != seed else []  # fmt: skip
    dm = sum(d) / len(d) if d else None
    se = math.sqrt(sum((x - dm) ** 2 for x in d) / (len(d) - 1) / len(d)) if len(d) > 1 else None
    return {"score": round(m, 3), "n": len(xs), "diff": None if dm is None else round(dm, 3),
            "ci95": None if se is None else round(1.96 * se, 3)}  # fmt: skip


def vtest_pass(result: dict) -> bool:
    """A variant passes its test: better than its seed on its target (mean difference > 0) and
    not clearly worse in general (the general difference's 95% interval not below 0)."""
    t, g = result.get("target") or {}, result.get("general") or {}
    return (t.get("diff") or 0) > 0 and not (
        g.get("diff") is not None and g["diff"] + g["ci95"] < 0
    )


def card_entrants(screen2_kept, variants: list[dict], exceptions=()) -> list[str]:
    """The full card's teams: the seeds kept by screen 2, and the accepted variants that passed
    their test whose seed was kept (or that the user kept: ``exceptions``). ``variants``: registry
    rows (id, seed, accepted, results)."""
    out = list(screen2_kept)
    for r in variants:
        res = r.get("results") or {}
        ok = r["accepted"] and bool(res.get("target")) and vtest_pass(res)
        if (ok and r["seed"] in screen2_kept) or r["id"] in exceptions:
            out.append(r["id"])
    return out


# --- the round robin --------------------------------------------------------------------------


def round_robin(games) -> tuple[dict, collections.Counter, dict]:
    """(points, games, head to head) from (team of bot A, team of bot B, A's score) triples;
    h2h[(a, b)] = [a's points against b, games]."""
    pts = collections.defaultdict(float)
    n = collections.Counter()
    h2h = collections.defaultdict(lambda: [0.0, 0])
    for ta, tb, s in games:
        pts[ta] += s
        pts[tb] += 1 - s
        n[ta] += 1
        n[tb] += 1
        h2h[(ta, tb)][0] += s
        h2h[(ta, tb)][1] += 1
        h2h[(tb, ta)][0] += 1 - s
        h2h[(tb, ta)][1] += 1
    return pts, n, h2h


def bradley_terry(h2h, teams: list[str], iters: int = 200) -> dict[str, float]:
    """Bradley-Terry strengths by minorization-maximization (Hunter 2004), normalized to a
    geometric mean of 1 (Elo = 400 log10 strength). ``h2h``: (a, b) -> [a's points, games]."""
    st = {t: 1.0 for t in teams}

    def cell(a, b):
        return h2h.get((a, b), (0.0, 0))

    for _ in range(iters):
        new = {}
        for i in teams:
            wins = sum(cell(i, j)[0] for j in teams if j != i)
            den = sum(cell(i, j)[1] / (st[i] + st[j]) for j in teams if j != i and cell(i, j)[1])
            new[i] = wins / den if den else st[i]
        g = math.exp(sum(math.log(max(v, 1e-9)) for v in new.values()) / len(new))
        st = {k: v / g for k, v in new.items()}
    return st


# --- names ------------------------------------------------------------------------------------

# card6 (the previous pool's full card) named its teams by ladder_robust_20261109's files
CARD6_NAMES = {"team_00": "team_028", "team_01": "team_021", "team_02": "team_026", "team_03": "team_025",
               "team_04": "team_032", "team_05": "team_029"}  # fmt: skip


def team_id(stage: str, label: str) -> str:
    """A pool's team label -> the selection's id: card6's ladder_robust names -> the seeds',
    the pilot's "team_007.v0" -> "team_007_1"."""
    if stage == "card6":
        return CARD6_NAMES.get(label, label)
    return re.sub(r"\.v(\d+)$", lambda m: f"_{int(m.group(1)) + 1}", label)
