#!/usr/bin/env python3
"""Offline analysis for the reasoning graph (rr/reasoning_graph.py, Idea 2). No GPU, no LLM.

Replays recorded trajectories (results/v5/*, results/v4/*; the evolving-database runs evo_* are
skipped because their databases changed during the run) through the ReasoningGraph mechanism
in question order per database, exactly as it would have learned online: describe_table steps,
queries that returned rows (join conditions -> key-join check), binder errors, DISTINCT probes and
the final SQL (uses, interpretations). Before each question the graph is asked for its candidate
join paths (question + evidence if the run used evidence, probe on the real database unless
--no-probe). Gold SQL is used only to score, never to build the graph.

Per question with a multi-table gold (>= 1 column-equality join edge, edges as in
scripts/analysis/failure_taxonomy.py):
  composable    every gold join edge is a verified join edge learned on EARLIER questions of the
                same database in this run (upper bound of what the graph can offer)
  connected     the gold's joined tables are connected by earlier verified edges (any path)
  gold_key      every gold join edge passes the key-join check (else never composable)
  offered       the graph offered at least one candidate path
  top1 / anyk   the first / any offered candidate has exactly the gold edge set
  top1_wrong_on_correct  the first candidate differs from gold on a question the run answered
                correctly (exposure to a misleading suggestion)
'gold-learned' rows: the same replay where the graph learns the gold join edges of earlier
questions (key-checked) instead of the agent's queries: the bound if every earlier answer had
been right (one row, run-independent; order = v5_baseline order).

Wrong-join errors: wrong answers whose join-edge set differs from the gold's (failure taxonomy
'wrong_join', multi-label) and, where results/analysis/failure_taxonomy/per_question.csv has the
run, those whose primary label is wrong_join (held-out split).

Outputs (results/analysis/graph_offline/): per_question.csv, summary.csv, SUMMARY.md, summary.json,
join_info_cache.json (key-join checks with direction; reused across invocations).
Run: OPENBLAS_NUM_THREADS=1 python scripts/analysis/graph_offline.py [--runs results/v5/v5_mem_ngram ...]
"""
import argparse
import csv
import glob
import gzip
import json
import os
import shutil
import sys
import tempfile
import time
from collections import Counter, defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import failure_taxonomy as ft  # noqa: E402
from rr.db import DuckDBBackend  # noqa: E402
from rr.reasoning_graph import ReasoningGraph, canon_join, key_join_info  # noqa: E402

OUT = os.path.join(ROOT, "results", "analysis", "graph_offline")
DB_DIR = os.path.join(ROOT, "..", "bird_duckdb", "duckdb")
TOOL_ACTIONS = ("list_tables", "describe_table", "run_sql", "submit")


def load(run_dir):
    with gzip.open(os.path.join(run_dir, "scored.jsonl.gz"), "rt", encoding="utf-8") as f:
        return [json.loads(x) for x in f if x.strip()]


class KJCache:
    """Key-join check with direction, cached on disk per (db, edge id)."""

    def __init__(self, path):
        self.path = path
        self.d = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
        self.db_id, self.n_new = None, 0

    def fn(self, a, b, db):
        eid = "join:" + " = ".join(f"{t}.{c}" for t, c in (a, b)).lower()
        k = f"{self.db_id}|{eid}"
        if k not in self.d:
            info = key_join_info(a, b, db)
            self.d[k] = {"ok": info["ok"], "card": info["card"],
                         "fk": list(info["fk"]) if info["fk"] else None, "pk": list(info["pk"]) if info["pk"] else None}
            self.n_new += 1
        return self.d[k]

    def save(self):
        with open(self.path, "w", encoding="utf-8", newline="\n") as f:
            json.dump(dict(sorted(self.d.items())), f, indent=0)


def gold_edges(sql):
    f = ft.features(sql) if sql else None
    return (set(f["edges"]) if f else set()), f is not None


def components(edges):
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for e in edges:
        a, _, b = e.partition(" = ")
        parent[find(a.rpartition(".")[0])] = find(b.rpartition(".")[0])
    return find


def connected(verified, gold):
    tabs = {s.strip().rpartition(".")[0] for e in gold for s in e.split(" = ")}
    if not tabs:
        return False
    find = components(verified)
    return len({find(t) for t in tabs}) == 1 and all(
        any(t == s.strip().rpartition(".")[0] for e in verified for s in e.split(" = ")) for t in tabs)


def replay_db(db_id, recs, be, kj, probe, use_evidence, labels, run, gold_mode=False, tasks=None):
    tmp = tempfile.mkdtemp()
    g = ReasoningGraph(os.path.join(tmp, "g"), None, probe=probe, key_join_fn=kj.fn, interp=not gold_mode)
    rows = []
    try:
        for r in sorted(recs, key=lambda r: int(r.get("order_in_db", 0))):
            qid = int(r["question_id"])
            t = tasks.get(qid, {})
            gold = t.get("gold_sql_target") or r.get("gold_sql") or t.get("gold_sql")
            gedges, parsed = gold_edges(gold)
            task = {"db_id": db_id, "question_id": qid, "question": r["question"],
                    "evidence": r.get("evidence") if use_evidence else ""}
            st = g.store(db_id)
            verified = {k[5:] for k in g.verified(st, "join")}
            text = task["question"] + " " + (task["evidence"] or "")
            cands, _ = g.candidates(db_id, text, be if probe else None, qid)
            off = [{e[5:] for e in c["edges"]} for c in cands]
            correct = ft.is_correct(r)
            pred_edges, _ = gold_edges(r.get("pred_sql"))
            gkey = all(kj.fn(*canon_join(e, be)[1:], be)["ok"] if canon_join(e, be) else False for e in gedges)
            lab = labels.get((run, qid), {})
            rows.append({"run": run, "db": db_id, "qid": qid, "pos": int(r.get("order_in_db", 0)),
                         "split": r.get("split"), "correct": int(correct), "gold_parsed": int(parsed),
                         "n_gold_edges": len(gedges), "multi": int(bool(gedges)),
                         "composable": int(bool(gedges) and gedges <= verified),
                         "connected": int(bool(gedges) and connected(verified, gedges)),
                         "gold_key": int(bool(gedges) and gkey), "n_verified_before": len(verified),
                         "offered": int(bool(off)), "n_offered": len(off),
                         "top1": int(bool(off) and off[0] == gedges), "anyk": int(any(o == gedges for o in off)),
                         "top1_wrong_on_correct": int(bool(off) and bool(gedges) and off[0] != gedges and correct),
                         "offered_on_single_table": int(bool(off) and not gedges),
                         "wrong_join": int(not correct and parsed and pred_edges != gedges),
                         "pred_used_top1": int(bool(off) and off[0] <= pred_edges and bool(off[0])),
                         "tax_primary": lab.get("primary", ""),
                         "tax_wrong_join": int("wrong_join" in lab.get("labels", "").split(";")) if lab else ""})
            # learn from this question (what the mechanism would have seen)
            state = {"backend": be, "graph_offered": [c["cid"] for c in cands], "graph_probe": {}}
            if gold_mode:
                ok_edges = [e for e in gedges if canon_join(e, be)]
                fake = "SELECT 1 FROM x " + " ".join(f"JOIN y ON {e}" for e in ok_edges)
                for e in ok_edges:
                    g.admit_join(db_id, st, e, be, qid, [])
                g.task_end(task, {"steps": [{"action": "submit", "arg": fake, "obs": "", "tool": {
                    "error": False, "n_rows": 1}}], "pred_sql": gold}, state)
                continue
            steps = []
            for s in r.get("steps") or []:
                if s.get("action") not in TOOL_ACTIONS or not isinstance(s.get("tool"), dict):
                    continue
                s = dict(s, tool={"error": bool(s["tool"].get("error")), "n_rows": s["tool"].get("n_rows") or 0})
                steps.append(s)
                try:
                    g.observe_step(task, s, state)
                except Exception as e:  # noqa: BLE001 - a broken step must not stop the replay
                    print(f"    observe error {run} q{qid}: {e!r}"[:200], file=sys.stderr)
            g.task_end(task, {"steps": steps, "pred_sql": r.get("pred_sql")}, state)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return rows


def summarize(rows, key):
    multi = [r for r in rows if r["multi"]]
    wj = [r for r in rows if r["wrong_join"]]
    tw = [r for r in rows if r["tax_primary"] == "wrong_join"]
    n = lambda rs, k: sum(int(r[k]) for r in rs)  # noqa: E731
    pct = lambda a, b: f"{100 * a / b:.1f}" if b else ""  # noqa: E731
    return {"run": key, "questions": len(rows), "multi_table": len(multi),
            "composable": n(multi, "composable"), "composable%": pct(n(multi, "composable"), len(multi)),
            "connected": n(multi, "connected"), "gold_key": n(multi, "gold_key"),
            "offered": n(multi, "offered"), "top1": n(multi, "top1"), "top1%": pct(n(multi, "top1"), len(multi)),
            "anyk": n(multi, "anyk"), "anyk%": pct(n(multi, "anyk"), len(multi)),
            "top1_wrong_on_correct": n(multi, "top1_wrong_on_correct"),
            "offered_on_single_table": n(rows, "offered_on_single_table"),
            "wrong_join": len(wj), "wj_composable": n(wj, "composable"), "wj_anyk": n(wj, "anyk"),
            "wj_top1": n(wj, "top1"),
            "tax_primary_wrong_join": len(tw), "twj_composable": n(tw, "composable"), "twj_anyk": n(tw, "anyk"),
            "twj_top1": n(tw, "top1")}


def md_table(rows, cols):
    out = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    out += ["| " + " | ".join(str(r.get(c, "")) for c in cols) + " |" for r in rows]
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", default=None)
    ap.add_argument("--db-dir", default=DB_DIR)
    ap.add_argument("--tasks", default=os.path.join(ROOT, "bird_meta", "subset.json"))
    ap.add_argument("--taxonomy", default=os.path.join(ROOT, "results", "analysis", "failure_taxonomy",
                                                       "per_question.csv"))
    ap.add_argument("--no-probe", action="store_true")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)
    t0 = time.time()
    runs = a.runs or sorted(d for d in glob.glob(os.path.join(ROOT, "results", "v[45]", "*"))
                            if os.path.exists(os.path.join(d, "scored.jsonl.gz"))
                            and not os.path.basename(d).startswith("evo"))
    tasks = {int(t["question_id"]): t for t in json.load(open(a.tasks, encoding="utf-8"))}
    labels = {}
    if os.path.exists(a.taxonomy):
        for r in csv.DictReader(open(a.taxonomy, encoding="utf-8")):
            labels[(r["run"], int(r["qid"]))] = r
    data = {}
    for d in runs:
        key = os.path.relpath(d, os.path.join(ROOT, "results")).replace("\\", "/")
        cfg = json.load(open(os.path.join(d, "config.json"), encoding="utf-8")) \
            if os.path.exists(os.path.join(d, "config.json")) else {}
        by_db = defaultdict(list)
        for r in load(d):
            by_db[r["db_id"]].append(r)
        data[key] = (bool(cfg.get("use_evidence", True)), by_db)
    kj = KJCache(os.path.join(a.out, "join_info_cache.json"))
    rows = []
    dbs = sorted({db for _, by_db in data.values() for db in by_db})
    for db_id in dbs:
        p = os.path.join(a.db_dir, f"{db_id}.duckdb")
        be = DuckDBBackend(p, threads=1)
        kj.db_id = db_id
        t1 = time.time()
        gold_ref = data.get("v5/v5_baseline", next(iter(data.values())))[1].get(db_id, [])
        rows += replay_db(db_id, gold_ref, be, kj, not a.no_probe, True, {}, "gold-learned", gold_mode=True,
                          tasks=tasks)
        for key, (ev, by_db) in data.items():
            if db_id in by_db:
                rows += replay_db(db_id, by_db[db_id], be, kj, not a.no_probe, ev, labels, key, tasks=tasks)
        be.con.close()
        kj.save()
        print(f"  {db_id}: {time.time() - t1:.1f}s ({kj.n_new} new key checks so far)", file=sys.stderr)
    ft.write_csv(os.path.join(a.out, "per_question.csv"), rows)
    by_run = defaultdict(list)
    for r in rows:
        by_run[r["run"]].append(r)
    summ = []
    for key, rs in by_run.items():
        s_all = summarize(rs, key)
        s_all["split"] = "all"
        s_h = summarize([r for r in rs if r["split"] == "heldout"], key)
        s_h["split"] = "heldout"
        summ += [s_all, s_h]
    ft.write_csv(os.path.join(a.out, "summary.csv"), summ)
    agent = [r for r in rows if r["run"] != "gold-learned"]
    pooled = {sp: summarize([r for r in agent if sp == "all" or r["split"] == sp], "pooled (agent runs)")
              for sp in ("all", "heldout")}
    for sp, s in pooled.items():
        s["split"] = sp
    with open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"runs": list(data), "probe": not a.no_probe, "seconds": round(time.time() - t0, 1),
                   "pooled": pooled, "by_run": summ,
                   "primary_of_wrong_join_taxonomy": dict(Counter(r["tax_primary"] for r in agent
                                                                    if r["tax_wrong_join"] == 1))}, f, indent=1)
    cols = ["run", "split", "questions", "multi_table", "composable", "composable%", "connected", "gold_key",
            "offered", "top1", "top1%", "anyk", "anyk%", "top1_wrong_on_correct", "wrong_join", "wj_composable",
            "wj_anyk", "wj_top1", "tax_primary_wrong_join", "twj_composable", "twj_anyk", "twj_top1"]
    md = ["# Reasoning graph: offline replay (generated by scripts/analysis/graph_offline.py)", "",
          "See docs/design/reasoning_graph.md for definitions. Multi-table = gold has >= 1 join edge. "
          "composable = all gold edges verified on earlier questions of the database in the same run. "
          "top1/anyk = the graph's first / any offered candidate (max 2, probed) equals the gold edge set. "
          "wj_* = among wrong answers whose join edges differ from gold; twj_* = among held-out wrong answers "
          "whose failure-taxonomy primary label is wrong_join.", "",
          "## Pooled over agent runs", "", md_table(list(pooled.values()), cols), "",
          "## Per run (heldout)", "", md_table([s for s in summ if s["split"] == "heldout"], cols), "",
          "## Per run (all questions)", "", md_table([s for s in summ if s["split"] == "all"], cols), ""]
    with open(os.path.join(a.out, "SUMMARY.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md))
    print(f"wrote {a.out} in {time.time() - t0:.0f}s", file=sys.stderr)


if __name__ == "__main__":
    main()
