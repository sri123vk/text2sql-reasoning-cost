#!/usr/bin/env python3
"""Tests for rr/spec_reasoning.py (speculative reuse of exploration steps).
Run: python tests/test_spec_reasoning.py   (needs duckdb; MockLLM, no GPU).

'spec_reasoning' is not yet registered in rr/mechanisms.build_mechanisms; the tests build the
mechanism with rr.spec_reasoning.build (the proposed registration helper)."""
import json
import os
import shutil
import sys
import tempfile
from types import SimpleNamespace

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
import duckdb  # noqa: E402

from rr import spec_reasoning as sr  # noqa: E402
from rr.agent import Agent, parse_action  # noqa: E402
from rr.db import DuckDBBackend  # noqa: E402
from rr.mock import MockLLM  # noqa: E402
from rr.tools import ToolEnv  # noqa: E402


def make_db(path):
    con = duckdb.connect(path)
    con.execute("CREATE TABLE student(id INTEGER, name VARCHAR, gender VARCHAR, major VARCHAR)")
    con.execute("INSERT INTO student VALUES (1,'Ann','F','Physics'),(2,'Bob','M','History'),"
                "(3,'Cy','M','Physics'),(4,'Di','F','Physics')")
    con.execute("CREATE TABLE enrollment(student_id INTEGER, course_id INTEGER, grade VARCHAR)")
    con.execute("INSERT INTO enrollment VALUES (1,10,'A'),(1,11,'B'),(2,10,'B'),(3,11,'A'),(4,10,'A')")
    con.execute("CREATE TABLE course(id INTEGER, title VARCHAR, dept VARCHAR)")
    con.execute("INSERT INTO course VALUES (10,'Mechanics','Physics'),(11,'Rome','History')")
    con.close()


TASKS = [
    {"question_id": 1, "db_id": "toy", "question": "How many female students major in Physics?",
     "evidence": "", "gold_sql": "SELECT COUNT(*) FROM student WHERE gender = 'F' AND major = 'Physics'"},
    {"question_id": 2, "db_id": "toy", "question": "List the names of male students in History.",
     "evidence": "", "gold_sql": "SELECT name FROM student WHERE gender = 'M' AND major = 'History'"},
    {"question_id": 3, "db_id": "toy", "question": "Which students got grade A?",
     "evidence": "", "gold_sql": "SELECT student.name FROM student JOIN enrollment ON student.id = "
                                 "enrollment.student_id WHERE enrollment.grade = 'A'"},
    {"question_id": 4, "db_id": "toy", "question": "How many female students are there?",
     "evidence": "", "gold_sql": "SELECT COUNT(*) FROM student WHERE gender = 'F'"},
]

FAILS = []


def check(cond, msg):
    print(("ok   " if cond else "FAIL ") + msg)
    if not cond:
        FAILS.append(msg)


def run_questions(db, mechs, tasks):
    llm = MockLLM({t["question"]: t for t in tasks}, mistake_rate=0.0)
    recs = []
    for t in tasks:
        agent = Agent(llm, ToolEnv(db), mechs)
        recs.append(agent.run(t))
    return recs, llm


def test_abstraction():
    a = sr.abstract_step
    check(a("list_tables", "none") == ("list_tables", ""), "list_tables abstracts")
    check(a("describe_table", "student") == ("describe", "student"), "describe abstracts")
    check(a("run_sql", "SELECT DISTINCT major FROM student LIMIT 10") == ("probe", "student.major"), "probe")
    check(a("run_sql", "SELECT * FROM student LIMIT 5") == ("peek", "student"), "peek")
    check(a("run_sql", "SELECT * FROM student s JOIN enrollment e ON s.id = e.student_id LIMIT 3")
          == ("joinprobe", "enrollment.student_id = student.id"), "join probe canonical")
    check(a("run_sql", "SELECT DISTINCT major FROM student WHERE major LIKE '%Phys%'") is None,
          "probe with a literal is not a plan step")
    check(a("run_sql", "SELECT COUNT(*) FROM student WHERE gender = 'F'") is None, "draft query is not a plan step")
    check(a("run_sql", "SELECT name FROM student ORDER BY id") is None, "ordered query is not a plan step")
    check(a("submit", "SELECT 1") is None, "submit is never a plan step")
    check(not sr._literal_free("student.major = 'x'") and not sr._literal_free("t.c 5"), "literal detector")
    for step in [("list_tables", ""), ("describe", "student"), ("probe", "student.major"), ("peek", "student"),
                 ("joinprobe", "enrollment.student_id = student.id")]:
        text, action, inp = sr.render_step(step)
        p = parse_action(text)
        check(p is not None and p[1] == action and p[2] == inp and text.count("Action:") == 1,
              f"render {step[0]}: one action, parses back to the same tool call")
        check(sr.abstract_step(action, inp) == step or step[0] == "list_tables",
              f"render {step[0]}: round-trips through abstraction")
    t2, _, _ = sr.render_step(("describe", "student"), thoughts=False)
    check(t2.startswith("Action: describe_table"), "thoughts=False renders an Action-only turn")


def test_verification(db, tmp):
    m = sr.SpecReasoning(os.path.join(tmp, "v"))
    env = ToolEnv(db)
    ok, obs, ms = m.verify("toy", ("describe", "student"), env)
    check(ok and "Table student columns" in obs and ms >= 0, "describe verifies (deterministic output)")
    ok2, _, ms2 = m.verify("toy", ("describe", "student"), env)
    check(ok2 and ms2 < 1.0 and ms2 <= ms, "describe output is cached (no DB query the second time)")
    check(not m.verify("toy", ("describe", "nosuch"), env)[0], "missing table is rejected")
    check(not m.verify("toy", ("probe", "student.nosuch"), env)[0], "probe of a missing column is rejected")
    check(m.verify("toy", ("probe", "student.major"), env)[0], "probe that returns rows passes")
    check(m.verify("toy", ("joinprobe", "enrollment.student_id = student.id"), env)[0], "key join passes")
    check(not m.verify("toy", ("joinprobe", "enrollment.course_id = student.id"), env)[0],
          "non-key join (fails containment) is rejected")


def test_end_to_end(db, tmp):
    base_recs, _ = run_questions(db, [], TASKS)
    mech = sr.build("spec_reasoning", os.path.join(tmp, "e2e"), SimpleNamespace(max_rows=20))
    recs, llm = run_questions(db, [mech], TASKS)
    check(all(r["status"] == "submitted" for r in recs), "all questions submitted with spec_reasoning")
    check(all(r["pred_sql"] == t["gold_sql"] for r, t in zip(recs, TASKS)), "mock answers unchanged")
    first = recs[0]["spec_reasoning"]
    check(first["n_plans"] == 0 and not first["injected"], "no plans before the first question")
    later = [r["spec_reasoning"] for r in recs[1:]]
    check(all(x["injected"] for x in later), "later questions get injected steps")
    check(all(len(x["injected"]) <= 4 for x in later), "at most max_inject steps")
    n_base = sum(len(r["steps"]) for r in base_recs[1:])
    n_spec = sum(len(r["steps"]) for r in recs[1:])
    check(n_spec < n_base, f"fewer LLM steps after the first question ({n_spec} < {n_base})")
    tok_base = sum(s["llm"]["completion_tokens"] for r in base_recs[1:] for s in r["steps"])
    tok_spec = sum(s["llm"]["completion_tokens"] for r in recs[1:] for s in r["steps"])
    check(tok_spec < tok_base, f"fewer decode tokens ({tok_spec} < {tok_base})")
    for x in later:
        check(x["overhead_s_est"] < x["exp_saving_s"],
              f"estimated overhead {x['overhead_s_est']}s < expected saving {x['exp_saving_s']}s")
    # the agent does not redo an injected describe
    r2 = recs[1]
    inj = {tuple(s["step"]) for s in r2["spec_reasoning"]["injected"]}
    redone = [s for s in r2["steps"] if s["action"] == "describe_table" and ("describe", s["arg"]) in inj]
    check(not redone, "agent does not repeat injected describes")
    # plan store: abstracted steps only, no literal, no SQL
    store = json.load(open(os.path.join(tmp, "e2e", "spec_plans", "toy.json"), encoding="utf-8"))
    blob = json.dumps(store)
    check("'" not in blob and "select" not in blob.lower() and "where" not in blob.lower(),
          "plan store holds no literal and no SQL")
    check(all(s[0] in sr.KINDS for p in store for s in p["steps"]), "plan steps are known kinds")


def test_messages(db, tmp):
    mech = sr.SpecReasoning(os.path.join(tmp, "msg"))
    mech._plans["toy"] = [{"qid": 9, "words": ["female", "student", "physic"],
                           "steps": [["list_tables", "", True, 40], ["describe", "student", True, 50],
                                     ["describe", "course", False, 50], ["probe", "student.major", True, 45]]}]
    state = {"steps": [], "backend": db}
    task = {"question_id": 5, "db_id": "toy", "question": "How many female students major in Physics?"}
    mech.task_context(task, state)
    msgs = [{"role": "system", "content": "S"}, {"role": "user", "content": "Question: q"}]
    out = mech.transform_messages(msgs, task, state)
    check(out[:2] == msgs and len(out) == 2 + len(state["spec_pairs"]), "pairs go right after the question")
    check([m["role"] for m in out[2:]] == ["assistant", "user"] * (len(out[2:]) // 2), "assistant/user pairs")
    check(all(m["content"].startswith("Observation: ") for m in out[3::2]), "observations in the agent's format")
    check(all(m["content"].count("Action:") == 1 for m in out[2::2]), "one action per injected turn")
    more = msgs + [{"role": "assistant", "content": "x"}, {"role": "user", "content": "Observation: y"}]
    out2 = mech.transform_messages(more, task, state)
    check(out2[: len(out)] == out, "same prefix on the next step (prefix-cache stable)")
    steps = {tuple(x["step"]) for x in state["spec_info"]["injected"]}
    rej = {tuple(x["step"]): x["why"] for x in state["spec_info"]["rejected"]}
    check(("describe", "course") not in steps and rej.get(("describe", "course")) == "overhead",
          "base policy: a zero-relevance step saves nothing in expectation, so the overhead guard drops it")
    rel = sr.SpecReasoning(os.path.join(tmp, "msg2"), tau=0.6)
    rel._plans["toy"] = mech._plans["toy"]
    st2 = {"steps": [], "backend": db}
    rel.task_context(task, st2)
    steps2 = {tuple(x["step"]) for x in st2["spec_info"]["injected"]}
    check(rel.name == "spec_reasoning_rel" and ("describe", "course") not in steps2
          and ("describe", "student") in steps2, "relevance threshold drops the irrelevant table")
    check(("probe", "student.major") in steps2, "value/column overlap keeps the relevant probe")
    cap = sr.SpecReasoning(os.path.join(tmp, "msg3"), max_inject=2)
    cap._plans["toy"] = mech._plans["toy"]
    st3 = {"steps": [], "backend": db}
    cap.task_context(task, st3)
    check(len(st3["spec_info"]["injected"]) == 2, "cap on injected steps")
    # a plan step with a literal smuggled into the store is never rendered
    check(sr.render_step(("probe", "student.major = 'F'")) is None, "literal in a step is never rendered")
    # overhead guard: a step that saves ~nothing is not injected
    og = sr.SpecReasoning(os.path.join(tmp, "msg4"), max_overhead=0.01)
    og._plans["toy"] = [{"qid": 9, "words": ["female"], "steps": [["describe", "student", True, 1]]}]
    st4 = {"steps": [], "backend": db}
    og.task_context(task, st4)
    check(not st4["spec_info"]["injected"] and st4["spec_info"]["rejected"][0]["why"] == "overhead",
          "overhead guard rejects a step whose overhead exceeds its saving")


def main():
    tmp = tempfile.mkdtemp(prefix="spec_reasoning_test_")
    try:
        path = os.path.join(tmp, "toy.duckdb")
        make_db(path)
        db = DuckDBBackend(path, threads=1)
        test_abstraction()
        test_verification(db, tmp)
        test_end_to_end(db, tmp)
        test_messages(db, tmp)
    finally:
        try:
            db.con.close()
        except Exception:  # noqa: BLE001
            pass
        shutil.rmtree(tmp, ignore_errors=True)
    print(f"\n{len(FAILS)} failure(s)")
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
