#!/usr/bin/env python3
"""Database-side check of the original ProbeLayer hypothesis (proposal H1/H2).

For every successful SQL call (run_sql / submit) in a run's trajectories it asks:
  1. How long did the database take, compared with the LLM step that produced it?
  2. How does the query relate to earlier queries in the same question and on the
     same database: exact repeat, re-run of the last draft at submit, refinement
     of an earlier query over the same tables, or a candidate for answer
     derivation from an earlier result (an upper bound, see below)?
  3. What would intercepting and matching cost? sqlglot parse time per query is
     measured here, as a lower bound on any SQL-level reuse layer's overhead.

"Derivation candidate" (upper bound): an earlier query in the same question over
the same table set, with no GROUP BY / aggregate / LIMIT / DISTINCT, whose WHERE
conjuncts are a subset of the new query's. Projection coverage is not checked,
so the true derivable share is at most this number.

Usage:
  python scripts/sql_reuse_analysis.py --run results/v3/baseline [--split all|heldout|design]
Writes <run>/sql_reuse/summary.json and summary.md.
"""
import argparse
import gzip
import json
import os
import statistics as st
import time
from collections import Counter, defaultdict

import sqlglot
from sqlglot import exp


def load(run):
    for name in ("scored.jsonl.gz", "scored.jsonl", "trajectories.jsonl"):
        p = os.path.join(run, name)
        if os.path.exists(p):
            op = gzip.open if p.endswith(".gz") else open
            with op(p, "rt", encoding="utf-8") as f:
                return [json.loads(ln) for ln in f if ln.strip()]
    raise SystemExit(f"no trajectories in {run}")


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))] if xs else None


def shape(sql):
    """Parse once; return (canonical text, table set, where-conjunct set, simple?) or None."""
    t0 = time.perf_counter()
    try:
        tree = sqlglot.parse_one(sql, read="duckdb")
    except Exception:  # noqa: BLE001 - unparseable SQL is reported, not fatal
        return None, time.perf_counter() - t0
    dt = time.perf_counter() - t0
    if not isinstance(tree, exp.Select):
        return {"canon": tree.sql(dialect="duckdb", normalize=True), "tables": frozenset(),
                "where": frozenset(), "simple": False}, dt
    tables = frozenset(t.name.lower() for t in tree.find_all(exp.Table))
    where = tree.args.get("where")
    conj = frozenset()
    if where is not None:
        parts = list(where.this.flatten()) if isinstance(where.this, exp.And) else [where.this]
        conj = frozenset(p.sql(dialect="duckdb", normalize=True) for p in parts)
    simple = not (tree.args.get("group") or tree.args.get("limit") or tree.args.get("distinct")
                  or any(True for _ in tree.find_all(exp.AggFunc)))
    return {"canon": tree.sql(dialect="duckdb", normalize=True), "tables": tables,
            "where": conj, "simple": simple}, dt


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--split", default="all", choices=["all", "heldout", "design"])
    args = ap.parse_args()
    recs = load(args.run)
    if args.split != "all":
        recs = [r for r in recs if r.get("split") == args.split]
    recs.sort(key=lambda r: (r["db_id"], r.get("order_in_db", 0)))

    db_lat, llm_lat, parse_s = [], [], []
    q_db, q_llm = [], []
    kinds = Counter()
    seen_db = defaultdict(set)
    n_sql = unparsed = 0
    saved_db_s = 0.0
    for r in recs:
        prev = []          # shapes of earlier successful queries in this question
        last_run = None
        qd = ql = 0.0
        for s in r["steps"]:
            if s.get("llm"):
                llm_lat.append(s["llm"]["latency_s"])
                ql += s["llm"]["latency_s"]
            tool = s.get("tool") or {}
            qd += tool.get("db_latency_s") or 0.0
            if s["action"] not in ("run_sql", "submit") or tool.get("error"):
                continue
            n_sql += 1
            lat = tool.get("db_latency_s") or 0.0
            db_lat.append(lat)
            sh, dt = shape(s["arg"])
            parse_s.append(dt)
            if sh is None:
                unparsed += 1
                kinds["unparsed"] += 1
                continue
            canon = sh["canon"]
            if s["action"] == "submit" and last_run == canon:
                kind = "submit_rerun_of_last_draft"
            elif any(p["canon"] == canon for p in prev):
                kind = "exact_repeat_in_question"
            elif canon in seen_db[r["db_id"]]:
                kind = "exact_repeat_across_questions"
            elif any(p["tables"] == sh["tables"] and sh["tables"] and p["simple"]
                     and p["where"] <= sh["where"] for p in prev):
                kind = "derivation_candidate"
            elif any(p["tables"] == sh["tables"] and sh["tables"] for p in prev):
                kind = "refinement_same_tables"
            else:
                kind = "new"
            kinds[kind] += 1
            if kind != "new" and kind != "refinement_same_tables":
                saved_db_s += lat
            prev.append(sh)
            if s["action"] == "run_sql":
                last_run = canon
        for s in r["steps"]:
            if s["action"] in ("run_sql", "submit") and not (s.get("tool") or {}).get("error"):
                sh, _ = shape(s["arg"])
                if sh:
                    seen_db[r["db_id"]].add(sh["canon"])
        q_db.append(qd)
        q_llm.append(ql)

    tot_db, tot_llm = sum(q_db), sum(q_llm)
    summary = {
        "run": args.run, "split": args.split, "questions": len(recs), "successful_sql_calls": n_sql,
        "sql_calls_per_question": n_sql / max(1, len(recs)),
        "db_query_latency_ms": {"median": 1000 * pct(db_lat, .5), "p90": 1000 * pct(db_lat, .9),
                                "p99": 1000 * pct(db_lat, .99), "max": 1000 * max(db_lat)},
        "llm_step_latency_s": {"median": pct(llm_lat, .5), "p90": pct(llm_lat, .9)},
        "llm_step_to_db_query_ratio_median": pct(llm_lat, .5) / max(1e-9, pct(db_lat, .5)),
        "db_share_of_llm_plus_db_time": tot_db / max(1e-9, tot_db + tot_llm),
        "sqlglot_parse_ms": {"median": 1000 * pct(parse_s, .5), "p90": 1000 * pct(parse_s, .9)},
        "parse_vs_query_median": pct(parse_s, .5) / max(1e-9, pct(db_lat, .5)),
        "query_relationship_counts": dict(kinds),
        "query_relationship_share": {k: v / max(1, n_sql) for k, v in kinds.items()},
        "upper_bound_db_seconds_saved_per_question": saved_db_s / max(1, len(recs)),
        "llm_seconds_per_question": tot_llm / max(1, len(recs)),
    }
    out = os.path.join(args.run, "sql_reuse")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "summary.json"), "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1)
    rows = [
        ("Questions", summary["questions"]),
        ("Successful SQL calls per question", f"{summary['sql_calls_per_question']:.2f}"),
        ("DB time per query, median / p90 / p99 (ms)",
         "{median:.1f} / {p90:.1f} / {p99:.1f}".format(**summary["db_query_latency_ms"])),
        ("LLM time per step, median / p90 (s)", "{median:.2f} / {p90:.2f}".format(**summary["llm_step_latency_s"])),
        ("LLM step / DB query, median ratio", f"{summary['llm_step_to_db_query_ratio_median']:.0f}x"),
        ("DB share of LLM + DB time", f"{100 * summary['db_share_of_llm_plus_db_time']:.2f}%"),
        ("sqlglot parse per query, median (ms)", f"{summary['sqlglot_parse_ms']['median']:.2f}"),
        ("Parse time / query time, median", f"{summary['parse_vs_query_median']:.2f}x"),
        ("Upper bound on DB seconds saved per question by SQL reuse",
         f"{summary['upper_bound_db_seconds_saved_per_question']:.4f}"),
        ("LLM seconds per question", f"{summary['llm_seconds_per_question']:.1f}"),
    ]
    md = ["| Quantity | Value |", "|---|---|"] + [f"| {a} | {b} |" for a, b in rows]
    md += ["", "| Relationship to earlier queries | Count | Share |", "|---|---|---|"]
    for k, v in kinds.most_common():
        md.append(f"| {k} | {v} | {100 * v / max(1, n_sql):.1f}% |")
    with open(os.path.join(out, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("\n".join(md))


if __name__ == "__main__":
    main()
