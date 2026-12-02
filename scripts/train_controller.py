#!/usr/bin/env python3
"""Train and evaluate the cost-aware per-step controller (rr/controller.py) offline.

Contextual-bandit view of the saved traces (the 51 non-evolving runs used by
scripts/train_stop_policy.py; the many conditions form a natural mixture logging policy):
  decision point  after step t of a question that went on to step t+1
  context x       rr.controller.ctx_features (online-available only)
  logged arm      plan of step t+1: stop (= a submit that repeats the fallback, i.e. a commit),
                  explore_think / explore_fast (metadata with / without a Thought),
                  sql_think / sql_fast (run_sql, a new submit or a format error)
  outcome         final correctness and remaining cost of steps t+1.. (decode tokens; warehouse $
                  at 1x and 1000x priced per query exactly as scripts/analysis/warehouse/model.py:
                  BigQuery on-demand, metadata via free APIs, per-question result cache)
  stop arm        full information: its correctness is the execution label of the fallback query
                  (results/analysis/learned_stop/exec_cache.json.gz) and its cost is 0.

1. Heads on the DESIGN split only (grouped 5-fold CV by question for model checks and for choosing
   lambda per data scale): P(fallback correct); per continuation arm P(final correct), remaining
   tokens, remaining warehouse $ at 1x / 1000x. Propensity model pi0(arm | x) (multinomial), also
   design only.
2. HELDOUT, once:
   a. exact replay of the controller's stop/commit decisions on each base run's realized
      trajectories (the part of the policy whose counterfactual outcome is known), vs
      learned_stop and the base runs, on the Pareto (accuracy vs total $ per 1k questions) at 1x
      and 1000x;
   b. one-step off-policy evaluation of the full arm choice ("deviate at this step, then the
      logging policy"): DM, SNIPS and doubly robust, with overlap diagnostics (propensity of the
      chosen arm, effective sample size, share of trajectories with sequential support).

Usage:  OPENBLAS_NUM_THREADS=1 python scripts/train_controller.py
"""
import argparse
import glob
import gzip
import json
import math
import os
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)
from rr.controller import ARMS, CONT_ARMS, FEATURES, CatalogBytes, ControllerModel, arm_of_step, ctx_features  # noqa: E402
from rr.learned_stop import FEATURES as LS_FEATURES  # noqa: E402

CLIP = 5.0
MIB, TIB = 2 ** 20, 2 ** 40
SCALES = (1.0, 1000.0)
BASE_RUNS = {"baseline": "v5/v5_baseline", "no_thoughts": "v4/v4_no_thoughts",
             "nothink_mem": "v5/v5_nothink_mem_ngram", "mem (think)": "v5/v5_mem_ngram",
             "ugt": "v5/v5_ugt_ngram", "combo": "v5/v5_combo_ngram"}
SWEEP_RUNS = ["baseline", "ugt", "nothink_mem"]


def norm_sql(s):
    return " ".join((s or "").split()).rstrip(";").strip()


# ---------------------------------------------------------------- warehouse $ per step
def step_wh(path, usd_per_tib, min_mib):
    """{(run, qid, step): [wh$@1x, wh$@1000x, verify$@1x, verify$@1000x]} (BigQuery on-demand,
    metadata=api, result_cache=question; model.query_cost vectorized)."""
    q = pd.read_csv(path, usecols=["run", "qid", "step", "category", "n_exec", "billable", "dup_q",
                                   "n_tables", "bytes"])
    q = q[q.qid.notna() & (q.category != "maintenance")]
    free = (~q.billable) | (q.dup_q & (q.category != "branch")) | (q.category == "metadata")
    zero = (q.n_tables == 0) & (q.bytes == 0)
    out = {}
    cols = []
    for s in SCALES:
        b = np.maximum(q.bytes.values * s, min_mib * MIB * q.n_tables.values)
        usd = np.where(free | zero, 0.0, q.n_exec.values * b / TIB * usd_per_tib)
        cols.append(usd)
    q = q.assign(u1=cols[0], u1000=cols[1], v=(q.category == "memory_verify").astype(float))
    q["v1"], q["v1000"] = q.u1 * q.v, q.u1000 * q.v
    g = q.groupby(["run", "qid", "step"])[["u1", "u1000", "v1", "v1000"]].sum()
    for (run, qid, st), r in g.iterrows():
        out[(run, int(qid), int(st))] = [r.u1, r.u1000, r.v1, r.v1000]
    return out


def cost_constants(per_run_csv, results_dir):
    pr = pd.read_csv(per_run_csv)
    pr = pr[pr["llm_s_per_q@1x"] > 0]
    usd_per_s = float(np.median(pr["llm_gpu_usd_1k"] / 1000.0 / pr["llm_s_per_q@1x"]))
    return usd_per_s


# ---------------------------------------------------------------- dataset (streamed per run)
def run_files(results_dir):
    for p in sorted(glob.glob(os.path.join(results_dir, "v*", "*", "scored.jsonl.gz"))):
        yield os.path.relpath(os.path.dirname(p), results_dir).replace("\\", "/"), p


def build(results_dir, cache, wh, cb):
    X, meta, qrows, runs = [], [], [], []
    for run, path in run_files(results_dir):
        recs = [json.loads(line) for line in gzip.open(path, "rt", encoding="utf-8")]
        if any("online_score" in r for r in recs):
            continue  # evolving database: the files on disk are not the state the agent saw
        runs.append(run)
        xr = []
        for r in recs:
            steps, qid, db = r["steps"], int(r["question_id"]), r["db_id"]
            final = bool(r["correct"])
            pred = norm_sql(r.get("pred_sql"))
            tok = np.array([(s.get("llm") or {}).get("completion_tokens") or 0 for s in steps], float)
            lat = np.array([(s.get("llm") or {}).get("latency_s") or 0.0 for s in steps], float)
            w = np.array([wh.get((run, qid, i), [0, 0, 0, 0]) for i in range(len(steps))], float).reshape(-1, 4)
            qrows.append(dict(run=run, qid=qid, split=r["split"], final=final, tok=tok.sum(), lat=lat.sum(),
                              wh1=w[:, 0].sum(), wh1000=w[:, 1].sum(), n_steps=len(steps)))
            fb = None
            for t in range(len(steps) - 1):
                s = steps[t]
                if s["action"] == "run_sql" and not s["tool"]["error"]:
                    fb = s["arg"]
                f = ctx_features(steps[: t + 1], db, cb)
                if fb is None:
                    ex = False
                elif norm_sql(fb) == pred:
                    ex = final
                else:
                    ex = cache.get(f"{qid}\t{fb}")
                    ex = (norm_sql(fb) == pred and final) if ex is None else bool(ex)
                nx = steps[t + 1]
                if nx["action"] == "submit" and not nx["tool"]["error"] and fb is not None \
                        and norm_sql(nx["arg"]) == norm_sql(fb):
                    arm = "stop"
                else:
                    arm = arm_of_step(nx)
                xr.append([f[k] for k in FEATURES])
                meta.append((run, qid, r["split"], t, final, bool(ex), arm,
                             tok[t + 1:].sum(), w[t + 1:, 0].sum(), w[t + 1:, 1].sum(),
                             tok[: t + 1].sum(), w[: t + 1, 0].sum(), w[: t + 1, 1].sum(),
                             w[t + 1:, 2].sum(), w[t + 1:, 3].sum()))
        X.append(np.asarray(xr, dtype=np.float64).reshape(-1, len(FEATURES)))
        print(f"  {run}: {len(recs)} questions, {len(meta)} rows so far", flush=True)
        del recs
    df = pd.DataFrame(meta, columns=["run", "qid", "split", "step", "final", "stop_exact", "arm",
                                     "rem_tok", "rem_wh1", "rem_wh1000", "cum_tok", "cum_wh1", "cum_wh1000",
                                     "rem_ver1", "rem_ver1000"])
    return np.concatenate(X, 0), df, pd.DataFrame(qrows), runs


# ---------------------------------------------------------------- heads
def sig(z):
    return 1.0 / (1.0 + np.exp(-z))


def fit_logit(X, y, C):
    from sklearn.linear_model import LogisticRegression
    if y.min() == y.max():
        return None
    return LogisticRegression(C=C, max_iter=5000).fit(X, y)


def fit_pois(X, y, alpha):
    from sklearn.linear_model import PoissonRegressor
    unit = max(float(y.mean()), 1e-12)
    return PoissonRegressor(alpha=alpha, max_iter=3000).fit(X, y / unit), unit


HEADS = [("fb", "logit", None), ("down", "logit", None), ("up", "logit", "*"), ("tok", "pois", "*"),
         ("wh1", "pois", "*"), ("wh1000", "pois", "*")] + [(f"{k}_{a}", kind, a) for a in CONT_ARMS
     for k, kind in (("up", "logit"), ("tok", "pois"), ("wh1", "pois"), ("wh1000", "pois"))]
TARGET = {"up": "y_up", "tok": "rem_tok", "wh1": "rem_wh1", "wh1000": "rem_wh1000"}


def head_rows(name, arm, df):
    if name == "fb":
        return df["has_fallback"].values > 0
    if name == "down":
        return df["has_fallback"].values > 0
    if arm == "*":  # pooled: continue under the logging policy (all rows, as the replay continues)
        return np.ones(len(df), bool)
    return (df["arm"] == arm).values


def head_y(name, df):
    if name == "fb":
        return df["stop_exact"].values.astype(int)
    if name == "down":
        return df["y_down"].values.astype(int)
    k = name.split("_")[0]
    y = df[TARGET[k]].values
    return y.astype(int) if k == "up" else y.astype(float)


def fit_all(X, df, C, alpha):
    out = {}
    for name, kind, arm in HEADS:
        m = head_rows(name, arm, df)
        y = head_y(name, df)[m]
        if kind == "logit":
            out[name] = ("logit", fit_logit(X[m], y, C), float(y.mean()))
        else:
            mdl, unit = fit_pois(X[m], y, alpha)
            out[name] = ("pois", mdl, unit)
    return out


def predict_all(models, X):
    """-> {head: raw linear prediction (logit for logistic, log-mean for Poisson incl. unit)}."""
    out = {}
    for name, (kind, mdl, extra) in models.items():
        if kind == "logit":
            out[name] = mdl.decision_function(X) if mdl is not None else np.full(len(X), math.log(
                max(extra, 1e-6) / max(1 - extra, 1e-6)))
        else:
            out[name] = X @ mdl.coef_ + mdl.intercept_ + math.log(extra)
    return out


def platt(z, y):
    from sklearn.linear_model import LogisticRegression
    m = LogisticRegression(C=1e6, max_iter=1000).fit(z.reshape(-1, 1), y)
    return [float(m.coef_[0, 0]), float(m.intercept_[0])]


def to_probs(raw, calib):
    """raw linear predictions -> {head: prob or expected value}."""
    out = {}
    for name, z in raw.items():
        if name in ("fb", "down") or name.startswith("up_"):
            a, b = calib.get(name, [1.0, 0.0])
            out[name] = sig(a * z + b)
        else:
            out[name] = np.exp(np.minimum(z, 30.0))
    return out


def arm_values(P, df, lam, scale, cconst, allowed=None):
    """Per-arm Q (rows x 5, order ARMS), predicted p and cost per arm, and the policy's pick
    (two stages as ControllerModel.decide: pooled stop-vs-continue, then the best plan arm)."""
    n = len(df)
    p = np.zeros((n, len(ARMS)))
    c = np.zeros((n, len(ARMS)))
    hf = df["has_fallback"].values > 0
    fb = np.where(hf, P["fb"], 0.0)
    down = np.where(hf, P["down"], 0.0)
    rate = cconst["ms_per_token"] / 1000 * cconst["usd_per_llm_s"]

    def cost(sfx):
        return P[f"tok{sfx}"] * rate + np.maximum(P[f"wh1{sfx}"], P[f"wh1000{sfx}"] * scale / 1000.0)
    p[:, 0] = fb
    for j, a in enumerate(CONT_ARMS, start=1):
        p[:, j] = np.clip(fb + P[f"up_{a}"] - down, 0.0, 1.0)
        c[:, j] = cost(f"_{a}")
    q = p - lam * c
    q_cont = np.clip(fb + P["up"] - down, 0.0, 1.0) - lam * cost("")
    allowed = list(allowed or ARMS)
    stop = hf & (fb >= q_cont) & ("stop" in allowed)
    qa = np.full_like(q, -1e18)
    idx = [ARMS.index(a) for a in allowed if a != "stop"]
    qa[:, idx] = q[:, idx]
    pick = np.where(stop, 0, qa.argmax(1))
    return q, p, c, pick


# ---------------------------------------------------------------- replay (exact for stop)
def replay(df, q, stop, cconst, scale):
    """Stop at the first row where stop is True; cost = steps up to and including t. Returns
    accuracy and $ per 1k questions over q's (run, qid) set."""
    llm_rate = cconst["ms_per_token"] / 1000 * cconst["usd_per_llm_s"]
    whcol = "wh1" if scale == 1.0 else "wh1000"
    d = df[stop]
    first = d.sort_values("step").groupby(["run", "qid"], sort=False).head(1).set_index(["run", "qid"])
    qq = q.set_index(["run", "qid"])
    hit = qq.index.isin(first.index)
    acc = qq["final"].values.astype(float).copy()
    llm = qq["tok"].values * llm_rate
    wh = qq[whcol].values.copy()
    fi = first.reindex(qq.index[hit])
    acc[hit] = fi["stop_exact"].values.astype(float)
    llm[hit] = fi["cum_tok"].values * llm_rate
    wh[hit] = fi[f"cum_{whcol}"].values
    return {"n": int(len(qq)), "n_stopped": int(hit.sum()), "acc": float(acc.mean()),
            "llm_usd_1k": float(1000 * llm.mean()), "wh_usd_1k": float(1000 * wh.mean()),
            "total_usd_1k": float(1000 * (llm.mean() + wh.mean()))}


def ls_decide(spec, Xls, value):
    """learned_stop's rule on the same rows (rr/learned_stop.py, its model.json)."""
    mu, sd = np.array(spec["mean"]), np.array(spec["scale"])
    Z = np.clip((Xls - mu) / sd, -spec.get("clip", 1e9), spec.get("clip", 1e9))
    def pr(h):
        a, b = h.get("calib", [1.0, 0.0])
        return sig(a * (Z @ np.array(h["coef"]) + h["intercept"]) + b)
    cost = np.exp(np.minimum(Z @ np.array(spec["cost"]["coef"]) + spec["cost"]["intercept"], 20))
    return pr(spec["up"]), pr(spec["down"]), cost


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results-dir", default=os.path.join(ROOT, "results"))
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "analysis", "controller"))
    ap.add_argument("--catalog-dir", default=os.path.join(ROOT, "results", "analysis", "warehouse", "cache"))
    ap.add_argument("--bq-usd-per-tib", type=float, default=6.25)
    ap.add_argument("--bq-min-mib", type=float, default=10.0)
    ap.add_argument("--C", type=float, default=0.1)
    ap.add_argument("--alpha", type=float, default=1e-3)
    ap.add_argument("--max-dacc-pp", type=float, default=1.0,
                    help="lambda per scale chosen on design OOF: most $ saved with pooled accuracy at most "
                         "this far below the runs without the controller")
    ap.add_argument("--boot", type=int, default=300)
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)
    rng = np.random.default_rng(0)

    an = os.path.join(args.results_dir, "analysis")
    wh = step_wh(os.path.join(an, "warehouse", "queries.csv.gz"), args.bq_usd_per_tib, args.bq_min_mib)
    with gzip.open(os.path.join(an, "learned_stop", "exec_cache.json.gz"), "rt", encoding="utf-8") as f:
        cache = json.load(f)
    cb = CatalogBytes(args.catalog_dir)
    X, df, q, runs = build(args.results_dir, cache, wh, cb)
    for k in ("has_fallback", "t"):
        df[k] = X[:, FEATURES.index(k)]
    df["y_up"] = (df.final & ~df.stop_exact).astype(int)
    df["y_down"] = (~df.final & df.stop_exact).astype(int)
    print(f"{len(runs)} runs, {len(df)} decision rows, {len(q)} run-questions")

    usd_per_s = cost_constants(os.path.join(an, "warehouse", "per_run.csv"), args.results_dir)
    dmask = (df.split == "design").values
    dq = q[q.split == "design"]
    ms_per_tok = 1000 * float(dq.lat.sum() / max(dq.tok.sum(), 1))
    cconst = {"ms_per_token": ms_per_tok, "usd_per_llm_s": usd_per_s, "bq_usd_per_tib": args.bq_usd_per_tib,
              "bq_min_mib": args.bq_min_mib, "usd_per_prompt_token": 0.0,
              "source": "ms/token = design LLM s / decode tokens; $/LLM-s = median over runs of the warehouse "
                        "report's GPU-view LLM $ / LLM s (per_run.csv)"}
    summary = {"runs": runs, "n_rows": {"design": int(dmask.sum()), "heldout": int((~dmask).sum())},
               "cost_constants": cconst,
               "logged_arm_share": {s: df[df.split == s].arm.value_counts(normalize=True).round(4).to_dict()
                                    for s in ("design", "heldout")}}
    # check the per-step warehouse pricing against the warehouse report
    pr = pd.read_csv(os.path.join(an, "warehouse", "per_run.csv")).set_index("run")
    chk = {}
    for name, run in BASE_RUNS.items():
        hq = q[(q.run == run) & (q.split == "heldout")]
        if len(hq) and run in pr.index:
            chk[run] = {"mine_bq_1k@1x": round(1000 * hq.wh1.mean(), 4),
                        "report_bq_1k@1x": round(float(pr.loc[run, "bq_usd_1k@1x"]), 4),
                        "mine_bq_1k@1000x": round(1000 * hq.wh1000.mean(), 3),
                        "report_bq_1k@1000x": round(float(pr.loc[run, "bq_usd_1k@1000x"]), 3)}
    summary["pricing_check"] = chk
    print("pricing check:", json.dumps(chk))

    # ---- standardize on design
    Xd, dd = X[dmask], df[dmask].reset_index(drop=True)
    Xh, dh = X[~dmask], df[~dmask].reset_index(drop=True)
    mu = Xd.mean(0)
    sd = Xd.std(0)
    sd[sd < 1e-9] = 1.0
    Zd = np.clip((Xd - mu) / sd, -CLIP, CLIP)
    Zh = np.clip((Xh - mu) / sd, -CLIP, CLIP)
    del X

    # ---- grouped CV on design: OOF raw predictions for every head on every row
    from sklearn.model_selection import GroupKFold
    from sklearn.metrics import roc_auc_score, log_loss
    oof = {name: np.zeros(len(dd)) for name, _, _ in HEADS}
    for tr, te in GroupKFold(n_splits=5).split(Zd, groups=dd.qid.values):
        m = fit_all(Zd[tr], dd.iloc[tr], args.C, args.alpha)
        for k, v in predict_all(m, Zd[te]).items():
            oof[k][te] = v
    calib = {}
    cv = {}
    for name, kind, arm in HEADS:
        rows = head_rows(name, arm, dd)
        y = head_y(name, dd)[rows]
        if kind == "logit":
            calib[name] = platt(oof[name][rows], y)
            p = np.clip(sig(calib[name][0] * oof[name][rows] + calib[name][1]), 1e-6, 1 - 1e-6)
            cv[name] = {"n": int(rows.sum()), "base_rate": round(float(y.mean()), 4),
                        "auc": round(float(roc_auc_score(y, p)), 4) if 0 < y.mean() < 1 else None,
                        "logloss": round(float(log_loss(y, p)), 4)}
        else:
            pred = np.exp(np.minimum(oof[name][rows], 30))
            cv[name] = {"n": int(rows.sum()), "mean_y": float(y.mean()),
                        "mae": float(np.abs(pred - y).mean()), "mae_const": float(np.abs(y - y.mean()).mean())}
    summary["cv_design"] = cv
    Pd = to_probs(oof, calib)

    # ---- lambda per scale on design (OOF), exact replay of the stop decision pooled over all runs
    grid = [0.0] + [float(v) for v in np.round(np.logspace(-1, 4, 41), 3)]
    lam_rec, sweep_d = {}, []
    for s in SCALES:
        base = replay(dd, dq, np.zeros(len(dd), bool), cconst, s)
        best = None
        for lam in grid:
            stop = arm_values(Pd, dd, lam, s, cconst)[3] == 0
            r = replay(dd, dq, stop, cconst, s)
            r.update(scale=s, lam=lam, dacc_pp=100 * (r["acc"] - base["acc"]),
                     saved_pct=100 * (1 - r["total_usd_1k"] / base["total_usd_1k"]))
            sweep_d.append(r)
            if r["dacc_pp"] >= -args.max_dacc_pp and (best is None or r["saved_pct"] > best["saved_pct"]):
                best = r
        lam_rec[str(int(s))] = best["lam"] if best else grid[0]
    summary["lam_recommended"] = lam_rec
    pd.DataFrame(sweep_d).round(6).to_csv(os.path.join(args.out, "design_oof_sweep.csv"), index=False)
    print("lambda recommended (design OOF):", lam_rec)

    # ---- final heads on all design rows -> JSON
    final = fit_all(Zd, dd, args.C, args.alpha)
    heads = {}
    for name, (kind, mdl, extra) in final.items():
        if kind == "logit":
            if mdl is None:
                heads[name] = {"coef": [0.0] * len(FEATURES),
                               "intercept": math.log(max(extra, 1e-6) / max(1 - extra, 1e-6)), "calib": [1.0, 0.0]}
            else:
                heads[name] = {"coef": mdl.coef_[0].tolist(), "intercept": float(mdl.intercept_[0]),
                               "calib": calib[name]}
        else:
            heads[name] = {"coef": mdl.coef_.tolist(), "intercept": float(mdl.intercept_), "y_unit": extra}
    spec = {"name": "controller", "arms": ARMS, "features": FEATURES, "mean": mu.tolist(), "scale": sd.tolist(),
            "clip": CLIP, "heads": heads, "cost_params": cconst, "lam_recommended": lam_rec,
            "trained_on": "design split only", "C": args.C, "alpha": args.alpha, "n_rows": int(len(dd)),
            "runs": runs}
    with open(os.path.join(args.out, "model.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(spec, f, indent=1)
    # the JSON model reproduces sklearn
    cm = ControllerModel(spec)
    raw_d = predict_all(final, Zd)
    for i in range(0, len(dd), max(1, len(dd) // 40)):
        feats = dict(zip(FEATURES, Xd[i]))
        tab = cm.arm_table(feats, 1.0)
        if feats["has_fallback"]:
            pf = sig(calib["fb"][0] * raw_d["fb"][i] + calib["fb"][1])
            pdn = sig(calib["down"][0] * raw_d["down"][i] + calib["down"][1])
            pu = sig(calib["up_sql_think"][0] * raw_d["up_sql_think"][i] + calib["up_sql_think"][1])
            assert abs(tab["sql_think"]["p"] - min(1.0, max(0.0, pf + pu - pdn))) < 1e-8
        assert abs(tab["sql_think"]["tok"] - math.exp(raw_d["tok_sql_think"][i])) < 1e-6 * max(1, tab["sql_think"]["tok"])

    # ---- propensity pi0(arm | x), design only
    from sklearn.linear_model import LogisticRegression
    prop = LogisticRegression(C=args.C, max_iter=5000).fit(Zd, dd.arm.values)
    cls = list(prop.classes_)
    ph = prop.predict_proba(Zh)
    pi0 = np.zeros((len(dh), len(ARMS)))
    for j, a in enumerate(ARMS):
        if a in cls:
            pi0[:, j] = ph[:, cls.index(a)]
    pi0 = np.clip(pi0, 1e-4, 1.0)

    # ================================================================ HELDOUT (evaluation only)
    hq = q[q.split == "heldout"]
    Ph = to_probs(predict_all(final, Zh), calib)
    hm = {}
    for name, kind, arm in HEADS:
        rows = head_rows(name, arm, dh)
        y = head_y(name, dh)[rows]
        if kind == "logit" and 0 < y.mean() < 1:
            hm[name] = {"n": int(rows.sum()), "auc": round(float(roc_auc_score(y, Ph[name][rows])), 4),
                        "mean_p": round(float(Ph[name][rows].mean()), 4), "base_rate": round(float(y.mean()), 4)}
        elif kind == "pois":
            hm[name] = {"n": int(rows.sum()), "mae": float(np.abs(Ph[name][rows] - y).mean()),
                        "mae_const_design": float(np.abs(y - dd[TARGET[name.split('_')[0]]][head_rows(name, arm, dd)].mean()).mean())}
    summary["heldout_heads"] = hm

    # ---- (a) exact replay Pareto
    ls_spec = json.load(open(os.path.join(an, "learned_stop", "model.json"), encoding="utf-8"))
    Xls = np.stack([Xh[:, FEATURES.index(k)] for k in LS_FEATURES], 1)
    up, down, lscost = ls_decide(ls_spec, Xls, None)
    ls_grid = [float(v) for v in np.round(np.logspace(0, 4, 41), 2)]
    rows_out = []
    for s in SCALES:
        picks = {lam: arm_values(Ph, dh, lam, s, cconst)[3] for lam in grid}
        for name, run in list(BASE_RUNS.items()) + [("all_runs", None)]:
            m = (dh.run == run).values if run else np.ones(len(dh), bool)
            if not m.any():
                continue
            d, qq = dh[m], (hq[hq.run == run] if run else hq)
            b = replay(d, qq, np.zeros(m.sum(), bool), cconst, s)
            rows_out.append(dict(scale=s, base=name, policy="base", param=None, **b))
            for lam in grid:
                st = picks[lam][m] == 0
                rows_out.append(dict(scale=s, base=name, policy="controller", param=lam,
                                     **replay(d, qq, st, cconst, s)))
            for v in ls_grid:
                st = (v * (up[m] - down[m]) < lscost[m]) & (d["has_fallback"].values > 0)
                rows_out.append(dict(scale=s, base=name, policy="learned_stop", param=v,
                                     **replay(d, qq, st, cconst, s)))
            orc = (d["stop_exact"].values >= d["final"].values) & (d["has_fallback"].values > 0)
            rows_out.append(dict(scale=s, base=name, policy="oracle_no_loss", param=None,
                                 **replay(d, qq, orc, cconst, s)))
    res = pd.DataFrame(rows_out)
    res.round(6).to_csv(os.path.join(args.out, "heldout_pareto.csv"), index=False)
    headline = []
    for s in SCALES:
        lam = lam_rec[str(int(s))]
        for name in BASE_RUNS:
            r = res[(res.scale == s) & (res.base == name)]
            if r.empty:
                continue
            b = r[r.policy == "base"].iloc[0]
            c = r[(r.policy == "controller") & (r.param == lam)].iloc[0]
            l = r[(r.policy == "learned_stop") & (r.param == ls_spec["value"])]
            l = l.iloc[0] if len(l) else r[r.policy == "learned_stop"].iloc[
                (r[r.policy == "learned_stop"].param - ls_spec["value"]).abs().argmin()]
            # learned_stop at the accuracy the controller reached: cheapest setting with acc >= controller's
            ls_m = r[(r.policy == "learned_stop") & (r.acc >= c.acc - 1e-12)]
            lm = ls_m.loc[ls_m.total_usd_1k.idxmin()] if len(ls_m) else None
            for pol, x in (("base", b), ("controller", c), ("learned_stop@value", l), ("learned_stop@matched_acc", lm)):
                if x is None:
                    continue
                headline.append({"scale": s, "base": name, "policy": pol, "param": x.param,
                                 "acc": round(100 * x.acc, 2), "dacc_pp": round(100 * (x.acc - b.acc), 2),
                                 "total_usd_1k": round(x.total_usd_1k, 4), "llm_usd_1k": round(x.llm_usd_1k, 4),
                                 "wh_usd_1k": round(x.wh_usd_1k, 4),
                                 "saved_pct": round(100 * (1 - x.total_usd_1k / b.total_usd_1k), 2),
                                 "n_stopped": int(x.n_stopped)})
    hl = pd.DataFrame(headline)
    # frontier comparison (both families swept on heldout, same privilege): max % of total $ saved
    # with accuracy at most `budget` points below the base run
    fr = []
    for s in SCALES:
        for name in list(BASE_RUNS) + ["all_runs"]:
            r = res[(res.scale == s) & (res.base == name)]
            b = r[r.policy == "base"].iloc[0]
            for budget in (0.0, 0.5, 1.0, 2.0):
                row = {"scale": s, "base": name, "dacc_budget_pp": -budget}
                for pol in ("controller", "learned_stop", "oracle_no_loss"):
                    x = r[(r.policy == pol) & (100 * (r.acc - b.acc) >= -budget - 1e-9)]
                    row[f"{pol}_saved_pct"] = round(float(100 * (1 - x.total_usd_1k.min() / b.total_usd_1k)), 2)                         if len(x) else None
                fr.append(row)
    fr = pd.DataFrame(fr)
    fr.to_csv(os.path.join(args.out, "heldout_frontier.csv"), index=False)
    summary["heldout_frontier"] = fr.to_dict("records")
    print(fr.to_string(index=False))
    hl.to_csv(os.path.join(args.out, "heldout_headline.csv"), index=False)
    summary["heldout_headline"] = hl.to_dict("records")
    print(hl.to_string(index=False))

    # ---- (b) one-step off-policy evaluation of the full arm choice
    ope = []
    llm_rate = cconst["ms_per_token"] / 1000 * cconst["usd_per_llm_s"]
    a_idx = dh.arm.map({a: i for i, a in enumerate(ARMS)}).values
    qids = dh.qid.values
    uq = np.unique(qids)
    qpos = {v: i for i, v in enumerate(uq)}
    qi = np.array([qpos[v] for v in qids])
    subsets = {"all_runs": np.ones(len(dh), bool), "ugt_runs": dh.run.str.contains("ugt").values}
    for (s, sub) in [(s, sub) for s in SCALES for sub in subsets]:
        lam = lam_rec[str(int(s))]
        Q, p, c, pick_full = arm_values(Ph, dh, lam, s, cconst)
        cost_l = dh.rem_tok.values * llm_rate + (dh.rem_wh1 if s == 1.0 else dh.rem_wh1000).values
        R = dh.final.values.astype(float) - lam * cost_l  # logged one-step outcome
        stop_val = dh.stop_exact.values.astype(float)       # exact, cost 0
        for label, allowed in (("full", ARMS), ("no_stop", CONT_ARMS), ("stop_or_logged", None)):
            if allowed is None:  # exact: stop (exact label) or follow the logged plan
                st = pick_full == 0
                v_exact = np.where(st, stop_val, R)
                acc_exact = np.where(st, stop_val, dh.final.values)
                cst_exact = np.where(st, 0.0, cost_l)
                mk = subsets[sub]
                ope.append(dict(subset=sub, **_ope_row(s, lam, label, R[mk], v_exact[mk], v_exact[mk], v_exact[mk],
                                    acc_exact[mk], cst_exact[mk], dh[mk], qi[mk], len(uq), rng, args.boot,
                                    np.ones(mk.sum()), st[mk], a_idx[mk], np.where(st, 0, a_idx)[mk])))
                continue
            pick = arm_values(Ph, dh, lam, s, cconst, allowed)[3]
            is_stop = pick == 0
            match = pick == a_idx
            w = np.where(match & ~is_stop, 1.0 / pi0[np.arange(len(dh)), pick], 0.0)
            w = np.minimum(w, 50.0)
            qhat_pick = p[np.arange(len(dh)), pick] - lam * c[np.arange(len(dh)), pick]
            qhat_log = p[np.arange(len(dh)), a_idx] - lam * c[np.arange(len(dh)), a_idx]
            dm = np.where(is_stop, stop_val, qhat_pick)
            ips = np.where(is_stop, stop_val, w * R)
            ns = ~is_stop
            snips = np.where(is_stop, stop_val, w * R * (ns.sum() / max(w[ns].sum(), 1e-12)))
            dr = np.where(is_stop, stop_val, qhat_pick + w * (R - qhat_log))
            # accuracy and cost parts of DR
            acc_dr = np.where(is_stop, stop_val, p[np.arange(len(dh)), pick]
                              + w * (dh.final.values - p[np.arange(len(dh)), a_idx]))
            cst_dr = np.where(is_stop, 0.0, c[np.arange(len(dh)), pick] + w * (cost_l - c[np.arange(len(dh)), a_idx]))
            mk = subsets[sub]
            ns_m = (~is_stop) & mk
            sn = np.where(is_stop, stop_val, w * R * (ns_m.sum() / max(w[ns_m].sum(), 1e-12)))
            ope.append(dict(subset=sub, **_ope_row(s, lam, label, R[mk], dm[mk], sn[mk], dr[mk], acc_dr[mk], cst_dr[mk],
                                dh[mk], qi[mk], len(uq), rng, args.boot, w[mk], is_stop[mk], a_idx[mk], pick[mk],
                                pi0=pi0[np.arange(len(dh)), pick][mk])))
    ope = pd.DataFrame(ope)
    ope.to_csv(os.path.join(args.out, "heldout_ope.csv"), index=False)
    summary["heldout_ope"] = ope.to_dict("records")
    print(ope.round(4).to_string(index=False))

    # sequential support: trajectories where the controller (full, no stop) agrees with every logged arm
    seq = {}
    for s in SCALES:
        lam = lam_rec[str(int(s))]
        pk = arm_values(Ph, dh, lam, s, cconst, CONT_ARMS)[3]
        agree = pd.Series(pk == a_idx).groupby([dh.run.values, dh.qid.values]).all()
        seq[str(int(s))] = {"share_trajectories_all_agree": round(float(agree.mean()), 4),
                            "n_trajectories": int(len(agree))}
    summary["sequential_support"] = seq

    # overlap: logged arm share per run family on heldout
    fam = dh.run.str.extract(r"(v\d)/(.*)")[1].fillna("")
    summary["arm_by_condition_heldout"] = {
        k: dh[fam == k].arm.value_counts(normalize=True).round(3).to_dict()
        for k in ("v5_baseline", "v4_no_thoughts", "v5_nothink_mem_ngram", "v5_ugt_ngram", "v5_mem_ngram")}

    # per-question routing oracle among the v5 trio (question-level full information: headroom only)
    trio = ["v5/v5_nothink_mem_ngram", "v5/v5_mem_ngram", "v5/v5_ugt_ngram"]
    orc = {}
    for s in SCALES:
        whc = "wh1" if s == 1.0 else "wh1000"
        t = hq[hq.run.isin(trio)].copy()
        t["usd"] = t.tok * llm_rate + t[whc]
        piv_c = t.pivot_table(index="qid", columns="run", values="final", aggfunc="first")
        piv_u = t.pivot_table(index="qid", columns="run", values="usd", aggfunc="first")
        best_acc, best_usd = [], []
        for qid in piv_c.index:
            cc, uu = piv_c.loc[qid], piv_u.loc[qid]
            ok = [r for r in trio if r in cc.index and bool(cc[r])]
            r = min(ok, key=lambda x: uu[x]) if ok else min(trio, key=lambda x: uu[x])
            best_acc.append(bool(cc[r]))
            best_usd.append(float(uu[r]))
        orc[str(int(s))] = {"acc": round(100 * float(np.mean(best_acc)), 2),
                            "total_usd_1k": round(1000 * float(np.mean(best_usd)), 4),
                            **{r.split("/")[1]: {"acc": round(100 * float(piv_c[r].mean()), 2),
                                                 "total_usd_1k": round(1000 * float(piv_u[r].mean()), 4)}
                               for r in trio}}
    summary["routing_oracle_v5_trio"] = orc

    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=1, default=float)
    plot(res, lam_rec, ls_spec["value"], args.out)
    print("done:", args.out)


def _ope_row(s, lam, label, R, dm, snips, dr, acc_dr, cst_dr, dh, qi, nq, rng, boot, w, is_stop, a_idx, pick,
             pi0=None):
    ns = ~is_stop
    ess = float(w[ns].sum() ** 2 / max((w[ns] ** 2).sum(), 1e-12)) if ns.any() else 0.0
    # cluster bootstrap over questions of DR - logged
    diff = dr - R
    sums = np.bincount(qi, weights=diff, minlength=nq)
    cnts = np.bincount(qi, minlength=nq)
    bs = []
    for _ in range(boot):
        idx = rng.integers(0, nq, nq)
        bs.append(sums[idx].sum() / max(cnts[idx].sum(), 1))
    lo, hi = np.percentile(bs, [2.5, 97.5]) if bs else (np.nan, np.nan)
    share = pd.Series(np.array(ARMS)[pick]).value_counts(normalize=True).round(3).to_dict()
    return {"scale": s, "lam": lam, "policy": label, "logged_value": float(R.mean()),
            "dm": float(np.mean(dm)), "snips": float(np.mean(snips)), "dr": float(np.mean(dr)),
            "dr_minus_logged": float(diff.mean()), "dr_ci_lo": float(lo), "dr_ci_hi": float(hi),
            "dr_acc": float(np.mean(acc_dr)), "logged_acc": float(dh.final.mean()),
            "dr_cost_usd": float(np.mean(cst_dr)),
            "share_stop": float(is_stop.mean()), "share_agree_logged": float((pick == a_idx).mean()),
            "ess": ess, "n_nonstop": int(ns.sum()),
            "share_pi0_lt_0.05": float((pi0[ns] < 0.05).mean()) if pi0 is not None and ns.any() else 0.0,
            "pick_share": json.dumps(share)}


def plot(res, lam_rec, ls_value, out):
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:  # noqa: BLE001
        return
    fig, axes = plt.subplots(1, 2, figsize=(14, 5.2))
    colors = {"baseline": "#7a7a7a", "ugt": "#2a6fbb", "nothink_mem": "#c0392b"}
    for ax, s in zip(axes, SCALES):
        r = res[res.scale == s]
        for name in SWEEP_RUNS:
            col = colors[name]
            for pol, ls in (("controller", "-"), ("learned_stop", ":")):
                x = r[(r.base == name) & (r.policy == pol)].sort_values("total_usd_1k")
                ax.plot(x.total_usd_1k, 100 * x.acc, ls, color=col, lw=1.6, label=f"{name} + {pol}")
            lam = lam_rec[str(int(s))]
            c = r[(r.base == name) & (r.policy == "controller") & (r.param == lam)]
            ax.plot(c.total_usd_1k, 100 * c.acc, "*", color=col, ms=13)
        for name in [n for n in r.base.unique() if n != "all_runs"]:
            b = r[(r.base == name) & (r.policy == "base")]
            ax.plot(b.total_usd_1k, 100 * b.acc, "o", color=colors.get(name, "k"), ms=7)
            ax.annotate(name, (b.total_usd_1k.iloc[0], 100 * b.acc.iloc[0]), fontsize=8,
                        xytext=(4, 4), textcoords="offset points")
        ax.set_xscale("log")
        ax.set_title(f"heldout, data scale {int(s)}x (BigQuery on-demand + GPU LLM)")
        ax.set_xlabel("total $ per 1,000 questions (log)")
        ax.set_ylabel("execution accuracy (%)")
        ax.grid(alpha=0.3, which="both")
    axes[0].legend(fontsize=7, loc="lower right")
    fig.tight_layout()
    fig.savefig(os.path.join(out, "pareto_heldout.png"), dpi=130)


if __name__ == "__main__":
    main()
