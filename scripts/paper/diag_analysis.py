"""The exploratory diagnostics' analysis (the paper repository's experiments.md, 2026-11-13 entry,
revised before any run, and the 2026-11-14 entry; issues #80-#82, #90, #92, #93): the estimates the registry fixed, from the runs of
scripts/paper/diag_queue.py (data/eval/diag/<job>/) and the offline fit (diag_fit.py).

- an arm (one evaluation): A's mean score per pair, its normal 95% CI over pairs (the arena's
  ci95_paired), Elo, a CI clustered by the pool's source game as a check, the two-sided p of 50%;
- a contrast (a - b; either side may be several runs, averaged per pair): paired over the pairs
  both have, CI and p;
- pooled (E7: k models, the same pairs): the per-pair mean of the k scores with its CI; the ICC
  (the pair-common share of the variance, from the pairs x models table); the seed effect by the
  two-way pairs x models analysis (F on k - 1 and (n - 1)(k - 1) df) and a within-pair permutation
  of the model labels; the between-model SD tau with a CI from the F distribution;
- the offline fit on the 7,500 held-out positions: per network KL(stored target || prior), top-1,
  KL to the 1,600 / 6,400 re-searches, value BCE, KL(base || prior); differences paired over
  positions (CI over positions; clustered by game as a check); the training's last validation
  (human CE, value ECE);
- Holm's correction across the family's arms' and contrasts' p-values (diag_runs.json "holm": E7-r2, E6b, E6a,
  E6b-budget, E10, E9).

  diag_analysis.py entry E7-r2 [--out data/eval/diag/analysis]     # one entry (diag_runs.json)
  diag_analysis.py entry holm                                      # Holm across the family
"""

import argparse
import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy import stats

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))

DIAG = ROOT / "data" / "eval" / "diag"
RUNS = ROOT / "scripts" / "paper" / "diag_runs.json"
Z = 1.959963984540054


# ---- scales --------------------------------------------------------------------------------
def elo(p: float) -> float:
    p = min(max(p, 1e-6), 1 - 1e-6)
    return -400 * math.log10(1 / p - 1)


def elo_slope(p: float) -> float:
    """Elo per unit of score at p (near 50%: about 695)."""
    p = min(max(p, 1e-3), 1 - 1e-3)
    return 400 / (math.log(10) * p * (1 - p))


# ---- the statistics ------------------------------------------------------------------------
def mean_ci(x: np.ndarray, clusters: np.ndarray | None = None) -> dict:
    """Mean, normal 95% CI (SD / sqrt(n), ddof 1); with ``clusters`` also the cluster-robust SE
    (the sum of each cluster's residuals; G / (G - 1) small-sample factor)."""
    x = np.asarray(x, float)
    n = len(x)
    m = float(x.mean())
    se = float(x.std(ddof=1) / math.sqrt(n)) if n > 1 else float("nan")
    out = {"n": n, "mean": m, "se": se, "ci95": [m - Z * se, m + Z * se]}
    if clusters is not None:
        _, inv = np.unique(clusters, return_inverse=True)
        g = int(inv.max()) + 1
        s = np.bincount(inv, weights=x - m)
        sec = math.sqrt(g / max(g - 1, 1) * float((s**2).sum())) / n
        out |= {"clusters": g, "se_clustered": sec, "ci95_clustered": [m - Z * sec, m + Z * sec]}
    return out


def p_two_sided(est: float, se: float, null: float = 0.0) -> float:
    return float(2 * stats.norm.sf(abs(est - null) / se)) if se > 0 else float("nan")


def arm_stats(scores: np.ndarray, clusters: np.ndarray | None = None) -> dict:
    """An arm: A's per-pair scores -> mean, CI, Elo (endpoints mapped), p of 50%."""
    r = mean_ci(scores, clusters)
    r["elo"] = elo(r["mean"])
    r["elo_ci95"] = [elo(r["ci95"][0]), elo(r["ci95"][1])]
    r["p_vs_50"] = p_two_sided(r["mean"], r["se"], 0.5)
    return r


def contrast_stats(a: np.ndarray, b: np.ndarray, clusters: np.ndarray | None = None) -> dict:
    """a - b paired over pairs: the difference's mean, CI, p; Elo-equivalent at the two arms'
    mean score (slope x points)."""
    d = np.asarray(a, float) - np.asarray(b, float)
    r = mean_ci(d, clusters)
    k = elo_slope(float((np.mean(a) + np.mean(b)) / 2))
    r |= {"elo": k * r["mean"], "elo_ci95": [k * r["ci95"][0], k * r["ci95"][1]],
          "p": p_two_sided(r["mean"], r["se"]), "mean_a": float(np.mean(a)),
          "mean_b": float(np.mean(b))}  # fmt: skip
    return r


def two_way(table: np.ndarray) -> dict:
    """The pairs x models table (n x k, no missing cells): the two-way ANOVA without replication
    (pairs and models as factors): mean squares, F for models on (k - 1, (n - 1)(k - 1)) df and its
    p, the ICC (consistency, ICC(3,1): the pair-common share of the variance with model effects
    removed)."""
    y = np.asarray(table, float)
    n, k = y.shape
    g = y.mean()
    ss_p = k * ((y.mean(1) - g) ** 2).sum()
    ss_m = n * ((y.mean(0) - g) ** 2).sum()
    ss_e = ((y - g) ** 2).sum() - ss_p - ss_m
    df_p, df_m, df_e = n - 1, k - 1, (n - 1) * (k - 1)
    ms_p, ms_m, ms_e = ss_p / df_p, ss_m / df_m, ss_e / df_e
    f = ms_m / ms_e if ms_e > 0 else float("inf")
    return {"n": n, "k": k, "ms_pairs": ms_p, "ms_models": ms_m, "ms_error": ms_e,
            "df": [df_m, df_e], "F": f, "p": float(stats.f.sf(f, df_m, df_e)),
            "icc": (ms_p - ms_e) / (ms_p + (k - 1) * ms_e)}  # fmt: skip


def permutation_p(table: np.ndarray, n_perm: int = 10_000, seed: int = 0) -> float:
    """The models' effect by a within-pair permutation of the model labels: the statistic is the
    variance of the column means; p = (1 + #{perm >= observed}) / (1 + n_perm)."""
    y = np.asarray(table, float)
    rng = np.random.default_rng(seed)
    obs = y.mean(0).var()
    hit = 0
    for _ in range(n_perm):
        perm = rng.permuted(y, axis=1)
        hit += perm.mean(0).var() >= obs - 1e-15
    return (1 + hit) / (1 + n_perm)


def tau(table: np.ndarray) -> dict:
    """The between-model SD tau (points) with a 95% CI: E[MS_models] = s2 + n tau^2, and
    F / (1 + n tau^2 / s2) ~ F(k - 1, (n - 1)(k - 1)), s2 taken as MS_error."""
    a = two_way(table)
    n, ms_e, f = a["n"], a["ms_error"], a["F"]
    d1, d2 = a["df"]
    t2 = max(0.0, (a["ms_models"] - ms_e) / n)
    lo_q, hi_q = stats.f.ppf(0.975, d1, d2), stats.f.ppf(0.025, d1, d2)
    lo = max(0.0, (f / lo_q - 1) * ms_e / n)
    hi = max(0.0, (f / hi_q - 1) * ms_e / n)
    return {"tau": math.sqrt(t2), "tau_ci95": [math.sqrt(lo), math.sqrt(hi)]}


def holm(pvals: dict[str, float]) -> dict[str, float]:
    """Holm's step-down adjusted p-values (monotone, capped at 1)."""
    items = sorted(((p, k) for k, p in pvals.items() if p == p), key=lambda x: x[0])
    m = len(items)
    out, run = {}, 0.0
    for i, (p, k) in enumerate(items):
        run = max(run, min(1.0, (m - i) * p))
        out[k] = run
    return out


def pooled_stats(
    table: np.ndarray, clusters: np.ndarray | None = None, n_perm: int = 10_000
) -> dict:
    """E7: the per-pair mean of the k models (an arm), the two-way analysis, the permutation p,
    tau in points and in Elo (slope at the pooled mean), the models' own means."""
    y = np.asarray(table, float)
    pooled = arm_stats(y.mean(1), clusters)
    tw = two_way(y)
    t = tau(y)
    k = elo_slope(pooled["mean"])
    return {"pooled": pooled, "two_way": tw, "permutation_p": permutation_p(y, n_perm),
            "tau": t["tau"], "tau_ci95": t["tau_ci95"], "tau_elo": k * t["tau"],
            "tau_elo_ci95": [k * x for x in t["tau_ci95"]],
            "models": [arm_stats(y[:, j], clusters) for j in range(y.shape[1])]}  # fmt: skip


# ---- the offline fit -----------------------------------------------------------------------
def kl_rows(q: np.ndarray, p: np.ndarray) -> np.ndarray:
    """KL(q || p) per row over q's support (p floored at 1e-12)."""
    q = np.asarray(q, float)
    p = np.asarray(p, float)
    with np.errstate(divide="ignore", invalid="ignore"):
        t = np.where(q > 0, q * (np.log(np.maximum(q, 1e-12)) - np.log(np.maximum(p, 1e-12))), 0.0)
    return t.sum(1)


def fit_rows(held: dict, probs: np.ndarray, vlog: np.ndarray, base: np.ndarray | None) -> dict:
    """Per-position metrics of one network (value BCE on the rows with an outcome: NaN elsewhere)."""
    pi = held["pi"] / np.maximum(held["pi"].sum(1, keepdims=True), 1e-12)
    won = held["won"].astype(float)
    ok = held["value_ok"] > 0
    z = vlog.astype(float)
    bce = np.maximum(z, 0) - z * won + np.log1p(np.exp(-np.abs(z)))
    out = {"kl_target": kl_rows(pi, probs), "top1": (probs.argmax(1) == pi.argmax(1)).astype(float),
           "kl_1600": kl_rows(held["pi1600"], probs), "kl_6400": kl_rows(held["pi6400"], probs),
           "top1_6400": (probs.argmax(1) == held["pi6400"].argmax(1)).astype(float),
           "value_bce": np.where(ok, bce, np.nan)}  # fmt: skip
    if base is not None:
        out["kl_base"] = kl_rows(base, probs)
    return out


def load_fit(name: str) -> tuple[np.ndarray, np.ndarray] | None:
    f = DIAG / "fit" / f"{Path(name).name}.npz"
    if not f.exists():
        return None
    z = np.load(f)
    return z["probs"], z["value_logit"]


def last_val(name: str) -> dict:
    run = Path(name) if "/" in name else ROOT / "data" / "train" / "v75" / "runs" / name
    m = run / "metrics.jsonl"
    if not m.exists():
        return {}
    val = [json.loads(x) for x in m.read_text().splitlines() if '"event": "val"' in x]
    keep = ("step", "hce_true", "hce_unk", "value_ece", "sp_kl", "sp_top1", "sp_bce", "sp_kl_ref")
    return {k: val[-1][k] for k in keep if k in val[-1]} if val else {}


def _metric_mean(rows: dict, k: str, games: np.ndarray) -> dict:
    x = rows[k]
    ok = ~np.isnan(x)
    return mean_ci(x[ok], games[ok])


def fit_analysis(spec: dict, contrasts: list[dict] | None = None) -> dict:
    held_path = DIAG / "heldout7500.npz"
    if not held_path.exists():
        return {"missing": str(held_path)}
    held = dict(np.load(held_path))
    games = held["game"]
    b = load_fit(spec["base"])
    base_p = b[0] if b else None
    names = [spec["base"], *spec["models"]]
    rows, out = {}, {"base": spec["base"], "models": {}, "missing": []}
    for name in names:
        f = load_fit(name)
        if f is None:
            out["missing"].append(name)
            continue
        rows[name] = fit_rows(held, f[0], f[1], base_p)
        out["models"][name] = {"metrics": {k: _metric_mean(rows[name], k, games)
                                           for k in rows[name]},
                               "last_val": last_val(name)}  # fmt: skip
        if name != spec["base"] and spec["base"] in rows:
            out["models"][name]["vs_base"] = {
                k: _diff(rows[name][k], rows[spec["base"]][k], games)
                for k in rows[name]
                if k != "kl_base"
            }
    for c in contrasts or []:
        a, bb = _group(rows, c["a"]), _group(rows, c["b"])
        if a is None or bb is None:
            out.setdefault("contrasts", {})[c["name"]] = {"missing": True}
            continue
        out.setdefault("contrasts", {})[c["name"]] = {k: _diff(a[k], bb[k], games) for k in a
                                                      if k in bb}  # fmt: skip
    groups = spec.get("spread")
    if groups:
        present = [g for g in groups if g in rows]
        if len(present) >= 2:
            out["spread"] = {k: {"range": float(np.ptp([np.nanmean(rows[g][k]) for g in present])),
                                 "sd": float(np.std([np.nanmean(rows[g][k]) for g in present], ddof=1)),
                                 "models": present}
                             for k in rows[present[0]]}  # fmt: skip
    return out


def _group(rows: dict, names) -> dict | None:
    names = [names] if isinstance(names, str) else names
    if any(n not in rows for n in names):
        return None
    return {k: np.mean([rows[n][k] for n in names], axis=0) for k in rows[names[0]]}


def _diff(a: np.ndarray, b: np.ndarray, games: np.ndarray) -> dict:
    d = a - b
    ok = ~np.isnan(d)
    r = mean_ci(d[ok], games[ok])
    r["p"] = p_two_sided(r["mean"], r["se"])
    return r


# ---- the runs' scores ----------------------------------------------------------------------
def scores(job: str) -> dict[int, float] | None:
    """Pair -> A's mean score of the job's log (pairs with both games scored), None if no log."""
    from alpha_poke.eval.arena import pair_score_map

    d = DIAG / job
    logs = (
        [p for p in d.glob("*.jsonl") if not p.name.endswith(".players.jsonl")]
        if d.exists()
        else []
    )
    if not logs:
        return None
    from alpha_poke.eval.arena import read_log

    log = max(logs, key=lambda p: p.stat().st_mtime)
    return pair_score_map(read_log(str(log)))


def job_pool(cfg: dict, job: str) -> str:
    """A run's own pool (its job's "pool"; the file's default otherwise)."""
    for j in cfg.get("jobs", []):
        if j.get("id") == job:
            return j.get("pool") or cfg["pool"]
    return cfg["pool"]


def pair_games(cfg: dict, jobs=None) -> np.ndarray:
    """The pool's source game per pair (meta.json "games"), as integer codes: the pool of
    ``jobs`` (one run id or a list, all on one pool), else the file's default pool. (Until
    2026-11-21 the default pool was used for every run, so the clustered check of the runs on
    fair1000 -- FP-mv, FP-lcb, FP-dz, FP-om -- clustered by the wrong pool's games.)"""
    pools = {job_pool(cfg, j) for j in ([jobs] if isinstance(jobs, str) else jobs or [])}
    if len(pools) > 1:
        raise ValueError(f"runs on different pools: {sorted(pools)}")
    meta = json.loads((ROOT / (pools.pop() if pools else cfg["pool"]) / "meta.json").read_text())
    _, codes = np.unique(np.asarray([str(g) for g in meta["games"]]), return_inverse=True)
    return codes


def side(jobs, sc: dict, limit: int | None) -> tuple[list[int], list[dict]] | None:
    jobs = [jobs] if isinstance(jobs, str) else jobs
    maps = [sc.get(j) for j in jobs]
    if any(m is None for m in maps):
        return None
    common = sorted(set.intersection(*(set(m) for m in maps)))
    if limit is not None:
        common = [p for p in common if p < limit]
    return common, maps


def entry(cfg: dict, name: str, n_perm: int = 10_000) -> dict:
    spec = cfg["analyses"][name]
    if name == "holm":
        return holm_entry(cfg, spec)
    jobs = set()
    for v in spec.get("arms", []):
        jobs.add(v)
    for c in spec.get("contrasts", []):
        for s_ in (c["a"], c["b"]):
            jobs.update([s_] if isinstance(s_, str) else s_)
    for v in spec.get("pooled", {}).values():
        jobs.update(v)
    sc = {j: scores(j) for j in jobs}
    out: dict = {"entry": name, "missing_runs": sorted(j for j, v in sc.items() if v is None)}
    out["arms"] = {}
    for j in spec.get("arms", []):
        if sc[j] is None:
            continue
        p = sorted(sc[j])
        out["arms"][j] = arm_stats(np.array([sc[j][k] for k in p]), pair_games(cfg, j)[p])
    out["contrasts"] = {}
    for c in spec.get("contrasts", []):
        a, b = side(c["a"], sc, c.get("pairs")), side(c["b"], sc, c.get("pairs"))
        if a is None or b is None:
            continue
        common = sorted(set(a[0]) & set(b[0]))
        av = np.array([np.mean([m[k] for m in a[1]]) for k in common])
        bv = np.array([np.mean([m[k] for m in b[1]]) for k in common])
        both = [c["a"]] if isinstance(c["a"], str) else list(c["a"])
        both += [c["b"]] if isinstance(c["b"], str) else list(c["b"])
        r = contrast_stats(av, bv, pair_games(cfg, both)[common])
        if c.get("scale"):  # (a list side is averaged: x2 turns a difference of differences
            k = float(c["scale"])  # of two runs each into the interaction itself)
            for f in ("mean", "se", "se_clustered", "elo"):
                if f in r:
                    r[f] *= k
            for f in ("ci95", "ci95_clustered", "elo_ci95"):
                if f in r:
                    r[f] = sorted(x * k for x in r[f])
            r["scale"] = k
        out["contrasts"][c["name"]] = r
    out["pooled"] = {}
    for label, js in spec.get("pooled", {}).items():
        s_ = side(js, sc, None)
        if s_ is None:
            continue
        common, maps = s_
        table = np.array([[m[k] for m in maps] for k in common])
        out["pooled"][label] = pooled_stats(table, pair_games(cfg, js)[common], n_perm) | {
            "runs": js
        }
    if "fit" in spec:
        out["fit"] = fit_analysis(spec["fit"], spec.get("fit_contrasts"))
    return out


def holm_entry(cfg: dict, spec: dict) -> dict:
    """Holm across the listed entries: every arm's p of 50%, every contrast's p, every pooled
    estimate's p of 50% and its seed F test's p."""
    pv = {}
    for e in spec["entries"]:
        r = entry(cfg, e, n_perm=1000)
        for k, v in r["arms"].items():
            pv[f"{e} arm {k}"] = v["p_vs_50"]
        for k, v in r["contrasts"].items():
            pv[f"{e} contrast {k}"] = v["p"]
        for k, v in r["pooled"].items():
            pv[f"{e} pooled {k}"] = v["pooled"]["p_vs_50"]
            pv[f"{e} seeds {k} (F)"] = v["two_way"]["p"]
    return {"entry": "holm", "p": pv, "holm": holm(pv)}


# ---- output --------------------------------------------------------------------------------
def _pct(r: dict) -> str:
    return (f"{100 * r['mean']:.1f}% [{100 * r['ci95'][0]:.1f}, {100 * r['ci95'][1]:.1f}], "
            f"{r['elo']:+.0f} Elo [{r['elo_ci95'][0]:+.0f}, {r['elo_ci95'][1]:+.0f}], {r['n']} pairs")  # fmt: skip


def markdown(r: dict) -> str:
    if r["entry"] == "holm":
        lines = ["| test | p | Holm |", "|---|---|---|"]
        lines += [
            f"| {k} | {v:.4f} | {r['holm'].get(k, float('nan')):.4f} |" for k, v in r["p"].items()
        ]
        return "\n".join(lines)
    lines = [f"## {r['entry']}", ""]
    if r["missing_runs"]:
        lines += [f"Runs without a log yet: {', '.join(r['missing_runs'])}", ""]
    for k, v in r["arms"].items():
        lines.append(
            f"- arm {k}: {_pct(v)}; clustered by game ±{100 * Z * v['se_clustered']:.1f} points"
        )
    for k, v in r["contrasts"].items():
        lines.append(f"- {k}: {100 * v['mean']:+.1f} points [{100 * v['ci95'][0]:+.1f}, "
                     f"{100 * v['ci95'][1]:+.1f}], {v['elo']:+.0f} Elo [{v['elo_ci95'][0]:+.0f}, "
                     f"{v['elo_ci95'][1]:+.0f}], {v['n']} pairs, p {v['p']:.3f}")  # fmt: skip
    for k, v in r["pooled"].items():
        tw = v["two_way"]
        lines += [f"- pooled {k}: {_pct(v['pooled'])}",
                  f"  - ICC {tw['icc']:.3f}; models F({tw['df'][0]}, {tw['df'][1]}) = {tw['F']:.2f}, "
                  f"p {tw['p']:.3f}; permutation p {v['permutation_p']:.3f}; tau {v['tau_elo']:.0f} Elo "
                  f"[{v['tau_elo_ci95'][0]:.0f}, {v['tau_elo_ci95'][1]:.0f}]",
                  "  - models: " + "; ".join(f"{run} {100 * m['mean']:.1f}%" for run, m in
                                              zip(v["runs"], v["models"], strict=True))]  # fmt: skip
    if "fit" in r and "models" in r["fit"]:
        f = r["fit"]
        lines += ["", f"Offline fit (7,500 held-out positions; differences vs {f['base']}, 95% CI over positions):",
                  "", "| network | KL target | top-1 | KL 1,600 | KL 6,400 | value BCE | KL from base | human CE | ECE |",
                  "|---|---|---|---|---|---|---|---|---|"]  # fmt: skip
        for name, m in f["models"].items():
            mt, lv = m["metrics"], m["last_val"]
            lines.append(
                f"| {name} | {mt['kl_target']['mean']:.4f} | {mt['top1']['mean']:.3f} | "
                f"{mt['kl_1600']['mean']:.4f} | {mt['kl_6400']['mean']:.4f} | "
                f"{mt['value_bce']['mean']:.4f} | {mt.get('kl_base', {}).get('mean', 0):.4f} | "
                f"{lv.get('hce_true', float('nan')):.4f} | {lv.get('value_ece', float('nan')):.4f} |"
            )
        for name, c in f.get("contrasts", {}).items():
            if c.get("missing"):
                continue
            kt = c["kl_target"]
            lines.append(
                f"- {name}: KL target {kt['mean']:+.4f} [{kt['ci95'][0]:+.4f}, {kt['ci95'][1]:+.4f}]"
            )
        if f.get("missing"):
            lines.append(f"- fits missing: {', '.join(f['missing'])}")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["entry"])
    ap.add_argument("name")
    ap.add_argument("--runs", default=str(RUNS))
    ap.add_argument("--out", default="", help="a directory: <name>.json and <name>.md there")
    a = ap.parse_args()
    cfg = json.loads(Path(a.runs).read_text(encoding="utf-8"))
    r = entry(cfg, a.name)
    md = markdown(r)
    if a.out:
        out = Path(a.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{a.name}.json").write_text(json.dumps(r, indent=1, default=float))
        (out / f"{a.name}.md").write_text(md + "\n")
    print(md)


if __name__ == "__main__":
    main()
