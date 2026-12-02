#!/usr/bin/env python3
"""Tests for rr/txn_memory.py (transactional reasoning memory) and
scripts/run_concurrent_txn.py / scripts/make_concurrent_change_stream.py.
Run: python tests/test_txn_memory.py   (needs duckdb + sqlglot; MockLLM, no GPU).

Toy data: one DuckDB database 'school' (student, course, enrollment) built here, 16 questions,
and a change stream made by scripts/make_concurrent_change_stream.py (recode / rename / delete,
gold rewritten for every question at every version). Threads + a concurrent change applier.
"""
import json
import os
import random
import shutil
import sys
import tempfile
import threading
import time

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import duckdb  # noqa: E402

from rr.db import qident  # noqa: E402
from rr.txn_memory import (Oracle, RestartQuestion, SnapshotBackend, TxnMemory, TxnSession,  # noqa: E402
                           VersionCoordinator, lineage)
from rr.tools import ToolResult  # noqa: E402

DB = "school"
RECODE_GENDER = {"id": "g", "db_id": DB, "kind": "recode", "touched": ["col:student.gender"],
                 "sql": "UPDATE student SET gender = lower(gender)"}
DELETE_ENR = {"id": "d", "db_id": DB, "kind": "delete", "touched": ["rows:enrollment"],
              "sql": "DELETE FROM enrollment WHERE rowid % 20 = 3"}
RENAME_DEPT = {"id": "r", "db_id": DB, "kind": "rename", "touched": ["catalog", "table:course", "col:course.dept"],
               "sql": "ALTER TABLE course RENAME COLUMN dept TO course_dept"}
RECODE_GRADE = {"id": "a", "db_id": DB, "kind": "recode", "touched": ["col:enrollment.grade"],
                "sql": "UPDATE enrollment SET grade = lower(grade)"}
STREAM = [RECODE_GENDER, DELETE_ENR, RENAME_DEPT, RECODE_GRADE]

QUESTIONS = [
    ("How many students are female?", "SELECT COUNT(*) FROM student WHERE gender = 'F'"),
    ("How many male students major in Physics?",
     "SELECT COUNT(*) FROM student WHERE gender = 'M' AND major = 'Physics'"),
    ("List the titles of courses in the CS department.", "SELECT title FROM course WHERE dept = 'CS'"),
    ("How many enrollments have grade A?", "SELECT COUNT(*) FROM enrollment WHERE grade = 'A'"),
    ("Names of students enrolled in Databases.",
     "SELECT s.name FROM student AS s JOIN enrollment AS e ON e.student_id = s.student_id "
     "JOIN course AS c ON c.course_id = e.course_id WHERE c.title = 'Databases'"),
    ("Average credits of BIO courses.", "SELECT AVG(credits) FROM course WHERE dept = 'BIO'"),
    ("How many students enrolled in 2021?", "SELECT COUNT(*) FROM student WHERE enroll_year = 2021"),
    ("How many female students got an A?",
     "SELECT COUNT(*) FROM student AS s JOIN enrollment AS e ON e.student_id = s.student_id "
     "WHERE s.gender = 'F' AND e.grade = 'A'"),
    ("How many students major in History?", "SELECT COUNT(*) FROM student WHERE major = 'History'"),
    ("How many enrollments are in the Fall 2023 term?", "SELECT COUNT(*) FROM enrollment WHERE term = 'Fall 2023'"),
    ("How many distinct majors are there?", "SELECT COUNT(DISTINCT major) FROM student"),
    ("How many grade D enrollments are in Genetics?",
     "SELECT COUNT(*) FROM enrollment AS e JOIN course AS c ON c.course_id = e.course_id "
     "WHERE c.title = 'Genetics' AND e.grade = 'D'"),
    ("How many enrollments are in CS courses?",
     "SELECT COUNT(*) FROM enrollment AS e JOIN course AS c ON c.course_id = e.course_id WHERE c.dept = 'CS'"),
    ("How many male students enrolled in 2024?",
     "SELECT COUNT(*) FROM student WHERE gender = 'M' AND enroll_year = 2024"),
    ("How many courses have 4 credits?", "SELECT COUNT(*) FROM course WHERE credits = 4"),
    ("How many female students major in Biology?",
     "SELECT COUNT(*) FROM student WHERE gender = 'F' AND major = 'Biology'"),
]


def make_db(path):
    rng = random.Random(7)
    con = duckdb.connect(path)
    con.execute("CREATE TABLE student(student_id INTEGER, name VARCHAR, gender VARCHAR, major VARCHAR, "
                "enroll_year INTEGER)")
    majors = ["Physics", "History", "Computer Science", "Biology"]
    con.executemany("INSERT INTO student VALUES (?,?,?,?,?)",
                    [(i, f"Student {i}", rng.choice("MF"), rng.choice(majors), rng.randint(2019, 2024))
                     for i in range(1, 121)])
    con.execute("CREATE TABLE course(course_id INTEGER, title VARCHAR, dept VARCHAR, credits INTEGER)")
    con.executemany("INSERT INTO course VALUES (?,?,?,?)",
                    [(1, "Databases", "CS", 4), (2, "Operating Systems", "CS", 4), (3, "Genetics", "BIO", 3),
                     (4, "World History", "HIST", 3), (5, "Quantum Mechanics", "PHYS", 4)])
    con.execute("CREATE TABLE enrollment(student_id INTEGER, course_id INTEGER, grade VARCHAR, term VARCHAR)")
    rows = []
    for s in range(1, 121):
        for c in rng.sample(range(1, 6), 2):
            rows.append((s, c, rng.choice("ABCD"), rng.choice(["Fall 2023", "Spring 2024"])))
    con.executemany("INSERT INTO enrollment VALUES (?,?,?,?)", rows)
    con.close()


def setup(tmp):
    d = os.path.join(tmp, "duckdb")
    os.makedirs(d, exist_ok=True)
    make_db(os.path.join(d, f"{DB}.duckdb"))
    tasks = [{"question_id": i, "db_id": DB, "question": q, "evidence": "", "SQL": g, "gold_sql": g,
              "difficulty": "simple", "split": "heldout"} for i, (q, g) in enumerate(QUESTIONS)]
    tp = os.path.join(tmp, "tasks.json")
    with open(tp, "w", encoding="utf-8") as f:
        json.dump(tasks, f)
    return d, tp, tasks


def coord_for(tmp, tag, mode="copy", keep=False):
    return VersionCoordinator(DB, os.path.join(tmp, "duckdb", f"{DB}.duckdb"), os.path.join(tmp, "work", tag),
                              mode=mode, keep_snapshots=keep, log_path=os.path.join(tmp, f"{tag}_log.jsonl"))


def gender_vals(be):
    return sorted(r[0] for r in be.execute("SELECT DISTINCT gender FROM student").rows)


# ------------------------------------------------------------------------------------------
def test_duckdb_semantics(tmp):
    """The two DuckDB facts behind the snapshot design: BEGIN does not fix the snapshot (a
    catalog read does), and any error aborts the transaction."""
    p = os.path.join(tmp, "sem.duckdb")
    con = duckdb.connect(p)
    con.execute("CREATE TABLE s(x INTEGER)")
    con.execute("INSERT INTO s VALUES (1)")
    r = con.cursor()
    r.execute("BEGIN TRANSACTION")
    r.execute("SELECT 1").fetchall()
    con.execute("UPDATE s SET x = 2")
    assert r.execute("SELECT x FROM s").fetchall() == [(2,)], "SELECT 1 should not pin the snapshot"
    r.execute("ROLLBACK")
    r.execute("BEGIN TRANSACTION")
    r.execute("SELECT count(*) FROM duckdb_tables()").fetchall()
    con.execute("UPDATE s SET x = 3")
    assert r.execute("SELECT x FROM s").fetchall() == [(2,)], "a catalog read pins the snapshot"
    try:
        r.execute("SELECT nope FROM s")
    except Exception:  # noqa: BLE001
        pass
    try:
        r.execute("SELECT x FROM s").fetchall()
        raise AssertionError("expected an aborted transaction")
    except duckdb.Error as e:
        assert "aborted" in str(e).lower(), e
    con.close()


def test_copy_snapshots(tmp):
    c = coord_for(tmp, "copy")
    a, b = SnapshotBackend(c, "snapshot"), SnapshotBackend(c, "snapshot")
    a.begin()
    assert a.version == 0 and gender_vals(a) == ["F", "M"]
    c.apply(RECODE_GENDER)
    assert c.head == 1 and gender_vals(a) == ["F", "M"], "pinned reader must keep v0"
    b.begin()
    assert b.version == 1 and gender_vals(b) == ["f", "m"]
    c.apply(RENAME_DEPT)
    assert "dept" in [x for x, _ in a.columns("course")] and "course_dept" not in [x for x, _ in b.columns("course")]
    assert not b.execute("SELECT dept FROM course").error, "b is still on v1 (before the rename)"
    b.begin()
    assert b.version == 2 and b.execute("SELECT dept FROM course").error
    # v1 is unpinned and not the head: vacuumed; v0 is the original file and is kept
    assert 1 not in c.paths and c.gc_removed == 1 and 0 in c.paths
    # writes are impossible on a snapshot
    assert a.execute("DELETE FROM student").error
    # read_committed follows the head
    rc = SnapshotBackend(c, "read_committed")
    rc.begin()
    c.apply(RECODE_GRADE)
    assert rc.execute("SELECT 1").rows and rc.version == 3
    for x in (a, b, rc):
        x.release()
    c.close()


def test_txn_mode(tmp):
    c = coord_for(tmp, "txn", mode="txn")
    a = SnapshotBackend(c, "snapshot")
    a.begin()
    c.apply(RECODE_GENDER)
    assert gender_vals(a) == ["F", "M"] and a.version == 0, "transaction snapshot"
    assert a.execute("SELECT no_such_col FROM student").error
    assert a.lost == 1 and a.version == 1 and gender_vals(a) == ["f", "m"], "abort -> moved to head"
    assert a.execute("UPDATE student SET gender = 'x'").error  # read-only check
    a.release()
    c.close()


def _values_fact(be, t, c):
    r = be.execute(f"SELECT DISTINCT {qident(c)} FROM {qident(t)} ORDER BY 1 LIMIT 13")
    vals = [str(x[0]) for x in r.rows[:12]]
    return {"kind": "values", "text": f"{t}.{c} values: " + ", ".join(vals) + (" ..." if len(r.rows) > 12 else ""),
            "keys": []}


def test_mvcc_store(tmp):
    c = coord_for(tmp, "mvcc", keep=True)
    m = TxnMemory(os.path.join(tmp, "mem_mvcc"), os.path.join(tmp, "mvcc_mem.jsonl"), policy="refresh")
    m.attach(c)
    a = SnapshotBackend(c, "snapshot")
    a.begin()
    g0 = m.publish(DB, "values:student.gender", _values_fact(a, "student", "gender"), 0)
    m.publish(DB, "values:enrollment.term", _values_fact(a, "enrollment", "term"), 0)
    assert g0["begin"] == 0 and g0["end"] is None
    assert m.publish(DB, "values:student.gender", _values_fact(a, "student", "gender"), 0) is None  # dup
    c.apply(RECODE_GENDER)                                    # v1: CDC refresh
    assert g0["end"] == 1 and m._mv(DB)["vers"][0] is g0
    at0 = {f["fid"]: f["text"] for f in m.visible(DB, 0)}
    at1 = {f["fid"]: f["text"] for f in m.visible(DB, 1)}
    assert at0["values:student.gender"].endswith("F, M") and at1["values:student.gender"].endswith("f, m")
    assert at0["values:enrollment.term"] == at1["values:enrollment.term"]
    # refresh with the same text keeps the version open (no prefix change)
    c.apply(DELETE_ENR)                                       # v2 touches rows:enrollment
    term = [f for f in m._mv(DB)["vers"] if f["fid"] == "values:enrollment.term"]
    assert len(term) == 1 and term[0]["end"] is None and m.stats["unchanged"] >= 1
    # late publication: a fact verified at v0 published at head v2; the recode at v1 touched it
    stale_f = {"kind": "values", "text": "student.gender values: F, M", "keys": []}
    m2 = TxnMemory(os.path.join(tmp, "mem_mvcc2"), os.path.join(tmp, "mvcc_mem2.jsonl"), policy="refresh")
    c2 = coord_for(tmp, "mvcc2", keep=True)
    m2.attach(c2)
    c2.apply(RECODE_GENDER)
    c2.apply(DELETE_ENR)
    rec = m2.publish(DB, "values:student.gender", stale_f, 0)
    assert rec["begin"] == 0 and rec["end"] == 1 and m2.stats["late_ended"] == 1 and m2.stats["catchup"] == 1
    assert [f["text"] for f in m2.visible(DB, 2)] == ["student.gender values: f, m"]
    # begin = snapshot: a fact verified at v2 is invisible to a reader at v0 ...
    m2.publish(DB, "values:enrollment.grade", {"kind": "values", "text": "enrollment.grade values: A, B, C, D",
                                               "keys": []}, 2)
    assert not [f for f in m2.visible(DB, 0) if f["fid"] == "values:enrollment.grade"]
    # ... unless extend_back: no change in (0, 2] touched enrollment.grade's keys? rows:enrollment at v2 did
    m3 = TxnMemory(os.path.join(tmp, "mem_mvcc3"), os.path.join(tmp, "mvcc_mem3.jsonl"), extend_back=True)
    m3.attach(c2)
    r3 = m3.publish(DB, "values:course.title", {"kind": "values", "text": "course.title values: Databases, "
                                                "Genetics, Operating Systems, Quantum Mechanics, World History",
                                                "keys": []}, 2)
    assert r3["begin"] == 0, r3
    r4 = m3.publish(DB, "values:enrollment.term", {"kind": "values", "text": "enrollment.term values: "
                                                   "Fall 2023, Spring 2024", "keys": []}, 2)
    assert r4["begin"] == 2, r4  # rows:enrollment touched at v2
    # invalidate ends, none never ends
    for pol, want_end in (("invalidate", 1), ("none", None)):
        cx = coord_for(tmp, f"pol_{pol}", keep=True)
        mx = TxnMemory(os.path.join(tmp, f"mem_{pol}"), os.path.join(tmp, f"{pol}.jsonl"), policy=pol)
        mx.attach(cx)
        fx = mx.publish(DB, "values:student.gender", {"kind": "values", "text": "student.gender values: F, M",
                                                      "keys": []}, 0)
        cx.apply(RECODE_GENDER)
        assert fx["end"] == want_end, (pol, fx)
        cx.close()
    a.release()
    c.close()
    c2.close()


def test_oracle_and_lineage(tmp):
    c = coord_for(tmp, "oracle", keep=True)
    a = SnapshotBackend(c, "snapshot")
    a.begin()
    o = Oracle("v5")
    f = {"kind": "values", "text": "student.gender values: F, M"}
    assert o.valid("values:student.gender", f, a)
    assert o.valid("values:student.gender", {"kind": "values", "text": "student.gender values: M, F"}, a)
    assert o.valid("values:student.gender", {"kind": "values", "text": "student.gender values: F"}, a)
    assert not Oracle("v5", complete_lists=True).valid("values:student.gender",
                                                       {"kind": "values", "text": "student.gender values: F"}, a)
    assert not o.valid("values:student.gender", {"kind": "values", "text": "student.gender values: F, X"}, a)
    assert o.valid("values:student.gender", {"kind": "values", "text": "student.gender values: F ..."}, a)
    # a value containing ', ' is split into tokens by the list format; the oracle re-segments it
    assert o.valid("values:student.name", {"kind": "values", "text": "student.name values: Student 1, Student 2"}, a)
    a.release()
    cv = coord_for(tmp, "oracle_comma", keep=True)
    cv.apply({"id": "c", "db_id": DB, "kind": "recode", "touched": ["col:student.name"],
              "sql": "UPDATE student SET name = 'Cho-Manno, Revolutionary' WHERE student_id = 1"})
    bv = SnapshotBackend(cv, "snapshot")
    bv.begin()
    txt = "student.name values: Cho-Manno, Revolutionary, Student 2"
    assert o.valid("values:student.name", {"kind": "values", "text": txt}, bv)
    assert not o.valid("values:student.name", {"kind": "values", "text": "student.name values: Cho-Manno, Student 2"}, bv)
    bv.release()
    cv.close()
    a.begin()
    j = {"kind": "join", "text": "join enrollment.student_id = student.student_id"}
    assert o.valid("join:enrollment.student_id = student.student_id", j, a)
    assert not o.valid("failure:dept", {"kind": "failure", "text": "no column named 'dept' exists in this database"}, a)
    c.apply(RECODE_GENDER)
    a.begin()
    assert not o.valid("values:student.gender", f, a)
    cons = [{"fid": "values:student.gender", "kind": "values", "text": "student.gender values: F, M"},
            {"fid": "values:enrollment.grade", "kind": "values", "text": "enrollment.grade values: A, B"},
            {"fid": "schema:course", "kind": "schema", "text": "course(...)"},
            {"fid": "join:enrollment.student_id = student.student_id", "kind": "join", "text": j["text"]}]
    got = {x["fid"] for x in lineage(cons, "SELECT COUNT(*) FROM student WHERE gender = 'F'")}
    assert got == {"values:student.gender"}, got
    got = {x["fid"] for x in lineage(cons, "SELECT * FROM course c JOIN enrollment e ON e.student_id = "
                                           "s.student_id JOIN student s ON 1=1 WHERE e.grade = 'C'")}
    assert got == {"schema:course", "join:enrollment.student_id = student.student_id"}, got
    a.release()
    c.close()


def _invariant_run(tmp, tag, policy, mode="copy", n_readers=4, n_writers=2, rounds=30):
    """Readers pin snapshots and check every fact they would be shown against the oracle on
    their snapshot; writers publish facts read from their own snapshots; the applier applies
    the stream concurrently. Returns (violations, checks)."""
    c = coord_for(tmp, tag, mode=mode)
    m = TxnMemory(os.path.join(tmp, f"mem_{tag}"), os.path.join(tmp, f"{tag}.jsonl"), policy=policy,
                  budget_chars=100000)
    m.attach(c)
    oracle = Oracle("v5")
    stop = threading.Event()
    viol, checks, errors = [], [0], []
    lock = threading.Lock()
    facts = [("student", "gender"), ("enrollment", "grade"), ("course", "dept"), ("enrollment", "term"),
             ("student", "major")]

    def writer(k):
        try:
            be = SnapshotBackend(c, "snapshot")
            rng = random.Random(k)
            while not stop.is_set():
                be.begin()
                t, col = rng.choice(facts)
                if be.execute(f"SELECT {qident(col)} FROM {qident(t)} LIMIT 1").error:
                    continue  # renamed at this version
                fid = f"values:{t}.{col}"
                fact = _values_fact(be, t, col)
                time.sleep(rng.random() * 0.01)  # verified at v, published a little later
                if oracle.valid(fid, fact, be):
                    m.publish(DB, fid, fact, be.version)
                sch = m._rich_schema(t, be)[0]
                m.publish(DB, f"schema:{t}", {"kind": "schema", "text": sch, "keys": []}, be.version)
            be.release()
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))

    def reader(k):
        try:
            be = SnapshotBackend(c, "snapshot")
            for _ in range(rounds):
                be.begin()
                st = {"backend": be}
                m.task_context({"db_id": DB, "question_id": k}, st)
                time.sleep(0.003)  # changes land while the 'question' is in flight
                for x in st.get("txn_consumed", []):
                    with lock:
                        checks[0] += 1
                    if not oracle.valid(x["fid"], x, be):
                        with lock:
                            viol.append((be.version, x["fid"], x["text"]))
            be.release()
        except Exception as e:  # noqa: BLE001
            errors.append(repr(e))

    def applier():
        for ch in STREAM:
            time.sleep(0.03)
            c.apply(ch)

    ws = [threading.Thread(target=writer, args=(k,)) for k in range(n_writers)]
    rs = [threading.Thread(target=reader, args=(k,)) for k in range(n_readers)]
    ap = threading.Thread(target=applier)
    for t in ws + rs + [ap]:
        t.start()
    ap.join()
    for t in rs:
        t.join()
    stop.set()
    for t in ws:
        t.join()
    c.close()
    assert not errors, errors
    return viol, checks[0], m.stats


def test_invariant_concurrent(tmp):
    for pol in ("refresh", "invalidate"):
        viol, n, stats = _invariant_run(tmp, f"inv_{pol}", pol)
        assert n > 0 and not viol, (pol, viol[:5], n)
        print(f"   invariant {pol}: {n} fact reads checked, 0 violations; stats {stats}")
    viol, n, stats = _invariant_run(tmp, "inv_none", "none")
    assert viol, "the checker must catch stale facts when versions never end (policy none)"
    print(f"   invariant none (negative control): {len(viol)} violations of {n} reads")


def test_session_policies(tmp):
    def scenario(policy, scope="injected", validate="keys", sql="SELECT COUNT(*) FROM student WHERE gender = 'F'"):
        tag = f"sess_{policy}_{scope}_{validate}"
        c = coord_for(tmp, tag, keep=True)
        m = TxnMemory(os.path.join(tmp, f"mem_{tag}"), os.path.join(tmp, f"{tag}.jsonl"))
        m.attach(c)
        be = SnapshotBackend(c, "snapshot")
        be.begin()
        m.publish(DB, "values:student.gender", _values_fact(be, "student", "gender"), 0)
        sess = TxnSession(submit_at="head", stale_policy=policy, scope=scope, validate=validate, memory=m,
                          oracle=Oracle("v5"))
        task = {"db_id": DB, "question_id": 1}
        st = {"backend": be, "steps": []}
        sess.task_context(task, st)
        m.task_context(task, st)
        assert [x["fid"] for x in st["txn_consumed"]] == ["values:student.gender"]
        c.apply(RECODE_GENDER)
        calls = []

        def call_next(a, x):
            calls.append(be.version)
            return be.execute(x) and ToolResult("Submitted.")

        return c, m, be, sess, task, st, calls, call_next, sql

    c, m, be, sess, task, st, calls, nxt, sql = scenario("ignore")
    sess.wrap_tool("submit", sql, nxt, task, st)
    assert calls == [1] and st["txn"]["validations"][0]["action"] == "accept_stale"
    c.close()
    c, m, be, sess, task, st, calls, nxt, sql = scenario("restart")
    try:
        sess.wrap_tool("submit", sql, nxt, task, st)
        raise AssertionError("expected a restart")
    except RestartQuestion as r:
        assert r.info["from"] == 0 and r.info["to"] == 1 and not calls
    c.close()
    c, m, be, sess, task, st, calls, nxt, sql = scenario("reverify")
    r = sess.wrap_tool("submit", sql, nxt, task, st)
    assert r.error and "now: student.gender values: f, m" in r.text and not calls, r.text
    assert be.version == 1 and st["txn_consumed"][0]["text"].endswith("f, m")
    sess.wrap_tool("submit", sql.replace("'F'", "'f'"), nxt, task, st)
    assert calls == [1]
    c.close()
    # scope 'used': the submitted SQL does not use the stale fact -> accepted without restart
    c, m, be, sess, task, st, calls, nxt, sql = scenario("restart", scope="used",
                                                         sql="SELECT COUNT(*) FROM course")
    sess.wrap_tool("submit", sql, nxt, task, st)
    assert calls == [1] and st["txn"]["validations"][0]["n_stale"] == 0
    c.close()
    # oracle validation (what the unversioned baselines can do: re-run the checks)
    c, m, be, sess, task, st, calls, nxt, sql = scenario("restart", validate="oracle")
    try:
        sess.wrap_tool("submit", sql, nxt, task, st)
        raise AssertionError("expected a restart")
    except RestartQuestion:
        pass
    c.close()


def test_change_stream_generator(tmp, d, tp):
    import make_concurrent_change_stream as mccs
    out = os.path.join(tmp, "changes.json")
    mccs.main(["--tasks", tp, "--db-dir", d, "--split", "all", "--period", "3", "--first", "2", "--out", out])
    chs = json.load(open(out, encoding="utf-8"))
    assert len(chs) >= 3, chs
    assert all("trigger_pos" in ch and ch["touched"] for ch in chs)
    # every question's gold runs at every version (cumulative overrides)
    c = coord_for(tmp, "gen", keep=True)
    tasks = json.load(open(tp, encoding="utf-8"))
    for v in range(len(chs) + 1):
        if v:
            c.apply(chs[v - 1])
        be = c.backend_at(v)
        for t in tasks:
            g = c.gold_at(t["question_id"], v, t["gold_sql"])
            assert not be.execute(g).error, (v, t["question_id"], g)
    c.close()
    return out


def test_no_change_control(tmp, d, tp):
    """Without changes the oracle must find no stale read in any memory (no false positives)."""
    import run_concurrent_txn as rct
    for mem in ("board", "maintained", "txn"):
        out = os.path.join(tmp, "runs_nochange", mem)
        rct.main(["--tasks", tp, "--db-dir", d, "--llm", "mock", "--agents", "4", "--memory", mem, "--out", out])
        s = json.load(open(os.path.join(out, "run_summary.json"), encoding="utf-8"))
        assert s["consumed_per_q"] > 0 and s["stale_reads"] == 0 and s["ex"] == 1.0, (mem, s)
    # false facts through the normal write path: rejected at the snapshot with verification on;
    # with it off they are admitted and the oracle counts every read of them as a violation
    for verify, want in (("on", False), ("off", True)):
        out = os.path.join(tmp, "runs_nochange", f"inject_{verify}")
        rct.main(["--tasks", tp, "--db-dir", d, "--llm", "mock", "--agents", "4", "--memory", "txn",
                  "--inject-false", "6", "--verify", verify, "--out", out])
        inj = [json.loads(x) for x in open(os.path.join(out, "injected.jsonl"), encoding="utf-8")]
        s = json.load(open(os.path.join(out, "run_summary.json"), encoding="utf-8"))
        assert inj and any(r["admitted"] for r in inj) == want, (verify, inj)
        assert (s["stale_reads"] > 0) == want, (verify, s)


def test_runner(tmp, d, tp, changes):
    import run_concurrent_txn as rct
    conds = {
        "none":        ["--memory", "none"],
        "board":       ["--memory", "board"],
        "maintained":  ["--memory", "maintained"],
        "txn_snap":    ["--memory", "txn"],
        "txn_head_ign": ["--memory", "txn", "--submit-at", "head", "--stale-policy", "ignore"],
        "txn_head_rst": ["--memory", "txn", "--submit-at", "head", "--stale-policy", "restart"],
        "txn_head_rev": ["--memory", "txn", "--submit-at", "head", "--stale-policy", "reverify"],
        "txn_duckdb":  ["--memory", "txn", "--snapshot-mode", "txn"],
    }
    rows = {}
    for name, extra in conds.items():
        out = os.path.join(tmp, "runs", name)
        rct.main(["--tasks", tp, "--db-dir", d, "--llm", "mock", "--agents", "4", "--mock-delay-s", "0.004",
                  "--change-stream", changes, "--change-delay-s", "0.01", "--out", out] + extra)
        s = json.load(open(os.path.join(out, "run_summary.json"), encoding="utf-8"))
        recs = [json.loads(x) for x in open(os.path.join(out, "trajectories.jsonl"), encoding="utf-8")]
        assert s["records"] == len(QUESTIONS) and s["harness_errors"] == 0, (name, s)
        assert all("online_score" in r and "txn" in r for r in recs)
        rows[name] = s
        if name in ("txn_snap", "txn_duckdb"):
            # with the final SQL on the snapshot, every consumed fact is valid there (the invariant);
            # txn_duckdb: a lost snapshot moves the agent, the facts can then be off-version
            if name == "txn_snap":
                assert s["invariant_violations"] == 0, s
            assert all(r["exec_version"] in (None, r["txn"]["snapshot"]) or r["txn"]["snapshots_lost"]
                       for r in recs)
        if name in ("txn_head_rst", "txn_head_rev"):
            # violations only where validation gave up (cap reached) and accepted a stale read
            capped = sum(1 for r in recs for v in r["txn"]["validations"] if v["action"] == "accept_stale")
            assert s["invariant_violations"] <= capped, (name, s, capped)
        applied = sum(x["changes_applied"] for x in s["per_db"].values())
        assert applied >= 1, (name, s["per_db"])
    keys = ["ex", "llm_s_per_q", "cache_hit_share", "consumed_per_q", "stale_reads", "invariant_violations",
            "restarts", "reverifies", "snapshots_lost", "q_exec_off_snapshot"]
    print("   " + "condition".ljust(14) + " ".join(k[:12].rjust(12) for k in keys))
    for name, s in rows.items():
        print("   " + name.ljust(14) + " ".join(str(s.get(k)).rjust(12) for k in keys))


if __name__ == "__main__":
    os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
    tmp = tempfile.mkdtemp(prefix="rr_txn_")
    try:
        d, tp, _ = setup(tmp)
        test_duckdb_semantics(tmp)
        print("ok duckdb transaction semantics (lazy snapshot, abort on error)")
        test_copy_snapshots(tmp)
        print("ok copy-mode snapshots (isolation, rename, vacuum, read_committed)")
        test_txn_mode(tmp)
        print("ok txn-mode snapshots (isolation, lost snapshot on error)")
        test_mvcc_store(tmp)
        print("ok MVCC fact store (CDC refresh, late publication, begin=snapshot, extend_back, policies)")
        test_oracle_and_lineage(tmp)
        print("ok oracle and lineage")
        test_invariant_concurrent(tmp)
        print("ok invariant under concurrent readers, writers and change applier")
        test_session_policies(tmp)
        print("ok submit-time validation policies (ignore, restart, reverify, scope, oracle)")
        changes = test_change_stream_generator(tmp, d, tp)
        print("ok concurrent change-stream generator (gold valid at every version)")
        test_no_change_control(tmp, d, tp)
        print("ok no-change control (oracle: 0 stale reads for board, maintained, txn)")
        test_runner(tmp, d, tp, changes)
        print("ok run_concurrent_txn.py mock runs (8 conditions)")
        print("all txn-memory tests passed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
