#!/usr/bin/env python3
"""Tests for rr/maintained_memory_v5.py (maintained memory on db_memory_v5) and for the
deterministic defining queries of rr/maintained_memory.py.
Run: python tests/test_maintained_memory_v5.py   (needs duckdb; MockLLM, no GPU).

Unit tests use a toy DuckDB file; the end-to-end test builds the toy BIRD data
(tests/make_toy_bird.py + scripts/prepare_bird.py) and runs scripts/run_agent.py --llm mock
in-process with a change stream. 'maintained_memory_v5' is not yet registered in
rr/mechanisms.build_mechanisms (nor --maintain-delta in run_agent.py), so the test wraps
build_mechanisms with the proposed registration line."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import duckdb  # noqa: E402

from rr import mechanisms as rr_mechs  # noqa: E402
from rr.db import DuckDBBackend  # noqa: E402
from rr.maintained_memory import MaintainedMemory  # noqa: E402
from rr.maintained_memory_v5 import MaintainedMemoryV5, affected_v5, fact_deps_v5, is_pure_delete  # noqa: E402
import run_agent  # noqa: E402

_ORIG_BUILD = rr_mechs.build_mechanisms
OVERRIDES = {}


def build_with_new(names, out_dir, args):
    """build_mechanisms plus the proposed registration line for maintained_memory_v5."""
    for k, v in OVERRIDES.items():
        setattr(args, k, v)
    mechs, rest = [], []
    for n in [x.strip() for x in names.replace("+", ",").split(",") if x.strip() and x.strip() != "none"]:
        if n == "maintained_memory_v5":
            from rr.maintained_memory_v5 import build as build_maintained_v5
            mechs.append(build_maintained_v5(out_dir, args))
        else:
            rest.append(n)
    return _ORIG_BUILD("+".join(rest) or "none", out_dir, args) + mechs


run_agent.build_mechanisms = build_with_new


# ------------------------------------------------------------------------------------------
# toy database
# ------------------------------------------------------------------------------------------
def make_db(path):
    con = duckdb.connect(path)
    con.execute("CREATE TABLE student(id INTEGER, name VARCHAR, gender VARCHAR, major VARCHAR)")
    con.execute("INSERT INTO student VALUES (1,'Ann','F','Physics'),(2,'Bob','M','History'),"
                "(3,'Cy','M','Physics'),(4,'Di','F','Physics')")
    con.execute("CREATE TABLE enrollment(student_id INTEGER, course_id INTEGER, grade VARCHAR)")
    con.execute("INSERT INTO enrollment VALUES (1,10,'A'),(1,11,'B'),(2,10,'B'),(3,11,'A'),(4,10,'A')")
    con.close()


def mem(tmp, policy, layout="append", tag="", **kw):
    m = MaintainedMemoryV5(os.path.join(tmp, f"mem_{policy}_{layout}{tag}"), os.path.join(tmp, f"log{tag}.jsonl"),
                           policy=policy, layout=layout, budget_chars=4000, **kw)
    return m


def seed(m, be):
    """Facts as maintained_memory_v5 writes them at admission (learned order)."""
    s = m._store("toy")
    s.clear()
    s["tables"] = {"kind": "tables", "text": "Tables: enrollment, student", "keys": []}
    s["values:student.gender"] = {"kind": "values", "text": "student.gender values: M, F", "keys": []}
    s["schema:student"] = {"kind": "schema", "text": m._rich_schema("student", be)[0], "keys": []}
    s["join:enrollment.student_id = student.id"] = {"kind": "join", "text": "join enrollment.student_id = student.id",
                                                    "keys": []}
    s["loc:major"] = {"kind": "loc", "text": "column major is in table(s) student", "keys": []}
    s["failure:email"] = {"kind": "failure", "text": "no column named 'email' exists in this database", "keys": []}
    s["values:student.major"] = {"kind": "values", "text": "student.major values: Physics, History", "keys": []}
    s["echo:0"] = {"kind": "echo", "text": "Earlier question: q\nThought: x", "keys": []}
    return s


def block(m):
    st = {}
    m.task_context({"db_id": "toy", "question": "q", "question_id": 0}, st)
    return st.get("memory_prefix", "")


def last_log(tmp, tag=""):
    with open(os.path.join(tmp, f"log{tag}.jsonl"), encoding="utf-8") as f:
        return [json.loads(x) for x in f][-1]


# ------------------------------------------------------------------------------------------
# unit tests
# ------------------------------------------------------------------------------------------
def test_deps():
    assert fact_deps_v5("loc:major", {"kind": "loc"}) == {"catalog"}
    assert fact_deps_v5("schema:student", {"kind": "schema"}) == {"table:student", "data:student"}
    assert fact_deps_v5("schema:student", {"kind": "schema"}, rich=False) == {"table:student"}
    assert affected_v5({"data:student"}, {"col:student.gender"})
    assert affected_v5({"data:student"}, {"rows:student"})
    assert not affected_v5({"data:student"}, {"col:enrollment.grade"})
    assert affected_v5({"*"}, {"rows:enrollment"}) and not affected_v5({"*"}, set())
    assert affected_v5({"catalog"}, {"catalog"}) and not affected_v5({"catalog"}, {"rows:student"})
    assert affected_v5({"col:student.gender"}, {"rows:student"})
    assert is_pure_delete({"kind": "delete", "touched": ["rows:t"]})
    assert is_pure_delete({"sql": "DELETE FROM t WHERE x", "touched": ["rows:t"]})
    assert not is_pure_delete({"sql": "INSERT INTO t VALUES (1)", "touched": ["rows:t"]})
    assert not is_pure_delete({"kind": "delete", "touched": ["rows:t", "col:t.c"]})


def test_admission(tmp):
    p = os.path.join(tmp, "a.duckdb")
    make_db(p)
    be = DuckDBBackend(p, writable=True, threads=4)
    m = mem(tmp, "refresh", tag="_adm")
    task = {"db_id": "toy", "question_id": 1, "question": "q"}
    step = {"action": "describe_table", "arg": "student", "obs": "", "tool": {"error": None, "n_rows": 0,
                                                                             "truncated": False}}
    m.observe_step(task, step, {"backend": be})
    text = m._stores["toy"]["schema:student"]["text"]
    assert text == "student(id INTEGER e.g. '1', name VARCHAR e.g. 'Ann', gender VARCHAR e.g. 'F', " \
                   "major VARCHAR e.g. 'Physics')", text
    assert m._recompute("schema:student", m._stores["toy"]["schema:student"], be) == text
    # a binder error on a column of another table -> column-location fact (inherited from v5)
    err = be.execute("SELECT major FROM enrollment").error
    step = {"action": "run_sql", "arg": "SELECT major FROM enrollment", "obs": "Error: " + err,
            "tool": {"error": err, "n_rows": 0, "truncated": False}}
    m.observe_step(task, step, {"backend": be})
    loc = m._stores["toy"]["loc:major"]
    assert loc["text"] == "column major is in table(s) student", loc
    assert m._recompute("loc:major", loc, be) == loc["text"]


def test_policies(tmp):
    p = os.path.join(tmp, "p.duckdb")
    make_db(p)
    be = DuckDBBackend(p, writable=True)
    m0 = mem(tmp, "refresh", tag="_tmp")
    base = dict(seed(m0, be))
    be.apply_change("UPDATE student SET gender = CASE gender WHEN 'F' THEN 'Female' ELSE 'Male' END")
    ch = {"id": "c1", "touched": ["col:student.gender"]}

    m = mem(tmp, "none"); seed(m, be); m.on_change("toy", ch, be)
    assert m._stores["toy"]["values:student.gender"]["text"] == "student.gender values: M, F"

    m = mem(tmp, "flush"); seed(m, be); m.on_change("toy", ch, be)
    assert m._stores["toy"] == {}

    m = mem(tmp, "invalidate"); seed(m, be); m.on_change("toy", ch, be)
    s = m._stores["toy"]
    # the values fact, the rich schema fact (its examples), the join (its column? no: gender
    # is not a join column) and the echo are affected
    assert set(base) - set(s) == {"values:student.gender", "schema:student", "echo:0"}, set(base) - set(s)

    m = mem(tmp, "refresh"); seed(m, be); m.on_change("toy", ch, be)
    s = m._stores["toy"]
    assert s["values:student.gender"]["text"] == "student.gender values: Female, Male", s["values:student.gender"]
    assert "gender VARCHAR e.g. 'Female'" in s["schema:student"]["text"], s["schema:student"]
    assert "echo:0" not in s
    assert [f for f in base if f in s] == list(s), "refresh must keep fact positions"

    # rename major -> field: loc fact dropped (no table has 'major'), schema refreshed
    be.apply_change("ALTER TABLE student RENAME COLUMN major TO field")
    m = mem(tmp, "refresh"); seed(m, be)
    m.on_change("toy", {"id": "c2", "touched": ["catalog", "table:student", "col:student.major"]}, be)
    s = m._stores["toy"]
    assert "loc:major" not in s and "values:student.major" not in s
    assert "field VARCHAR e.g. 'Physics'" in s["schema:student"]["text"]
    assert s["join:enrollment.student_id = student.id"]["text"].startswith("join")  # still a key join

    # refresh re-verifies joins with the key-join check: a duplicate student id makes the join
    # non-key (neither side unique); the one-row test of the v4 maintained memory still passes
    be.apply_change("INSERT INTO student VALUES (1, 'Dup', 'Male', 'Art')")
    ch3 = {"id": "c3", "touched": ["rows:student"]}
    m = mem(tmp, "refresh"); seed(m, be); m.on_change("toy", ch3, be)
    assert "join:enrollment.student_id = student.id" not in m._stores["toy"]
    v4 = MaintainedMemory(os.path.join(tmp, "mem_v4"), os.path.join(tmp, "log_v4.jsonl"), policy="refresh",
                          budget_chars=4000)
    v4._stores["toy"] = {"join:enrollment.student_id = student.id": dict(base["join:enrollment.student_id = student.id"])}
    v4.on_change("toy", ch3, be)
    assert "join:enrollment.student_id = student.id" in v4._stores["toy"]
    rec = last_log(tmp)
    assert rec["change_id"] == "c3" and "join:enrollment.student_id = student.id" in rec["dropped"]


def test_granularity(tmp):
    p = os.path.join(tmp, "g.duckdb")
    make_db(p)
    be = DuckDBBackend(p, writable=True)
    be.apply_change("UPDATE enrollment SET grade = 'A+' WHERE grade = 'A'")
    ch = {"id": "g1", "touched": ["col:enrollment.grade"]}
    m = mem(tmp, "invalidate", tag="_gc"); seed(m, be); m.on_change("toy", ch, be)
    assert "join:enrollment.student_id = student.id" in m._stores["toy"]
    m = mem(tmp, "invalidate", tag="_gt", granularity="table"); seed(m, be); m.on_change("toy", ch, be)
    assert "join:enrollment.student_id = student.id" not in m._stores["toy"]


def big_db(path):
    con = duckdb.connect(path)
    con.execute("CREATE TABLE big AS SELECT i AS id, 'v' || (i * 7919 % 300)::VARCHAR AS code, "
                "(i % 50)::VARCHAR AS grp, CASE WHEN i % 3 = 0 THEN NULL ELSE 'x' || i::VARCHAR END AS note "
                "FROM range(200000) t(i)")
    con.close()


def test_determinism(tmp):
    """Refreshing with no data change rewrites nothing, also under DuckDB threads > 1."""
    p = os.path.join(tmp, "d.duckdb")
    big_db(p)
    be = DuckDBBackend(p, writable=True, threads=4)
    noop = {"id": "noop", "sql": "DELETE FROM big WHERE false", "kind": "delete", "touched": ["rows:big"]}
    for cls, tag in ((MaintainedMemoryV5, "_det5"), (MaintainedMemory, "_det4")):
        m = cls(os.path.join(tmp, "mem" + tag), os.path.join(tmp, f"log{tag}.jsonl"), policy="refresh",
                budget_chars=8000)
        st = m._store("toy")
        # as the agent writes them: its own (unordered) listing; a complete one and a truncated one
        st["values:big.grp"] = {"kind": "values", "text": "big.grp values: " +
                                ", ".join(str(x) for x in reversed(range(50))) + " ...", "keys": []}
        st["values:big.code"] = {"kind": "values", "text": "big.code values: v5, v1, v3 ...", "keys": []}
        st["schema:big"] = {"kind": "schema", "text": "big(id BIGINT)", "keys": []}
        m.on_change("toy", noop, be)  # first refresh may normalize agent-written text, once
        snap = {k: v["text"] for k, v in st.items()}
        for i in range(3):
            be.apply_change("DELETE FROM big WHERE false")
            m.on_change("toy", noop, be)
            rec = last_log(tmp, tag)
            assert rec["n_refreshed"] == 0 and rec["n_dropped"] == 0, (cls.__name__, i, rec)
            assert {k: v["text"] for k, v in st.items()} == snap
        # and the queries themselves: 10 runs, one text
        for fid in list(st):
            outs = {m._recompute(fid, st[fid], be) for _ in range(10)}
            assert len(outs) == 1, (cls.__name__, fid, outs)
    # a complete values list in another order is not rewritten (same set)
    m = MaintainedMemoryV5(os.path.join(tmp, "mem_set"), os.path.join(tmp, "log_set.jsonl"), policy="refresh")
    st = m._store("toy")
    st["values:big.grp"] = {"kind": "values", "text": "big.grp values: 3, 1, 2", "keys": []}
    m.max_values = 100
    be.apply_change("DELETE FROM big WHERE CAST(grp AS INTEGER) > 3")
    m.on_change("toy", {"id": "d", "kind": "delete", "touched": ["rows:big"]}, be)
    assert st["values:big.grp"]["text"] == "big.grp values: 0, 1, 2, 3"  # value 0 is new to the list
    m.on_change("toy", noop, be)
    assert last_log(tmp, "_set")["n_refreshed"] == 0


def test_delta(tmp):
    p = os.path.join(tmp, "dl.duckdb")
    make_db(p)
    be = DuckDBBackend(p, writable=True)
    # delete Ann (F, Physics): F and Physics remain -> both values facts are spared
    be.apply_change("DELETE FROM student WHERE name = 'Ann'")
    ch = {"id": "d1", "kind": "delete", "sql": "DELETE FROM student WHERE name = 'Ann'", "touched": ["rows:student"]}
    m = mem(tmp, "invalidate", tag="_d1", delta=True); seed(m, be); m.on_change("toy", ch, be)
    rec = last_log(tmp, "_d1")
    assert sorted(rec["delta_spared"]) == ["values:student.gender", "values:student.major"], rec
    assert "values:student.gender" in m._stores["toy"] and "schema:student" not in m._stores["toy"]
    m = mem(tmp, "invalidate", tag="_d0"); seed(m, be); m.on_change("toy", ch, be)
    assert "values:student.gender" not in m._stores["toy"], "without delta keys the fact is invalidated"
    # delete Bob, the only History student -> major fact not spared, refresh rewrites it
    be.apply_change("DELETE FROM student WHERE name = 'Bob'")
    ch = {"id": "d2", "kind": "delete", "touched": ["rows:student"]}
    m = mem(tmp, "refresh", tag="_d2", delta=True); seed(m, be); m.on_change("toy", ch, be)
    rec = last_log(tmp, "_d2")
    assert rec["delta_spared"] == ["values:student.gender"], rec  # Cy (M) and Di (F) remain
    s = m._stores["toy"]
    assert s["values:student.major"]["text"] == "student.major values: Physics"
    # not a pure delete (an insert) -> never spared
    be.apply_change("INSERT INTO student VALUES (9, 'Ed', 'M', 'Art')")
    m = mem(tmp, "refresh", tag="_d3", delta=True); seed(m, be)
    m.on_change("toy", {"id": "i1", "sql": "INSERT INTO student VALUES (9, 'Ed', 'M', 'Art')",
                        "touched": ["rows:student"]}, be)
    assert last_log(tmp, "_d3")["delta_spared"] == []


def test_layout(tmp):
    p = os.path.join(tmp, "l.duckdb")
    make_db(p)
    be = DuckDBBackend(p, writable=True)
    m = mem(tmp, "refresh", layout="grouped", tag="_lg", echo_chars=1000)
    seed(m, be)
    lines = [ln for ln in block(m).splitlines() if ln.startswith(("- ", "[earlier"))]
    kinds = [("tables" if ln.startswith("- Tables") else "loc" if "is in table(s)" in ln else
              "failure" if ln.startswith("- no ") else "join" if ln.startswith("- join") else
              "values" if " values: " in ln else "echo" if ln.startswith("[earlier") else "schema") for ln in lines]
    assert kinds == ["tables", "loc", "failure", "join", "schema", "values", "values", "echo"], kinds
    before = block(m)
    be.apply_change("UPDATE student SET major = 'Physics' WHERE major = 'History'")
    m.on_change("toy", {"id": "l1", "touched": ["col:student.major"]}, be)
    after = block(m)
    i = 0
    while i < min(len(before), len(after)) and before[i] == after[i]:
        i += 1
    # the rich schema fact (examples of student) and later blocks may change, nothing before it
    assert before.index("- student(") <= i, (i, before.index("- student("))
    m2 = mem(tmp, "refresh", tag="_la")  # echo off by default: no echo line in the block
    seed(m2, be)
    assert "[earlier work" not in block(m2)


# ------------------------------------------------------------------------------------------
# end-to-end with MockLLM and a change stream
# ------------------------------------------------------------------------------------------
CHANGES = [
    {"id": "school:rename:student.major", "db_id": "school", "before_qid": 4, "kind": "rename",
     "table": "student", "column": "major", "sql": "ALTER TABLE student RENAME COLUMN major TO field",
     "touched": ["catalog", "table:student", "col:student.major"],
     "gold_overrides": {"4": "SELECT DISTINCT s.field FROM student s JOIN enrollment e ON s.student_id = e.student_id "
                             "JOIN course c ON e.course_id = c.course_id WHERE c.title = 'Genetics'"}},
    {"id": "shop:recode:customers.state", "db_id": "shop", "before_qid": 10, "kind": "recode",
     "table": "customers", "column": "state",
     "sql": "UPDATE customers SET state = CASE WHEN state = 'IL' THEN 'Illinois' ELSE state END",
     "touched": ["col:customers.state"],
     "gold_overrides": {"10": "SELECT AVG(o.amount) FROM orders o JOIN customers c ON o.cust_id = c.cust_id "
                              "WHERE c.state = 'Illinois'"}},
    {"id": "shop:delete:orders", "db_id": "shop", "before_qid": 11, "kind": "delete", "table": "orders",
     "column": None, "sql": "DELETE FROM orders WHERE order_id % 20 = 3", "touched": ["rows:orders"]},
]


def setup_data(tmp):
    bird, data = os.path.join(tmp, "bird"), os.path.join(tmp, "data")
    subprocess.run([sys.executable, os.path.join(ROOT, "tests", "make_toy_bird.py"), bird], check=True,
                   capture_output=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "prepare_bird.py"), "--bird-dir", bird,
                    "--out-dir", data], check=True, capture_output=True)
    with open(os.path.join(data, "changes.json"), "w", encoding="utf-8") as f:
        json.dump(CHANGES, f)
    return data


def run(data, out, policy, extra=()):
    run_agent.main(["--tasks", os.path.join(data, "tasks.json"), "--db-dir", os.path.join(data, "duckdb"),
                    "--out", out, "--llm", "mock", "--mechanisms", "maintained_memory_v5", "--workers", "2",
                    "--db-threads", "2", "--change-stream", os.path.join(data, "changes.json"),
                    "--maintain-policy", policy, *extra])
    with open(os.path.join(out, "trajectories.jsonl"), encoding="utf-8") as f:
        recs = {int(r["question_id"]): r for r in map(json.loads, f)}
    with open(os.path.join(out, "maintain_log.jsonl"), encoding="utf-8") as f:
        log = [json.loads(x) for x in f]
    return recs, log


def test_e2e(tmp):
    data = setup_data(tmp)
    res = {}
    for pol, delta in (("none", False), ("refresh", False), ("refresh", True), ("invalidate", True)):
        OVERRIDES.clear()
        OVERRIDES["maintain_delta"] = delta
        recs, log = run(data, os.path.join(tmp, f"run_{pol}_{int(delta)}"), pol)
        # q4: the mock keeps submitting the pre-rename gold (column 'major'), which now fails
        assert len(recs) == 12 and all(r["status"] == "submitted" for q, r in recs.items() if q != 4)
        assert sorted(c for r in recs.values() for c in r.get("changes_applied", [])) == sorted(c["id"] for c in CHANGES)
        assert len(log) == 3 and all(x["policy"] == pol for x in log)
        assert all(isinstance(r.get("online_score"), dict) for r in recs.values())
        res[(pol, delta)] = (recs, log)
    stale = res[("none", False)][0][10].get("memory_prefix") or ""
    fresh = res[("refresh", False)][0][10].get("memory_prefix") or ""
    assert "customers.state values" in stale and "Illinois" not in stale, stale[-400:]
    assert "Illinois" in fresh, fresh[-400:]
    assert "e.g. " in fresh, "rich schema facts (example values) in the block"
    r5 = res[("refresh", False)][0][5].get("memory_prefix") or ""
    line = next((ln for ln in r5.splitlines() if "student(" in ln), "")
    assert "field" in line and "major" not in line, line
    # the delete before q11 leaves every status value in place: delta keys spare that fact
    d_log = {x["change_id"]: x for x in res[("refresh", True)][1]}["shop:delete:orders"]
    n_log = {x["change_id"]: x for x in res[("refresh", False)][1]}["shop:delete:orders"]
    assert "values:orders.status" in d_log["delta_spared"], d_log
    assert d_log["n_affected"] + d_log["n_delta_spared"] == n_log["n_affected"], (d_log, n_log)
    assert n_log["n_refreshed"] == 0 or "values:orders.status" not in n_log["refreshed"], n_log
    i_log = {x["change_id"]: x for x in res[("invalidate", True)][1]}["shop:delete:orders"]
    assert "values:orders.status" in i_log["delta_spared"] and "values:orders.status" not in i_log["dropped"]
    q11 = res[("invalidate", True)][0][11].get("memory_prefix") or ""
    assert "orders.status values" in q11, q11[-400:]


if __name__ == "__main__":
    tmp = tempfile.mkdtemp()
    try:
        test_deps()
        print("ok deps")
        test_admission(tmp)
        print("ok admission")
        test_policies(tmp)
        print("ok policies")
        test_granularity(tmp)
        print("ok granularity")
        test_determinism(tmp)
        print("ok determinism (threads=4)")
        test_delta(tmp)
        print("ok delta keys")
        test_layout(tmp)
        print("ok layout")
        test_e2e(tmp)
        print("ok mock run with a change stream")
        print("all maintained-memory-v5 tests passed")
    finally:
        run_agent.build_mechanisms = _ORIG_BUILD
        shutil.rmtree(tmp, ignore_errors=True)
