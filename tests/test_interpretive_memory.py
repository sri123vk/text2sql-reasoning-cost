#!/usr/bin/env python3
"""Tests for rr/interpretive_memory.py and rr/reflection_baselines.py.
Run: python tests/test_interpretive_memory.py   (needs duckdb; MockLLM, no GPU).

Unit tests cover the SQL atom parser, the alignment rules, the Wilson gate and the judge.
End-to-end tests build the toy BIRD data (tests/make_toy_bird.py + scripts/prepare_bird.py) in a
temp dir and run scripts/run_agent.py --llm mock in-process. The new mechanism names are not yet
registered in rr/mechanisms.build_mechanisms, so the test wraps it with the proposed registration.
MockLLM reads the gold SQL, so here 'gold' is just a script for the agent's final SQL; the
mechanisms themselves only ever see the agent's final SQL (record['pred_sql'])."""
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from rr import mechanisms as rr_mechs  # noqa: E402
from rr.interpretive_memory import extract, judge, parse_atoms, wilson_lb  # noqa: E402
from rr.reflection_baselines import parse_item  # noqa: E402
import run_agent  # noqa: E402

_ORIG_BUILD = rr_mechs.build_mechanisms
OVERRIDES = {}


def build_with_new(names, out_dir, args):
    """build_mechanisms plus the proposed registration lines for the new mechanisms."""
    for k, v in OVERRIDES.items():
        setattr(args, k, v)
    mechs = []
    for n in [x.strip() for x in names.replace("+", ",").split(",") if x.strip() and x.strip() != "none"]:
        if n == "interpretive_memory":
            from rr.interpretive_memory import build as build_interp
            mechs.append(build_interp(out_dir, args))
        elif n in ("reflection_memory", "reasoning_bank"):
            from rr.reflection_baselines import build as build_reflect
            mechs.append(build_reflect(n, out_dir, args))
        else:
            mechs.extend(_ORIG_BUILD(n, out_dir, args))
    return mechs


run_agent.build_mechanisms = build_with_new


# ------------------------------------------------------------------------------------------
# unit tests
# ------------------------------------------------------------------------------------------
def keys(sql):
    return [a["key"] for a in parse_atoms(sql)]


def ext(q, sql):
    return {(e["phrase_key"], e["frag"], e["kind"]) for e in extract(q, parse_atoms(sql))}


def test_atoms():
    assert keys("SELECT COUNT(*) FROM student WHERE gender = 'F' AND major = 'Physics'") == [
        "pred|student.gender|=|F", "pred|student.major|=|Physics"]
    k = keys("SELECT c.name FROM customers c JOIN orders o ON c.cust_id = o.cust_id "
             "WHERE o.order_date LIKE '2024-03%' ORDER BY o.amount DESC LIMIT 1")
    assert "like_ym|orders.order_date" in k and "dir|orders.amount|high" in k, k
    assert not any(x.startswith("pred|orders.cust_id") for x in k), "a join is not a literal predicate"
    assert keys("SELECT state FROM customers GROUP BY state ORDER BY AVG(amount) DESC LIMIT 1") == [
        "dir|expr:avg(amount)|high"]
    assert keys("SELECT MIN(amount) FROM orders WHERE amount >= 100") == [
        "pred|orders.amount|>=|100", "cmpn|>=|100.0", "dir|orders.amount|low"]
    assert keys("SELECT name FROM t WHERE tier IN ('gold', 'silver')") == ["pred|t.tier|=|gold", "pred|t.tier|=|silver"]
    assert keys("SELECT name FROM t WHERE x = 'it''s'") == ["pred|t.x|=|it's"]


def test_extract():
    e = ext("How many female students major in Physics?",
            "SELECT COUNT(*) FROM student WHERE gender = 'F' AND major = 'Physics'")
    assert ("w:female", "pred|student.gender|=|F", "abbrev") in e
    assert ("w:physics", "pred|student.major|=|Physics", "literal") in e
    assert ("w:wisconsin", "pred|customers.state|=|WI", "abbrev") in ext(
        "How many customers are in Wisconsin?", "SELECT COUNT(*) FROM customers WHERE state = 'WI'")
    assert ("w:computer science", "pred|course.dept|=|CS", "abbrev") in ext(
        "List course titles in Computer Science.", "SELECT title FROM course WHERE dept = 'CS'")
    assert ("t:month_year", "like_ym|orders.order_date", "date") in ext(
        "Orders in March 2024?", "SELECT COUNT(*) FROM orders WHERE order_date LIKE '2024-03%'")
    assert ("c:at least", "cmp|>=", "cmp") in ext(
        "How many orders have an amount of at least 100?", "SELECT COUNT(*) FROM orders WHERE amount >= 100")
    assert ("w:most recent", "dir|orders.order_date|high", "dir") in ext(
        "Which customer placed the most recent order?",
        "SELECT c.name FROM customers c JOIN orders o ON c.cust_id = o.cust_id ORDER BY o.order_date DESC LIMIT 1")
    # ambiguous abbreviation ('M' could be 'male' or 'majors'): no candidate
    assert not any(k[0] in ("w:male", "w:majors") for k in ext(
        "How many male students are in two majors?", "SELECT COUNT(*) FROM student WHERE gender = 'M'"))
    assert not ext("How many female students?", "SELECT COUNT(*) FROM student WHERE gender = 'F'") - {
        ("w:female", "pred|student.gender|=|F", "abbrev")}


def test_wilson_and_judge():
    assert wilson_lb(0, 0) == 0.0
    assert wilson_lb(3, 3) > 0.5 > wilson_lb(2, 2)  # min_n=3 at tau 0.5
    assert wilson_lb(3, 4) > 0.3 > wilson_lb(3, 5)  # one refutation keeps it, two retract it
    cand = {"phrase_key": "w:female", "frag": "pred|student.gender|=|F", "slot": "pred|student.gender",
            "kind": "abbrev"}

    def j(q, sql):
        atoms = parse_atoms(sql)
        return judge(cand, q, atoms, extract(q, atoms))
    assert j("Count female students in Physics", "SELECT COUNT(*) FROM student WHERE gender = 'F'") == "confirm"
    assert j("Count female students", "SELECT COUNT(*) FROM student WHERE gender = 'Female'") == "refute"
    # the fragment present wins over another value in the same slot
    assert j("Ratio of female to male", "SELECT SUM(gender = 'F') / SUM(gender = 'M') FROM student") == "confirm"
    assert j("Count female students", "SELECT COUNT(*) FROM student WHERE major = 'X'") is None  # neutral
    assert j("Count male students", "SELECT COUNT(*) FROM student WHERE gender = 'M'") is None  # phrase absent
    cmp_c = {"phrase_key": "c:at least", "frag": "cmp|>=", "slot": "cmp|at least", "kind": "cmp"}
    atoms = parse_atoms("SELECT COUNT(*) FROM orders WHERE amount > 50")
    assert judge(cmp_c, "orders of at least 50 dollars", atoms, []) == "refute"
    assert judge(cmp_c, "orders of at least 60 dollars", atoms, []) is None


def test_parse_item():
    it = parse_item("Title: Check codes\nDescription: Look up codes first.\nContent: Run SELECT DISTINCT on\n"
                    "coded columns before filtering.")
    assert it == {"title": "Check codes", "description": "Look up codes first.",
                  "content": "Run SELECT DISTINCT on coded columns before filtering."}
    assert parse_item("just some text")["content"] == "just some text"


# ------------------------------------------------------------------------------------------
# end-to-end with MockLLM
# ------------------------------------------------------------------------------------------
INTERP_TASKS = [  # school database; the scripted final SQL first agrees with 'female' -> gender = 'F',
    # then contradicts it twice (a deliberately inconsistent stream to exercise retraction)
    (100, "How many female students are there?", "SELECT COUNT(*) FROM student WHERE gender = 'F'"),
    (101, "List the names of female students majoring in History.",
     "SELECT name FROM student WHERE gender = 'F' AND major = 'History'"),
    (102, "What is the average enroll year of female students?",
     "SELECT AVG(enroll_year) FROM student WHERE gender = 'F'"),
    (103, "How many students enrolled after 2020?", "SELECT COUNT(*) FROM student WHERE enroll_year > 2020"),
    (104, "How many female students major in Biology?",
     "SELECT COUNT(*) FROM student WHERE gender = 'M' AND major = 'Biology'"),
    (105, "Count the female students in Physics.",
     "SELECT COUNT(*) FROM student WHERE gender = 'M' AND major = 'Physics'"),
    (106, "Name one female student.", "SELECT name FROM student WHERE gender = 'M' LIMIT 1"),
]


def setup_data(tmp):
    bird = os.path.join(tmp, "bird")
    data = os.path.join(tmp, "data")
    subprocess.run([sys.executable, os.path.join(ROOT, "tests", "make_toy_bird.py"), bird], check=True,
                   capture_output=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "prepare_bird.py"), "--bird-dir", bird,
                    "--out-dir", data], check=True, capture_output=True)
    tasks = [{"question_id": i, "db_id": "school", "question": q, "evidence": "", "gold_sql": s,
              "difficulty": "simple"} for i, q, s in INTERP_TASKS]
    with open(os.path.join(data, "interp_tasks.json"), "w", encoding="utf-8") as f:
        json.dump(tasks, f)
    return data


def run(data, tasks_file, out, mechanisms, extra=()):
    run_agent.main(["--tasks", os.path.join(data, tasks_file), "--db-dir", os.path.join(data, "duckdb"),
                    "--out", out, "--llm", "mock", "--mechanisms", mechanisms, "--workers", "2", *extra])
    with open(os.path.join(out, "trajectories.jsonl"), encoding="utf-8") as f:
        recs = [json.loads(x) for x in f]
    return sorted(recs, key=lambda r: (r["db_id"], r["order_in_db"]))


def read_log(out):
    with open(os.path.join(out, "interp_log.jsonl"), encoding="utf-8") as f:
        return [json.loads(x) for x in f]


FEMALE = "w:female => pred|student.gender|=|F"


def test_interp_e2e_tombstone(data, tmp):
    OVERRIDES.clear()
    out = os.path.join(tmp, "run_interp")
    recs = run(data, "interp_tasks.json", out, "short_thoughts+interpretive_memory")
    assert [r["question_id"] for r in recs] == [r[0] for r in INTERP_TASKS]
    assert all(r["status"] == "submitted" for r in recs), [r["status"] for r in recs]
    log = read_log(out)
    ev = [(e["question_id"], e["event"]) for e in log if e["cid"] == FEMALE]
    assert ev == [(100, "candidate"), (101, "confirm"), (102, "confirm"), (102, "publish"),
                  (104, "refute"), (105, "refute"), (105, "retract"), (106, "refute")], ev
    pub = [e for e in log if e["cid"] == FEMALE and e["event"] == "publish"][0]
    assert pub["n"] == 3 and pub["lb"] >= 0.5
    ret = [e for e in log if e["event"] == "retract"][0]
    assert ret["lb"] < 0.3 and not ret["cache_break"]
    assert any(e["event"] == "candidate" and e["kind"] == "cmp" for e in log), "'after 2020' -> '>'"
    blocks = [r.get("interp_block", "") for r in recs]
    # shadow mode: nothing shown before the publish at the end of q102
    assert blocks[:3] == ["", "", ""], blocks[:3]
    assert '"female" -> student.gender = \'F\'' in blocks[3]
    assert "RETRACTED" not in blocks[5] and "RETRACTED" in blocks[6]
    # append-only: each question's block extends the previous one
    for a, b in zip(blocks, blocks[1:]):
        assert b.startswith(a), (a, b)
    # the block is in the system message, after short_thoughts' note
    sys_msg_q3 = recs[3]["interp_block"]
    assert sys_msg_q3.startswith("\n\nHow earlier questions")
    assert any("interp:" + FEMALE == f for f in recs[3]["facts_injected"])
    assert recs[3]["interp"]["confirm"] == 0 and recs[4]["interp"]["refute"] >= 1
    # the store is on disk for resume / frozen use
    st = json.load(open(os.path.join(out, "interp", "school.json"), encoding="utf-8"))
    assert st["cands"][FEMALE]["state"] == "retracted" and len(st["block"]) == 2
    # no gold reaches the mechanism: the store only names SQL fragments of pred_sql
    for c in st["cands"].values():
        assert c["first_qid"] in {r["question_id"] for r in recs}


def test_interp_e2e_drop(data, tmp):
    OVERRIDES.clear()
    OVERRIDES["interp_retract_mode"] = "drop"
    out = os.path.join(tmp, "run_interp_drop")
    recs = run(data, "interp_tasks.json", out, "interpretive_memory")
    OVERRIDES.clear()
    blocks = [r.get("interp_block", "") for r in recs]
    assert "female" in blocks[5] and blocks[6] == "", blocks[6]  # stopped showing
    ret = [e for e in read_log(out) if e["event"] == "retract"]
    assert len(ret) == 1 and ret[0]["cache_break"]


def test_combined_with_v5_and_llm_extract(data, tmp):
    OVERRIDES.clear()
    OVERRIDES["interp_llm_extract"] = True
    OVERRIDES["interp_min_n"] = 1  # publish at once, to see both blocks in one prompt
    OVERRIDES["interp_tau_publish"] = 0.0
    out = os.path.join(tmp, "run_combo")
    recs = run(data, "tasks.json", out, "short_thoughts+loop_stop+db_memory_v5+trust_memory+interpretive_memory")
    OVERRIDES.clear()
    assert len(recs) == 12
    # LLM extraction cost is recorded for every question that ended with rows
    built = [r for r in recs if r.get("interp")]
    assert built and all("interp_build" in r for r in built)
    assert all(r["interp_build"].get("prompt_tokens", 0) > 0 for r in built)
    # both blocks are present, v5 notes before the interp block (append order = mechanism order)
    later = [r for r in recs if r.get("interp_block") and r.get("memory_prefix")]
    assert later, "expected questions with both blocks"
    # interp block stays append-only per database
    for db in ("school", "shop"):
        bl = [r.get("interp_block", "") for r in recs if r["db_id"] == db]
        for a, b in zip(bl, bl[1:]):
            assert b.startswith(a)
    log = read_log(out)
    assert any(e["event"] == "publish" for e in log)


def test_reflection_baselines(data, tmp):
    OVERRIDES.clear()
    out = os.path.join(tmp, "run_reflect")
    recs = run(data, "tasks.json", out, "reflection_memory")
    assert all("reflection_build" in r and r["reflection_build"].get("completion_tokens", 0) > 0 for r in recs)
    for db in ("school", "shop"):
        rs = [r for r in recs if r["db_id"] == db]
        bl = [r.get("reflection_block", "") for r in rs]
        assert bl[0] == "" and bl[1].count("\n- ") == 1 and bl[-1].count("\n- ") == len(rs) - 1
        for a, b in zip(bl, bl[1:]):
            assert b.startswith(a), "reflection block must be append-only"
    lessons = json.load(open(os.path.join(out, "reflections", "school.json"), encoding="utf-8"))
    assert {le["signal"] for le in lessons} <= {"success", "failure"}

    out = os.path.join(tmp, "run_rb")
    recs = run(data, "tasks.json", out, "reasoning_bank")
    assert all(r["reasoning_bank_build"]["item"]["content"] for r in recs)
    assert all(r["reasoning_bank_build"]["label"] in ("success", "failure") for r in recs)
    bank = json.load(open(os.path.join(out, "reasoning_bank", "shop.json"), encoding="utf-8"))
    assert len(bank) == 6 and all({"title", "description", "content", "label"} <= set(it) for it in bank)
    # retrieval: notes go into the first user message, at most top_k=1 item
    with_notes = [r for r in recs if r["notes_injected"]]
    assert with_notes and all(r["notes_injected"].count("\n- [") == 1 for r in with_notes)
    assert all(r["notes_injected"].startswith("Strategies from your earlier attempts") for r in with_notes)


if __name__ == "__main__":
    tmp = tempfile.mkdtemp()
    try:
        test_atoms()
        test_extract()
        test_wilson_and_judge()
        test_parse_item()
        data = setup_data(tmp)
        test_interp_e2e_tombstone(data, tmp)
        test_interp_e2e_drop(data, tmp)
        test_combined_with_v5_and_llm_extract(data, tmp)
        test_reflection_baselines(data, tmp)
        print("all interpretive-memory / reflection-baseline tests passed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
