#!/usr/bin/env python3
"""Train and evaluate the learned stopping policy (rr/learned_stop.py) offline.

1. Step-level dataset from every saved run (results/v*/<run>/scored.jsonl.gz; the
   evolving-database runs are skipped, their database changed under the questions).
   One row per decision point: after step t of a question that went on to step t+1.
   Features: rr.learned_stop.step_features (online-available only).
   Labels from the realized trajectory:
     stop_*      would stopping now be correct (fallback = last run_sql without error,
                 as Agent.run does), three ways:
                   exact  the fallback SQL executed on the DuckDB files and scored as
                          score.py does (needs --db-dir/--parity)
                   cons   correct only if fallback SQL == final SQL and final correct
                   opt    correctness of the same SQL if any run's final answer to this
                          question was that SQL (scored), otherwise = final correctness
     rem_s       LLM seconds of steps t+1.. (saved by stopping), rem_ctoks likewise.
2. Model selection and training on the DESIGN split only (grouped CV by question).
3. Offline replay on HELDOUT: learned policy (value sweep), LoopStop heuristic, no stop.

Usage:
  python scripts/train_stop_policy.py --db-dir <bird>/duckdb --parity <bird>/parity.json
"""
import argparse
import glob
import gzip
import json
import math
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from rr.learned_stop import FEATURES, StopModel, step_features  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
CLIP = 5.0  # standardized features are clipped (an outlier made the log-link cost head overflow)


def norm_sql(s):
    return " ".join((s or "").split()).rstrip(";").strip()


# ---------------------------------------------------------------- loading
def load_runs(results_dir):
    runs = {}
    for p in sorted(glob.glob(os.path.join(results_dir, "v*", "*", "scored.jsonl.gz"))):
        name = os.path.relpath(os.path.dirname(p), results_dir).replace("\\", "/")
        recs = [json.loads(line) for line in gzip.open(p, "rt", encoding="utf-8")]
        if any("online_score" in r for r in recs):
            continue  # evolving database: the files on disk are not the state the agent saw
        runs[name] = recs
    return runs


def loopstop_fire(steps_prefix, max_errors=4, max_repeats=2, strict_total=None):
    """Would LoopStop (rr/mechanisms.py) set stop after the last step of this prefix?"""
    run = 0
    counts = {}
    total = 0
    fire = False
    for s in steps_prefix:
        err = bool(s["tool"]["error"])
        run = run + 1 if err else 0
        total += err
        key = (s["action"], " ".join((s.get("arg") or "").split()))
        if s["action"] != "format_error":
            counts[key] = counts.get(key, 0) + 1
        fire = run >= max_errors or counts.get(key, 0) > max_repeats or \
            (strict_total is not None and total >= strict_total)
    return fire


# ---------------------------------------------------------------- execution labels
def exec_cache(runs, db_dir, parity_path, cache_path, timeout):
    from rr.db import db_path, open_backend
    from rr.normalize import result_key
    cache = {}
    if os.path.exists(cache_path):
        with gzip.open(cache_path, "rt", encoding="utf-8") as f:
            cache = json.load(f)
    if not db_dir:
        return cache
    parity = json.load(open(parity_path, encoding="utf-8")) if parity_path else {}
    todo = {}
    for recs in runs.values():
        for r in recs:
            sqls = {s["arg"] for s in r["steps"] if s["action"] == "run_sql" and not s["tool"]["error"]}
            if r.get("pred_sql"):
                sqls.add(r["pred_sql"])
            for q in sqls:
                k = f"{r['question_id']}\t{q}"
                if k not in cache:
                    todo[k] = (r["db_id"], r["question_id"], q, r["gold_sql"])
    print(f"exec: {len(cache)} cached, {len(todo)} to run", flush=True)
    backends, gold = {}, {}
    for n, (k, (db, qid, sql, gsql)) in enumerate(sorted(todo.items(), key=lambda kv: kv[1][0])):
        if db not in backends:
            backends[db] = open_backend("duckdb", db_path("duckdb", db_dir, db))
        be = backends[db]
        if qid not in gold:  # same logic as scripts/score.py
            gk = parity.get(str(qid), {}).get("key")
            if gk is None:
                g = be.execute(gsql, timeout_s=timeout)
                gk = None if g.error else result_key(g.rows)[0]
            gt = parity.get(str(qid), {}).get("gold_sql_target") or gsql
            g = be.execute(gt, timeout_s=timeout)
            gold[qid] = (gk, None if g.error else g.rows)
        gk, grows = gold[qid]
        # cap the fetch: a runaway join can return millions of rows (MemoryError). A result
        # over 10x the gold row count (min 1000) is counted wrong without comparing.
        cap = max(1000, 10 * int(parity.get(str(qid), {}).get("n_rows") or 0))
        x = be.execute(sql, max_rows=cap, timeout_s=timeout)
        if x.error or x.truncated:
            cache[k] = False
        else:
            ok = gk is not None and result_key(x.rows)[0] == gk
            if not ok and x.rows and grows is not None and (gk is None or result_key(grows)[0] == gk):
                ok = result_key(x.rows, float_sig=6)[0] == result_key(grows, float_sig=6)[0]
            cache[k] = bool(ok)
        if n % 500 == 499:
            print(f"  exec {n + 1}/{len(todo)}", flush=True)
            with gzip.open(cache_path, "wt", encoding="utf-8") as f:
                json.dump(cache, f)
    with gzip.open(cache_path, "wt", encoding="utf-8") as f:
        json.dump(cache, f)
    return cache


# ---------------------------------------------------------------- dataset
def build_dataset(runs, cache):
    # correctness of SQL text that some run submitted as its final answer (scored)
    known = {}
    for recs in runs.values():
        for r in recs:
            if r.get("pred_sql"):
                known.setdefault((r["question_id"], norm_sql(r["pred_sql"])), bool(r["correct"]))
    rows, qrows = [], []
    agree = [0, 0]
    for run, recs in runs.items():
        mechs = recs[0].get("mechanisms") or "none"
        has_ls = "loop_stop" in mechs
        strict = "loop_stop_strict" in mechs
        for r in recs:
            steps = r["steps"]
            final = bool(r["correct"])
            pred = norm_sql(r.get("pred_sql"))
            if r.get("pred_sql"):
                k = f"{r['question_id']}\t{r['pred_sql']}"
                if k in cache:
                    agree[0] += cache[k] == final
                    agree[1] += 1
            lat = [s["llm"].get("latency_s") or 0.0 for s in steps]
            ctk = [s["llm"].get("completion_tokens") or 0 for s in steps]
            qrows.append(dict(run=run, qid=r["question_id"], split=r["split"], final=final,
                              llm_s=sum(lat), ctoks=sum(ctk), n_steps=len(steps), has_loopstop=has_ls))
            fb = None
            for t in range(len(steps) - 1):
                s = steps[t]
                if s["action"] == "run_sql" and not s["tool"]["error"]:
                    fb = s["arg"]
                prefix = steps[: t + 1]
                f = step_features(prefix)
                if fb is None:
                    ex = cons = opt = False
                else:
                    same = norm_sql(fb) == pred
                    cons = same and final
                    if same:
                        ex = final
                    else:
                        ex = cache.get(f"{r['question_id']}\t{fb}")
                        ex = None if ex is None else bool(ex)
                    opt = known.get((r["question_id"], norm_sql(fb)), final)
                    if same:
                        opt = final
                f.update(run=run, qid=r["question_id"], db=r["db_id"], split=r["split"], step=t,
                         final=final, stop_exact=ex, stop_cons=bool(cons), stop_opt=bool(opt),
                         rem_s=sum(lat[t + 1:]), rem_ctoks=sum(ctk[t + 1:]),
                         loopstop=loopstop_fire(prefix, strict_total=3 if strict else None),
                         has_loopstop=has_ls)
                rows.append(f)
    if agree[1]:
        print(f"exec check: final-answer correctness reproduced for {agree[0]}/{agree[1]} "
              f"({agree[0] / agree[1]:.4f})")
    return pd.DataFrame(rows), pd.DataFrame(qrows)


# ---------------------------------------------------------------- models
def fit_heads(X, df, C, alpha):
    from sklearn.linear_model import LogisticRegression, PoissonRegressor
    heads = {}
    for name, y in (("up", df["y_up"].values), ("down", df["y_down"].values)):
        m = LogisticRegression(C=C, max_iter=5000)
        m.fit(X, y)
        heads[name] = m
    c = PoissonRegressor(alpha=alpha, max_iter=3000)
    c.fit(X, df["rem_s"].values)
    heads["cost"] = c
    return heads


def standardize(df):
    X = df[FEATURES].astype(float).values
    mu = X.mean(0)
    sd = X.std(0)
    sd[sd < 1e-9] = 1.0
    return mu, sd


def grouped_cv(df, mu, sd, C, alpha, n_splits=5, seed=0, hgb=False):
    """Out-of-fold logits/predictions on design, grouped by question."""
    from sklearn.model_selection import GroupKFold
    X = ((df[FEATURES].astype(float).values - mu) / sd).clip(-CLIP, CLIP)
    oof = {k: np.zeros(len(df)) for k in ("up", "down", "cost")}
    gkf = GroupKFold(n_splits=n_splits)
    for tr, te in gkf.split(X, groups=df["qid"].values):
        if hgb:
            from sklearn.ensemble import HistGradientBoostingClassifier, HistGradientBoostingRegressor
            for name in ("up", "down"):
                m = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=200,
                                                   random_state=seed)
                m.fit(X[tr], df[f"y_{name}"].values[tr])
                p = np.clip(m.predict_proba(X[te])[:, 1], 1e-6, 1 - 1e-6)
                oof[name][te] = np.log(p / (1 - p))
            c = HistGradientBoostingRegressor(loss="poisson", max_depth=3, learning_rate=0.05,
                                              max_iter=200, random_state=seed)
            c.fit(X[tr], df["rem_s"].values[tr])
            oof["cost"][te] = c.predict(X[te])
        else:
            h = fit_heads(X[tr], df.iloc[tr], C, alpha)
            oof["up"][te] = h["up"].decision_function(X[te])
            oof["down"][te] = h["down"].decision_function(X[te])
            oof["cost"][te] = h["cost"].predict(X[te])
    return oof


def platt(logit, y):
    from sklearn.linear_model import LogisticRegression
    m = LogisticRegression(C=1e6, max_iter=1000).fit(logit.reshape(-1, 1), y)
    return float(m.coef_[0, 0]), float(m.intercept_[0])


def sig(z):
    return 1 / (1 + np.exp(-z))


def head_metrics(logit, y, calib=(1.0, 0.0)):
    from sklearn.metrics import brier_score_loss, log_loss, roc_auc_score
    p = np.clip(sig(calib[0] * logit + calib[1]), 1e-6, 1 - 1e-6)
    return {"auc": round(float(roc_auc_score(y, p)), 4), "logloss": round(float(log_loss(y, p)), 4),
            "brier": round(float(brier_score_loss(y, p)), 4), "mean_p": round(float(p.mean()), 4),
            "base_rate": round(float(y.mean()), 4)}


def reliability(p, y, bins=10):
    edges = np.quantile(p, np.linspace(0, 1, bins + 1))
    out = []
    for i in range(bins):
        m = (p >= edges[i]) & (p <= edges[i + 1]) if i == bins - 1 else (p >= edges[i]) & (p < edges[i + 1])
        if m.sum():
            out.append({"p_mean": round(float(p[m].mean()), 4), "y_rate": round(float(y[m].mean()), 4),
                        "n": int(m.sum())})
    return out


# ---------------------------------------------------------------- replay
def replay(df, q, stop_col):
    """Stop at the first decision point where df[stop_col] is True. Returns the summary
    over all (run, question) pairs in q (questions with no decision rows never stop)."""
    d = df[df[stop_col]]
    first = d.sort_values("step").groupby(["run", "qid"], sort=False).head(1)
    first = first.set_index(["run", "qid"])
    qq = q.set_index(["run", "qid"])
    stopped = qq.index.isin(first.index)
    out = {"n": len(qq), "n_stopped": int(stopped.sum())}
    base_s, base_tok = qq["llm_s"].sum(), qq["ctoks"].sum()
    saved_s = first["rem_s"].sum()
    saved_tok = first["rem_ctoks"].sum()
    out["llm_s"] = float(base_s - saved_s)
    out["saved_s"] = float(saved_s)
    out["saved_s_pct"] = float(100 * saved_s / base_s) if base_s else 0.0
    out["saved_ctoks_pct"] = float(100 * saved_tok / base_tok) if base_tok else 0.0
    base_acc = qq["final"].mean()
    out["acc_base"] = float(base_acc)
    for lab in ("exact", "cons", "opt"):
        col = first[f"stop_{lab}"]
        if lab == "exact":
            col = col.fillna(False)  # unexecuted (no --db-dir): counted wrong
        n_ok = qq["final"].sum() - first["final"].sum() + col.astype(bool).sum()
        out[f"acc_{lab}"] = float(n_ok / len(qq))
        out[f"dacc_{lab}_pp"] = float(100 * (n_ok / len(qq) - base_acc))
    out["lost_exact"] = int((first["final"] & ~first["stop_exact"].fillna(False).astype(bool)).sum())
    out["gained_exact"] = int((~first["final"] & first["stop_exact"].fillna(False).astype(bool)).sum())
    return out


def decide(df, up_logit, down_logit, cost, calib_up, calib_down, value, require_fallback=True):
    p_up = sig(calib_up[0] * up_logit + calib_up[1])
    p_down = sig(calib_down[0] * down_logit + calib_down[1])
    stop = value * (p_up - p_down) < cost
    if require_fallback:
        stop &= df["has_fallback"].values > 0
    return stop


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results-dir", default=os.path.join(ROOT, "results"))
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "analysis", "learned_stop"))
    ap.add_argument("--db-dir", default=None, help="DuckDB files: exact fallback labels by execution")
    ap.add_argument("--parity", default=None)
    ap.add_argument("--exec-timeout", type=float, default=30)
    ap.add_argument("--max-dacc-pp", type=float, default=0.25,
                    help="value chosen on design (out-of-fold): the learned+loop_stop policy saving the "
                         "most LLM s with accuracy at most this far below loop_stop alone")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    runs = load_runs(args.results_dir)
    print(f"{len(runs)} runs: {', '.join(runs)}")
    cache = exec_cache(runs, args.db_dir, args.parity, os.path.join(args.out, "exec_cache.json.gz"),
                       args.exec_timeout)
    df, q = build_dataset(runs, cache)
    df.to_csv(os.path.join(args.out, "step_dataset.csv.gz"), index=False)
    n_unexec = int(df["stop_exact"].isna().sum())
    print(f"dataset: {len(df)} decision rows ({n_unexec} without an exact label), {len(q)} run-questions")
    df["stop_exact"] = df["stop_exact"].astype("boolean")
    lab = df["stop_exact"].fillna(df["stop_cons"]).astype(bool)  # training label: exact, else conservative
    df["y_up"] = (df["final"] & ~lab).astype(int)
    df["y_down"] = (~df["final"] & lab).astype(int)

    dz, qz = df[df.split == "design"].reset_index(drop=True), q[q.split == "design"]
    dh, qh = df[df.split == "heldout"].reset_index(drop=True), q[q.split == "heldout"]
    summary = {"runs": list(runs), "n_rows": {"design": len(dz), "heldout": len(dh)},
               "n_questions": {"design": int(qz.qid.nunique()), "heldout": int(qh.qid.nunique())},
               "label_rates_design": {"stop_exact_eq_final": float((lab[df.split == "design"].values == dz["final"].values).mean()),
                                      "y_up": float(dz.y_up.mean()), "y_down": float(dz.y_down.mean())},
               "label_bounds_disagree": {k: float((df[f"stop_{k}"] != df["stop_exact"].fillna(df["stop_cons"])).mean())
                                         for k in ("cons", "opt")}}

    # ---- model selection on design (grouped CV by question)
    mu, sd = standardize(dz)
    cv = {}
    for C in (0.01, 0.1, 1.0):
        oof = grouped_cv(dz, mu, sd, C, alpha=1.0)
        cv[f"lr_C{C}"] = {h: head_metrics(oof[h], dz[f"y_{h}"].values) for h in ("up", "down")}
        cv[f"lr_C{C}"]["cost_mae"] = float(np.abs(oof["cost"] - dz.rem_s).mean())
        cv[f"lr_C{C}"]["_oof"] = oof
    oof_h = grouped_cv(dz, mu, sd, None, None, hgb=True)
    cv["hgb"] = {h: head_metrics(oof_h[h], dz[f"y_{h}"].values) for h in ("up", "down")}
    cv["hgb"]["cost_mae"] = float(np.abs(oof_h["cost"] - dz.rem_s).mean())
    best = min((k for k in cv if k.startswith("lr")),
               key=lambda k: cv[k]["up"]["logloss"] + cv[k]["down"]["logloss"])
    C = float(best.split("C")[1])
    oof = cv[best]["_oof"]
    cal_up = platt(oof["up"], dz.y_up.values)
    cal_down = platt(oof["down"], dz.y_down.values)
    summary["cv_design"] = {k: {kk: vv for kk, vv in v.items() if kk != "_oof"} for k, v in cv.items()}
    summary["cv_design"]["chosen"] = best
    summary["cv_design"]["calibrated"] = {"up": head_metrics(oof["up"], dz.y_up.values, cal_up),
                                          "down": head_metrics(oof["down"], dz.y_down.values, cal_down)}
    summary["reliability_design_oof"] = {
        "up": reliability(sig(cal_up[0] * oof["up"] + cal_up[1]), dz.y_up.values),
        "down": reliability(sig(cal_down[0] * oof["down"] + cal_down[1]), dz.y_down.values)}
    summary["cost_baseline_mae_design"] = float(np.abs(dz.rem_s - dz.rem_s.mean()).mean())

    # ---- value sweep on design (out-of-fold) -> recommended value
    grid = [float(v) for v in np.round(np.logspace(0, 4, 41), 2)]
    dz["_ls"] = dz["loopstop"]
    ls_d = replay(dz, qz, "_ls")
    summary["design_loopstop"] = ls_d
    sweep_d = []
    for v in grid:
        dz["_stop"] = decide(dz, oof["up"], oof["down"], oof["cost"], cal_up, cal_down, v)
        sweep_d.append({"policy": "learned", "value": v, **replay(dz, qz, "_stop")})
        dz["_stop"] |= dz["loopstop"].values
        sweep_d.append({"policy": "learned+loop_stop", "value": v, **replay(dz, qz, "_stop")})
    ok = [s for s in sweep_d if s["policy"] == "learned+loop_stop"
          and s["dacc_exact_pp"] >= ls_d["dacc_exact_pp"] - args.max_dacc_pp]
    rec = max(ok, key=lambda s: (s["saved_s_pct"], s["value"]))["value"] if ok else grid[-1]
    summary["value_recommended"] = rec
    summary["design_oof_sweep"] = sweep_d

    # ---- final model on all design rows -> JSON
    Xd = ((dz[FEATURES].astype(float).values - mu) / sd).clip(-CLIP, CLIP)
    heads = fit_heads(Xd, dz, C, alpha=1.0)
    spec = {"name": "learned_stop", "features": FEATURES, "mean": mu.tolist(), "scale": sd.tolist(),
            "up": {"coef": heads["up"].coef_[0].tolist(), "intercept": float(heads["up"].intercept_[0]),
                   "calib": list(cal_up)},
            "down": {"coef": heads["down"].coef_[0].tolist(), "intercept": float(heads["down"].intercept_[0]),
                     "calib": list(cal_down)},
            "cost": {"coef": heads["cost"].coef_.tolist(), "intercept": float(heads["cost"].intercept_),
                     "target": "remaining LLM seconds (Poisson, log link)"},
            "clip": CLIP, "value": rec, "require_fallback": True, "min_steps": 1,
            "trained_on": "design split only", "C": C, "n_rows": len(dz), "runs": list(runs)}
    with open(os.path.join(args.out, "model.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(spec, f, indent=1)
    # the JSON model must reproduce sklearn exactly
    sm = StopModel(spec)
    for i in range(0, len(dz), max(1, len(dz) // 50)):
        pr = sm.predict(dz.iloc[i][FEATURES].to_dict())
        z = heads["up"].decision_function(Xd[i:i + 1])[0]
        assert abs(pr["p_up"] - sig(cal_up[0] * z + cal_up[1])) < 1e-9
        assert abs(pr["cost_s"] - heads["cost"].predict(Xd[i:i + 1])[0]) < 1e-6 * max(1, pr["cost_s"])
    coefs = sorted(zip(FEATURES, heads["up"].coef_[0], heads["down"].coef_[0], heads["cost"].coef_),
                   key=lambda r: -abs(r[1]))
    pd.DataFrame(coefs, columns=["feature", "coef_up", "coef_down", "coef_cost"]).round(4).to_csv(
        os.path.join(args.out, "coefficients.csv"), index=False)

    # ---- heldout replay (evaluation only)
    Xh = ((dh[FEATURES].astype(float).values - mu) / sd).clip(-CLIP, CLIP)
    up_h, down_h, cost_h = heads["up"].decision_function(Xh), heads["down"].decision_function(Xh), heads["cost"].predict(Xh)
    summary["heldout_heads"] = {"up": head_metrics(up_h, dh.y_up.values, cal_up),
                                "down": head_metrics(down_h, dh.y_down.values, cal_down),
                                "cost_mae": float(np.abs(cost_h - dh.rem_s).mean()),
                                "cost_baseline_mae": float(np.abs(dh.rem_s - dz.rem_s.mean()).mean())}
    rows = []
    groups = {"all": (dh, qh), "with_loopstop": (dh[dh.has_loopstop].reset_index(drop=True), qh[qh.has_loopstop]),
              "without_loopstop": (dh[~dh.has_loopstop].reset_index(drop=True), qh[~qh.has_loopstop])}
    for g, (d, qq) in groups.items():
        m = dh.has_loopstop.values if g == "with_loopstop" else (~dh.has_loopstop.values if g == "without_loopstop"
                                                                 else np.ones(len(dh), bool))
        d = d.copy()
        d["_none"] = False
        rows.append({"group": g, "policy": "no_stop", "value": None, **replay(d, qq, "_none")})
        d["_ls"] = d["loopstop"]
        rows.append({"group": g, "policy": "loop_stop", "value": None, **replay(d, qq, "_ls")})
        d["_oracle"] = d["stop_exact"].fillna(False).astype(bool) >= d["final"]
        d["_oracle"] &= d["has_fallback"] > 0
        rows.append({"group": g, "policy": "oracle_no_loss", "value": None, **replay(d, qq, "_oracle")})
        for v in grid:
            st = decide(d, up_h[m], down_h[m], cost_h[m], cal_up, cal_down, v)
            d["_st"] = st
            rows.append({"group": g, "policy": "learned", "value": v, **replay(d, qq, "_st")})
            d["_stl"] = st | d["loopstop"].values
            rows.append({"group": g, "policy": "learned+loop_stop", "value": v, **replay(d, qq, "_stl")})
    res = pd.DataFrame(rows)
    res.round(5).to_csv(os.path.join(args.out, "heldout_pareto.csv"), index=False)
    pd.DataFrame(sweep_d).round(5).to_csv(os.path.join(args.out, "design_oof_sweep.csv"), index=False)
    at = res[(res.value == rec) | res.value.isna()]
    summary["heldout_at_recommended"] = at.round(5).to_dict("records")
    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=1, default=float)

    cols = ["group", "policy", "value", "n_stopped", "saved_s_pct", "saved_ctoks_pct",
            "dacc_exact_pp", "dacc_cons_pp", "dacc_opt_pp", "lost_exact", "gained_exact"]
    print(f"chosen {best}, value={rec}")
    print(at[cols].round(2).to_string(index=False))
    plot(res, rec, args.out)


def plot(res, rec, out):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:  # noqa: BLE001
        return
    fig, axes = plt.subplots(1, 3, figsize=(15, 4.5), sharey=False)
    for ax, g in zip(axes, ("all", "without_loopstop", "with_loopstop")):
        r = res[res.group == g]
        for pol, c in (("learned", "#2a6fbb"), ("learned+loop_stop", "#7b4fb0")):
            s = r[r.policy == pol].sort_values("value")
            ax.plot(s.saved_s_pct, s.dacc_exact_pp, "-o", ms=3, color=c, label=f"{pol} (exact)")
            ax.fill_between(s.saved_s_pct, s.dacc_cons_pp, s.dacc_opt_pp, color=c, alpha=0.12)
            rr_ = s[s.value == rec]
            ax.plot(rr_.saved_s_pct, rr_.dacc_exact_pp, "*", ms=14, color=c)
        for pol, mk in (("loop_stop", "s"), ("oracle_no_loss", "^"), ("no_stop", "o")):
            p = r[r.policy == pol]
            ax.plot(p.saved_s_pct, p.dacc_exact_pp, mk, color="k", ms=8, label=pol)
        ax.axhline(0, color="#999", lw=0.8)
        ax.set_title(f"heldout, runs: {g}")
        ax.set_xlabel("LLM seconds saved (%)")
        ax.set_ylabel("accuracy change (pp)")
        ax.grid(alpha=0.3)
    axes[0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(os.path.join(out, "pareto_heldout.png"), dpi=130)


if __name__ == "__main__":
    main()
