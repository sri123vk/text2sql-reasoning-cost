#!/usr/bin/env python3
"""Failure taxonomy: when do memory and reuse hurt, and what do wrong answers look like?

  python scripts/analysis/failure_taxonomy.py                      # curated v3/v4/v5 runs in results/
  python scripts/analysis/failure_taxonomy.py --runs DIR [DIR...]  # any run directories
      [--db-dir ../bird_duckdb/duckdb] [--tasks bird_meta/subset.json] [--changes bird_meta/changes_v1.json]
      [--no-split-filter] [--out results/analysis/failure_taxonomy]

Every answer is compared with the gold SQL structurally (sqlglot, DuckDB dialect). Gold is
`gold_sql_now` for evolving-database runs (the gold rewritten for the database version the
question was asked on), else `gold_sql_target` from the task file (the DuckDB-checked gold),
else the record's `gold_sql`. Held-out split only unless --no-split-filter.

Labels (multi-label, computed for every answer; counted on wrong answers):
  no_answer       no SQL at all (no submit and no query ever ran)
  step_limit      the 15-step limit was reached (status max_steps*, incl. the fallback answer)
  loop_stopped    loop_stop ended the question (status stopped*)
  format_error    at least one reply the parser could not read
  exec_error      the predicted SQL fails on the database
  stale_fact      (evo runs) the SQL uses a column name renamed, or a value recoded, by a
                  change applied earlier in that database's stream; `stale_in_prompt` when the
                  old name/value also appears in the memory block shown for this question
  poisoned_join   the SQL uses a join that (a) was shown as a memory fact, (b) fails the
                  key-join check of rr/memory_v5.py on the database, (c) is not in the gold
  echo_anchor     (runs with echo) the SQL is a near copy (difflib >= 0.9 on normalised SQL)
                  of an earlier question's SQL echoed in the prompt, and not the gold
  multi_action    at least one reply holds two or more 'Action:' lines (e.g. 'Action: run_sql "..."'
                  followed by 'Action: submit'): the compressed trace format of the v5 echo
                  block, copied by the model; only the first action runs, so such replies
                  repeat and end in loop_stop without an answer
  copied_earlier  the SQL is a near copy of this run's own answer to an earlier question on
                  the same database (control for echo_anchor; computed for every run)
  value_mismatch  a string literal compared with a column (=, IN, LIKE without wildcards)
                  matches no row of that column; `value_casing` when it matches only
                  case-insensitively (needs --db-dir; skipped for evo runs, whose DB changed)
  wrong_join      the set of column-equality join edges (ON and WHERE, aliases resolved)
                  differs from the gold's
  wrong_tables    the set of tables read differs from the gold's
  over_selected   more top-level SELECT items than the gold (`*` counts as over-selection
                  unless the gold is `*`); under_selected: fewer
  aggregation     the set of aggregate functions differs
  filter_columns  the set of columns in WHERE differs
  order_limit     ORDER BY presence or LIMIT value differs
  distinct        DISTINCT differs
  unparsed        sqlglot cannot parse the prediction
Primary label: the first that applies in the order stale_fact, poisoned_join, echo_anchor,
multi_action (reuse-caused), no_answer, step_limit, loop_stopped, exec_error (answer level),
then the structural differences in the order listed; `result_only` when the SQL matches the gold on every
structural feature and still returns a different result.

Paired 'memory hurts' analysis: for each configuration and its reference (same version,
same questions) the questions the reference answers correctly and the configuration does not
(-flips) are broken down by primary label, next to the +flips.

Outputs (in --out): per_question.csv, counts.csv, primary.csv, flips.csv, reuse.csv,
summary.json, TAXONOMY.md, and caches value_cache.json / join_cache.json (so the counts can
be regenerated without the database files).
"""
import argparse
import csv
import difflib
import gzip
import json
import os
import re
import sys
from collections import Counter, OrderedDict, defaultdict

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, ROOT)

import sqlglot  # noqa: E402
from sqlglot import exp  # noqa: E402

DEFAULT_OUT = os.path.join(ROOT, "results", "analysis", "failure_taxonomy")
DEFAULT_DB = os.path.join(ROOT, "..", "bird_duckdb", "duckdb")

# curated set: group -> runs (relative to results/)
GROUPS = OrderedDict([
    ("baseline", ["v3/baseline", "v4/v4_baseline", "v5/v5_baseline", "v5/v5_baseline_o1", "v5/v5_baseline_o2"]),
    ("memory (v3)", ["v3/db_memory", "v3/db_memory_prefix", "v3/baseline_noev", "v3/db_memory_noev"]),
    ("combo", ["v3/combo", "v4/v4_combo", "v4/v4_combo_ngram", "v5/v5_combo_ngram", "v5/v5_combo_ngram_o1"]),
    ("best v4", ["v4/v4_combo_trust", "v4/v4_best", "v4/v4_best_ngram"]),
    ("best v5", ["v5/v5_mem_ngram", "v5/v5_ugt_ngram", "v5/v5_nothink_mem_ngram", "v5/v5_schema_combo_ngram"]),
    ("echo (v5)", ["v5/v5_ugt_echo_ngram", "v5/v5_ugt_echo_ngram_o1", "v5/v5_ugt_echo_ngram_o2", "v5/v5_ugt_echo",
                   "v5/v5_typed_ugt_echo_ngram"]),
    ("evolving DB", ["v4/evo_nomem", "v4/evo_stale", "v4/evo_flush", "v4/evo_invalidate", "v4/evo_refresh",
                     "v4/evo_refresh_grouped"]),
])
# configuration -> paired reference for the flip analysis
PAIRS = [
    ("v3/db_memory", "v3/baseline"), ("v3/db_memory_prefix", "v3/baseline"),
    ("v3/db_memory_noev", "v3/baseline_noev"), ("v3/combo", "v3/baseline"),
    ("v4/v4_combo", "v4/v4_baseline"), ("v4/v4_combo_trust", "v4/v4_combo"), ("v4/v4_best", "v4/v4_baseline"),
    ("v5/v5_combo_ngram", "v5/v5_baseline"), ("v5/v5_mem_ngram", "v5/v5_baseline"),
    ("v5/v5_ugt_ngram", "v5/v5_baseline"), ("v5/v5_nothink_mem_ngram", "v5/v5_baseline"),
    ("v5/v5_ugt_echo_ngram", "v5/v5_ugt_ngram"), ("v5/v5_ugt_echo_ngram_o1", "v5/v5_ugt_ngram"),
    ("v5/v5_ugt_echo_ngram_o2", "v5/v5_ugt_ngram"), ("v5/v5_typed_ugt_echo_ngram", "v5/v5_ugt_echo_ngram"),
    ("v4/evo_stale", "v4/evo_nomem"), ("v4/evo_refresh", "v4/evo_nomem"), ("v4/evo_stale", "v4/evo_refresh"),
]
ORDER = ["stale_fact", "poisoned_join", "echo_anchor", "multi_action", "no_answer", "step_limit", "loop_stopped",
         "exec_error", "value_mismatch", "wrong_join", "wrong_tables", "over_selected", "under_selected", "aggregation",
         "filter_columns", "order_limit", "distinct", "unparsed"]
EXTRA = ["format_error", "copied_earlier", "value_casing", "stale_in_prompt"]  # multi-label only
SIM = 0.9
POISON_EXAMPLE = "badges.userid = users.accountid"


# ------------------------------------------------------------------------- loading


def load_records(run_dir):
    for name in ("scored.jsonl.gz", "scored.jsonl"):
        p = os.path.join(run_dir, name)
        if os.path.exists(p):
            op = gzip.open if name.endswith(".gz") else open
            with op(p, "rt", encoding="utf-8") as f:
                return [json.loads(x) for x in f if x.strip()]
    raise FileNotFoundError(f"no scored.jsonl(.gz) in {run_dir}")


def is_correct(r):
    o = r.get("online_score")
    if isinstance(o, dict):
        return bool(o.get("correct"))
    return bool(r.get("correct"))


def norm_sql(s):
    return re.sub(r"\s+", " ", (s or "").strip().rstrip(";")).lower()


# ------------------------------------------------------------------------- SQL structure

_PARSE = {}


def parse(sql):
    if sql in _PARSE:
        return _PARSE[sql]
    tree = None
    for d in ("duckdb", "sqlite"):
        try:
            tree = sqlglot.parse_one(sql, read=d)
            break
        except Exception:  # noqa: BLE001
            continue
    _PARSE[sql] = tree
    return tree


def _scope_tables(sel):
    """alias/name (lower) -> table name (lower) for the FROM/JOIN of one SELECT."""
    m = {}
    parts = []
    if sel.args.get("from"):
        parts.append(sel.args["from"])
    parts += sel.args.get("joins") or []
    for p in parts:
        for t in p.find_all(exp.Table):
            if t.find_ancestor(exp.Select) is not sel and t.find_ancestor(exp.Subquery):
                # a table inside a derived table belongs to that subquery's scope
                continue
            name = t.name.lower()
            m[name] = name
            if t.alias:
                m[t.alias.lower()] = name
    return m


def _resolve(col, gmap):
    sel = col.find_ancestor(exp.Select)
    smap = _scope_tables(sel) if sel is not None else {}
    q = col.table.lower() if col.table else ""
    if q:
        return smap.get(q) or gmap.get(q) or q
    tabs = set(smap.values())
    return next(iter(tabs)) if len(tabs) == 1 else ""


def features(sql):
    """Structural features of one SQL string (None if it cannot be parsed)."""
    tree = parse(sql) if sql else None
    if tree is None:
        return None
    gmap = {}
    for t in tree.find_all(exp.Table):
        gmap[t.name.lower()] = t.name.lower()
        if t.alias:
            gmap.setdefault(t.alias.lower(), t.name.lower())
    top = tree
    while isinstance(top, (exp.Union, exp.Except, exp.Intersect)):
        top = top.left
    if isinstance(top, exp.Subquery):
        top = top.this
    sel = top if isinstance(top, exp.Select) else top.find(exp.Select)
    proj = list(sel.expressions) if sel is not None else []
    star = any(isinstance(p, exp.Star) or (isinstance(p, exp.Column) and isinstance(p.this, exp.Star))
               for p in proj)
    edges, literals = set(), []
    for eq in tree.find_all(exp.EQ):
        a, b = eq.left, eq.right
        if isinstance(a, exp.Column) and isinstance(b, exp.Column):
            ta, tb = _resolve(a, gmap), _resolve(b, gmap)
            if ta and tb and ta != tb:
                edges.add(" = ".join(sorted([f"{ta}.{a.name.lower()}", f"{tb}.{b.name.lower()}"])))
    for node in tree.find_all(exp.EQ, exp.In, exp.Like, exp.ILike):
        col = node.this if isinstance(node, exp.In) else node.left
        if isinstance(node, (exp.EQ,)) and not isinstance(col, exp.Column) and isinstance(node.right, exp.Column):
            col, lits = node.right, [node.left]
        elif isinstance(node, exp.In):
            lits = list(node.expressions)
        else:
            lits = [node.right]
        if not isinstance(col, exp.Column):
            continue
        for lit in lits:
            if isinstance(lit, exp.Literal) and lit.is_string:
                v = lit.this
                if isinstance(node, (exp.Like, exp.ILike)) and ("%" in v or "_" in v):
                    continue
                literals.append((_resolve(col, gmap), col.name, v, isinstance(node, exp.ILike)))
    where_cols = set()
    for w in tree.find_all(exp.Where):
        for c in w.find_all(exp.Column):
            where_cols.add(c.name.lower())
    lim = top.args.get("limit") if hasattr(top, "args") else None
    return {
        "n_proj": len(proj), "star": star,
        "tables": {t.name.lower() for t in tree.find_all(exp.Table)},
        "edges": edges, "literals": literals,
        "aggs": sorted({type(a).__name__ for a in tree.find_all(exp.AggFunc)}),
        "where_cols": where_cols,
        "order": bool(top.args.get("order")) if hasattr(top, "args") else False,
        "limit": lim.sql() if lim is not None else None,
        "distinct": bool(sel.args.get("distinct")) if sel is not None else False,
        "columns": {c.name.lower() for c in tree.find_all(exp.Column)},
        "col_refs": [(_resolve(c, gmap), c.name.lower()) for c in tree.find_all(exp.Column)],
    }


# ------------------------------------------------------------------------- database checks


class DBChecks:
    """Literal-in-column and key-join checks against the (original) databases, cached."""

    def __init__(self, db_dir, out_dir):
        self.db_dir = db_dir if db_dir and os.path.isdir(db_dir) else None
        self.vpath = os.path.join(out_dir, "value_cache.json")
        self.jpath = os.path.join(out_dir, "join_cache.json")
        self.values = json.load(open(self.vpath, encoding="utf-8")) if os.path.exists(self.vpath) else {}
        self.joins = json.load(open(self.jpath, encoding="utf-8")) if os.path.exists(self.jpath) else {}
        self._be = {}

    def backend(self, db):
        if not self.db_dir:
            return None
        if db not in self._be:
            p = os.path.join(self.db_dir, f"{db}.duckdb")
            if not os.path.exists(p):
                self._be[db] = None
            else:
                from rr.db import DuckDBBackend
                self._be[db] = DuckDBBackend(p, threads=2)
        return self._be[db]

    def literal(self, db, table, col, val):
        """'ok' | 'casing' | 'absent' | None (unknown)."""
        key = f"{db}|{table}|{col}|{val}"
        if key in self.values:
            return self.values[key]
        be = self.backend(db)
        if be is None:
            return None
        from rr.db import qident
        tabs = [be.resolve_table(table)] if table else []
        if not tabs or tabs[0] is None:
            tabs = [t for t in be.tables() if col.lower() in {c.lower() for c, _ in be.columns(t)}]
        res = None
        for t in tabs:
            cname = next((c for c, _ in be.columns(t) if c.lower() == col.lower()), None)
            if cname is None:
                continue
            v = val.replace("'", "''")
            r = be.execute(f"SELECT COUNT(*) FROM {qident(t)} WHERE CAST({qident(cname)} AS VARCHAR) = '{v}'",
                           max_rows=1, timeout_s=20)
            if r.error:
                continue
            if r.rows[0][0]:
                res = "ok"
                break
            r = be.execute(f"SELECT COUNT(*) FROM {qident(t)} WHERE lower(trim(CAST({qident(cname)} AS VARCHAR))) "
                           f"= lower(trim('{v}'))", max_rows=1, timeout_s=20)
            res = "casing" if (not r.error and r.rows[0][0]) else (res or "absent")
        self.values[key] = res
        return res

    def key_join(self, db, cond):
        key = f"{db}|{cond}"
        if key in self.joins:
            return self.joins[key]
        be = self.backend(db)
        if be is None:
            return None
        from rr.memory_v5 import DBMemoryV5
        stub = type("Stub", (), {"_join_cache": {}})()
        ok = bool(DBMemoryV5._key_join(stub, cond, be))
        self.joins[key] = ok
        return ok

    def save(self):
        os.makedirs(os.path.dirname(self.vpath), exist_ok=True)
        for p, d in ((self.vpath, self.values), (self.jpath, self.joins)):
            with open(p, "w", encoding="utf-8", newline="\n") as f:
                json.dump(dict(sorted(d.items())), f, indent=0)


# ------------------------------------------------------------------------- reuse-specific signals

_JOIN_FACT = re.compile(r"join\s+([\w\"`]+\.[\w\"`]+)\s*=\s*([\w\"`]+\.[\w\"`]+)", re.I)
_ECHO_FINAL = re.compile(r"Final SQL query:\s*\n(.+?)(?=\n\[earlier work|\n- |\Z)", re.S)
_ECHO_RUN = re.compile(r"^Action: (?:run_sql|submit)\s+\"(.+)\"\s*$", re.M)


def prompt_text(r):
    return (r.get("memory_prefix") or "") + "\n" + (r.get("notes_injected") or "")


def join_facts(text):
    out = set()
    for a, b in _JOIN_FACT.findall(text):
        a, b = a.replace('"', "").replace("`", "").lower(), b.replace('"', "").replace("`", "").lower()
        out.add(" = ".join(sorted([a, b])))
    return out


def echoed_sql(text):
    if "[earlier work" not in text:
        return []
    out = [m.strip() for m in _ECHO_FINAL.findall(text)]
    out += [m.strip() for m in _ECHO_RUN.findall(text)]
    return [s for s in out if s]


def sim(a, b):
    m = difflib.SequenceMatcher(None, norm_sql(a), norm_sql(b), autojunk=False)
    if m.real_quick_ratio() < SIM or m.quick_ratio() < SIM:  # upper bounds: skip the exact ratio
        return 0.0
    return m.ratio()


_ACTION_LINE = re.compile(r"^\s*Action\s*:", re.M)


def stale_shown(text, table, col, old=None):
    """Is the stale item (old column name, or old value of a column) in a memory fact of the prompt?
    Schema facts look like 'table(col TYPE e.g. 'v', ...)', value facts 'table.col values: a, b'."""
    tq = r'(?<![\w.])[\"`]?' + re.escape(table) + r'[\"`]?'
    cq = r'[\"`]?' + re.escape(col) + r'[\"`]?'
    for line in text.splitlines():
        low = line  # noqa: one memory fact per line
        if old is None:
            m = re.search(tq + r"\((.*)\)", low, re.I)
            if m and re.search(r"(^|,\s*)" + cq + r"\s", m.group(1), re.I):
                return True
            if re.search(tq + r"\." + cq + r"(?![\w])", low, re.I):
                return True
        else:
            if re.search(tq + r"\." + cq + r"\s+values", low, re.I) and old in low:
                return True
            m = re.search(tq + r"\((.*)\)", low, re.I)
            if m and re.search(cq + r"\s+\w+[^,]*e\.g\.\s*'" + re.escape(old) + "'", m.group(1), re.I):
                return True
    return False


def stale_items(changes, applied_ids):
    """Old column names / old values made stale by the changes applied so far."""
    renames, recodes = [], []
    for cid in applied_ids:
        ch = changes.get(cid)
        if not ch:
            continue
        if ch["kind"] == "rename":
            renames.append((ch["table"].lower(), ch["column"].lower()))
        elif ch["kind"] == "recode":
            for old, new in re.findall(r"WHEN\s+\"?[\w ]+\"?\s*=\s*'((?:[^']|'')*)'\s+THEN\s+'((?:[^']|'')*)'",
                                       ch["sql"], re.I):
                if old != new:
                    recodes.append((ch["table"].lower(), ch["column"].lower(), old.replace("''", "'")))
    return renames, recodes


# ------------------------------------------------------------------------- per answer


def classify(r, gold, f_pred, f_gold, ctx, dbc, evo):
    lab = set()
    pred = r.get("pred_sql")
    status = r.get("status") or ""
    steps = r.get("steps") or []
    if not pred:
        lab.add("no_answer")
    if status.startswith("max_steps"):
        lab.add("step_limit")
    if status.startswith("stopped"):
        lab.add("loop_stopped")
    if any(s.get("action") == "format_error" for s in steps):
        lab.add("format_error")
    if any(len(_ACTION_LINE.findall(s.get("raw") or "")) >= 2 for s in steps):
        lab.add("multi_action")
    perr = r.get("pred_error")
    if isinstance(r.get("online_score"), dict):
        perr = r["online_score"].get("pred_error")
    if pred and perr:
        lab.add("exec_error")
    if not pred:
        return lab
    if f_pred is None:
        lab.add("unparsed")
    ptxt = prompt_text(r)
    # stale facts (evolving databases)
    if evo and f_pred is not None:
        renames, recodes = ctx["stale"]
        for t, c in renames:
            if any(cn == c and (tt in ("", t)) for tt, cn in f_pred["col_refs"]):
                lab.add("stale_fact")
                if stale_shown(ptxt, t, c):
                    lab.add("stale_in_prompt")
        for t, c, old in recodes:
            if any(lc.lower() == c and lv == old for _, lc, lv, _ in f_pred["literals"]):
                lab.add("stale_fact")
                if stale_shown(ptxt, t, c, old):
                    lab.add("stale_in_prompt")
    # poisoned join facts
    if f_pred is not None:
        shown = join_facts(ptxt)
        for e in f_pred["edges"] & shown:
            if f_gold is not None and e in f_gold["edges"]:
                continue
            if dbc.key_join(r["db_id"], e) is False:
                lab.add("poisoned_join")
    # echo anchoring and copies of earlier answers
    ech = echoed_sql(ptxt)
    gold_n = norm_sql(gold)
    if ech and norm_sql(pred) != gold_n and max(sim(pred, e) for e in ech) >= SIM:
        lab.add("echo_anchor")
    if ctx["earlier"] and norm_sql(pred) != gold_n and max(sim(pred, e) for e in ctx["earlier"]) >= SIM:
        lab.add("copied_earlier")
    # literals
    if f_pred is not None and not evo:
        for t, c, v, ilike in f_pred["literals"]:
            res = dbc.literal(r["db_id"], t, c, v)
            if res == "absent" or (res == "casing" and not ilike):
                lab.add("value_mismatch")
                if res == "casing":
                    lab.add("value_casing")
    # structure vs gold
    if f_pred is not None and f_gold is not None:
        if f_pred["edges"] != f_gold["edges"]:
            lab.add("wrong_join")
        if f_pred["tables"] != f_gold["tables"]:
            lab.add("wrong_tables")
        gp = f_gold["n_proj"] if not f_gold["star"] else 10 ** 6
        pp = f_pred["n_proj"] if not f_pred["star"] else 10 ** 6
        if pp > gp:
            lab.add("over_selected")
        elif pp < gp:
            lab.add("under_selected")
        if f_pred["aggs"] != f_gold["aggs"]:
            lab.add("aggregation")
        if f_pred["where_cols"] != f_gold["where_cols"]:
            lab.add("filter_columns")
        if f_pred["order"] != f_gold["order"] or f_pred["limit"] != f_gold["limit"]:
            lab.add("order_limit")
        if f_pred["distinct"] != f_gold["distinct"]:
            lab.add("distinct")
    return lab


def primary(lab, correct):
    if correct:
        return "correct"
    for k in ORDER:
        if k in lab:
            return k
    return "result_only"


# ------------------------------------------------------------------------- main


def analyse_run(key, run_dir, tasks, changes, dbc, split_filter):
    recs = load_records(run_dir)
    evo = any("online_score" in r for r in recs) or os.path.basename(run_dir).startswith("evo")
    # question order within each database; cumulative applied changes
    by_db = defaultdict(list)
    for r in recs:
        by_db[r["db_id"]].append(r)
    rows = []
    for db, rs in by_db.items():
        rs.sort(key=lambda r: int(r.get("order_in_db", 0)))
        applied, earlier = [], []
        for r in rs:
            applied += r.get("changes_applied") or []
            qid = int(r["question_id"])
            t = tasks.get(qid, {})
            gold = r.get("gold_sql_now") if evo and r.get("gold_sql_now") else \
                (t.get("gold_sql_target") or r.get("gold_sql") or t.get("gold_sql"))
            pred = r.get("pred_sql")
            ctx = {"stale": stale_items(changes, applied), "earlier": list(earlier)}
            if split_filter and r.get("split") != "heldout":
                if pred:
                    earlier.append(pred)
                continue
            f_pred = features(pred) if pred else None
            f_gold = features(gold) if gold else None
            ok = is_correct(r)
            lab = classify(r, gold, f_pred, f_gold, ctx, dbc, evo)
            fmt = sum(s.get("action") == "format_error" for s in r.get("steps") or [])
            rows.append({"run": key, "qid": qid, "db": db, "pos": int(r.get("order_in_db", 0)),
                         "correct": int(ok), "primary": primary(lab, ok), "labels": ";".join(sorted(lab)),
                         "status": r.get("status"), "steps": len(r.get("steps") or []), "format_errors": fmt,
                         "n_proj_pred": f_pred["n_proj"] if f_pred else "", "n_proj_gold": f_gold["n_proj"] if f_gold else "",
                         "poison_example": int(bool(f_pred and POISON_EXAMPLE in f_pred["edges"])),
                         "poison_example_shown": int(POISON_EXAMPLE in join_facts(prompt_text(r))),
                         "echo_in_prompt": int(bool(echoed_sql(prompt_text(r)))),
                         "join_facts_shown": len(join_facts(prompt_text(r)))})
            if pred:
                earlier.append(pred)
    return rows


def write_csv(path, rows, cols=None):
    cols = cols or (list(rows[0].keys()) if rows else [])
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def md_table(rows, cols, headers=None):
    out = ["| " + " | ".join(headers or cols) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", default=None, help="run directories (default: curated results/ set)")
    ap.add_argument("--db-dir", default=DEFAULT_DB)
    ap.add_argument("--tasks", default=os.path.join(ROOT, "bird_meta", "subset.json"))
    ap.add_argument("--changes", default=os.path.join(ROOT, "bird_meta", "changes_v1.json"))
    ap.add_argument("--no-split-filter", action="store_true", help="use all questions, not only heldout")
    ap.add_argument("--out", default=DEFAULT_OUT)
    a = ap.parse_args(argv)
    os.makedirs(a.out, exist_ok=True)

    tasks = {}
    if a.tasks and os.path.exists(a.tasks) and not a.runs:
        tasks = {int(t["question_id"]): t for t in json.load(open(a.tasks, encoding="utf-8"))}
    changes = {}
    if a.runs:
        for d in a.runs:  # toy/other runs: changes come from the run's own --change-stream
            cfg = os.path.join(d, "config.json")
            cs = json.load(open(cfg, encoding="utf-8")).get("change_stream") if os.path.exists(cfg) else None
            if cs and os.path.exists(cs):
                changes.update({c["id"]: c for c in json.load(open(cs, encoding="utf-8"))})
    elif os.path.exists(a.changes):
        changes = {c["id"]: c for c in json.load(open(a.changes, encoding="utf-8"))}
    dbc = DBChecks(a.db_dir, a.out)

    if a.runs:
        runs = OrderedDict((os.path.basename(os.path.normpath(d)), d) for d in a.runs)
        group_of = {k: "runs" for k in runs}
    else:
        runs, group_of = OrderedDict(), {}
        for g, keys in GROUPS.items():
            for k in keys:
                d = os.path.join(ROOT, "results", k)
                if os.path.exists(d):
                    runs[k] = d
                    group_of[k] = g

    rows = []
    for k, d in runs.items():
        rows += analyse_run(k, d, tasks, changes, dbc, not a.no_split_filter)
        print(f"  {k}: done", file=sys.stderr)
    dbc.save()
    write_csv(os.path.join(a.out, "per_question.csv"), rows)

    # counts per run: multi-label incidence among wrong answers + primary breakdown
    by_run = defaultdict(list)
    for r in rows:
        by_run[r["run"]].append(r)
    counts, prim = [], []
    for k, rs in by_run.items():
        wrong = [r for r in rs if not r["correct"]]
        c = {"group": group_of.get(k, ""), "run": k, "n": len(rs), "correct": len(rs) - len(wrong), "wrong": len(wrong),
             "EX%": f"{100 * (len(rs) - len(wrong)) / max(1, len(rs)):.1f}"}
        for lab in ORDER + EXTRA:
            c[lab] = sum(lab in r["labels"].split(";") for r in wrong)
        c["format_error_steps"] = sum(r["format_errors"] for r in rs)
        c["answers_copied_earlier"] = sum("copied_earlier" in r["labels"].split(";") for r in rs)
        c["answers_echo_anchor"] = sum("echo_anchor" in r["labels"].split(";") for r in rs)
        c["poison_example_used"] = sum(r["poison_example"] for r in rs)
        c["poison_example_used_wrong"] = sum(r["poison_example"] for r in wrong)
        c["poison_example_shown"] = sum(r["poison_example_shown"] for r in rs)
        counts.append(c)
        pc = Counter(r["primary"] for r in wrong)
        prim.append({"group": c["group"], "run": k, "wrong": len(wrong),
                     **{p: pc.get(p, 0) for p in ORDER + ["result_only"]}})
    write_csv(os.path.join(a.out, "counts.csv"), counts)
    write_csv(os.path.join(a.out, "primary.csv"), prim)

    # paired flips
    flips = []
    idx = {(r["run"], r["qid"]): r for r in rows}
    for cfg, ref in PAIRS:
        if cfg not in by_run or ref not in by_run:
            continue
        qs = sorted({r["qid"] for r in by_run[cfg]} & {r["qid"] for r in by_run[ref]})
        minus = [idx[(cfg, q)] for q in qs if idx[(ref, q)]["correct"] and not idx[(cfg, q)]["correct"]]
        plus = [idx[(cfg, q)] for q in qs if not idx[(ref, q)]["correct"] and idx[(cfg, q)]["correct"]]
        pc = Counter(r["primary"] for r in minus)
        lc = Counter(lab for r in minus for lab in r["labels"].split(";") if lab)
        row = {"config": cfg, "reference": ref, "n": len(qs), "plus_flips": len(plus), "minus_flips": len(minus)}
        for p in ORDER + ["result_only"]:
            row[f"minus:{p}"] = pc.get(p, 0)
        for lab in ("stale_fact", "stale_in_prompt", "poisoned_join", "echo_anchor", "multi_action", "copied_earlier",
                    "no_answer", "value_mismatch", "wrong_join", "over_selected"):
            row[f"minus_any:{lab}"] = lc.get(lab, 0)
        flips.append(row)
    write_csv(os.path.join(a.out, "flips.csv"), flips)

    # reuse-specific summary
    reuse = []
    for c in counts:
        rs = by_run[c["run"]]
        n_echo = sum(r["echo_in_prompt"] for r in rs)
        reuse.append({"run": c["run"], "n": c["n"], "EX%": c["EX%"],
                      "answers copying an earlier answer": c["answers_copied_earlier"],
                      "…of them wrong": c["copied_earlier"],
                      "echo shown (questions)": n_echo,
                      "echo-anchored answers (wrong)": c["echo_anchor"],
                      "questions shown join facts": sum(1 for r in rs if r["join_facts_shown"]),
                      "poisoned-join answers (wrong)": c["poisoned_join"],
                      "badges.UserId=users.AccountId shown / used / used&wrong":
                          f"{c['poison_example_shown']} / {c['poison_example_used']} / {c['poison_example_used_wrong']}",
                      "stale-fact answers (wrong)": c["stale_fact"],
                      "…stale item also in memory prompt": c["stale_in_prompt"]})
    write_csv(os.path.join(a.out, "reuse.csv"), reuse)

    summary = {"runs": list(runs), "split": "all" if a.no_split_filter else "heldout",
               "db_checks": bool(dbc.db_dir) or bool(dbc.values),
               "totals": {c["run"]: {k: c[k] for k in ["n", "wrong"] + ORDER + EXTRA} for c in counts}}
    with open(os.path.join(a.out, "summary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=1)

    # markdown
    md = ["# Failure taxonomy (generated by scripts/analysis/failure_taxonomy.py)", "",
          f"Split: {summary['split']}. Counts are wrong answers carrying each label (multi-label) unless noted. "
          "See docs/failure_taxonomy.md for definitions and reading.", "",
          "## Wrong answers by label (multi-label)", "",
          md_table(counts, ["group", "run", "n", "EX%", "wrong"] + ORDER + EXTRA + ["format_error_steps"]), "",
          "## Wrong answers by primary label (each wrong answer once)", "",
          md_table(prim, ["group", "run", "wrong"] + ORDER + ["result_only"]), "",
          "## Reuse-specific failure signals (all answers of the run)", "",
          md_table(reuse, list(reuse[0].keys()) if reuse else []), "",
          "## When the configuration loses a question its reference answered (-flips)", "",
          md_table(flips, list(flips[0].keys()) if flips else []), ""]
    with open(os.path.join(a.out, "TAXONOMY.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(md))
    print(f"wrote {a.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
