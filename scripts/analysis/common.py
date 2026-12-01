"""Shared helpers for the analysis layer (scripts/analysis/*).

Loading runs, per-question metrics, statistics (paired / database-cluster bootstrap,
exact McNemar, TOST, Holm) and plot styling. Every random procedure takes a fixed seed,
so all outputs are deterministic.

Cost parameters (override on the command line of make_all.py or the single scripts):
  GPU_USD_PER_HOUR   0.71   g2-standard-4 (1x NVIDIA L4) on-demand, us-central1 (assumption)
  API_IN_USD_PER_M   1.00   illustrative API price per 1M uncached input tokens
  API_OUT_USD_PER_M  4.00   illustrative API price per 1M output tokens
  API_CACHED_FACTOR  0.10   cached input tokens billed at 10% of the input price
"""
import functools
import glob
import gzip
import json
import math
import os
import random
import re
import statistics as st
import sys
from collections import OrderedDict, defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
RESULTS = os.path.join(ROOT, "results")
OUT = os.path.join(RESULTS, "analysis")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

GPU_USD_PER_HOUR = 0.71
API_IN_USD_PER_M = 1.00
API_OUT_USD_PER_M = 4.00
API_CACHED_FACTOR = 0.10
CONCURRENCY = 8          # --workers 8: databases processed in parallel
SEED = 0
N_BOOT = 2000

LOGS = [os.path.join(RESULTS, "v4", "runall_v4.log"), os.path.join(RESULTS, "v4", "after_v4.log"),
        os.path.join(RESULTS, "v5", "run_v5.log")]

# Version baselines and "combo" references used throughout.
BASELINE = {"v3": "v3/baseline", "v4": "v4/v4_baseline", "v5": "v5/v5_baseline"}
COMBO = {"v3": "v3/combo", "v4": "v4/v4_combo", "v5": "v5/v5_combo_ngram"}
EVO_BASE = "v4/evo_nomem"

# ---------------------------------------------------------------------------- output


def out_dir(*parts):
    d = os.path.join(OUT, *parts)
    os.makedirs(d, exist_ok=True)
    return d


def write_csv(path, rows, cols=None):
    import csv
    if not rows:
        open(path, "w").close()
        return
    cols = cols or list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: fmt_cell(r.get(k)) for k in cols})


def fmt_cell(v):
    if isinstance(v, float):
        return f"{v:.6g}"
    return v


def md_table(rows, cols, headers=None):
    headers = headers or cols
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        lines.append("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")
    return "\n".join(lines)


def write_json(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=1, default=str)


# ---------------------------------------------------------------------------- runs


@functools.lru_cache(maxsize=None)
def spec_by_run():
    """Run name -> speculative decoding mode, from the queue logs (v3: none)."""
    spec = {}
    pat = re.compile(r"^=== (\S+) \((\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\) spec=(\S+)")
    for p in LOGS:
        if not os.path.exists(p):
            continue
        for line in open(p, encoding="utf-8", errors="replace"):
            m = pat.match(line)
            if m:
                spec[m.group(1)] = m.group(3)
    return spec


@functools.lru_cache(maxsize=None)
def log_intervals():
    """Run name -> (start, next start) timestamps from the queue logs.

    The interval includes vLLM start-up, scoring and characterization of that run, so
    it is an upper bound on the run's GPU time."""
    from datetime import datetime
    pat = re.compile(r"^=== (\S+)(?: \((\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\))?")
    out = {}
    for p in LOGS:
        if not os.path.exists(p):
            continue
        events = []
        for line in open(p, encoding="utf-8", errors="replace"):
            m = re.match(r"^=== (\S+) \((\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\)", line)
            if m:
                events.append((m.group(1), datetime.strptime(m.group(2), "%Y-%m-%d %H:%M:%S")))
            m2 = re.match(r"^=== all done \((\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\)", line)
            if m2:
                events.append(("__done__", datetime.strptime(m2.group(1), "%Y-%m-%d %H:%M:%S")))
        for (name, t0), (_, t1) in zip(events, events[1:]):
            if name not in ("all", "__done__"):
                out[name] = (t0, t1)
    return out


@functools.lru_cache(maxsize=None)
def all_runs():
    """OrderedDict 'vX/name' -> info, for every run with a scored.jsonl.gz."""
    runs = OrderedDict()
    spec = spec_by_run()
    for v in ("v3", "v4", "v5"):
        for p in sorted(glob.glob(os.path.join(RESULTS, v, "*", "scored.jsonl.gz"))):
            d = os.path.dirname(p)
            name = os.path.basename(d)
            cfg = json.load(open(os.path.join(d, "config.json"), encoding="utf-8"))
            runs[f"{v}/{name}"] = {
                "key": f"{v}/{name}", "version": v, "name": name, "dir": d,
                "mechanisms": cfg.get("mechanisms"), "evidence": cfg.get("use_evidence"),
                "order_seed": cfg.get("order_seed"), "spec": spec.get(name, "none"),
                "evo": name.startswith("evo_"), "policy": cfg.get("maintain_policy"),
                "layout": cfg.get("memory_layout"),
                "memory": any(k in (cfg.get("mechanisms") or "") for k in ("memory", "maintained")),
            }
    return runs


def short(key):
    return key.split("/", 1)[1]


@functools.lru_cache(maxsize=None)
def load(key):
    """All records of a run (list of dicts), question_id as int."""
    p = os.path.join(all_runs()[key]["dir"], "scored.jsonl.gz")
    recs = []
    with gzip.open(p, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            r["question_id"] = int(r["question_id"])
            recs.append(r)
    return recs


def is_correct(r):
    """Correctness; evolving-database runs are scored against the database version
    the question was asked on (online_score)."""
    if isinstance(r.get("online_score"), dict):
        return bool(r["online_score"].get("correct"))
    return bool(r.get("correct"))


@functools.lru_cache(maxsize=None)
def per_question(key):
    """qid -> per-question metrics (all 398 questions of the run)."""
    out = {}
    for r in load(key):
        s = r["steps"]
        pt = sum(x["llm"]["prompt_tokens"] for x in s)
        ct = sum(x["llm"]["cached_tokens"] or 0 for x in s)
        out[r["question_id"]] = {
            "qid": r["question_id"], "db": r["db_id"], "split": r.get("split"),
            "pos": int(r.get("order_in_db", 0)), "difficulty": r.get("difficulty"),
            "correct": 1 if is_correct(r) else 0, "steps": len(s), "calls": len(s),
            "prompt_tok": pt, "cached_tok": ct, "uncached_tok": pt - ct,
            "output_tok": sum(x["llm"]["completion_tokens"] for x in s),
            "llm_s": sum(x["llm"]["latency_s"] for x in s),
            "db_s": sum(x["tool"]["db_latency_s"] for x in s),
            "wall_s": float(r.get("wall_s") or 0.0), "status": r.get("status"),
        }
    return out


def heldout(key):
    return {q: m for q, m in per_question(key).items() if m["split"] == "heldout"}


def common_heldout(*keys):
    sets = [set(heldout(k)) for k in keys]
    return sorted(set.intersection(*sets))


def mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else float("nan")


# ---------------------------------------------------------------------------- statistics


def pct(lo_hi, a=0.025):
    s = sorted(lo_hi)
    n = len(s)
    return s[int(a * n)], s[min(n - 1, int((1 - a) * n))]


def paired_boot(x, y=None, n=N_BOOT, seed=SEED, stat=None, alpha=0.05):
    """Percentile CI of mean(x - y) (or stat(idx)) under a paired, iid question bootstrap."""
    rng = random.Random(seed)
    m = len(x)
    d = [a - b for a, b in zip(x, y)] if y is not None else list(x)
    vals = []
    for _ in range(n):
        idx = [rng.randrange(m) for _ in range(m)]
        vals.append(stat(idx) if stat else sum(d[i] for i in idx) / m)
    return pct(vals, alpha / 2)


def cluster_boot(diffs, clusters, n=N_BOOT, seed=SEED, alpha=0.05, ratio_den=None):
    """Percentile CI of the mean difference, resampling whole databases (clusters).

    ratio_den: optional second per-question series; then the statistic is
    sum(diffs)/sum(ratio_den) over the resample."""
    rng = random.Random(seed)
    by = defaultdict(list)
    for i, c in enumerate(clusters):
        by[c].append(i)
    groups = list(by.values())
    vals = []
    for _ in range(n):
        idx = [i for _ in groups for i in groups[rng.randrange(len(groups))]]
        if ratio_den is None:
            vals.append(sum(diffs[i] for i in idx) / len(idx))
        else:
            den = sum(ratio_den[i] for i in idx)
            vals.append(sum(diffs[i] for i in idx) / den if den else float("nan"))
    vals = [v for v in vals if not math.isnan(v)]
    return pct(vals, alpha / 2)


def binom_cdf(k, n, p=0.5):
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(0, k + 1))


def mcnemar_exact(b, c):
    """Two-sided exact McNemar p-value from the discordant counts b (+) and c (-)."""
    n = b + c
    if n == 0:
        return 1.0
    return min(1.0, 2 * binom_cdf(min(b, c), n))


def norm_cdf(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def tost(diffs, margin):
    """Paired TOST for mean(diffs) within (-margin, +margin), normal approximation.

    Returns (p, ci90_lo, ci90_hi). Equivalence at alpha 0.05 iff p < 0.05, i.e. the
    90% CI lies inside the margins."""
    n = len(diffs)
    m = sum(diffs) / n
    sd = st.pstdev(diffs) if n > 1 else 0.0
    se = sd / math.sqrt(n) if sd > 0 else 1e-12
    p_lower = 1 - norm_cdf((m + margin) / se)   # H0: diff <= -margin
    p_upper = norm_cdf((m - margin) / se)       # H0: diff >= +margin
    return max(p_lower, p_upper), m - 1.6449 * se, m + 1.6449 * se


def holm(pvals):
    """Holm step-down adjusted p-values (same order as input)."""
    order = sorted(range(len(pvals)), key=lambda i: pvals[i])
    adj = [0.0] * len(pvals)
    running = 0.0
    m = len(pvals)
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (m - rank) * pvals[i]))
        adj[i] = running
    return adj


def ols(X, y):
    """Least squares with intercept handled by the caller; returns (coef, r2)."""
    import numpy as np
    X = np.asarray(X, float)
    y = np.asarray(y, float)
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    pred = X @ coef
    ss_res = float(((y - pred) ** 2).sum())
    ss_tot = float(((y - y.mean()) ** 2).sum())
    return coef, 1 - ss_res / ss_tot if ss_tot else float("nan")


# ---------------------------------------------------------------------------- plotting

INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e6e5e1", "#fcfcfb"
SERIES = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
MUTED = "#a3a29c"


def plt_setup():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"font.size": 10, "text.color": INK, "axes.labelcolor": INK2,
                         "xtick.color": INK2, "ytick.color": INK2, "axes.edgecolor": GRID,
                         "figure.facecolor": SURF, "axes.facecolor": SURF, "savefig.facecolor": SURF})
    return plt


def style(ax, grid="both"):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.spines["left"].set_color(GRID)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(length=0)
    if grid in ("both", "y"):
        ax.grid(axis="y", color=GRID, linewidth=0.8)
    if grid in ("both", "x"):
        ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def tokenizer():
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    from tokenizers import Tokenizer
    return Tokenizer.from_pretrained("Qwen/Qwen2.5-Coder-7B-Instruct")


@functools.lru_cache(maxsize=1)
def _tok():
    return tokenizer()


@functools.lru_cache(maxsize=None)
def step_thought_tokens(key):
    """(qid, step index) -> Qwen tokens in the step's Thought text (0 if none)."""
    items = [((r["question_id"], i), s.get("thought") or "") for r in load(key) for i, s in enumerate(r["steps"])]
    texts = [t for _, t in items]
    enc = _tok().encode_batch(texts, add_special_tokens=False) if texts else []
    return {k: (len(e.ids) if t else 0) for (k, t), e in zip(items, enc)}


@functools.lru_cache(maxsize=None)
def thought_tokens(key):
    """qid -> Qwen tokens spent on Thought text in the whole question."""
    out = defaultdict(int)
    for (q, _), n in step_thought_tokens(key).items():
        out[q] += n
    return dict(out)
