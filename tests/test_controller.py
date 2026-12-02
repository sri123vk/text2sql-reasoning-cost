#!/usr/bin/env python3
"""Tests for rr/controller.py: context features, the JSON model and decision rule, the cost
model's scale behaviour, and the mechanism inside the real harness (scripts/run_agent.py
--llm mock on the toy data): commit / stop, act-without-thought prefill, explore note,
verification probe and retrieval. No GPU, no BIRD.
Run: python tests/test_controller.py"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)

from rr.controller import (ARMS, CONT_ARMS, FEATURES, CatalogBytes, Controller,  # noqa: E402
                           ControllerModel, arm_of_step, ctx_features)


def step(i, action, arg="", error=False, n_rows=None, thought="t", ctoks=10, lat=0.5, obs="", ctx=1000):
    return {"i": i, "action": action, "arg": arg, "thought": thought, "obs": obs,
            "llm": {"completion_tokens": ctoks, "latency_s": lat, "finish_reason": "stop", "context_chars": ctx},
            "tool": {"error": error, "n_rows": n_rows, "truncated": False}}


def spec(fb=0.0, up=None, down=-30.0, tok=None, wh1=-30.0, wh1000=-30.0, pool=None, lam=1.0):
    """Heads ignore the features: constant logits / log-means. up/tok are per plan arm;
    pool = (up, tok, wh1, wh1000) of the pooled 'continue' head (default: the sql_think values)."""
    n = len(FEATURES)
    z = [0.0] * n
    up = up or {a: 0.0 for a in CONT_ARMS}
    tok = tok or {a: 0.0 for a in CONT_ARMS}
    pool = pool or (up["sql_think"], tok["sql_think"], wh1, wh1000)
    heads = {"fb": {"coef": z, "intercept": fb, "calib": [1.0, 0.0]},
             "down": {"coef": z, "intercept": down, "calib": [1.0, 0.0]},
             "up": {"coef": z, "intercept": pool[0], "calib": [1.0, 0.0]},
             "tok": {"coef": z, "intercept": pool[1], "y_unit": 1.0},
             "wh1": {"coef": z, "intercept": pool[2], "y_unit": 1.0},
             "wh1000": {"coef": z, "intercept": pool[3], "y_unit": 1.0}}
    for a in CONT_ARMS:
        heads[f"up_{a}"] = {"coef": z, "intercept": up[a], "calib": [1.0, 0.0]}
        heads[f"tok_{a}"] = {"coef": z, "intercept": tok[a], "y_unit": 1.0}
        heads[f"wh1_{a}"] = {"coef": z, "intercept": wh1, "y_unit": 1.0}
        heads[f"wh1000_{a}"] = {"coef": z, "intercept": wh1000, "y_unit": 1.0}
    return {"features": FEATURES, "mean": z, "scale": [1.0] * n, "clip": 5.0, "heads": heads,
            "cost_params": {"ms_per_token": 1000.0, "usd_per_llm_s": 1.0, "bq_usd_per_tib": 6.25,
                            "bq_min_mib": 10.0, "usd_per_prompt_token": 0.0},
            "lam_recommended": {"1": lam, "1000": lam}}


FREE = {a: -30.0 for a in CONT_ARMS}
# continuing gains nothing (up ~0) and costs ~1 token-$: stop as soon as there is a fallback
ALWAYS_STOP = spec(fb=0.0, up={a: -20.0 for a in CONT_ARMS})
# continuing is free and gains; sql_fast is the best plan arm
FAST = spec(up={"explore_think": -1.0, "explore_fast": -1.0, "sql_think": 0.0, "sql_fast": 1.0}, tok=FREE)
# metadata exploration best
EXPLORE = spec(up={"explore_think": 2.0, "explore_fast": -1.0, "sql_think": 0.0, "sql_fast": 0.0}, tok=FREE)
THINK = spec(up={"explore_think": 0.0, "explore_fast": -1.0, "sql_think": 1.0, "sql_fast": 0.0}, tok=FREE)


def test_features_and_arms():
    cb = CatalogBytes(None)
    steps = [step(0, "list_tables", n_rows=3, thought=""),
             step(1, "run_sql", "SELECT a FROM t", error=True, obs="Binder Error: column a not found"),
             step(2, "run_sql", "SELECT b FROM t", n_rows=4)]
    f = ctx_features(steps[:2], "nodb", cb)
    assert set(f) == set(FEATURES), set(f) ^ set(FEATURES)
    assert f["last_err_unknown"] == 1 and f["frac_thought"] == 0.5 and f["last_thought"] == 1
    assert f["log_ctx0"] > 0 and f["log_db_mb"] == 0
    assert arm_of_step(steps[0]) == "explore_fast" and arm_of_step(steps[2]) == "sql_think"
    assert arm_of_step(step(3, "describe_table", "t")) == "explore_think"


def test_catalog_bytes(tmp):
    cat = {"t": {"rows": 10, "columns": {"a": {"type": "BIGINT", "bytes": 80}, "b": {"type": "VARCHAR", "bytes": 500}},
                 "bytes": 580}}
    json.dump(cat, open(os.path.join(tmp, "catalog_db1.json"), "w"))
    cb = CatalogBytes(tmp)
    assert cb.db_bytes("db1") == 580
    assert cb.refs("db1", "SELECT a FROM t")[0] == 80
    assert cb.refs("db1", "SELECT * FROM t")[0] == 580
    assert cb.refs("db1", "SELECT 1")[0] == 0
    assert cb.col_bytes("db1", "T", "B") == 500


def test_decide_and_scale():
    with_fb = ctx_features([step(0, "run_sql", "SELECT 1", n_rows=1)])
    no_fb = ctx_features([step(0, "list_tables", n_rows=2)])
    m = ControllerModel(ALWAYS_STOP)
    assert m.decide(with_fb, 1.0, 1.0)[0] == "stop"
    assert m.decide(no_fb, 1.0, 1.0)[0] != "stop"  # no fallback query: never stop
    assert ControllerModel(FAST).decide(no_fb, 1.0, 1.0)[0] == "sql_fast"
    assert ControllerModel(EXPLORE).decide(no_fb, 1.0, 1.0)[0] == "explore_think"
    # the warehouse head: 1x prediction dominates at small scale, bytes x S at large scale
    assert ControllerModel.wh_at(1.0, 50.0, 1.0) == 1.0 and ControllerModel.wh_at(1.0, 50.0, 1000.0) == 50.0
    # a warehouse cost that only bites at large scale flips the decision to stop
    cm = ControllerModel(spec(up={a: 0.0 for a in CONT_ARMS}, tok=FREE, wh1=-30.0, wh1000=0.0))
    assert cm.decide(with_fb, 1.0, 1.0)[0] != "stop"   # gain 0.5 > $0.001
    assert cm.decide(with_fb, 1.0, 1000.0)[0] == "stop"  # gain 0.5 < $1
    # staleness risk: mu * stale_rate penalizes stop / fast arms when memory is in use
    c2 = ControllerModel(spec(up={"explore_think": -30.0, "explore_fast": -30.0, "sql_think": -30.0,
                                  "sql_fast": -30.0}, tok=FREE))
    assert c2.decide(with_fb, 1.0, 1.0)[0] == "stop"
    assert c2.decide(with_fb, 1.0, 1.0, mu=1.0, stale_rate=0.5, uses_memory=True)[0] == "explore_think"
    # restricted arms
    assert ControllerModel(FAST).decide(no_fb, 1.0, 1.0, allowed={"sql_think"})[0] == "sql_think"


def test_trained_model_file():
    p = os.path.join(ROOT, "results", "analysis", "controller", "model.json")
    if not os.path.exists(p):
        print("  (no trained model.json yet; skipped)")
        return
    m = ControllerModel.load(p)
    f = ctx_features([step(0, "list_tables", n_rows=8), step(1, "run_sql", "SELECT 1", n_rows=1)])
    tab = m.arm_table(f, 1000.0)
    assert set(tab) == set(ARMS) | {"continue"}
    for a, r in tab.items():
        assert 0 <= r["p"] <= 1 and r["c_llm"] >= 0 and r["c_sql"] >= 0, (a, r)


def _run_agent_module():
    spec_ = importlib.util.spec_from_file_location("run_agent_mod", os.path.join(ROOT, "scripts", "run_agent.py"))
    mod = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(mod)
    return mod


def run_harness(mod, tasks, db_dir, out, mechanisms, model_path=None, **kw):
    """run_agent.main with 'controller' resolved here, so the test does not depend on the
    registration line in rr/mechanisms.py."""
    orig = mod.build_mechanisms

    def build(names, out_dir, args):
        parts = [n.strip() for n in names.replace("+", ",").split(",") if n.strip()]
        mechs = orig(",".join(n for n in parts if n != "controller") or "none", out_dir, args)
        if "controller" in parts:
            mechs.append(Controller(model_path, **kw))
        return mechs

    mod.build_mechanisms = build
    try:
        mod.main(["--tasks", tasks, "--db-dir", db_dir, "--llm", "mock", "--mechanisms", mechanisms,
                  "--out", out, "--workers", "1"])
    finally:
        mod.build_mechanisms = orig
    with open(os.path.join(out, "trajectories.jsonl"), encoding="utf-8") as f:
        return {r["question_id"]: r for r in map(json.loads, f)}


def test_harness(tmp):
    py = sys.executable
    toy, data = os.path.join(tmp, "toy"), os.path.join(tmp, "toydata")
    subprocess.run([py, os.path.join(HERE, "make_toy_bird.py"), toy], check=True, capture_output=True)
    subprocess.run([py, os.path.join(ROOT, "scripts", "prepare_bird.py"), "--bird-dir", toy, "--out-dir", data],
                   check=True, capture_output=True)
    tasks, db_dir = os.path.join(data, "tasks.json"), os.path.join(data, "duckdb")
    mod = _run_agent_module()
    paths = {}
    for name, sp in (("stop", ALWAYS_STOP), ("fast", FAST), ("explore", EXPLORE), ("think", THINK)):
        paths[name] = os.path.join(tmp, f"{name}.json")
        json.dump(sp, open(paths[name], "w"))

    base = run_harness(mod, tasks, db_dir, os.path.join(tmp, "r_none"), "none")
    think = run_harness(mod, tasks, db_dir, os.path.join(tmp, "r_think"), "controller", paths["think"])
    assert len(base) == len(think) > 0
    # always choosing the normal plan (sql_think) leaves every trajectory unchanged and logs the decision
    for q, r in base.items():
        assert [s["raw"] for s in r["steps"]] == [s["raw"] for s in think[q]["steps"]], q
        assert think[q]["pred_sql"] == r["pred_sql"]
    infos = [s["controller_info"] for r in think.values() for s in r["steps"] if "controller_info" in s]
    assert infos and all(i["arm"] == "sql_think" and "c_llm" in i and "c_sql" in i for i in infos if "arm" in i)

    # always stop: commit (a synthesized submit of the fallback, 0 tokens) or stop with the fallback
    stop = run_harness(mod, tasks, db_dir, os.path.join(tmp, "r_stop"), "controller", paths["stop"], verify=False)
    n_commit = 0
    for q, r in stop.items():
        steps = r["steps"]
        first_ok = next((i for i, s in enumerate(steps) if s["action"] == "run_sql" and not s["tool"]["error"]), None)
        if first_ok is None:
            continue
        assert len(steps) <= first_ok + 2, (q, len(steps), first_ok)
        if r["status"] == "submitted":
            n_commit += 1
            last = steps[-1]
            assert last["action"] == "submit" and last["arg"] == steps[first_ok]["arg"]
            assert last["llm"]["completion_tokens"] == 0
            assert last["controller_info"]["applied"] == "commit"
        else:
            assert r["status"] == "stopped_fallback" and r["pred_sql"] == steps[first_ok]["arg"], r["status"]
    assert n_commit > 0

    # act without thought: every step after the first is generated from an 'Action:' prefill
    fast = run_harness(mod, tasks, db_dir, os.path.join(tmp, "r_fast"), "controller", paths["fast"])
    n_pref = sum(1 for r in fast.values() for s in r["steps"][1:] if s.get("prefill") == "Action:")
    assert n_pref > 0
    for r in fast.values():
        for s in r["steps"][1:]:
            assert s.get("prefill") == "Action:" and not s["thought"], s["raw"][:80]

    # explore arm: the warehouse note is appended to the latest observation
    exp = run_harness(mod, tasks, db_dir, os.path.join(tmp, "r_explore"), "controller", paths["explore"])
    assert any(s.get("controller_info", {}).get("arm") == "explore_think" for r in exp.values() for s in r["steps"])
    assert all(r["pred_sql"] == base[q]["pred_sql"] for q, r in exp.items())  # mock ignores the note


def test_verify_and_retrieve():
    """Unit-level: the verification probe cancels a commit on a many-to-many join; retrieval
    re-surfaces the schema lines for the tables a failing query touches."""
    class Res:
        def __init__(self, v):
            self.error, self.rows = None, [(v,)]

    class BE:
        def __init__(self):
            self.sql = []

        def execute(self, sql, max_rows=None, timeout_s=30):
            self.sql.append(sql)
            return Res(3)  # both sides non-unique

    tmp = tempfile.mkdtemp()
    try:
        p = os.path.join(tmp, "m.json")
        json.dump(ALWAYS_STOP, open(p, "w"))
        c = Controller(p, lam=1.0)  # continuing costs ~1 $: stop -> commit -> verify
        be = BE()
        st = {"steps": [step(0, "run_sql", "SELECT COUNT(*) FROM a JOIN b ON a.x = b.y", n_rows=1)], "backend": be}
        c.transform_messages([{"role": "system", "content": "sys\n- a(x INT, z INT)\n- b(y INT)"},
                              {"role": "user", "content": "Question: q"}], {}, st)
        c.observe_step({"db_id": "d"}, st["steps"][-1], st)
        info = st["steps"][-1]["controller_info"]
        assert info["arm"] == "stop" and info["verify"]["many_to_many"] == ["a.x = b.y"], info
        assert st["ctl_plan"]["realized"] == "think" and "many-to-many" in st["ctl_plan"]["verify_note"]
        assert len(be.sql) == 2 and "stop" not in st
        msgs = c.transform_messages([{"role": "system", "content": "s"}, {"role": "user", "content": "Obs"}], {}, st)
        assert "many-to-many" in msgs[-1]["content"]
        # retrieval after an unknown-column error
        c2 = Controller(os.path.join(tmp, "m.json"), lam=0.0)
        st2 = {"steps": [step(0, "run_sql", "SELECT q FROM a", error=True, obs='Binder Error: Referenced column "q" not found')],
               "backend": be}
        c2.transform_messages([{"role": "system", "content": "sys\n- a(x INT, z INT)"},
                               {"role": "user", "content": "Question: q"}], {}, st2)
        c2.observe_step({"db_id": "d"}, st2["steps"][-1], st2)
        assert "- a(x INT, z INT)" in st2["ctl_plan"].get("retrieve_text", ""), st2["ctl_plan"]
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def main():
    tmp = tempfile.mkdtemp(prefix="rr_controller_")
    try:
        test_features_and_arms()
        print("ok features/arms")
        test_catalog_bytes(tmp)
        print("ok catalog bytes")
        test_decide_and_scale()
        print("ok decide/scale/staleness")
        test_trained_model_file()
        print("ok trained model file")
        test_verify_and_retrieve()
        print("ok verify/retrieve")
        test_harness(tmp)
        print("ok harness (mock LLM)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("all controller tests passed")


if __name__ == "__main__":
    main()
