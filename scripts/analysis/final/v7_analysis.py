#!/usr/bin/env python3
"""Frozen v7 analysis (docs/preregistration_v7.md, sections 4-7).

Implements, exactly as pre-registered:
  - order pooling: per question, mean correctness and cost over the orders used
  - paired bootstrap over questions (10,000 resamples, seed 0, percentile 95% CI; one-sided p with floor 1/10,000)
  - paired sign-flip permutation for H2 and H3 (100,000 flips, seed 0, one-sided)
  - database-cluster bootstrap (11 databases resampled with replacement, 10,000 resamples, seed 0)
  - exact two-sided McNemar per order for H1-acc, H2, H3, H-equiv; Holm across those McNemar p values
  - TOST at +-3 and +-5 points (90% paired-bootstrap CI inside the margin) for every accuracy comparison
  - Holm over the five primary p values only (H1-cost, H1-acc, H2, H3, H-equiv), alpha 0.05
  - decision-rule cells from section 6; secondary H4-H9 with CIs

Usage (v7, run ONCE after freezing):
  python3 v7_analysis.py --runs-dir runs_v7 --prefix v7_ --orders 0 1 2 --out v7_report.md
Dry run on old data (code check only, not a result):
  python3 v7_analysis.py --map dryrun_map.json --split heldout --out dryrun_report.md

LLM s/q = sum of per-call latency_s; output tokens/q = sum of completion_tokens (scripts/compare_runs.py).
A question with no record in a run counts as wrong with zero cost only if it is in the task set; missing
questions are reported, never silently dropped.
"""
import argparse, gzip, json, math, os, sys
from collections import defaultdict
import numpy as np

CONFIGS = ["baseline", "baseline_ngram", "combo_ngram", "mem_ngram", "ugt_ngram", "nothink_mem_ngram"]
B, PERM, SEED = 10_000, 100_000, 0


# ------------------------------------------------------------------ loading
def load_run(path, split=None):
    fn = None
    for cand in ("scored.jsonl", "scored.jsonl.gz"):
        if os.path.exists(os.path.join(path, cand)):
            fn = os.path.join(path, cand)
            break
    if fn is None:
        raise FileNotFoundError(f"no scored.jsonl(.gz) in {path}")
    op = gzip.open if fn.endswith(".gz") else open
    out = {}
    with op(fn, "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            if split and r.get("split") != split:
                continue
            steps = r.get("steps") or []
            out[r["question_id"]] = dict(
                db=r["db_id"], correct=1.0 if r.get("correct") else 0.0,
                tok=float(sum((s.get("llm") or {}).get("completion_tokens", 0) or 0 for s in steps)),
                llm=float(sum((s.get("llm") or {}).get("latency_s", 0) or 0 for s in steps)),
                steps=float(len(steps)),
                uncached=float(sum(((s.get("llm") or {}).get("prompt_tokens", 0) or 0)
                                   - ((s.get("llm") or {}).get("cached_tokens", 0) or 0) for s in steps)))
    return out


def errors_count(path):
    p = os.path.join(path, "errors.jsonl")
    return sum(1 for _ in open(p)) if os.path.exists(p) else 0


# ------------------------------------------------------------------ statistics
def boot_idx(n, rng):
    return rng.integers(0, n, size=(B, n))


def paired_boot(d, idx):
    return d[idx].mean(axis=1)


def cluster_boot(d, dbs, rng):
    uniq = sorted(set(dbs))
    groups = [np.flatnonzero(np.array(dbs) == u) for u in uniq]
    sums = np.array([d[g].sum() for g in groups]); cnts = np.array([len(g) for g in groups])
    pick = rng.integers(0, len(uniq), size=(B, len(uniq)))
    return sums[pick].sum(axis=1) / cnts[pick].sum(axis=1)


def ci(x, lo=2.5, hi=97.5):
    return float(np.percentile(x, lo)), float(np.percentile(x, hi))


def p_one_sided(bm, h0_side):
    """share of bootstrap means on the H0 side, floor 1/B. h0_side(x) -> bool array."""
    return max(float(np.mean(h0_side(bm))), 1.0 / B)


def signflip_p(d, rng):
    obs = d.mean()
    signs = rng.choice(np.array([-1.0, 1.0]), size=(PERM, len(d)))
    perm = (signs * d).mean(axis=1)
    return max(float(np.mean(perm >= obs)), 1.0 / PERM)


def mcnemar_exact(a, b):
    """a, b: 0/1 arrays (same questions, one order). two-sided exact binomial on discordant pairs."""
    n10 = int(np.sum((a == 1) & (b == 0))); n01 = int(np.sum((a == 0) & (b == 1))); n = n10 + n01
    if n == 0:
        return 1.0, n10, n01
    k = min(n10, n01)
    p = 2 * sum(math.comb(n, i) for i in range(0, k + 1)) / 2 ** n
    return min(1.0, p), n10, n01


def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i]); m = len(ps); adj = [0.0] * m; run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * ps[i])); adj[i] = run
    return adj


# ------------------------------------------------------------------ main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs-dir"); ap.add_argument("--prefix", default="v7_")
    ap.add_argument("--orders", nargs="+", type=int, default=[0, 1, 2])
    ap.add_argument("--map", help="JSON {config: [run dir per order]} (dry run)")
    ap.add_argument("--split", default=None, help="restrict to a split (dry run on v5/v6: heldout)")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    if a.map:
        runmap = json.load(open(a.map))
    else:
        runmap = {c: [os.path.join(a.runs_dir, f"{a.prefix}{c}_o{k}") for k in a.orders] for c in CONFIGS}
    # section 7: use the orders that completed for EVERY configuration
    done = {c: [os.path.exists(os.path.join(p, "scored.jsonl")) or os.path.exists(os.path.join(p, "scored.jsonl.gz"))
                for p in runmap[c]] for c in CONFIGS}
    n_orders = min(len(v) for v in runmap.values())
    use = [k for k in range(n_orders) if all(done[c][k] for c in CONFIGS)]
    if not use:
        sys.exit("no order is complete for every configuration")
    R = {c: [load_run(runmap[c][k], a.split) for k in use] for c in CONFIGS}
    qs = sorted(set.intersection(*[set(r) for c in CONFIGS for r in R[c]]))
    allq = sorted(set.union(*[set(r) for c in CONFIGS for r in R[c]]))
    dbs = [R["baseline"][0][q]["db"] for q in qs]
    n = len(qs)
    L = []
    w = L.append
    w(f"# v7 frozen analysis report\n")
    w(f"Orders used: {', '.join('o' + str(runmap_order) for runmap_order in use)} ({len(use)} of {n_orders}); questions: {n}"
      f" (union {len(allq)}; {len(allq) - n} not present in every run)\n")
    for c in CONFIGS:
        w(f"- {c}: " + "; ".join(f"{runmap[c][k]} (errors.jsonl: {errors_count(runmap[c][k])})" for k in use))
    w("")

    def arr(c, key, k=None):
        if k is not None:
            return np.array([R[c][k][q][key] for q in qs])
        return np.mean([[R[c][kk][q][key] for q in qs] for kk in range(len(use))], axis=0)

    # ---------------- descriptive table
    w("## All runs (per order and order-pooled)\n")
    w("| Config | Order | EX % | Output tok/q | LLM s/q | Uncached prompt tok/q | Steps/q |")
    w("| --- | --- | --- | --- | --- | --- | --- |")
    for c in CONFIGS:
        for k in range(len(use)):
            w(f"| {c} | o{use[k]} | {100*arr(c,'correct',k).mean():.1f} | {arr(c,'tok',k).mean():.1f} | {arr(c,'llm',k).mean():.2f} |"
              f" {arr(c,'uncached',k).mean():.0f} | {arr(c,'steps',k).mean():.2f} |")
        exs = [100 * arr(c, 'correct', k).mean() for k in range(len(use))]
        w(f"| **{c}** | pooled | **{np.mean(exs):.1f}** (range {min(exs):.1f}–{max(exs):.1f}) | {arr(c,'tok').mean():.1f} |"
          f" {arr(c,'llm').mean():.2f} | {arr(c,'uncached').mean():.0f} | {arr(c,'steps').mean():.2f} |")
    w("")

    rng = np.random.default_rng(SEED)
    IDX = boot_idx(n, rng)

    def acc_cmp(x, y):
        d = 100 * (arr(x, 'correct') - arr(y, 'correct'))
        bm = paired_boot(d, IDX); cb = cluster_boot(d, dbs, np.random.default_rng(SEED))
        return d, bm, cb

    def tost(bm, m):
        lo90, hi90 = ci(bm, 5, 95)
        return lo90 > -m and hi90 < m, (lo90, hi90)

    res = {}
    # ---------------- H1-cost
    pc = []
    savings = {}
    for key, label in (("llm", "LLM s/q"), ("tok", "output tokens/q")):
        mn, mb = arr("nothink_mem_ngram", key), arr("baseline", key)
        d = mn - 0.30 * mb
        bm = paired_boot(d, IDX)
        pc.append(p_one_sided(bm, lambda v: v >= 0))
        sav = 1 - mn[IDX].mean(axis=1) / mb[IDX].mean(axis=1)
        savings[label] = (100 * (1 - mn.mean() / mb.mean()), *[100 * v for v in ci(sav)])
    res["H1-cost"] = dict(p=max(pc), savings=savings)
    # ---------------- H1-acc
    d, bm, cb = acc_cmp("nothink_mem_ngram", "baseline")
    res["H1-acc"] = dict(p=p_one_sided(bm, lambda v: v <= -3), delta=d.mean(), ci=ci(bm), cl=ci(cb), bm=bm)
    # ---------------- H2, H3
    for hid, (x, y) in (("H2", ("ugt_ngram", "baseline")), ("H3", ("ugt_ngram", "mem_ngram"))):
        d, bm, cb = acc_cmp(x, y)
        res[hid] = dict(p=signflip_p(d, np.random.default_rng(SEED)), delta=d.mean(), ci=ci(bm), cl=ci(cb), bm=bm,
                        per_order=[100 * (arr(x, 'correct', k) - arr(y, 'correct', k)).mean() for k in range(len(use))])
    # ---------------- H-equiv (TOST +-5 via one-sided bootstrap p)
    d, bm, cb = acc_cmp("nothink_mem_ngram", "combo_ngram")
    p_eq = max(p_one_sided(bm, lambda v: v <= -5), p_one_sided(bm, lambda v: v >= 5))
    res["H-equiv"] = dict(p=p_eq, delta=d.mean(), ci=ci(bm), cl=ci(cb), bm=bm)

    prim = ["H1-cost", "H1-acc", "H2", "H3", "H-equiv"]
    adj = holm([res[h]["p"] for h in prim])
    for h, pa in zip(prim, adj):
        res[h]["p_holm"] = pa

    # ---------------- decision cells (section 6)
    def cell(h):
        r = res[h]
        if h == "H1-cost":
            pts = [v[0] for v in r["savings"].values()]; ups = [v[2] for v in r["savings"].values()]
            if r["p_holm"] < 0.05: return "Confirmed"
            if any(p < 70 and u < 70 for p, u in zip(pts, ups)): return "Refuted"
            return "Not confirmed (inconclusive)"
        if h == "H1-acc":
            if r["p_holm"] < 0.05: return "Confirmed"
            if r["ci"][1] < 0: return "Refuted"
            return "Not confirmed (inconclusive)"
        if h == "H2":
            if r["delta"] <= 0 or r["ci"][1] < 4: return "Refuted"
            if r["p_holm"] < 0.05:
                strong = r["delta"] >= 6 and r["cl"][0] > 0 and all(x > 0 for x in r["per_order"])
                return "Confirmed (strong)" if strong else "Confirmed (medium)"
            return "Not confirmed (inconclusive)"
        if h == "H3":
            if r["delta"] <= 0 or r["ci"][1] < 2: return "Refuted"
            if r["p_holm"] < 0.05 and r["cl"][0] > 0: return "Confirmed"
            return "Not confirmed (inconclusive)"
        if h == "H-equiv":
            if r["p_holm"] < 0.05: return "Confirmed (equivalent at ±5)"
            if r["ci"][0] > 5 or r["ci"][1] < -5: return "Refuted"
            return "Not confirmed"

    w("## Primary family (Holm over these five, α = 0.05)\n")
    w("| ID | Comparison | Estimate | 95% paired CI | Cluster CI | raw p | Holm p | Decision |")
    w("| --- | --- | --- | --- | --- | --- | --- | --- |")
    s = res["H1-cost"]["savings"]
    w(f"| H1-cost | nothink_mem_ngram vs baseline, saving ≥ 70% | LLM s {s['LLM s/q'][0]:.1f}% [{s['LLM s/q'][1]:.1f}, {s['LLM s/q'][2]:.1f}]; "
      f"tokens {s['output tokens/q'][0]:.1f}% [{s['output tokens/q'][1]:.1f}, {s['output tokens/q'][2]:.1f}] | – | – |"
      f" {res['H1-cost']['p']:.4g} | {res['H1-cost']['p_holm']:.4g} | {cell('H1-cost')} |")
    for h, lab in (("H1-acc", "nothink_mem_ngram vs baseline, EX (margin −3)"), ("H2", "ugt_ngram vs baseline, EX"),
                   ("H3", "ugt_ngram vs mem_ngram, EX"), ("H-equiv", "nothink_mem_ngram vs combo_ngram, TOST ±5")):
        r = res[h]
        w(f"| {h} | {lab} | {r['delta']:+.1f} pts | [{r['ci'][0]:+.1f}, {r['ci'][1]:+.1f}] | [{r['cl'][0]:+.1f}, {r['cl'][1]:+.1f}] |"
          f" {r['p']:.4g} | {r['p_holm']:.4g} | {cell(h)} |")
    h1 = "Confirmed" if cell("H1-cost") == "Confirmed" and cell("H1-acc") == "Confirmed" else (
        "Refuted" if "Refuted" in (cell("H1-cost"), cell("H1-acc")) else "Not confirmed")
    w(f"\n**H1 overall:** {h1}.  H2 per-order Δ: {', '.join(f'{x:+.1f}' for x in res['H2']['per_order'])}.\n")

    # ---------------- per-order McNemar (consistency check), Holm across the 12 (or fewer)
    w("## Per-order exact McNemar (Holm across these tests)\n")
    pairs = (("H1-acc", "nothink_mem_ngram", "baseline"), ("H2", "ugt_ngram", "baseline"),
             ("H3", "ugt_ngram", "mem_ngram"), ("H-equiv", "nothink_mem_ngram", "combo_ngram"))
    rows = []
    for h, x, y in pairs:
        for k in range(len(use)):
            p, n10, n01 = mcnemar_exact(arr(x, 'correct', k), arr(y, 'correct', k))
            rows.append((h, use[k], n10, n01, p))
    padj = holm([r[4] for r in rows])
    w("| ID | Order | first right only | second right only | p | Holm p |")
    w("| --- | --- | --- | --- | --- | --- |")
    for r, pa in zip(rows, padj):
        w(f"| {r[0]} | o{r[1]} | {r[2]} | {r[3]} | {r[4]:.4g} | {pa:.4g} |")
    w("")

    # ---------------- TOST for every accuracy comparison
    w("## TOST at ±3 and ±5 (90% paired CI)\n")
    comps = [("nothink_mem_ngram", "baseline"), ("ugt_ngram", "baseline"), ("ugt_ngram", "mem_ngram"),
             ("nothink_mem_ngram", "combo_ngram"), ("mem_ngram", "combo_ngram"), ("baseline_ngram", "baseline"),
             ("nothink_mem_ngram", "baseline_ngram")]
    w("| Comparison | Δ EX | 90% CI | equivalent ±3 | equivalent ±5 |")
    w("| --- | --- | --- | --- | --- |")
    for x, y in comps:
        d, bm, _ = acc_cmp(x, y)
        e3, c90 = tost(bm, 3); e5, _ = tost(bm, 5)
        w(f"| {x} vs {y} | {d.mean():+.1f} | [{c90[0]:+.1f}, {c90[1]:+.1f}] | {'yes' if e3 else 'no'} | {'yes' if e5 else 'no'} |")
    w("")

    # ---------------- secondary
    w("## Secondary (pre-registered, CIs only; not used for headline claims)\n")
    w("**H4, step log-ratios of the order-pooled means** (fresh set; compare with the old-set CIs):\n")
    w("| Step | log-ratio LLM s [95% CI] | log-ratio tokens [95% CI] |")
    w("| --- | --- | --- |")
    chain = ["baseline", "baseline_ngram", "combo_ngram", "mem_ngram", "nothink_mem_ngram"]
    tot = {}
    for x, y in list(zip(chain, chain[1:])) + [("baseline", "nothink_mem_ngram")]:
        cells = []
        for key in ("llm", "tok"):
            a1, a2 = arr(x, key), arr(y, key)
            lr = np.log(a2[IDX].mean(axis=1) / a1[IDX].mean(axis=1))
            cells.append(f"{math.log(a2.mean() / a1.mean()):+.3f} [{ci(lr)[0]:+.3f}, {ci(lr)[1]:+.3f}]")
        w(f"| {x} → {y} | {cells[0]} | {cells[1]} |")
    w("")
    for key, label in (("llm", "LLM s"), ("tok", "output tokens")):
        mn, mb = arr("nothink_mem_ngram", key), arr("baseline_ngram", key)
        sav = 1 - mn[IDX].mean(axis=1) / mb[IDX].mean(axis=1)
        w(f"- **H5** nothink_mem_ngram vs baseline_ngram, {label} saving: {100*(1-mn.mean()/mb.mean()):.1f}% "
          f"[{100*ci(sav)[0]:.1f}, {100*ci(sav)[1]:.1f}] (target ≥ 70%)")
    d, bm, cb = acc_cmp("mem_ngram", "combo_ngram")
    t1, t2 = arr("mem_ngram", "tok"), arr("combo_ngram", "tok")
    tb = (t1 - t2)[IDX].mean(axis=1)
    w(f"- **H6** mem_ngram vs combo_ngram: EX {d.mean():+.1f} [{ci(bm)[0]:+.1f}, {ci(bm)[1]:+.1f}], "
      f"output tokens {(t1-t2).mean():+.1f} [{ci(tb)[0]:+.1f}, {ci(tb)[1]:+.1f}]")
    d, bm, _ = acc_cmp("nothink_mem_ngram", "combo_ngram")
    e3, c90 = tost(bm, 3)
    w(f"- **H7** nothink_mem_ngram vs combo_ngram, TOST ±3: {'equivalent' if e3 else 'not shown'} (90% CI [{c90[0]:+.1f}, {c90[1]:+.1f}])")
    d = 100 * (arr("ugt_ngram", "correct") - arr("baseline", "correct"))
    keep = np.array([db != "card_games" for db in dbs])
    dk = d[keep]; bk = dk[boot_idx(len(dk), np.random.default_rng(SEED))].mean(axis=1)
    w(f"- **H8** ugt_ngram vs baseline without card_games: {dk.mean():+.1f} [{ci(bk)[0]:+.1f}, {ci(bk)[1]:+.1f}] "
      f"({'CI > 0' if ci(bk)[0] > 0 else 'CI includes 0'}). Share of the total gain by database:")
    by = defaultdict(float)
    for di, db in zip(d, dbs):
        by[db] += di
    total = sum(by.values())
    w("    " + "; ".join(f"{db} {100*v/total:.0f}%" for db, v in sorted(by.items(), key=lambda kv: -kv[1])) if total else "    (no total gain)")
    d, bm, _ = acc_cmp("baseline_ngram", "baseline")
    e3, c90 = tost(bm, 3)
    w(f"- **H9** baseline_ngram vs baseline: Δ {d.mean():+.1f}, TOST ±3 {'equivalent' if e3 else 'not shown'} (90% CI [{c90[0]:+.1f}, {c90[1]:+.1f}])")
    w("\nCorrected-gold sensitivity (section 5) needs scripts/rescore_corrected_gold.py and the corrected BIRD release; not run here.")

    open(a.out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    main()
