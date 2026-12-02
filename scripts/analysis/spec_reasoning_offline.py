#!/usr/bin/env python3
"""Offline estimate for spec_reasoning (rr/spec_reasoning.py; docs/design/spec_reasoning.md).

No GPU. Replays saved trajectories database by database in run order (order_in_db). Before each
question, plans are the abstracted exploration of the EARLIER questions on the same database that
ended in a submit returning rows (both splits; the agent's own trajectories, never gold). For
each heldout question:

  exploration   its steps that are list_tables, describe_table, value probes (any, also with
                literals), table peeks or select-star join checks; their decode tokens and LLM s
  upper bound   exploration steps whose abstraction (exact action + arguments, no literals) occurs
                in ANY earlier plan on the database = the most any plan-based injection could
                save (decode tokens, model seconds = tokens x 63 ms, measured step LLM seconds)
  policies      steps the question's memory notes already show (facts_injected) are skipped,
                as the mechanism does with the memory block; then the mechanism's own choice (SpecReasoning.choose: retrieval, relevance, real DB
                verification incl. the key-join check, overhead guard), per policy:
                  hits        injected steps the agent actually executed (saved: their tokens/s)
                  irrelevant  injected steps the agent did not execute (precision = 1 - this),
                              and, separately, injected steps on tables the gold SQL does not
                              read (gold used for evaluation only)
                  overhead    verification DB ms (measured, first use per database; describe
                              and probe results are cached thereafter) + extra prefill tokens
                              (injected action text for every step, whole turn + observation
                              for irrelevant steps) x 0.35 ms

Counterfactual caveat: the agent's later steps are taken as unchanged by the injection (it does
not re-run an injected step, and the injected context does not change the rest of the path).

Usage:
  python scripts/analysis/spec_reasoning_offline.py --db-dir <dir with <db>.duckdb> [--runs v5/v5_baseline ...]
Writes results/analysis/spec_reasoning/{summary.json, summary.md, per_question.csv.gz}.
"""
import argparse
import csv
import gzip
import json
import os
import sys
import tempfile
from collections import defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

from rr import sqlutil  # noqa: E402
from rr import spec_reasoning as sr  # noqa: E402

DEFAULT_RUNS = ["v5/v5_baseline", "v5/v5_baseline_o1", "v5/v5_baseline_o2", "v5/v5_combo_ngram",
                "v5/v5_mem_ngram", "v5/v5_ugt_ngram", "v5/v5_nothink_mem_ngram", "v4/v4_plan_cache"]

POLICIES = {  # name -> SpecReasoning kwargs
    "spec_reasoning": dict(max_inject=4, tau=None),
    "spec_reasoning_rel": dict(max_inject=4, tau=0.6),
    "spec_reasoning_rel_strict": dict(max_inject=4, tau=1.0),
    "spec_reasoning_cap8": dict(max_inject=8, tau=None),
    # memory runs: also inject steps whose result the memory notes already show (the agent of
    # those runs still re-describes such tables; injecting the observation saves that decode)
    "spec_reasoning_rel_dupmem": dict(max_inject=4, tau=0.6, skip_known=False),
}


def load(run):
    path = os.path.join(ROOT, "results", run, "scored.jsonl.gz")
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return [json.loads(line) for line in f]


def chars_per_token(recs):
    """Calibrate chars/token from prompt deltas between consecutive calls of a question."""
    ch = tok = 0
    for r in recs:
        st = r["steps"]
        for a, b in zip(st, st[1:]):
            dc = b["llm"]["context_chars"] - a["llm"]["context_chars"]
            dt = b["llm"]["prompt_tokens"] - a["llm"]["prompt_tokens"]
            if dc > 0 and dt > 0:
                ch += dc
                tok += dt
    return ch / tok if tok else 3.5


def ok_submit(r):
    st = r["steps"]
    last = st[-1] if st else None
    return bool(last and last["action"] == "submit" and not last["tool"]["error"] and last["tool"]["n_rows"])


def mine(r, resolve):
    """The plan of a finished question (as SpecReasoning.task_end stores it)."""
    plan, seen = [], set()
    for s in r["steps"]:
        if s["action"] == "format_error" or s["tool"]["error"]:
            continue
        key = sr.abstract_step(s["action"], s.get("arg", ""), resolve)
        if key is None or key in seen or not sr._literal_free(key[1]):
            continue
        seen.add(key)
        plan.append([key[0], key[1], sr.step_used(key, r.get("pred_sql") or ""),
                     s["llm"].get("completion_tokens") or 0])
    return plan


def exploration(r, resolve):
    """[(key or None, tokens, llm_s, error)] for the question's exploration steps."""
    out = []
    for s in r["steps"]:
        a, arg = s["action"], s.get("arg", "")
        if a == "format_error" or not sr.is_exploration(a, arg):
            continue
        key = None if s["tool"]["error"] else sr.abstract_step(a, arg, resolve)
        out.append((key, s["llm"].get("completion_tokens") or 0, s["llm"].get("latency_s") or 0.0,
                    bool(s["tool"]["error"])))
    return out


def analyse_run(run, db_dir, backends, cpt):
    recs = load(run)
    sr.CHARS_PER_TOKEN = cpt
    by_db = defaultdict(list)
    for r in recs:
        by_db[r["db_id"]].append(r)
    tmp = tempfile.mkdtemp(prefix="specr_")
    mechs = {p: sr.SpecReasoning(os.path.join(tmp, p), thoughts=("nothink" not in run), **kw)
             for p, kw in POLICIES.items()}
    rows = []
    for db_id, rs in sorted(by_db.items()):
        rs.sort(key=lambda r: r.get("order_in_db", 0))
        db = backends(db_id)
        resolve = db.resolve_table
        plans = []
        for r in rs:
            if r.get("split") == "heldout":
                ex = exploration(r, resolve)
                done = {}
                for key, tok, lat, _ in ex:
                    if key is not None and key not in done:
                        done[key] = (tok, lat)
                union = {(s[0], s[1]) for p in plans for s in p["steps"]}
                gold_tabs = {t.lower() for t in sqlutil.tables_in(r.get("gold_sql") or "")}
                tot_tok = sum(s["llm"].get("completion_tokens") or 0 for s in r["steps"])
                tot_s = sum(s["llm"].get("latency_s") or 0.0 for s in r["steps"])
                row = {"run": run, "qid": r["question_id"], "db_id": db_id, "correct": int(bool(r.get("correct"))),
                       "n_plans": len(plans), "n_steps": len(r["steps"]), "tot_tokens": tot_tok, "tot_llm_s": tot_s,
                       "expl_steps": len(ex), "expl_err": sum(e[3] for e in ex),
                       "expl_tokens": sum(e[1] for e in ex), "expl_llm_s": sum(e[2] for e in ex)}
                ub = [e for e in ex if e[0] is not None and e[0] in union]
                row.update(ub_steps=len(ub), ub_tokens=sum(e[1] for e in ub), ub_llm_s=sum(e[2] for e in ub))
                for k in sr.KINDS:
                    row[f"ub_tok_{k}"] = sum(e[1] for e in ub if e[0][0] == k)
                for pname, m in mechs.items():
                    known = sr.known_from_fact_ids(r.get("facts_injected")) if m.skip_known else None
                    acc, info = m.choose(r, db_id, db, plans, known)
                    hit = [x for x in acc if x["step"] in done]
                    irr = [x for x in acc if x["step"] not in done]
                    irr_gold = [x for x in acc if x["step"][0] != "list_tables" and
                                not all(t.lower() in gold_tabs for t in sr.step_tables(x["step"]))]
                    pre_tok = sum(sr._toks(len(x["turn"])) for x in acc) + \
                        sum(sr._toks(len(x["obs"]) + 2) for x in irr)
                    row.update({
                        f"{pname}_inj": len(acc), f"{pname}_hit": len(hit), f"{pname}_irr": len(irr),
                        f"{pname}_irr_gold": len(irr_gold),
                        f"{pname}_saved_tok": sum(done[x["step"]][0] for x in hit),
                        f"{pname}_saved_llm_s": sum(done[x["step"]][1] for x in hit),
                        f"{pname}_db_ms": info["verify_db_ms"],
                        f"{pname}_prefill_tok": pre_tok,
                        f"{pname}_rej_verify": sum(1 for x in info["rejected"] if x["why"] == "verify"),
                        f"{pname}_rej_overhead": sum(1 for x in info["rejected"] if x["why"] == "overhead"),
                    })
                    for k in sr.KINDS:
                        row[f"{pname}_inj_{k}"] = sum(1 for x in acc if x["step"][0] == k)
                        row[f"{pname}_hit_{k}"] = sum(1 for x in hit if x["step"][0] == k)
                        row[f"{pname}_saved_tok_{k}"] = sum(done[x["step"]][0] for x in hit if x["step"][0] == k)
                rows.append(row)
            if ok_submit(r):
                p = mine(r, resolve)
                if p:
                    plans.append({"qid": r["question_id"], "words": sorted(sr.question_words(r)), "steps": p})
    return rows, cpt


def summarise(rows, cpt):
    n = len(rows)
    S = lambda k: sum(r[k] for r in rows)  # noqa: E731
    dec, pre = sr.DECODE_S_PER_TOKEN, sr.PREFILL_S_PER_TOKEN
    out = {"n_heldout": n, "chars_per_token": round(cpt, 3),
           "steps_per_q": S("n_steps") / n, "tokens_per_q": S("tot_tokens") / n, "llm_s_per_q": S("tot_llm_s") / n,
           "expl_steps_per_q": S("expl_steps") / n, "expl_err_per_q": S("expl_err") / n,
           "expl_tokens_per_q": S("expl_tokens") / n, "expl_llm_s_per_q": S("expl_llm_s") / n,
           "expl_share_of_tokens": S("expl_tokens") / max(1, S("tot_tokens")),
           "ub_steps_per_q": S("ub_steps") / n, "ub_share_of_expl_steps": S("ub_steps") / max(1, S("expl_steps")),
           "ub_tokens_per_q": S("ub_tokens") / n, "ub_model_s_per_q": S("ub_tokens") * dec / n,
           "ub_llm_s_per_q": S("ub_llm_s") / n, "ub_share_of_llm_s": S("ub_llm_s") / max(1e-9, S("tot_llm_s")),
           "ub_share_of_tokens": S("ub_tokens") / max(1, S("tot_tokens")),
           "ub_tokens_per_q_by_kind": {k: S(f"ub_tok_{k}") / n for k in sr.KINDS},
           "policies": {}}
    for p in POLICIES:
        inj = S(f"{p}_inj")
        saved_model = S(f"{p}_saved_tok") * dec
        over = S(f"{p}_db_ms") / 1000 + S(f"{p}_prefill_tok") * pre
        out["policies"][p] = {
            "q_with_injection": sum(1 for r in rows if r[f"{p}_inj"]) / n,
            "inj_per_q": inj / n, "hit_per_q": S(f"{p}_hit") / n,
            "precision": S(f"{p}_hit") / max(1, inj), "irrelevant_share": S(f"{p}_irr") / max(1, inj),
            "irrelevant_gold_share": S(f"{p}_irr_gold") / max(1, inj),
            "saved_tokens_per_q": S(f"{p}_saved_tok") / n, "saved_model_s_per_q": saved_model / n,
            "saved_llm_s_per_q": S(f"{p}_saved_llm_s") / n,
            "share_of_ub_tokens": S(f"{p}_saved_tok") / max(1, S("ub_tokens")),
            "share_of_llm_s": S(f"{p}_saved_llm_s") / max(1e-9, S("tot_llm_s")),
            "db_ms_per_q": S(f"{p}_db_ms") / n, "prefill_tok_per_q": S(f"{p}_prefill_tok") / n,
            "overhead_s_per_q": over / n, "overhead_over_saving": over / max(1e-9, saved_model),
            "net_model_s_per_q": (saved_model - over) / n,
            "rej_verify_per_q": S(f"{p}_rej_verify") / n, "rej_overhead_per_q": S(f"{p}_rej_overhead") / n,
            "by_kind": {k: {"inj_per_q": S(f"{p}_inj_{k}") / n, "hit_per_q": S(f"{p}_hit_{k}") / n,
                            "precision": S(f"{p}_hit_{k}") / max(1, S(f"{p}_inj_{k}")),
                            "saved_tokens_per_q": S(f"{p}_saved_tok_{k}") / n} for k in sr.KINDS},
        }
    return out


def to_md(summ):
    L = ["# spec_reasoning: offline estimate (no GPU)", "",
         "Generated by `scripts/analysis/spec_reasoning_offline.py`. Heldout questions; plans from earlier "
         "questions on the same database (agent's own trajectories). Model seconds = decode tokens x 63 ms; "
         "overhead = verification DB ms + extra prefill tokens x 0.35 ms. LLM s = measured step latency "
         "(GPU runs). DB ms are measured on the machine that ran this script (not the GPU VM), first use per "
         "database and policy; describe/probe results are cached after that.", "",
         "## Upper bound: exploration steps predictable from earlier plans (exact abstract match)", "",
         "| Run | steps/q | expl steps/q | expl tok/q (share) | predictable steps/q (share of expl) | "
         "predictable tok/q | model s/q | measured LLM s/q (share of LLM s) |",
         "|---|---|---|---|---|---|---|---|"]
    for run, s in summ.items():
        L.append(f"| {run} | {s['steps_per_q']:.2f} | {s['expl_steps_per_q']:.2f} | {s['expl_tokens_per_q']:.0f} "
                 f"({s['expl_share_of_tokens']:.0%}) | {s['ub_steps_per_q']:.2f} ({s['ub_share_of_expl_steps']:.0%}) | "
                 f"{s['ub_tokens_per_q']:.0f} | {s['ub_model_s_per_q']:.2f} | {s['ub_llm_s_per_q']:.2f} "
                 f"({s['ub_share_of_llm_s']:.1%}) |")
    L += ["", "## Mechanism policies (SpecReasoning.choose, real DB verification)", "",
          "| Run | Policy | q with inj | inj/q | hits/q | irrelevant (not executed) | irrelevant (gold tables) | "
          "saved tok/q | saved model s/q | saved LLM s/q (share) | DB ms/q | extra prefill tok/q | "
          "overhead s/q | overhead/saving | net model s/q |",
          "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for run, s in summ.items():
        for p, d in s["policies"].items():
            L.append(f"| {run} | {p} | {d['q_with_injection']:.0%} | {d['inj_per_q']:.2f} | {d['hit_per_q']:.2f} | "
                     f"{d['irrelevant_share']:.0%} | {d['irrelevant_gold_share']:.0%} | {d['saved_tokens_per_q']:.0f} | "
                     f"{d['saved_model_s_per_q']:.2f} | {d['saved_llm_s_per_q']:.2f} ({d['share_of_llm_s']:.1%}) | "
                     f"{d['db_ms_per_q']:.1f} | {d['prefill_tok_per_q']:.0f} | {d['overhead_s_per_q']:.3f} | "
                     f"{d['overhead_over_saving']:.2f} | {d['net_model_s_per_q']:.2f} |")
    L += ["", "## By step kind (policy spec_reasoning_rel_dupmem): injected/q / hits/q / precision / saved tok/q; "
          "upper-bound tok/q", "", "| Run | " + " | ".join(sr.KINDS) + " |", "|---|" + "---|" * len(sr.KINDS)]
    for run, s in summ.items():
        bk = s["policies"]["spec_reasoning_rel_dupmem"]["by_kind"]
        L.append(f"| {run} | " + " | ".join(
            f"{bk[k]['inj_per_q']:.2f} / {bk[k]['hit_per_q']:.2f} / {bk[k]['precision']:.0%} / "
            f"{bk[k]['saved_tokens_per_q']:.0f}; UB {s['ub_tokens_per_q_by_kind'][k]:.0f}" for k in sr.KINDS) + " |")
    return "\n".join(L) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", default=DEFAULT_RUNS)
    ap.add_argument("--db-dir", required=True, help="directory with <db_id>.duckdb files")
    ap.add_argument("--out", default=os.path.join(ROOT, "results", "analysis", "spec_reasoning"))
    a = ap.parse_args()
    from rr.db import DuckDBBackend
    cache = {}

    def backends(db_id):
        if db_id not in cache:
            cache[db_id] = DuckDBBackend(os.path.join(a.db_dir, f"{db_id}.duckdb"), threads=1)
        return cache[db_id]

    os.makedirs(a.out, exist_ok=True)
    # tokenisation does not depend on the configuration; per-run prompt deltas do (ugt sums its
    # probe and main call; memory runs rewrite the system block), so calibrate on the baseline
    cpt = chars_per_token(load("v5/v5_baseline"))
    summ, all_rows = {}, []
    for run in a.runs:
        if not os.path.exists(os.path.join(ROOT, "results", run, "scored.jsonl.gz")):
            print("skip (missing)", run)
            continue
        rows, _ = analyse_run(run, a.db_dir, backends, cpt)
        summ[run] = summarise(rows, cpt)
        all_rows += rows
        print(run, json.dumps({k: (round(v, 3) if isinstance(v, float) else v)
                               for k, v in summ[run].items() if k != "policies"}))
    with open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summ, f, indent=1)
    with open(os.path.join(a.out, "summary.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write(to_md(summ))
    cols = sorted({k for r in all_rows for k in r}, key=lambda k: (k not in ("run", "qid", "db_id"), k))
    with gzip.open(os.path.join(a.out, "per_question.csv.gz"), "wt", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in all_rows:
            w.writerow({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})


if __name__ == "__main__":
    main()
