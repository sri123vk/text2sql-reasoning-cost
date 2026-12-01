#!/usr/bin/env python3
"""Tests for rr/replay.py: record a mock-LLM run on the toy BIRD data, replay it from the
recording, and check that the two runs produce identical trajectories.
Run: python tests/test_replay.py   (needs duckdb; no LLM, no GPU; ~5 s)

The runs go through scripts/run_agent.py itself. run_agent.py has no --record-llm /
--replay-llm flags yet, so the test swaps rr.mock.MockLLM for a factory that returns the
wrapped client (the same objects the flags would build; see docs/ARTIFACT_README.md).
Both runs use --db-threads 1: multi-threaded DuckDB returns unordered rows in a varying
order, which changes the next prompt and makes the replay miss (rr/replay.py docstring)."""
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, ROOT)

import rr.mock  # noqa: E402
ORIG_MOCK = rr.mock.MockLLM
from rr.replay import CALLS_FILE, RecordingLLM, ReplayLLM, ReplayMiss, request_hash  # noqa: E402

# per-run timing that depends on the machine, not on the LLM: excluded from the comparison
VOLATILE_REC = ("wall_s",)
VOLATILE_TOOL = ("db_latency_s",)
CONDITIONS = [
    ("none", []),
    ("short_thoughts+loop_stop+db_memory_prefix", []),
    ("short_thoughts+loop_stop+db_memory_v5+trust_memory+ugt", ["--memory-echo-chars", "2000"]),
]


def load_run_agent():
    spec = importlib.util.spec_from_file_location("run_agent", os.path.join(ROOT, "scripts", "run_agent.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def build_toy(tmp):
    """Toy BIRD (2 databases, 12 questions) converted to DuckDB like the real data."""
    toy, data = os.path.join(tmp, "toy"), os.path.join(tmp, "toydata")
    subprocess.run([sys.executable, os.path.join(ROOT, "tests", "make_toy_bird.py"), toy],
                   check=True, capture_output=True)
    subprocess.run([sys.executable, os.path.join(ROOT, "scripts", "prepare_bird.py"), "--bird-dir", toy,
                    "--out-dir", data], check=True, capture_output=True)
    return os.path.join(data, "tasks.json"), os.path.join(data, "duckdb")


def run(run_agent, tasks, db_dir, out, mechs, extra, factory):
    """One run_agent.py invocation with rr.mock.MockLLM replaced by `factory`."""
    orig = rr.mock.MockLLM
    rr.mock.MockLLM = factory
    try:
        run_agent.main(["--tasks", tasks, "--db-dir", db_dir, "--llm", "mock", "--use-evidence",
                        "--mechanisms", mechs, "--out", out, "--workers", "2",
                        "--db-threads", "1"] + extra)
    finally:
        rr.mock.MockLLM = orig


def trajectories(out):
    recs = {}
    with open(os.path.join(out, "trajectories.jsonl"), encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            for k in VOLATILE_REC:
                r.pop(k, None)
            for s in r["steps"]:
                for k in VOLATILE_TOOL:
                    s["tool"].pop(k, None)
            recs[r["question_id"]] = r
    return recs


def test_record_replay(tmp, run_agent, tasks, db_dir):
    for i, (mechs, extra) in enumerate(CONDITIONS):
        rec_out, rep_out = os.path.join(tmp, f"rec{i}"), os.path.join(tmp, f"rep{i}")
        recorders = []

        def record_factory(*a, **kw):
            r = RecordingLLM(ORIG_MOCK(*a, **kw), rec_out)
            recorders.append(r)
            return r

        replayers = []

        def replay_factory(*a, **kw):
            r = ReplayLLM(os.path.join(rec_out, CALLS_FILE))
            replayers.append(r)
            return r

        run(run_agent, tasks, db_dir, rec_out, mechs, extra, record_factory)
        calls = [json.loads(x) for x in open(os.path.join(rec_out, CALLS_FILE), encoding="utf-8")]
        a = trajectories(rec_out)
        n_steps = sum(len(r["steps"]) for r in a.values())
        assert len(a) == 12, len(a)
        assert len(calls) >= n_steps, (len(calls), n_steps)  # ugt adds probe calls
        assert all("response" in c and c["hash"] for c in calls)

        run(run_agent, tasks, db_dir, rep_out, mechs, extra, replay_factory)
        b = trajectories(rep_out)
        assert set(a) == set(b)
        for q in a:
            assert a[q] == b[q], f"{mechs}: question {q} differs after replay"
        rp = replayers[0]
        assert rp.hits == len(calls), (rp.hits, len(calls))
        assert rp.unused() == 0
        print(f"  replay identical: {mechs} ({len(a)} questions, {n_steps} steps, {len(calls)} LLM calls)")


def test_miss_and_errors(tmp):
    path = os.path.join(tmp, "unit")

    class Fake:
        model = "fake"

        def __init__(self):
            self.n = 0

        def chat(self, messages, **kw):
            self.n += 1
            if "boom" in messages[-1]["content"]:
                raise RuntimeError("HTTP 400: context too long")
            return rr.mock.LLMResponse(f"answer {self.n}", 10, 2, 8, 0.5, "stop",
                                       top_logprobs=[[(" a", -0.1), (" b", -2.0)]], raw={"id": self.n})

    rec = RecordingLLM(Fake(), path)
    assert rec.model == "fake"  # attribute pass-through
    m1 = [{"role": "system", "content": "sys"}, {"role": "user", "content": "Question: q1\n\nHint: h"}]
    r1 = rec.chat(m1, stop=["Observation:"], top_logprobs=2)
    r2 = rec.chat(m1, stop=["Observation:"], top_logprobs=2)  # same request twice, different answers
    try:
        rec.chat([{"role": "user", "content": "boom"}])
        raise AssertionError("error not propagated")
    except RuntimeError:
        pass
    rp = ReplayLLM(path)
    assert len(rp) == 3
    x1 = rp.chat(m1, stop=["Observation:"], top_logprobs=2)
    x2 = rp.chat(m1, stop=["Observation:"], top_logprobs=2)
    assert (x1.text, x2.text) == (r1.text, r2.text) == ("answer 1", "answer 2")
    assert x1.top_logprobs == r1.top_logprobs and x1.raw == r1.raw and x1.cached_tokens == 8
    try:
        rp.chat(m1, stop=["Observation:"], top_logprobs=2)
        raise AssertionError("third occurrence must miss in strict mode")
    except ReplayMiss as e:
        assert "recorded 2 time(s)" in str(e)
    lax = ReplayLLM(path, strict=False)
    lax.chat(m1, stop=["Observation:"], top_logprobs=2)
    lax.chat(m1, stop=["Observation:"], top_logprobs=2)
    assert lax.chat(m1, stop=["Observation:"], top_logprobs=2).text == "answer 2"
    try:
        ReplayLLM(path).chat([{"role": "user", "content": "boom"}])
        raise AssertionError("recorded error must be replayed")
    except RuntimeError as e:
        assert "context too long" in str(e)
    # a changed prompt is a miss with a readable diff
    m2 = copy.deepcopy(m1)
    m2[1]["content"] = "Question: q1\n\nHint: a different hint"
    try:
        ReplayLLM(path).chat(m2, stop=["Observation:"], top_logprobs=2)
        raise AssertionError("changed prompt must miss")
    except ReplayMiss as e:
        s = str(e)
        assert "replay miss" in s and "first differs at message 1" in s, s
    # kwargs are part of the request
    assert request_hash(m1, {"stop": ["x"]}) != request_hash(m1, {"stop": ["y"]})
    assert request_hash(m1, {"seed": None}) == request_hash(m1, {})
    print("  replay unit checks passed (repeats, errors, misses)")


def main():
    tmp = tempfile.mkdtemp(prefix="rr_replay_")
    try:
        tasks, db_dir = build_toy(tmp)
        test_miss_and_errors(tmp)
        test_record_replay(tmp, load_run_agent(), tasks, db_dir)
        print("all replay tests passed")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
