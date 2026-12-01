#!/usr/bin/env python3
"""C4 evolving-database safety: stale-fact exposure of maintained memory.

Runs: results/v4/evo_* (no evidence; 96 changes from bird_meta/changes_v1.json applied between
questions; answers scored on the database version they were asked on: online_score).

For every question we parse the memory block the agent was shown (memory_prefix) into facts and
classify each shown fact two ways:

  dependency-stale   (the definition of the maintenance layer) the fact was affected by a change
                     applied after its text was produced (rr/maintained_memory.fact_deps /
                     affected) and was not refreshed since. Policy none keeps every affected fact;
                     refresh recomputes affected facts (refreshed or verified unchanged; dropped
                     ones disappear); invalidate and flush drop them.
  content-invalid    the fact's defining query gives a different answer on the database version
                     the question was asked on than on the version the text was produced from.
                     Computed by replaying the change stream on copies of the DuckDB databases
                     (default ../bird_duckdb/duckdb) and re-running each fact's defining query:
                       tables   table list differs
                       schema   column list / types differ, or the table is gone
                       values   table/column gone, a shown value no longer exists, or (when the
                                fact lists all values) the number of distinct values changed
                       join     the join no longer returns rows (rr.shared_board.check_fact)
                       failure  the 'no such column' claim became false
                     Results are cached in results/analysis/evo/fact_truth_cache.json, so the
                     script also runs without the databases once the cache exists.

Outputs (results/analysis/evo/): exposure.csv (per run x split), per_question.csv,
maintenance.csv (per run: cost per change), summary.json
"""
import argparse
import json
import os
import re
import shutil
import tempfile
from collections import defaultdict

import common as C
from rr.maintained_memory import affected, fact_deps

EVO = ["v4/evo_nomem", "v4/evo_stale", "v4/evo_flush", "v4/evo_invalidate", "v4/evo_refresh",
       "v4/evo_refresh_grouped"]
DEFAULT_DB_DIR = os.path.join(os.path.dirname(C.ROOT), "bird_duckdb", "duckdb")
CACHE = os.path.join(C.OUT, "evo", "fact_truth_cache.json")


# ------------------------------------------------------------------ facts shown to the agent
def parse_prefix(prefix):
    """memory_prefix -> list of (fid, kind, text), fid as in rr.maintained_memory."""
    out = []
    for line in (prefix or "").split("\n"):
        if not line.startswith("- "):
            continue
        t = line[2:]
        if t.startswith("Tables:"):
            out.append(("tables", "tables", t))
        elif " values: " in t:
            head = t.partition(" values: ")[0]
            out.append(("values:" + _unq_tc(head), "values", t))
        elif t.startswith("join "):
            out.append(("join:" + t[5:], "join", t))
        elif t.startswith("no "):
            m = re.search(r"'([^']*)'", t)
            out.append(("failure:" + (m.group(1) if m else t), "failure", t))
        elif "(" in t:
            out.append(("schema:" + _unq(t.split("(", 1)[0]), "schema", t))
    return out


def _unq(s):
    s = s.strip()
    return s[1:-1] if len(s) >= 2 and s[0] == s[-1] and s[0] in "\"`" else s


def _unq_tc(head):
    t, _, c = head.rpartition(".")
    return f"{_unq(t)}.{_unq(c)}"


# ------------------------------------------------------------------ change stream
def change_order():
    """db -> ordered change ids (version 1..n), taken from the no-memory evo run."""
    order = defaultdict(list)
    for r in sorted(C.load(C.EVO_BASE), key=lambda r: (r["db_id"], int(r["order_in_db"]))):
        for cid in r.get("changes_applied") or []:
            order[r["db_id"]].append(cid)
    return order


def changes_by_id():
    return {c["id"]: c for c in json.load(open(os.path.join(C.ROOT, "bird_meta", "changes_v1.json"),
                                               encoding="utf-8"))}


def maintain_log(key):
    p = os.path.join(C.all_runs()[key]["dir"], "maintain_log.jsonl")
    if not os.path.exists(p):
        return {}
    return {json.loads(line)["change_id"]: json.loads(line) for line in open(p, encoding="utf-8")}


# ------------------------------------------------------------------ dependency-stale + needs
def walk(key, chg):
    """Per question: shown facts with dependency-stale flag and the version its text was produced."""
    info = C.all_runs()[key]
    policy = info["policy"] if info["memory"] else None
    log = maintain_log(key)
    by_db = defaultdict(list)
    for r in C.load(key):
        by_db[r["db_id"]].append(r)
    out = []
    for db, rs in by_db.items():
        rs.sort(key=lambda r: int(r["order_in_db"]))
        known = {}        # fid -> (kind, last text)
        stale = {}        # fid -> stale text
        produced = {}     # (fid, text) -> version its text was produced on
        prev_v = 0
        for r in rs:
            v = int(r.get("db_version") or 0)
            shown = parse_prefix(r.get("memory_prefix")) if policy else []
            for fid, kind, text in shown:
                known.setdefault(fid, (kind, text))
            refreshed_now = set()
            for cid in r.get("changes_applied") or []:
                touched = set(chg[cid].get("touched", []))
                lg = log.get(cid, {})
                dropped = set(lg.get("dropped", []))
                refreshed_now |= set(lg.get("refreshed", []))
                for fid, (kind, text) in list(known.items()):
                    if not affected(fact_deps(fid, {"kind": kind}), touched):
                        continue
                    if policy == "none":
                        stale.setdefault(fid, text)
                    elif policy == "refresh":
                        stale.pop(fid, None)
                        if fid in dropped:
                            known.pop(fid, None)
                    else:  # invalidate / flush drop affected facts
                        stale.pop(fid, None)
                        known.pop(fid, None)
                if policy == "flush":
                    known.clear()
                    stale.clear()
            facts = []
            for fid, kind, text in shown:
                if fid in stale and stale[fid] != text:
                    stale.pop(fid)  # relearned with new text
                known[fid] = (kind, text)
                if (fid, text) not in produced:
                    produced[(fid, text)] = v if fid in refreshed_now else prev_v
                facts.append({"fid": fid, "kind": kind, "text": text, "dep_stale": fid in stale,
                              "v_rec": produced[(fid, text)], "v": v})
            out.append({"r": r, "facts": facts, "v": v})
            prev_v = v
    return out


# ------------------------------------------------------------------ content truth via replay
def truth(kind, text, db):
    from rr.db import qident
    from rr.shared_board import check_fact
    if kind == "tables":
        return ["T", sorted(t.lower() for t in db.tables())]
    if kind == "schema":
        t = db.resolve_table(_unq(text.split("(", 1)[0]))
        return ["S", None if not t else [[c.lower(), ty] for c, ty in db.columns(t)]]
    if kind == "values":
        head, _, rest = text.partition(" values: ")
        t_txt, _, c_txt = head.rpartition(".")
        t = db.resolve_table(_unq(t_txt))
        if not t:
            return ["V", None]
        col = next((c for c, _ in db.columns(t) if c.lower() == _unq(c_txt).lower()), None)
        if col is None:
            return ["V", None]
        more = rest.endswith(" ...")
        vals = [v.strip() for v in (rest[:-4] if more else rest).split(", ") if v.strip()]
        exists = []
        for v in vals:
            if v in ("NULL", "None") or v.endswith("..."):
                continue
            lit = "'" + v.replace("'", "''") + "'"
            r = db.execute(f"SELECT 1 FROM {qident(t)} WHERE CAST({qident(col)} AS VARCHAR) = {lit} LIMIT 1",
                           max_rows=1, timeout_s=30)
            if not r.error and r.rows:
                exists.append(v)
        r = db.execute(f"SELECT COUNT(DISTINCT {qident(col)}) FROM {qident(t)}", max_rows=1, timeout_s=60)
        nd = r.rows[0][0] if not r.error and r.rows else None
        return ["V", {"exists": exists, "ndistinct": nd, "complete": not more}]
    if kind in ("join", "failure"):
        return ["B", bool(check_fact(kind, text, db)[0])]
    return ["?", None]


def invalid(t_rec, t_now):
    if t_rec is None or t_now is None:
        return None
    if t_rec[0] == "V":
        a, b = t_rec[1], t_now[1]
        if a is None:
            return None  # not reproducible when recorded: cannot judge
        if b is None:
            return True
        if set(a["exists"]) - set(b["exists"]):
            return True
        return bool(a["complete"] and a["ndistinct"] != b["ndistinct"])
    if t_rec[0] == "B":
        return bool(t_rec[1] and not t_now[1])
    if t_rec[0] == "S" and t_rec[1] is None:
        return None
    return t_rec != t_now


def compute_truth(walks, db_dir, order, chg):
    cache = json.load(open(CACHE, encoding="utf-8")) if os.path.exists(CACHE) else {}
    need = defaultdict(set)  # db -> {(version, kind, text)}
    for w in walks:
        for q in w:
            db = q["r"]["db_id"]
            for f in q["facts"]:
                if f["v"] > f["v_rec"]:
                    for vv in (f["v_rec"], f["v"]):
                        k = f"{db}|{vv}|{f['kind']}|{f['text']}"
                        if k not in cache:
                            need[db].add((vv, f["kind"], f["text"]))
    if need and not (db_dir and os.path.isdir(db_dir)):
        print(f"evo: databases not found at {db_dir}; content-invalid check skipped for {sum(map(len, need.values()))} facts")
        return cache, False
    from rr.db import open_backend
    tmp = tempfile.mkdtemp(prefix="evo_replay_")
    try:
        for db, items in sorted(need.items()):
            work = os.path.join(tmp, f"{db}.duckdb")
            shutil.copyfile(os.path.join(db_dir, f"{db}.duckdb"), work)
            be = open_backend("duckdb", work, threads=4, writable=True)
            by_v = defaultdict(list)
            for vv, kind, text in items:
                by_v[vv].append((kind, text))
            cur = 0
            for vv in sorted(by_v):
                while cur < vv:
                    c = chg[order[db][cur]]
                    for sql in (c["sql"] if isinstance(c["sql"], list) else [c["sql"]]):
                        be.apply_change(sql)
                    cur += 1
                for kind, text in by_v[vv]:
                    cache[f"{db}|{vv}|{kind}|{text}"] = truth(kind, text, be)
            be.con.close()
            os.remove(work)
            print(f"evo: replayed {db}: {len(items)} fact checks")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    C.write_json(CACHE, cache)
    return cache, True


# ------------------------------------------------------------------ main
def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--db-dir", default=DEFAULT_DB_DIR)
    args = p.parse_args(argv)
    od = C.out_dir("evo")
    chg = changes_by_id()
    order = change_order()
    keys = [k for k in EVO if k in C.all_runs()]
    walks = [walk(k, chg) for k in keys]
    cache, _ = compute_truth(walks, args.db_dir, order, chg)

    # questions whose gold query reads an object some change touched (changes_v1 affected_qids)
    gold_touched = set()
    for c in chg.values():
        gold_touched |= {int(q) for q in c.get("affected_qids", [])}

    per_q, expo = [], []
    for key, w in zip(keys, walks):
        rows = []
        for q in w:
            r = q["r"]
            db = r["db_id"]
            n_inv = n_unk = n_chk = 0
            for f in q["facts"]:
                if f["v"] > f["v_rec"]:
                    n_chk += 1
                    a = cache.get(f"{db}|{f['v_rec']}|{f['kind']}|{f['text']}")
                    b = cache.get(f"{db}|{f['v']}|{f['kind']}|{f['text']}")
                    res = invalid(a, b)
                    if res is None:
                        n_unk += 1
                    elif res:
                        n_inv += 1
            rows.append({"run": key, "qid": r["question_id"], "db": db, "split": r.get("split"),
                         "pos": int(r["order_in_db"]), "db_version": q["v"],
                         "correct": int(C.is_correct(r)), "facts_shown": len(q["facts"]),
                         "dep_stale_shown": sum(f["dep_stale"] for f in q["facts"]),
                         "invalid_shown": n_inv, "unjudged_shown": n_unk, "checked_shown": n_chk,
                         "gold_touched": int(r["question_id"] in gold_touched),
                         "llm_s": sum(s["llm"]["latency_s"] for s in r["steps"])})
        per_q += rows
        for split in ("heldout", "all"):
            rs = [x for x in rows if split == "all" or x["split"] == split]
            n = len(rs)
            e = {"run": key, "split": split, "n": n, "accuracy": C.mean(x["correct"] for x in rs),
                 "llm_s_per_q": C.mean(x["llm_s"] for x in rs),
                 "facts_shown_per_q": C.mean(x["facts_shown"] for x in rs),
                 "checked_facts_per_q": C.mean(x["checked_shown"] for x in rs),
                 "unjudged_facts_per_q": C.mean(x["unjudged_shown"] for x in rs),
                 "acc_gold_touched": C.mean(x["correct"] for x in rs if x["gold_touched"]),
                 "n_gold_touched": sum(x["gold_touched"] for x in rs)}
            for tag, fld in (("dep", "dep_stale_shown"), ("inv", "invalid_shown")):
                ex = [x for x in rs if x[fld] > 0]
                ne = [x for x in rs if x[fld] == 0]
                e[f"{tag}_stale_facts_per_q"] = C.mean(x[fld] for x in rs)
                e[f"{tag}_exposed_q"] = len(ex)
                e[f"{tag}_exposed_share"] = len(ex) / n
                e[f"{tag}_acc_exposed"] = C.mean(x["correct"] for x in ex) if ex else None
                e[f"{tag}_acc_not_exposed"] = C.mean(x["correct"] for x in ne) if ne else None
                e[f"{tag}_exposed_wrong_per_10k"] = 1e4 * sum(1 for x in ex if not x["correct"]) / n
                e[f"{tag}_exposed_or_wrong_per_10k"] = 1e4 * sum(1 for x in rs if x[fld] > 0 or not x["correct"]) / n
            e["wrong_per_10k"] = 1e4 * (1 - e["accuracy"])
            expo.append(e)
    C.write_csv(os.path.join(od, "per_question.csv"), per_q)
    C.write_csv(os.path.join(od, "exposure.csv"), expo)

    # paired view: the questions on which evo_stale showed content-invalid facts, answered by
    # every evo run (same questions, same database versions) -- removes the position confound
    stale_ex = {(x["qid"]) for x in per_q if x["run"] == "v4/evo_stale" and x["invalid_shown"] > 0}
    corr = defaultdict(dict)
    for x in per_q:
        corr[x["run"]][x["qid"]] = x["correct"]
    paired = []
    for split in ("heldout", "all"):
        qs = sorted(q for q in stale_ex if split == "all" or
                    next(x["split"] for x in per_q if x["qid"] == q and x["run"] == "v4/evo_stale") == split)
        for key in keys:
            row = {"split": split, "run": key, "n_questions": len(qs), "accuracy": C.mean(corr[key][q] for q in qs)}
            if key != "v4/evo_stale":
                up = sum(1 for q in qs if corr["v4/evo_stale"][q] > corr[key][q])
                dn = sum(1 for q in qs if corr["v4/evo_stale"][q] < corr[key][q])
                row["stale_minus_run_pts"] = 100 * (C.mean(corr["v4/evo_stale"][q] for q in qs) - row["accuracy"])
                row["mcnemar_p_vs_stale"] = C.mcnemar_exact(up, dn)
            paired.append(row)
    C.write_csv(os.path.join(od, "stale_exposed_paired.csv"), paired)

    maint = []
    for key in keys:
        log = maintain_log(key)
        if not log:
            continue
        L = list(log.values())
        tot = sum(m["llm_s"] for m in C.per_question(key).values())
        maint.append({"run": key, "policy": C.all_runs()[key]["policy"], "layout": C.all_runs()[key]["layout"],
                      "changes": len(L), "facts_before_per_change": C.mean(x["n_facts_before"] for x in L),
                      "affected_per_change": C.mean(x["n_affected"] for x in L),
                      "refreshed_per_change": C.mean(x["n_refreshed"] for x in L),
                      "dropped_per_change": C.mean(x["n_dropped"] for x in L),
                      "unchanged_per_change": C.mean(x["n_unchanged"] for x in L),
                      "maint_ms_per_change": 1000 * C.mean(x["maint_s"] for x in L),
                      "maint_s_total": sum(x["maint_s"] for x in L),
                      "llm_s_total_run": tot, "maint_share_of_llm_time": sum(x["maint_s"] for x in L) / tot})
    C.write_csv(os.path.join(od, "maintenance.csv"), maint)
    C.write_json(os.path.join(od, "summary.json"), {"exposure": expo, "maintenance": maint,
                                                    "n_changes": len(chg), "n_gold_touched_qids": len(gold_touched)})
    print(f"evo: {len(keys)} runs -> {od}")


if __name__ == "__main__":
    main()
