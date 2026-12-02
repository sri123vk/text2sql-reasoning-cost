#!/usr/bin/env python3
"""Tests for rr/reasoning_graph.py (typed reasoning graph: composed join paths, alternatives,
contradictions, dependency-aware retraction, probe validation, cache-friendly prompt layout).
Run: python tests/test_reasoning_graph.py   (or pytest; needs duckdb; MockLLM, no GPU).

Unit tests use a toy DuckDB file. The end-to-end test builds the toy BIRD data
(tests/make_toy_bird.py + scripts/prepare_bird.py) and runs scripts/run_agent.py --llm mock in-process
with a change stream. 'reasoning_graph' is not yet registered in rr/mechanisms.build_mechanisms, so the
test wraps build_mechanisms with the proposed registration line."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import duckdb  # noqa: E402

from rr import mechanisms as rr_mechs  # noqa: E402
from rr.db import DuckDBBackend  # noqa: E402
from rr.memory_v5 import DBMemoryV5  # noqa: E402
from rr.reasoning_graph import ReasoningGraph, canon_join, key_join_info  # noqa: E402

_ORIG_BUILD = rr_mechs.build_mechanisms


def build_with_new(names, out_dir, args):
    """build_mechanisms plus the proposed registration line for reasoning_graph."""
    mechs, rest = [], []
    for n in [x.strip() for x in names.replace("+", ",").split(",") if x.strip() and x.strip() != "none"]:
        if n == "reasoning_graph":
            from rr.reasoning_graph import build as build_graph
            mechs.append(build_graph(out_dir, args))
        else:
            rest.append(n)
    return _ORIG_BUILD("+".join(rest) or "none", out_dir, args) + mechs


# ------------------------------------------------------------------------------------------
# toy database: student -< enrollment >- course, student -< waitlist >- course (alternative
# bridge), student >- dept -< course (a key path whose end-to-end join is empty)
# ------------------------------------------------------------------------------------------
def make_db(path):
    con = duckdb.connect(path)
    con.execute("CREATE TABLE student(student_id INTEGER, name VARCHAR, gender VARCHAR, major VARCHAR, home_dept VARCHAR)")
    con.execute("INSERT INTO student VALUES (1,'Ann','F','Physics','HIST'),(2,'Bob','M','History','HIST'),"
                "(3,'Cy','M','Physics','HIST'),(4,'Di','F','Physics','HIST')")
    con.execute("CREATE TABLE course(course_id INTEGER, title VARCHAR, dept VARCHAR)")
    con.execute("INSERT INTO course VALUES (10,'Databases','CS'),(11,'Genetics','BIO')")
    con.execute("CREATE TABLE enrollment(student_id INTEGER, course_id INTEGER, grade VARCHAR)")
    con.execute("INSERT INTO enrollment VALUES (1,10,'A'),(1,11,'B'),(2,10,'B'),(3,11,'A'),(4,10,'A')")
    con.execute("CREATE TABLE waitlist(student_id INTEGER, course_id INTEGER)")
    con.execute("INSERT INTO waitlist VALUES (2,10),(3,10)")
    con.execute("CREATE TABLE dept(code VARCHAR, dname VARCHAR)")
    con.execute("INSERT INTO dept VALUES ('CS','Computing'),('BIO','Biology'),('HIST','History')")
    con.close()


class Env:
    def __init__(self, policy="refresh", **kw):
        self.tmp = tempfile.mkdtemp()
        self.path = os.path.join(self.tmp, "toy.duckdb")
        make_db(self.path)
        self.db = DuckDBBackend(self.path, threads=1, writable=True)
        self.g = ReasoningGraph(os.path.join(self.tmp, "graph"), os.path.join(self.tmp, "graph_log.jsonl"),
                                policy=policy, **kw)
        self.qid = 0

    def close(self):
        self.db.con.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def state(self):
        return {"backend": self.db, "steps": []}

    def step(self, action, arg, error=False, n_rows=1, obs="", state=None):
        task = {"db_id": "toy", "question_id": self.qid, "question": "q"}
        st = {"action": action, "arg": arg, "obs": obs, "tool": {"error": error, "n_rows": n_rows}}
        self.g.observe_step(task, st, state or self.state())

    def answer(self, question, sql, rows=1):
        """One question: context, a run_sql + submit of sql, task_end. Returns (notes, state, record)."""
        self.qid += 1
        task = {"db_id": "toy", "question_id": self.qid, "question": question}
        state = self.state()
        notes, _ = self.g.task_context(task, state)
        steps = [{"action": "run_sql", "arg": sql, "obs": "x", "tool": {"error": False, "n_rows": rows}},
                 {"action": "submit", "arg": sql, "obs": "x", "tool": {"error": False, "n_rows": rows}}]
        for s in steps:
            self.g.observe_step(task, s, state)
        rec = {"steps": steps, "pred_sql": sql}
        self.g.task_end(task, rec, state)
        return notes, state, rec

    def st(self):
        return self.g.store("toy")

    def change(self, cid, sql, touched):
        self.db.apply_change(sql)
        self.g.on_change("toy", {"id": cid, "sql": sql, "touched": touched}, self.db)


Q_ENR = ("SELECT s.name FROM student s JOIN enrollment e ON s.student_id = e.student_id "
         "JOIN course c ON e.course_id = c.course_id WHERE c.title = 'Databases'")
Q_WAIT = ("SELECT s.name FROM student s JOIN waitlist w ON s.student_id = w.student_id "
          "JOIN course c ON w.course_id = c.course_id WHERE c.title = 'Databases'")
Q_DEPT = ("SELECT s.name FROM student s JOIN dept d ON s.home_dept = d.code JOIN course c ON c.dept = d.code")
E_SE = "join:enrollment.student_id = student.student_id"
E_CE = "join:course.course_id = enrollment.course_id"
E_SW = "join:student.student_id = waitlist.student_id"
E_CW = "join:course.course_id = waitlist.course_id"


def seed(env, uses_wait=0):
    """Joins learned from earlier questions (each through a query that returned rows)."""
    env.answer("Students with grades", "SELECT * FROM student s JOIN enrollment e ON s.student_id = e.student_id")
    env.answer("Courses with grades", "SELECT * FROM enrollment e JOIN course c ON e.course_id = c.course_id")
    env.answer("Waitlisted names", "SELECT * FROM waitlist w JOIN student s ON w.student_id = s.student_id")
    env.answer("Waitlisted titles", "SELECT * FROM waitlist w JOIN course c ON w.course_id = c.course_id")
    for _ in range(uses_wait):
        env.answer("Waitlisted student titles", Q_WAIT)


# ------------------------------------------------------------------------------------------
def test_key_join_info():
    env = Env()
    try:
        cases = ["enrollment.student_id = student.student_id", "course.course_id = enrollment.course_id",
                 "course.course_id = student.student_id", "enrollment.course_id = student.student_id",
                 "course.dept = dept.code", "dept.code = student.home_dept", "enrollment.grade = student.gender"]
        stub = type("Stub", (), {"_join_cache": {}})()
        for c in cases:
            eid, a, b = canon_join(c, env.db)
            info = key_join_info(a, b, env.db)
            assert info["ok"] == DBMemoryV5._key_join(stub, c, env.db), c  # same verdict as memory_v5
        _, a, b = canon_join("Student.STUDENT_ID = enrollment.student_id", env.db)
        info = key_join_info(a, b, env.db)
        assert info["ok"] and info["card"] == "N:1"
        assert tuple(info["fk"]) == ("enrollment", "student_id") and tuple(info["pk"]) == ("student", "student_id")
        assert canon_join("student.student_id = enrollment.student_id", env.db)[0] == E_SE
        assert canon_join("student.nope = enrollment.student_id", env.db) is None
    finally:
        env.close()


def test_composed_path_and_probe():
    env = Env()
    try:
        seed(env)
        st = env.st()
        assert {E_SE, E_CE, E_SW, E_CW} <= set(env.g.verified(st, "join"))
        assert st["edges"][E_SE]["src"] == "t:enrollment" and st["edges"][E_SE]["dst"] == "t:student"  # fk -> pk
        notes, state, _ = env.answer("Which student took the course Databases?", Q_ENR)
        # composed: student -> (bridge) -> course, two alternatives, both 2 hops
        assert notes.startswith(ReasoningGraph.PATH_HEADER), notes
        assert "1. " in notes and "2. " in notes and "(alternative)" in notes, notes
        offered = state["graph_offered"]
        assert len(offered) == 2 and all(st["composed"][c]["probe"] is True for c in offered)
        assert {frozenset(st["composed"][c]["edges"]) for c in offered} == {frozenset({E_SE, E_CE}),
                                                                             frozenset({E_SW, E_CW})}
        assert state["graph_probe"]["n_probes"] == 2
        # the answer used the enrollment path: uses go up, composed 'used' too
        assert st["edges"][E_SE]["uses"] >= 2
        assert any(st["composed"][c]["used"] == 1 for c in offered)
    finally:
        env.close()


def test_alternatives_ranked_by_use():
    env = Env()
    try:
        seed(env, uses_wait=3)
        notes, state, _ = env.answer("Which student took the course Databases?", Q_ENR)
        st = env.st()
        top = st["composed"][state["graph_offered"][0]]
        assert set(top["edges"]) == {E_SW, E_CW}, notes  # the more-used verified path ranks first
        assert "waitlist" in notes.splitlines()[1]
    finally:
        env.close()


def test_three_anchor_tree():
    env = Env(max_anchors=3)
    try:
        seed(env)
        task = {"db_id": "toy", "question_id": 90, "question": "Which student on the waitlist wants the course?"}
        c = env.g.compose(env.st(), task["question"])
        assert c and set(c[0]["edges"]) == {E_SW, E_CW} and set(c[0]["covered"]) == {"student", "waitlist", "course"}
        env.g.max_anchors = 2  # default: the two most relevant tables, any bridge
        c2 = env.g.compose(env.st(), task["question"])
        assert c2 and len(c2[0]["covered"]) == 2
    finally:
        env.close()


def test_probe_rejects_empty_path():
    env = Env(max_paths=5)
    try:
        env.answer("Student departments", "SELECT * FROM student s JOIN dept d ON s.home_dept = d.code")
        env.answer("Course departments", "SELECT * FROM course c JOIN dept d ON c.dept = d.code")
        st = env.st()
        assert len(env.g.verified(st, "join")) == 2
        notes, state, _ = env.answer("Which student and course share a department?", Q_DEPT, rows=0)
        # student -> dept <- course is made of two key joins but has no row end to end
        assert notes == "" and state["graph_offered"] == []
        failed = [c for c in st["composed"].values() if c["status"] == "probe_failed"]
        assert len(failed) == 1 and failed[0]["probe"] is False
        # without the probe it would have been shown
        env.g.probe = False
        for c in st["composed"].values():
            c["probe"], c["status"] = None, "active"
        notes, _ = env.g.task_context({"db_id": "toy", "question_id": 99,
                                       "question": "Which student and course share a department?"}, env.state())
        assert "dept" in notes
    finally:
        env.close()


def test_contradiction_join_alternative():
    env = Env()
    try:
        seed(env)
        # a join between student and enrollment that returns rows but is not a key join
        env.step("run_sql", "SELECT * FROM enrollment e JOIN student s ON e.course_id = s.student_id")
        env.step("run_sql", "SELECT * FROM enrollment e JOIN student s ON e.grade = s.gender")
        st = env.st()
        bad = "join:enrollment.course_id = student.student_id"
        assert st["edges"][bad]["status"] == "refuted"
        contra = [e for e in st["edges"].values() if e["type"] == "contradicts"]
        assert any(c["kind"] == "join_alternative" and c["src"] == bad and c["dst"] == E_SE for c in contra)
        assert st["edges"][E_SE]["status"] == "verified"  # nothing verified is retracted
        lines, _ = env.g.block_lines(st)
        assert not any("course_id = student" in ln or "student.student_id = enrollment.course_id" in ln
                       for ln in lines)
    finally:
        env.close()


def test_selective_retraction_on_change_and_append_only():
    env = Env()
    try:
        seed(env)
        _, s1, _ = env.answer("Which student took the course Databases?", Q_ENR)
        st = env.st()
        both = list(s1["graph_offered"])
        enr = next(c for c in both if E_CE in st["composed"][c]["edges"])
        wait = next(c for c in both if E_CW in st["composed"][c]["edges"])
        block1 = env.g.HEADER + "\n".join(env.g.block_lines(st)[0])
        # course 11 goes: enrollment.course_id (10, 11) is no longer contained in course; waitlist (10) is
        env.change("del11", "DELETE FROM course WHERE course_id = 11", ["rows:course"])
        assert st["edges"][E_CE]["status"] == "retracted"
        assert st["edges"][E_CW]["status"] == "verified" and st["edges"][E_SE]["status"] == "verified"
        assert st["composed"][enr]["status"] == "retracted"
        assert st["composed"][wait]["status"] == "active" and st["composed"][wait]["probe"] is None  # re-probe
        contra = [e for e in st["edges"].values() if e["type"] == "contradicts"]
        assert any(c["kind"] == "join_refuted" and c["src"] == E_CE and enr in c["retracted"] for c in contra)
        log = [json.loads(x) for x in open(env.g.log_path, encoding="utf-8")]
        m = [x for x in log if x.get("change_id") == "del11"][0]
        assert m["edges_retracted"] == [E_CE] and m["composed_retracted"] == [enr] and wait in m["composed_reprobe"]
        # append-only: the old block is a prefix of the new one, which ends with a tombstone
        block2 = env.g.HEADER + "\n".join(env.g.block_lines(st)[0])
        assert block2.startswith(block1) and "RETRACTED" in block2.splitlines()[-1]
        notes, s2, _ = env.answer("Which student took the course Databases?", Q_WAIT)
        assert s2["graph_offered"] == [wait], notes
        # a change on an unrelated table touches nothing
        n = len([e for e in st["edges"].values() if e["status"] == "retracted"])
        env.change("dept", "DELETE FROM dept WHERE code = 'BIO'", ["rows:dept"])
        assert len([e for e in st["edges"].values() if e["status"] == "retracted"]) == n
    finally:
        env.close()


def test_policies():
    for pol in ("none", "invalidate", "flush"):
        env = Env(policy=pol)
        try:
            seed(env)
            env.answer("Which student took the course Databases?", Q_ENR)
            env.change("w", "DELETE FROM waitlist WHERE student_id = 3", ["rows:waitlist"])  # joins still hold
            st = env.st()
            if pol == "none":
                assert st["edges"][E_SW]["status"] == "verified"
            elif pol == "invalidate":  # affected edges dropped without a re-check, and their composed facts
                assert st["edges"][E_SW]["status"] == "retracted" and st["edges"][E_CW]["status"] == "retracted"
                assert st["edges"][E_SE]["status"] == "verified"
                assert all(c["status"] == "retracted" for c in st["composed"].values() if E_SW in c["edges"])
                assert all(c["status"] != "retracted" for c in st["composed"].values() if E_SW not in c["edges"])
            else:
                assert env.st()["edges"] == {} and env.st()["block"] == []
        finally:
            env.close()


def test_refresh_keeps_valid_edges():
    env = Env()
    try:
        seed(env)
        env.change("w", "DELETE FROM waitlist WHERE student_id = 3", ["rows:waitlist"])
        st = env.st()
        assert all(st["edges"][e]["status"] == "verified" for e in (E_SE, E_CE, E_SW, E_CW))
    finally:
        env.close()


def test_column_location_conflict():
    env = Env()
    try:
        seed(env)
        env.step("describe_table", "student")
        st = env.st()
        assert st["edges"]["col:student.major"]["status"] == "verified"
        # the join on student.student_id requires col:student.student_id only if it was known first;
        # make a join that requires a described column
        env.step("describe_table", "dept")
        env.step("run_sql", "SELECT * FROM student s JOIN dept d ON s.home_dept = d.code")
        ej = "join:dept.code = student.home_dept"
        assert "col:student.home_dept" in st["edges"][ej]["requires"]
        # the column is renamed (no on_change: policy none), then a binder error reveals it
        env.g.policy = "none"
        env.change("ren", "ALTER TABLE student RENAME COLUMN home_dept TO dept_code",
                   ["catalog", "table:student", "col:student.home_dept"])
        env.step("run_sql", "SELECT s.home_dept FROM student s", error=True, n_rows=0,
                 obs='Binder Error: Table "s" does not have a column named "home_dept"')
        assert st["edges"]["col:student.home_dept"]["status"] == "retracted"
        assert st["edges"][ej]["status"] == "retracted"  # requires the retracted column: cascades
        assert st["edges"]["col:student.major"]["status"] == "verified"  # untouched
        assert any(e["type"] == "contradicts" and e["kind"] == "column_location" for e in st["edges"].values())
        # location facts: a newer binder error naming other homes retracts the old one
        env.step("run_sql", "SELECT title FROM student", error=True, n_rows=0,
                 obs='Binder Error: Referenced column "title" not found in FROM clause!')
        assert st["edges"]["loc:title:course"]["status"] == "verified"
        env.db.apply_change("ALTER TABLE course RENAME COLUMN title TO ctitle")
        env.db.apply_change("ALTER TABLE dept ADD COLUMN title VARCHAR")
        env.step("run_sql", "SELECT title FROM student", error=True, n_rows=0,
                 obs='Binder Error: Referenced column "title" not found in FROM clause!')
        assert st["edges"]["loc:title:course"]["status"] == "retracted"
        assert st["edges"]["loc:title:dept"]["status"] == "verified"
        lines, _ = env.g.block_lines(st)
        assert any(ln.startswith("- RETRACTED") and "title" in ln for ln in lines)
    finally:
        env.close()


def test_interp_conflict_and_supports():
    env = Env()
    try:
        seed(env)
        ist = env.g._interp._store("toy")
        base = {"slot": "pred|course.title", "kind": "literal", "first_qid": 0, "history": []}
        ist["cands"]["w:databases => pred|course.title|=|Databases"] = dict(
            base, cid="w:databases => pred|course.title|=|Databases", phrase_key="w:databases",
            frag="pred|course.title|=|Databases", display='"databases" -> course.title = \'Databases\'',
            s=5, n=5, state="published")
        ist["cands"]["w:databases => pred|dept.dname|=|Databases"] = dict(
            base, cid="w:databases => pred|dept.dname|=|Databases", phrase_key="w:databases",
            frag="pred|dept.dname|=|Databases", display='"databases" -> dept.dname = \'Databases\'',
            s=3, n=4, state="published")
        for i, c in enumerate(ist["cands"].values()):  # as InterpretiveMemory._gate publishes them
            c["pub_idx"] = i
            ist["block"].append({"idx": i, "type": "publish", "cid": c["cid"], "qid": 0, "text": c["display"]})
        st = env.st()
        env.g._sync_interp("toy", st, 50, [])
        keep, lose = ("interp:w:databases => pred|course.title|=|Databases",
                      "interp:w:databases => pred|dept.dname|=|Databases")
        assert st["edges"][keep]["status"] == "verified" and st["edges"][lose]["status"] == "retracted"
        assert any(e["type"] == "contradicts" and e["kind"] == "interp_conflict" and e["src"] == lose
                   for e in st["edges"].values())
        # the published interpretation makes 'course' relevant: the composed fact records it as support
        notes, state, _ = env.answer("Which student is in Databases?", Q_ENR)
        offered = state["graph_offered"]
        assert offered and all(keep in st["composed"][c]["supports"] for c in offered), notes
        # a refutation of the interpretation retracts the composed facts that relied on it, and only them
        other = env.g.compose(st, "Which student took the course?")  # needs no interpretation
        ist["cands"][keep[len("interp:"):]]["state"] = "retracted"
        env.g._sync_interp("toy", st, 51, [])
        assert st["edges"][keep]["status"] == "retracted"
        assert all(st["composed"][c]["status"] == "retracted" for c in offered)
        assert st["edges"][E_SE]["status"] == "verified"
        assert other  # the same tables are still composable from words
        # interpretation edge also invalidated by a recode of its column (refresh re-check)
    finally:
        env.close()


def test_interp_refresh_recode():
    env = Env()
    try:
        ist = env.g._interp._store("toy")
        cid = "w:databases => pred|course.title|=|Databases"
        ist["cands"][cid] = {"cid": cid, "phrase_key": "w:databases", "frag": "pred|course.title|=|Databases",
                             "slot": "pred|course.title", "kind": "literal", "display": "d", "s": 4, "n": 4,
                             "first_qid": 0, "history": [], "state": "published"}
        st = env.st()
        env.g._sync_interp("toy", st, 1, [])
        assert st["edges"]["interp:" + cid]["status"] == "verified"
        env.change("rc", "UPDATE course SET title = 'DB Systems' WHERE title = 'Databases'", ["col:course.title"])
        assert st["edges"]["interp:" + cid]["status"] == "retracted" and ist["cands"][cid]["state"] == "retracted"
    finally:
        env.close()


def test_prompt_layout():
    env = Env()
    try:
        seed(env)
        task = {"db_id": "toy", "question_id": 77, "question": "Which student took the course Databases?"}
        state = env.state()
        notes, ids = env.g.task_context(task, state)
        msgs = [{"role": "system", "content": "SYS"}, {"role": "user", "content": "Question: x\n\n" + notes}]
        out = env.g.transform_messages(msgs, task, state)
        sysmsg = out[0]["content"]
        assert sysmsg.startswith("SYS" + ReasoningGraph.HEADER)
        assert "join enrollment.student_id = student.student_id (many enrollment rows per student row" in sysmsg
        assert "Candidate join path" not in sysmsg and "Candidate join path" in out[1]["content"]
        assert any(i.startswith("graph:join:") for i in ids) and any(i.startswith("path:") for i in ids)
        # the same block for another question on the database (question-independent prefix)
        st2 = env.state()
        env.g.task_context({"db_id": "toy", "question_id": 78, "question": "How many waitlisted?"}, st2)
        assert st2["graph_block"] == state["graph_block"]
    finally:
        env.close()


# ------------------------------------------------------------------------------------------
# end-to-end with MockLLM and a change stream
# ------------------------------------------------------------------------------------------
CHANGES = [
    {"id": "shop:recode:customers.state", "db_id": "shop", "before_qid": 10, "kind": "recode",
     "table": "customers", "column": "state",
     "sql": "UPDATE customers SET state = CASE WHEN state = 'IL' THEN 'Illinois' ELSE state END",
     "touched": ["col:customers.state"]},
    {"id": "shop:delete:orders", "db_id": "shop", "before_qid": 11, "kind": "delete", "table": "orders",
     "column": None, "sql": "DELETE FROM orders WHERE order_id % 20 = 3", "touched": ["rows:orders"]},
]


def test_e2e():
    import run_agent
    tmp = tempfile.mkdtemp()
    run_agent.build_mechanisms = build_with_new
    try:
        bird, data = os.path.join(tmp, "bird"), os.path.join(tmp, "data")
        subprocess.run([sys.executable, os.path.join(ROOT, "tests", "make_toy_bird.py"), bird], check=True,
                       capture_output=True)
        subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "prepare_bird.py"), "--bird-dir", bird,
                        "--out-dir", data], check=True, capture_output=True)
        with open(os.path.join(data, "changes.json"), "w", encoding="utf-8") as f:
            json.dump(CHANGES, f)
        out = os.path.join(tmp, "out")
        run_agent.main(["--tasks", os.path.join(data, "tasks.json"), "--db-dir", os.path.join(data, "duckdb"),
                        "--out", out, "--llm", "mock", "--mechanisms", "db_memory_v5+reasoning_graph",
                        "--workers", "2", "--db-threads", "1", "--change-stream", os.path.join(data, "changes.json"),
                        "--maintain-policy", "refresh"])
        with open(os.path.join(out, "trajectories.jsonl"), encoding="utf-8") as f:
            recs = {int(r["question_id"]): r for r in map(json.loads, f)}
        assert len(recs) == 12 and all("graph" in r for r in recs.values())
        g = json.load(open(os.path.join(out, "graph", "shop.json"), encoding="utf-8"))
        joins = {k for k, e in g["edges"].items() if e["type"] == "join" and e["status"] == "verified"}
        assert "join:customers.cust_id = orders.cust_id" in joins, joins
        # the customers-orders join was learned on an earlier question and offered on a later one
        assert any(r["graph"]["offered"] for r in recs.values() if r["db_id"] == "shop"), \
            [(q, r["graph"]) for q, r in recs.items()]
        later = [r for r in recs.values() if r["db_id"] == "shop" and r.get("graph_block")]
        blocks = [r["graph_block"] for r in sorted(later, key=lambda r: r["order_in_db"])]
        assert all(b2.startswith(b1) for b1, b2 in zip(blocks, blocks[1:]))  # append-only
        log = [json.loads(x) for x in open(os.path.join(out, "graph_log.jsonl"), encoding="utf-8")]
        ch = {x["change_id"]: x for x in log if "change_id" in x}
        assert ch["shop:delete:orders"]["n_affected"] >= 1 and ch["shop:delete:orders"]["edges_retracted"] == []
    finally:
        run_agent.build_mechanisms = _ORIG_BUILD
        shutil.rmtree(tmp, ignore_errors=True)


TESTS = [test_key_join_info, test_composed_path_and_probe, test_alternatives_ranked_by_use, test_three_anchor_tree,
         test_probe_rejects_empty_path, test_contradiction_join_alternative,
         test_selective_retraction_on_change_and_append_only, test_policies, test_refresh_keeps_valid_edges,
         test_column_location_conflict, test_interp_conflict_and_supports, test_interp_refresh_recode,
         test_prompt_layout, test_e2e]

if __name__ == "__main__":
    for t in TESTS:
        t()
        print("ok", t.__name__)
    print("all reasoning-graph tests passed")
