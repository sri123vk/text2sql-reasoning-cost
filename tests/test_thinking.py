#!/usr/bin/env python3
"""Tests for reasoning-model support: rr/llm.py (reasoning fields, chat_template_kwargs,
thinking_token_budget, client-side stop), rr/mock.py (reasoning emulation) and
rr/thinking_mechs.py inside the real harness (scripts/run_agent.py --llm mock on the toy data).
No GPU, no server, no BIRD. Run: python tests/test_thinking.py"""
import functools
import importlib.util
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.join(HERE, "..")
sys.path.insert(0, ROOT)

import rr.mock  # noqa: E402
from rr import thinking_mechs as tm  # noqa: E402
from rr.agent import STOP  # noqa: E402
from rr.llm import LLMResponse, OpenAICompatLLM, split_think  # noqa: E402


# ---------------------------------------------------------------- rr/llm.py, no server
class _FakeHTTP:
    """Replaces urllib.request.urlopen: records the request body, returns a canned response."""

    def __init__(self, message, finish="stop", usage=None):
        self.message, self.finish = message, finish
        self.usage = usage or {"prompt_tokens": 100, "completion_tokens": 40}
        self.bodies = []

    def __call__(self, req, timeout=None):
        self.bodies.append(json.loads(req.data))
        out = {"choices": [{"message": self.message, "finish_reason": self.finish}], "usage": self.usage}
        return _Ctx(io.BytesIO(json.dumps(out).encode()))


class _Ctx:
    def __init__(self, f):
        self.f = f

    def __enter__(self):
        return self.f

    def __exit__(self, *a):
        return False


def _with_fake(fake, fn):
    orig = urllib.request.urlopen
    urllib.request.urlopen = fake
    try:
        return fn()
    finally:
        urllib.request.urlopen = orig


MSGS = [{"role": "system", "content": "s"}, {"role": "user", "content": "Question: q"}]
TURN = "Thought: t\nAction: list_tables\nAction Input: none"


def test_llm_unchanged_without_options():
    fake = _FakeHTTP({"content": TURN})
    llm = OpenAICompatLLM("http://x/v1", "m")
    r = _with_fake(fake, lambda: llm.chat(MSGS, stop=STOP))
    body = fake.bodies[0]
    assert set(body) == {"model", "messages", "temperature", "max_tokens", "stop"}, body
    assert r.text == TURN and r.reasoning is None and r.reasoning_tokens is None and r.thinking is None
    # a content that happens to contain think tags is left alone when no reasoning option is used
    fake = _FakeHTTP({"content": "<think>x</think>" + TURN})
    r = _with_fake(fake, lambda: llm.chat(MSGS, stop=STOP))
    assert r.text.startswith("<think>")


def test_llm_reasoning_fields():
    llm = OpenAICompatLLM("http://x/v1", "m")
    # current vLLM: message.reasoning; usage without reasoning_tokens -> estimate
    fake = _FakeHTTP({"content": TURN, "reasoning": "a" * 300})
    r = _with_fake(fake, lambda: llm.chat(MSGS, stop=STOP, chat_template_kwargs={"enable_thinking": True}))
    assert fake.bodies[0]["chat_template_kwargs"] == {"enable_thinking": True}
    assert r.text == TURN and r.reasoning == "a" * 300 and r.thinking is True
    assert r.reasoning_tokens_source == "estimate" and 0 < r.reasoning_tokens < 40
    # older vLLM: message.reasoning_content, read even without a reasoning option
    fake = _FakeHTTP({"content": TURN, "reasoning_content": "because"},
                     usage={"prompt_tokens": 5, "completion_tokens": 9,
                            "completion_tokens_details": {"reasoning_tokens": 3}})
    r = _with_fake(fake, lambda: llm.chat(MSGS, stop=STOP))
    assert r.reasoning == "because" and r.reasoning_tokens == 3 and r.reasoning_tokens_source == "server"
    # server without a reasoning parser: the think block is split off the content
    fake = _FakeHTTP({"content": "<think>\nhmm\n</think>\n\n" + TURN})
    r = _with_fake(fake, lambda: llm.chat(MSGS, stop=STOP, chat_template_kwargs={"enable_thinking": True}))
    assert r.text == TURN and r.reasoning == "hmm"
    # thinking off but the parser put everything in reasoning: moved back to the content
    fake = _FakeHTTP({"content": None, "reasoning": TURN})
    r = _with_fake(fake, lambda: llm.chat(MSGS, stop=STOP, chat_template_kwargs={"enable_thinking": False}))
    assert r.text == TURN and r.reasoning is None and r.thinking is False
    # a stop string fired while thinking: no content, flagged
    fake = _FakeHTTP({"content": None, "reasoning": "let me see\n"})
    r = _with_fake(fake, lambda: llm.chat(MSGS, stop=STOP, chat_template_kwargs={"enable_thinking": True}))
    assert r.text == "" and r.stop_in_reasoning
    # thinking_token_budget and client defaults are sent
    llm2 = OpenAICompatLLM("http://x/v1", "m", chat_template_kwargs={"enable_thinking": False})
    fake = _FakeHTTP({"content": TURN})
    _with_fake(fake, lambda: llm2.chat(MSGS, stop=STOP, chat_template_kwargs={"enable_thinking": True},
                                       thinking_token_budget=256))
    assert fake.bodies[0]["chat_template_kwargs"] == {"enable_thinking": True}
    assert fake.bodies[0]["thinking_token_budget"] == 256


def test_llm_client_stop():
    llm = OpenAICompatLLM("http://x/v1", "m", stop_mode="client")
    fake = _FakeHTTP({"content": TURN + "\nObservation: made up\nThought: more", "reasoning": "r"},
                     finish="length")
    r = _with_fake(fake, lambda: llm.chat(MSGS, stop=STOP, chat_template_kwargs={"enable_thinking": True}))
    assert "stop" not in fake.bodies[0]
    assert r.text == TURN and r.client_stopped and r.finish_reason == "stop"
    # thinking off or a prefill: stop strings go to the server as before
    for kw in ({"chat_template_kwargs": {"enable_thinking": False}}, {"prefill": "Action:"}):
        fake = _FakeHTTP({"content": TURN})
        _with_fake(fake, lambda: llm.chat(MSGS, stop=STOP, **kw))
        assert fake.bodies[0]["stop"] == STOP, kw


def test_split_think():
    assert split_think("<think>\na\n</think>\n\nB") == ("a", "B")
    assert split_think("<think>\nunfinished") == ("unfinished", "")
    assert split_think("plain") == (None, "plain")


# ---------------------------------------------------------------- rr/mock.py
def _task():
    return {"question_id": 1, "db_id": "d", "question": "How many?", "gold_sql": "SELECT COUNT(*) FROM t"}


def test_mock():
    t = _task()
    msgs = [{"role": "system", "content": "s"}, {"role": "user", "content": "Question: How many?"}]
    plain = rr.mock.MockLLM({"How many?": t}).chat(msgs, stop=STOP)
    same = rr.mock.MockLLM({"How many?": t}, reasoning=True).chat(msgs, stop=STOP,
                                                                  chat_template_kwargs={"enable_thinking": False})
    assert plain.text == same.text and plain.completion_tokens == same.completion_tokens
    assert plain.reasoning is None and same.reasoning is None
    on = rr.mock.MockLLM({"How many?": t}, reasoning=True).chat(msgs, stop=STOP)
    assert on.text == plain.text and on.reasoning and on.reasoning_tokens > 0
    assert on.completion_tokens == plain.completion_tokens + on.reasoning_tokens
    cap = rr.mock.MockLLM({"How many?": t}, reasoning=True).chat(msgs, stop=STOP, thinking_token_budget=10)
    assert cap.reasoning_tokens <= 10 and cap.text == plain.text
    short = rr.mock.MockLLM({"How many?": t}, reasoning=True).chat(msgs, stop=STOP, max_tokens=8)
    assert short.text == "" and short.finish_reason == "length"
    leak = rr.mock.MockLLM({"How many?": t}, reasoning=True, reasoning_leak_stop=True).chat(msgs, stop=STOP)
    assert leak.text == "" and leak.stop_in_reasoning
    leak_c = rr.mock.MockLLM({"How many?": t}, reasoning=True, reasoning_leak_stop=True,
                             stop_mode="client").chat(msgs, stop=STOP)
    assert leak_c.text == plain.text and not leak_c.stop_in_reasoning
    inline = rr.mock.MockLLM({"How many?": t}, reasoning=True, reasoning_field="inline").chat(msgs, stop=STOP)
    assert inline.text == plain.text and inline.reasoning
    pre = rr.mock.MockLLM({"How many?": t}, reasoning=True).chat(msgs, stop=STOP, prefill="Thought:")
    assert pre.reasoning is None  # a pre-filled turn never thinks


# ---------------------------------------------------------------- harness
def _run_agent_module():
    spec_ = importlib.util.spec_from_file_location("run_agent_mod_think", os.path.join(ROOT, "scripts", "run_agent.py"))
    mod = importlib.util.module_from_spec(spec_)
    spec_.loader.exec_module(mod)
    return mod


class _Knobs:
    pass


def run_harness(mod, tasks, db_dir, out, mechanisms, mock_kw=None, knobs=None):
    """run_agent.main with the thinking mechanisms resolved here (the test does not depend on
    the registration lines in rr/mechanisms.py) and a reasoning mock."""
    orig_build, orig_mock = mod.build_mechanisms, rr.mock.MockLLM
    names = [n.strip() for n in mechanisms.replace("+", ",").split(",") if n.strip()]

    def build(_names, out_dir, args):
        for k, v in (knobs or {}).items():
            setattr(args, k, v)
        rest = ",".join(n for n in names if n not in tm.NAMES) or "none"
        return [tm.build(n, args) for n in names if n in tm.NAMES] + orig_build(rest, out_dir, args)

    mod.build_mechanisms = build
    rr.mock.MockLLM = functools.partial(orig_mock, **(mock_kw if mock_kw is not None else {"reasoning": True}))
    try:
        mod.main(["--tasks", tasks, "--db-dir", db_dir, "--llm", "mock", "--mechanisms", mechanisms,
                  "--out", out, "--workers", "1", "--db-threads", "1"])
    finally:
        mod.build_mechanisms, rr.mock.MockLLM = orig_build, orig_mock
    with open(os.path.join(out, "trajectories.jsonl"), encoding="utf-8") as f:
        return {r["question_id"]: r for r in map(json.loads, f)}


def _raws(r):
    return [s["raw"] for s in r["steps"]]


def test_harness(tmp):
    py = sys.executable
    toy, data = os.path.join(tmp, "toy"), os.path.join(tmp, "toydata")
    subprocess.run([py, os.path.join(HERE, "make_toy_bird.py"), toy], check=True, capture_output=True)
    subprocess.run([py, os.path.join(ROOT, "scripts", "prepare_bird.py"), "--bird-dir", toy, "--out-dir", data],
                   check=True, capture_output=True)
    tasks, db_dir = os.path.join(data, "tasks.json"), os.path.join(data, "duckdb")
    mod = _run_agent_module()
    o = lambda n: os.path.join(tmp, n)  # noqa: E731

    base = run_harness(mod, tasks, db_dir, o("base"), "none", mock_kw={})
    off = run_harness(mod, tasks, db_dir, o("off"), "think_off")
    on = run_harness(mod, tasks, db_dir, o("on"), "think_on")
    assert len(base) == len(off) == len(on) > 0
    for q, r in base.items():
        # thinking off on a thinking model = the plain mock; thinking on adds hidden reasoning only
        assert _raws(r) == _raws(off[q]) == _raws(on[q]), q
        assert r["pred_sql"] == off[q]["pred_sql"] == on[q]["pred_sql"]
        assert all(s["think"]["thinking"] is False and not s["think"]["reasoning_tokens"] for s in off[q]["steps"])
        assert all(s["think"]["thinking"] and s["think"]["reasoning_tokens"] > 0 and s["reasoning"]
                   for s in on[q]["steps"])
        assert on[q]["think_summary"]["steps_thinking"] == len(on[q]["steps"])
        # the reasoning never enters the history: same prompts, so same prompt tokens
        assert [s["llm"]["prompt_tokens"] for s in r["steps"]] == [s["llm"]["prompt_tokens"] for s in on[q]["steps"]]
        assert sum(s["llm"]["completion_tokens"] for s in on[q]["steps"]) > \
            sum(s["llm"]["completion_tokens"] for s in r["steps"])

    # budget, server mode: every step's reasoning is capped, the turns are unchanged
    bud = run_harness(mod, tasks, db_dir, o("bud"), "think_budget",
                      knobs={"think_budget": 20, "think_budget_mode": "server"})
    for q, r in bud.items():
        assert _raws(r) == _raws(base[q]), q
        assert all(s["think"]["reasoning_tokens"] <= 20 and s["think"]["budget_mode"] == "server" for s in r["steps"])
    # budget, client mode: max_tokens = budget; a step that runs out is continued past a closed think block
    bc = run_harness(mod, tasks, db_dir, o("bud_client"), "think_budget",
                     knobs={"think_budget": 20, "think_budget_mode": "client"})
    exceeded = [s for r in bc.values() for s in r["steps"] if s["think"].get("budget_exceeded")]
    assert exceeded, "the mock thinks for 45+ words, so a 20-token cap must be exceeded"
    for q, r in bc.items():
        assert r["status"] == base[q]["status"], q

    # stop string inside thinking: server-side stop ends the turn in the think block -> format errors;
    # stop_mode client keeps the turns intact
    leak = run_harness(mod, tasks, db_dir, o("leak"), "think_on", mock_kw={"reasoning": True, "reasoning_leak_stop": True})
    assert all(s["think"]["stop_in_reasoning"] and s["action"] == "format_error" for r in leak.values() for s in r["steps"])
    leak_c = run_harness(mod, tasks, db_dir, o("leak_c"), "think_on",
                         mock_kw={"reasoning": True, "reasoning_leak_stop": True, "stop_mode": "client"})
    for q, r in leak_c.items():
        assert _raws(r) == _raws(base[q]), q

    # ugt_think: the mock's probe is certain, so tau 0.5 never thinks (except after errors) and tau > 1 always thinks
    ug = run_harness(mod, tasks, db_dir, o("ugt_lo"), "ugt_think",
                     knobs={"ugt_tau_run": 0.5, "ugt_tau_explore": 0.5, "ugt_tau_submit": 1.1})
    modes = [s["think"]["mode"] for r in ug.values() for s in r["steps"]]
    assert "no_think" in modes, set(modes)
    # tau_submit 1.1: a predicted submit is never confident, so it is the only step that thinks
    assert all(s["think"]["action"] == "submit" for r in ug.values() for s in r["steps"]
               if s["think"]["mode"] == "think")
    for r in ug.values():
        for i, s in enumerate(r["steps"]):
            if s["think"]["mode"] == "no_think":
                assert not s["think"]["reasoning_tokens"] and s["think"]["p"] >= 0.5
            if i and (r["steps"][i - 1]["tool"]["error"] or r["steps"][i - 1]["action"] == "format_error"):
                assert s["think"]["mode"] == "think_after_error"
    for q, r in ug.items():
        assert _raws(r) == _raws(base[q]), q
    # the probe is also logged as ugt_info, so scripts/calibrate_ugt.py reads it unchanged
    assert any(s.get("ugt_info", {}).get("action") for r in ug.values() for s in r["steps"])
    ug_hi = run_harness(mod, tasks, db_dir, o("ugt_hi"), "ugt_think",
                        knobs={"ugt_tau_run": 1.1, "ugt_tau_explore": 1.1, "ugt_tau_submit": 1.1})
    assert all(s["think"]["thinking"] for r in ug_hi.values() for s in r["steps"])
    ug_c = run_harness(mod, tasks, db_dir, o("ugt_commit"), "ugt_think",
                       knobs={"ugt_tau_run": 0.5, "ugt_tau_explore": 0.5, "ugt_tau_submit": 0.5})
    assert any(s["think"]["mode"] == "commit" for r in ug_c.values() for s in r["steps"])

    # think_mem_gate: exploration drafts kept; a run_sql on tables not yet seen thinks; with memory,
    # later questions keep run_sql drafts on tables whose schema is in the notes
    mg = run_harness(mod, tasks, db_dir, o("memgate"), "think_mem_gate+db_memory_v5")
    gates = [s["think"].get("gate") for r in mg.values() for s in r["steps"] if "gate" in s["think"]]
    assert "explore" in gates, gates
    assert "tables_in_memory_and_runs" in gates, gates
    for r in mg.values():
        for s in r["steps"]:
            th = s["think"]
            if th["mode"] == "draft_kept":
                assert th["thinking"] is False and not th["reasoning_tokens"]
            if th["mode"] == "think" and "draft_wasted_tokens" in th:
                assert th["reasoning_tokens"] > 0
                # the step's completion tokens include the dropped draft
                assert s["llm"]["completion_tokens"] >= th["draft_wasted_tokens"] + th["reasoning_tokens"]
    for q, r in mg.items():
        assert r["status"].startswith(("submitted", "max_steps")), r["status"]


def main():
    tmp = tempfile.mkdtemp(prefix="rr_thinking_")
    try:
        test_split_think()
        test_llm_unchanged_without_options()
        test_llm_reasoning_fields()
        test_llm_client_stop()
        print("ok llm")
        test_mock()
        print("ok mock")
        test_harness(tmp)
        print("ok harness (mock LLM): think_off, think_on, think_budget, ugt_think, think_mem_gate")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("all thinking tests passed")


if __name__ == "__main__":
    main()
