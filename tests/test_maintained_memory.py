#!/usr/bin/env python3
"""Unit tests for rr/maintained_memory.py and the writable DuckDB backend.
Run: python tests/test_maintained_memory.py   (needs duckdb; no LLM, no GPU)."""
import json
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import duckdb  # noqa: E402

from rr.db import DuckDBBackend  # noqa: E402
from rr.maintained_memory import MaintainedMemory, affected, fact_deps  # noqa: E402


def make_db(path):
    con = duckdb.connect(path)
    con.execute("CREATE TABLE student(id INTEGER, name VARCHAR, gender VARCHAR, major VARCHAR)")
    con.execute("INSERT INTO student VALUES (1,'Ann','F','Physics'),(2,'Bob','M','History'),(3,'Cy','M','Physics')")
    con.execute("CREATE TABLE enrollment(student_id INTEGER, course_id INTEGER, grade VARCHAR)")
    con.execute("INSERT INTO enrollment VALUES (1,10,'A'),(2,10,'B'),(3,11,'A')")
    con.close()


def facts():
    """A store as DBMemory writes it (learned order)."""
    return {
        "tables": {"kind": "tables", "text": "Tables: enrollment, student", "keys": []},
        "values:student.gender": {"kind": "values", "text": "student.gender values: F, M", "keys": []},
        "schema:student": {"kind": "schema", "text": "student(id INTEGER, name VARCHAR, gender VARCHAR, major VARCHAR)", "keys": []},
        "join:enrollment.student_id = student.id": {"kind": "join", "text": "join enrollment.student_id = student.id", "keys": []},
        "failure:email": {"kind": "failure", "text": "no column named 'email' exists in this database", "keys": []},
        "schema:enrollment": {"kind": "schema", "text": "enrollment(student_id INTEGER, course_id INTEGER, grade VARCHAR)", "keys": []},
        "values:enrollment.grade": {"kind": "values", "text": "enrollment.grade values: A, B", "keys": []},
    }


def mem(tmp, policy, layout="append"):
    m = MaintainedMemory(os.path.join(tmp, f"mem_{policy}_{layout}"), os.path.join(tmp, "log.jsonl"),
                         policy=policy, layout=layout, budget_chars=4000)
    m._stores["toy"] = json.loads(json.dumps(facts()))
    return m


def block(m):
    st = {}
    m.task_context({"db_id": "toy", "question": "q", "question_id": 0}, st)
    return st.get("memory_prefix", "")


def test_deps():
    assert fact_deps("values:student.gender", {"kind": "values"}) == {"col:student.gender", "table:student"}
    assert fact_deps("join:enrollment.student_id = student.id", {"kind": "join"}) == {
        "col:enrollment.student_id", "table:enrollment", "col:student.id", "table:student"}
    assert affected({"col:student.gender"}, {"col:student.gender"})
    assert affected({"col:student.gender"}, {"rows:student"})
    assert affected({"col:student.gender"}, {"table:student"})
    assert not affected({"col:student.gender"}, {"col:student.major"})
    assert not affected({"table:student"}, {"rows:student"})  # row changes leave the schema alone
    assert affected({"catalog"}, {"catalog"}) and not affected({"catalog"}, {"rows:student"})


def test_backend_guard(tmp):
    p = os.path.join(tmp, "g.duckdb")
    make_db(p)
    be = DuckDBBackend(p, writable=True)
    r = be.execute("INSERT INTO student VALUES (9,'X','F','Art')")
    assert r.error and "read-only" in r.error, r.error
    r = be.execute("DROP TABLE student")
    assert r.error, "DDL must be refused"
    assert not be.execute("SELECT count(*) FROM student").error
    assert be.columns("student")[-1][0] == "major"
    be.apply_change("ALTER TABLE student ADD COLUMN email VARCHAR")
    assert be.columns("student")[-1][0] == "email", "catalog cache must be dropped after a change"
    ro = os.path.join(tmp, "ro.duckdb")
    make_db(ro)
    try:
        DuckDBBackend(ro).apply_change("SELECT 1")
        raise AssertionError("read-only backend accepted a change")
    except RuntimeError:
        pass


def test_policies(tmp):
    p = os.path.join(tmp, "p.duckdb")
    make_db(p)
    be = DuckDBBackend(p, writable=True)
    # data change: recode gender values
    be.apply_change("UPDATE student SET gender = CASE gender WHEN 'F' THEN 'Female' ELSE 'Male' END")
    ch = {"id": "c1", "touched": ["col:student.gender"]}

    m = mem(tmp, "none"); m.on_change("toy", ch, be)
    assert m._stores["toy"]["values:student.gender"]["text"] == "student.gender values: F, M"

    m = mem(tmp, "flush"); m.on_change("toy", ch, be)
    assert m._stores["toy"] == {}

    m = mem(tmp, "invalidate"); m.on_change("toy", ch, be)
    s = m._stores["toy"]
    assert "values:student.gender" not in s and len(s) == len(facts()) - 1

    m = mem(tmp, "refresh"); m.on_change("toy", ch, be)
    s = m._stores["toy"]
    assert s["values:student.gender"]["text"] in ("student.gender values: Female, Male",
                                                  "student.gender values: Male, Female"), s["values:student.gender"]
    assert list(s) == list(facts()), "refresh must keep fact positions"

    # schema change: a column named email now exists -> the failure fact is false; schema refreshes
    be.apply_change("ALTER TABLE student ADD COLUMN email VARCHAR")
    m = mem(tmp, "refresh")
    m.on_change("toy", {"id": "c2", "touched": ["catalog", "table:student"]}, be)
    s = m._stores["toy"]
    assert "failure:email" not in s
    assert s["schema:student"]["text"].endswith("email VARCHAR)")
    assert s["join:enrollment.student_id = student.id"]["text"].startswith("join")  # still true

    # rename a joined column: the join fact must be dropped, schema refreshed
    be.apply_change("ALTER TABLE student RENAME COLUMN id TO student_id")
    m = mem(tmp, "refresh")
    m.on_change("toy", {"id": "c3", "touched": ["catalog", "table:student", "col:student.id"]}, be)
    s = m._stores["toy"]
    assert "join:enrollment.student_id = student.id" not in s
    assert s["schema:student"]["text"].startswith("student(student_id INTEGER")
    log = [json.loads(x) for x in open(os.path.join(tmp, "log.jsonl"), encoding="utf-8")]
    assert log[-1]["change_id"] == "c3" and log[-1]["n_dropped"] >= 1


def test_layout(tmp):
    p = os.path.join(tmp, "l.duckdb")
    make_db(p)
    be = DuckDBBackend(p, writable=True)
    m = mem(tmp, "refresh", layout="grouped")
    before = block(m)
    lines = [ln for ln in before.splitlines() if ln.startswith("- ")]
    kinds = [("values" in ln and "values:" in ln) for ln in lines]
    assert kinds[-2:] == [True, True] and not any(kinds[:-2]), lines  # values last
    be.apply_change("UPDATE enrollment SET grade = 'A+' WHERE grade = 'A'")
    m.on_change("toy", {"id": "c4", "touched": ["col:enrollment.grade"]}, be)
    after = block(m)
    i = 0
    while i < min(len(before), len(after)) and before[i] == after[i]:
        i += 1
    # the block is unchanged up to the changed values fact (the cached prefix survives)
    assert before.index("enrollment.grade values") <= i, (i, before.index("enrollment.grade values"))
    m2 = mem(tmp, "refresh", layout="append")
    b2 = block(m2)
    be.apply_change("UPDATE student SET gender = 'X' WHERE gender = 'F'")
    m2.on_change("toy", {"id": "c5", "touched": ["col:student.gender"]}, be)
    a2 = block(m2)
    j = 0
    while j < min(len(b2), len(a2)) and b2[j] == a2[j]:
        j += 1
    assert j < i, "in learned order an early values fact breaks the block earlier"


if __name__ == "__main__":
    tmp = tempfile.mkdtemp()
    try:
        test_deps()
        test_backend_guard(tmp)
        test_policies(tmp)
        test_layout(tmp)
        print("all maintained-memory tests passed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
