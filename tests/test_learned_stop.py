#!/usr/bin/env python3
"""Tests for rr/learned_stop.py: features, the JSON model, and the mechanism inside the
real harness (scripts/run_agent.py --llm mock on the toy data). No GPU, no BIRD.
Run: python tests/test_learned_stop.py"""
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

from rr.learned_stop import FEATURES, LearnedStop, StopModel, step_features  # noqa: E402


def step(i, action, arg="", error=False, n_rows=None, thought="t", ctoks=10, lat=0.5, **kw):
    s = {"i": i, "action": action, "arg": arg, "thought": thought, "obs": "",
         "llm": {"completion_tokens": ctoks, "latency_s": lat, "finish_reason": "stop"},
         "tool": {"error": error, "n_rows": n_rows, "truncated": False}}
    s.update(kw)
    return s


def spec(up_b, down_b, cost_b, value=1.0):
    """A model whose heads ignore the features: constant p_up, p_down, cost."""
    n = len(FEATURES)
    return {"features": FEATURES, "mean": [0.0] * n, "scale": [1.0] * n,
            "up": {"coef": [0.0] * n, "intercept": up_b, "calib": [1.0, 0.0]},
            "down": {"coef": [0.0] * n, "intercept": down_b, "calib": [1.0, 0.0]},
            "cost": {"coef": [0.0] * n, "intercept": cost_b},
            "value": value, "require_fallback": True, "min_steps": 1}


ALWAYS_STOP = spec(-20.0, -20.0, 5.0)    # gain ~0, cost e^5: stop as soon as there is a fallback
NEVER_STOP = spec(20.0, -20.0, -20.0, 1000.0)  # gain ~1 * 1000 >> cost


def test_features():
    steps = [step(0, "list_tables", n_rows=3),
             step(1, "run_sql", "SELECT a FROM t", error=True),
             step(2, "run_sql", "SELECT a FROM t", error=True),
             step(3, "run_sql", "SELECT b FROM t", n_rows=4, ugt_info={"p": 0.7, "mode": "thought"}),
             step(4, "format_error", error=True)]
    f = step_features(steps)
    assert set(f) == set(FEATURES), set(f) ^ set(FEATURES)
    assert f["t"] == 5 and f["n_run"] == 3 and f["n_format_err"] == 1
    assert f["err_streak"] == 1 and f["n_errors"] == 3
    assert f["max_repeat"] == 2 and f["n_distinct_sql"] == 2
    assert f["has_fallback"] == 1 and f["fallback_nonempty"] == 1 and f["steps_since_fallback"] == 1
    assert f["has_ugt"] == 1 and abs(f["ugt_p_min"] - 0.7) < 1e-9 and f["ugt_thought_last"] == 0
    assert 0 < f["sql_sim_last2"] < 1 and f["last_format"] == 1
    f0 = step_features(steps[:1])
    assert f0["has_fallback"] == 0 and f0["sql_sim_last2"] == 0 and f0["ugt_p_last"] == 1.0


def test_model_decide(tmp):
    p = os.path.join(tmp, "m.json")
    json.dump(ALWAYS_STOP, open(p, "w"))
    m = StopModel.load(p)
    with_fb = step_features([step(0, "run_sql", "SELECT 1", n_rows=1)])
    no_fb = step_features([step(0, "list_tables", n_rows=2)])
    assert m.decide(with_fb, 1.0)[0] is True
    assert m.decide(no_fb, 1.0)[0] is False  # no fallback query: never stop
    assert StopModel(NEVER_STOP).decide(with_fb, 1000.0)[0] is False
    # value sweep: the same prediction flips from stop to continue as value grows
    mid = StopModel(spec(0.0, -20.0, 0.0))  # p_up=0.5, cost=1s
    assert mid.decide(with_fb, 1.0)[0] and not mid.decide(with_fb, 3.0)[0]
    # mechanism hook
    mech = LearnedStop(p)
    st = {"steps": [step(0, "run_sql", "SELECT 1", n_rows=1)]}
    mech.observe_step({}, st["steps"][-1], st)
    assert st.get("stop", "").startswith("learned_stop"), st
    st = {"steps": [step(0, "submit", "SELECT 1", n_rows=1)]}
    mech.observe_step({}, st["steps"][-1], st)
    assert "stop" not in st  # a successful submit ends the question anyway


def test_trained_model_file():
    p = os.path.join(ROOT, "results", "analysis", "learned_stop", "model.json")
    if not os.path.exists(p):
        print("  (no trained model.json yet; skipped)")
        return
    m = LearnedStop(p)
    pr = m.model.predict(step_features([step(0, "list_tables", n_rows=8),
                                        step(1, "run_sql", "SELECT 1", n_rows=1)]))
    assert 0 <= pr["p_up"] <= 1 and 0 <= pr["p_down"] <= 1 and pr["cost_s"] > 0, pr


def _run_agent_module():
    spec_ = importlib.util.spec_from_file_location("run_agent_mod", os.path.join(ROOT, "scripts", "run_agent.py"))
    mod = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(mod)
    return mod


def run_harness(mod, tasks, db_dir, out, mechanisms, model_path=None):
    """run_agent.main with 'learned_stop' resolved here, so the test does not depend on the
    registration line in rr/mechanisms.py (it passes the same way after registration)."""
    orig = mod.build_mechanisms

    def build(names, out_dir, args):
        parts = [n for n in names.replace("+", ",").split(",") if n.strip()]
        rest = ",".join(n for n in parts if n.strip() != "learned_stop") or "none"
        mechs = orig(rest, out_dir, args)
        if "learned_stop" in [n.strip() for n in parts]:
            mechs.append(LearnedStop(model_path))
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
    stop_p, never_p = os.path.join(tmp, "stop.json"), os.path.join(tmp, "never.json")
    json.dump(ALWAYS_STOP, open(stop_p, "w"))
    json.dump(NEVER_STOP, open(never_p, "w"))

    base = run_harness(mod, tasks, db_dir, os.path.join(tmp, "r_none"), "none")
    never = run_harness(mod, tasks, db_dir, os.path.join(tmp, "r_never"), "learned_stop", never_p)
    stop = run_harness(mod, tasks, db_dir, os.path.join(tmp, "r_stop"), "learned_stop", stop_p)
    assert len(base) == len(never) == len(stop) > 0

    # a policy that never stops leaves every trajectory unchanged, and logs its predictions
    for q, r in base.items():
        assert [s["raw"] for s in r["steps"]] == [s["raw"] for s in never[q]["steps"]], q
        assert never[q]["pred_sql"] == r["pred_sql"]
    assert any("learned_stop_info" in s for r in never.values() for s in r["steps"])

    # a policy that always stops ends a question right after its first successful run_sql
    # (unless that same step was a submit) and falls back to that query, as LoopStop does
    n_stopped = 0
    for q, r in stop.items():
        steps = r["steps"]
        first_ok = next((i for i, s in enumerate(steps) if s["action"] == "run_sql" and not s["tool"]["error"]), None)
        if r["status"] == "stopped_fallback":
            n_stopped += 1
            assert first_ok == len(steps) - 1, (q, first_ok, len(steps))
            assert r["pred_sql"] == steps[first_ok]["arg"]
            assert steps[-1]["learned_stop_info"]["stop"] is True
        else:
            assert first_ok is None, (q, r["status"])
        assert len(steps) <= len(base[q]["steps"])
    assert n_stopped > 0, "the mock agent drafts with run_sql before submitting; some stop expected"

    # combined with loop_stop it still works (both set state['stop'])
    both = run_harness(mod, tasks, db_dir, os.path.join(tmp, "r_both"), "loop_stop+learned_stop", stop_p)
    assert sum(r["status"] == "stopped_fallback" for r in both.values()) == n_stopped


def main():
    tmp = tempfile.mkdtemp(prefix="rr_learned_stop_")
    try:
        test_features()
        print("ok features")
        test_model_decide(tmp)
        print("ok model/decide")
        test_trained_model_file()
        print("ok trained model file")
        test_harness(tmp)
        print("ok harness (mock LLM)")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("all learned_stop tests passed")


if __name__ == "__main__":
    main()
