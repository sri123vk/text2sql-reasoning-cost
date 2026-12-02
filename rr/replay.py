"""Recorded LLM calls for exact replay.

RecordingLLM wraps any client with the `chat(messages, **kwargs) -> LLMResponse` interface
(OpenAICompatLLM, MockLLM) and appends every request and its full response to
`<out>/llm_calls.jsonl`, one JSON object per call:

    {"hash": <sha256 of the canonical request>, "n": <occurrence of this hash, 0-based>,
     "request": {"messages": [...], "kwargs": {...}},
     "response": {"text", "prompt_tokens", "completion_tokens", "cached_tokens", "latency_s",
                  "finish_reason", "top_logprobs", "raw"}}            # or "error": "<message>"

ReplayLLM serves those responses back by request hash, so a run can be re-executed exactly
(same trajectories, token counts and LLM latencies) without a GPU or a server: every
downstream piece (parser, tools, mechanisms, memory, scoring, analysis) runs for real, only
the model is replaced by the recording. A request whose hash is not in the file raises
ReplayMiss, which names the question and the first differing message so a code change
that alters a prompt is caught instead of silently answered.

Determinism of the database side: replay is exact only if every observation the agent sees
is reproduced byte for byte, because observations become part of the next prompt. DuckDB
with several threads returns rows of SELECT DISTINCT / GROUP BY without ORDER BY in a
varying order (found by tests/test_replay.py: 2 of 12 toy questions missed), so record and
replay with `--db-threads 1`. Timing fields that do not reach the prompt (wall_s,
db_latency_s) still differ between the two runs.

Identical requests can occur more than once (e.g. the same question in two orders, or a
retry). The k-th occurrence of a hash is served the k-th recorded response for that hash;
past the last recorded one, `strict=True` raises and `strict=False` repeats the last.

What is hashed: the messages (role + content, in order) and every keyword argument the
agent passes (stop, seed, prefill, temperature, max_tokens, top_logprobs, stop_override,
extra). Model name and server URL are not hashed (they are recorded in config.json);
`include_model=True` adds the wrapped client's `.model` to the hash.

Existing results (results/v3..v5/*/scored.jsonl.gz) cannot be converted into replay files:
they store each step's raw reply and token counts, but not the exact prompt of each call
(the system prompt, the memory/notes block as it stood at that call, and the transformed
message list that mechanisms such as mask_obs, ugt or loop_stop produce). Without the
prompts there is no request hash, so those runs can only be re-scored and re-analysed, not
re-executed. Record from now on (see docs/ARTIFACT_README.md):

    run_agent.py ... --record-llm      # writes <out>/llm_calls.jsonl next to trajectories.jsonl
    run_agent.py ... --replay-llm <path/to/llm_calls.jsonl> --out <new dir>
"""
import hashlib
import json
import os
import threading

from .llm import LLMResponse

CALLS_FILE = "llm_calls.jsonl"
_RESP_FIELDS = ("text", "prompt_tokens", "completion_tokens", "cached_tokens", "latency_s",
                "finish_reason", "top_logprobs", "raw", "reasoning", "reasoning_tokens",
                "reasoning_tokens_source", "thinking", "stop_in_reasoning")


class ReplayMiss(KeyError):
    """A request that the replay file does not contain."""

    def __str__(self):  # KeyError would repr() the message
        return self.args[0] if self.args else "replay miss"


def _canon(obj):
    """JSON-safe, order-stable form of a request (tuples -> lists, sets -> sorted lists)."""
    if isinstance(obj, dict):
        return {str(k): _canon(v) for k, v in sorted(obj.items(), key=lambda kv: str(kv[0]))}
    if isinstance(obj, (list, tuple)):
        return [_canon(x) for x in obj]
    if isinstance(obj, set):
        return sorted(_canon(x) for x in obj)
    if obj is None or isinstance(obj, (str, int, float, bool)):
        return obj
    return repr(obj)


def request_payload(messages, kwargs, model=None):
    msgs = [{"role": m.get("role"), "content": m.get("content")} for m in messages]
    kw = {k: v for k, v in kwargs.items() if v is not None}
    p = {"messages": msgs, "kwargs": _canon(kw)}
    if model is not None:
        p["model"] = model
    return p


def request_hash(messages, kwargs, model=None):
    s = json.dumps(request_payload(messages, kwargs, model), sort_keys=True, ensure_ascii=False,
                   separators=(",", ":"))
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def response_to_dict(resp):
    d = {k: getattr(resp, k, None) for k in _RESP_FIELDS}
    if d["top_logprobs"] is not None:
        d["top_logprobs"] = [[list(t) for t in pos] for pos in d["top_logprobs"]]
    return d


def response_from_dict(d):
    tl = d.get("top_logprobs")
    if tl is not None:
        tl = [[tuple(t) for t in pos] for pos in tl]
    return LLMResponse(text=d["text"], prompt_tokens=d["prompt_tokens"],
                       completion_tokens=d["completion_tokens"], cached_tokens=d.get("cached_tokens"),
                       latency_s=d["latency_s"], finish_reason=d.get("finish_reason"), top_logprobs=tl,
                       raw=json.loads(json.dumps(d["raw"])) if d.get("raw") is not None else None,
                       **{k: d.get(k) for k in ("reasoning", "reasoning_tokens", "reasoning_tokens_source",
                                                "thinking", "stop_in_reasoning") if k in d})


def _question_of(messages):
    for m in messages:
        if m.get("role") == "user":
            return (m.get("content") or "").split("\n\n")[0][:160]
    return "?"


class RecordingLLM:
    """Pass-through wrapper that logs each call to <out_dir>/llm_calls.jsonl (thread safe,
    append mode, so a resumed run keeps the calls of its first part)."""

    def __init__(self, inner, out_dir, include_model=False, keep_raw=True, filename=CALLS_FILE):
        self.inner = inner
        os.makedirs(out_dir, exist_ok=True)
        self.path = os.path.join(out_dir, filename)
        self.include_model = include_model
        self.keep_raw = keep_raw
        self._lock = threading.Lock()
        self._seen = {}

    def __getattr__(self, name):  # model, temperature, ... of the wrapped client
        return getattr(self.inner, name)

    def chat(self, messages, **kwargs):
        model = getattr(self.inner, "model", None) if self.include_model else None
        payload = request_payload(messages, kwargs, model)
        h = request_hash(messages, kwargs, model)
        rec = {"hash": h, "request": payload}
        try:
            resp = self.inner.chat(messages, **kwargs)
        except Exception as e:  # noqa: BLE001 - recorded, then re-raised unchanged
            rec["error"] = f"{type(e).__name__}: {e}"
            self._write(h, rec)
            raise
        d = response_to_dict(resp)
        if not self.keep_raw:
            d["raw"] = None
        rec["response"] = d
        self._write(h, rec)
        return resp

    def _write(self, h, rec):
        with self._lock:
            rec["n"] = self._seen.get(h, 0)
            self._seen[h] = rec["n"] + 1
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")


class ReplayLLM:
    """Serves recorded responses by request hash. Raises ReplayMiss on an unknown request."""

    def __init__(self, path, strict=True, include_model=False, model=None):
        if os.path.isdir(path):
            path = os.path.join(path, CALLS_FILE)
        self.path = path
        self.strict = strict
        self.include_model = include_model
        self.model = model
        self._by_hash = {}
        self._requests = {}
        with open(path, encoding="utf-8") as f:
            for ln, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    rec = json.loads(line)
                except json.JSONDecodeError:
                    continue  # a half-written last line of an interrupted recording
                self._by_hash.setdefault(rec["hash"], []).append(rec)
                self._requests.setdefault(rec["hash"], rec["request"])
        for recs in self._by_hash.values():
            recs.sort(key=lambda r: r.get("n", 0))
        self._served = {}
        self._lock = threading.Lock()
        self.hits = 0

    def __len__(self):
        return sum(len(v) for v in self._by_hash.values())

    def chat(self, messages, **kwargs):
        model = self.model if self.include_model else None
        h = request_hash(messages, kwargs, model)
        with self._lock:
            recs = self._by_hash.get(h)
            if not recs:
                raise ReplayMiss(self._miss_message(messages, kwargs, h))
            k = self._served.get(h, 0)
            if k >= len(recs):
                if self.strict:
                    raise ReplayMiss(f"replay: request {h[:12]} (question: {_question_of(messages)!r}) was "
                                     f"recorded {len(recs)} time(s) but is asked for time {k + 1}; "
                                     "use strict=False to repeat the last recorded response")
                k = len(recs) - 1
            self._served[h] = self._served.get(h, 0) + 1
            self.hits += 1
            rec = recs[k]
        if "error" in rec:
            raise RuntimeError(f"(replayed) {rec['error']}")
        return response_from_dict(rec["response"])

    def unused(self):
        """Recorded calls that were never served (a replay that took a different path)."""
        return sum(max(0, len(v) - self._served.get(h, 0)) for h, v in self._by_hash.items())

    def _miss_message(self, messages, kwargs, h):
        q = _question_of(messages)
        msg = [f"replay miss: no recorded LLM call with request hash {h[:12]} in {self.path}",
               f"  question: {q!r}; {len(messages)} messages; kwargs: {sorted(k for k, v in kwargs.items() if v is not None)}"]
        # closest recorded request for the same question: first differing message
        same = [r for r in self._requests.values() if _question_of(r["messages"]) == q]
        if not same:
            msg.append("  no recorded call has this question: wrong recording, task file or split?")
        else:
            cur = request_payload(messages, kwargs)
            best, best_i = None, -1
            for r in same:
                i = 0
                while i < min(len(r["messages"]), len(cur["messages"])) and r["messages"][i] == cur["messages"][i]:
                    i += 1
                if i > best_i:
                    best, best_i = r, i
            if best_i < min(len(best["messages"]), len(cur["messages"])):
                a = (best["messages"][best_i].get("content") or "")
                b = (cur["messages"][best_i].get("content") or "")
                j = 0
                while j < min(len(a), len(b)) and a[j] == b[j]:
                    j += 1
                msg.append(f"  closest recording ({len(best['messages'])} messages) first differs at message "
                           f"{best_i} ({cur['messages'][best_i].get('role')}), char {j}:")
                msg.append(f"    recorded: {a[max(0, j - 40):j + 80]!r}")
                msg.append(f"    now:      {b[max(0, j - 40):j + 80]!r}")
            elif best["kwargs"] != cur["kwargs"]:
                msg.append(f"  messages match a recording but kwargs differ: recorded {best['kwargs']}, now {cur['kwargs']}")
            else:
                msg.append(f"  closest recording has {len(best['messages'])} messages, this call {len(cur['messages'])}")
        msg.append("  (a code or flag change altered the prompt; replay needs the exact recorded run)")
        return "\n".join(msg)


def wrap(llm, args, out_dir):
    """Helper for scripts/run_agent.py: apply --record-llm / --replay-llm to a client."""
    if getattr(args, "replay_llm", None):
        return ReplayLLM(args.replay_llm, strict=True)
    if getattr(args, "record_llm", False):
        return RecordingLLM(llm, out_dir)
    return llm
