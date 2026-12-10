"""FakeEngine: a small continuous-batching latency model of a vLLM server, for tests and
laptop dry runs of the scheduler. Not a performance model of the L4; the defaults are only
shaped like it (decode-bound steps, cheap prefill; results/analysis/REPORT.md section 1).

Model
  - One engine step every t_step + t_step_per_seq * running + t_prefill_tok * new uncached
    prompt tokens (seconds, multiplied by time_scale). Each running request emits one token
    per step; the first token of a request comes at the end of its admission step (TTFT).
  - KV pool of kv_capacity_tokens in blocks of block_tokens. A request needs its prompt blocks
    plus private blocks for its partial last block and its whole output (reserved at
    admission, so there is no preemption; vLLM preempts instead, which is worse).
  - Automatic prefix caching: full prompt blocks are chain-hashed (block i depends on blocks
    0..i). Cached blocks of finished requests stay resident until evicted LRU when space is
    needed; blocks of running requests are pinned. Only prompt blocks are cached.
  - Server queue: 'fcfs' (arrival) or 'priority' (request priority, then arrival); admission
    stops at the first waiting request that does not fit (head-of-line, as in vLLM).

Interfaces: FakeEngine.submit() (in-process), FakeEngineLLM (an LLM object: text from another
LLM, e.g. rr.mock.MockLLM, timing from the engine), FakeServer (HTTP: /v1/chat/completions,
/metrics, /v1/models) for the proxy and OpenAICompatLLM tests.
"""
import hashlib
import itertools
import json
import math
import threading
import time
from collections import OrderedDict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from ..llm import LLMResponse


class _Req:
    __slots__ = ("rid", "seq", "priority", "blocks", "partial_tokens", "prompt_tokens", "out_tokens",
                 "cached_tokens", "private_blocks", "generated", "t_submit", "t_admit", "t_first",
                 "t_done", "event")

    def __init__(self, rid, seq, priority, blocks, partial, prompt_tokens, out_tokens):
        self.rid, self.seq, self.priority = rid, seq, priority
        self.blocks, self.partial_tokens = blocks, partial
        self.prompt_tokens, self.out_tokens = prompt_tokens, max(1, int(out_tokens))
        self.cached_tokens = 0
        self.private_blocks = 0
        self.generated = 0
        self.t_submit = self.t_admit = self.t_first = self.t_done = None
        self.event = threading.Event()

    @property
    def latency_s(self):
        return self.t_done - self.t_submit

    @property
    def ttft_s(self):
        return self.t_first - self.t_submit


def serialize(messages):
    return "".join(f"<|{m.get('role')}|>{m.get('content') or ''}" for m in messages)


class FakeEngine:
    def __init__(self, max_num_seqs=256, kv_capacity_tokens=100_000, block_tokens=16, chars_per_token=4,
                 t_step=0.030, t_step_per_seq=0.0008, t_prefill_tok=0.0002, policy="fcfs",
                 time_scale=1.0):
        if policy not in ("fcfs", "priority"):
            raise ValueError(policy)
        self.max_num_seqs = max_num_seqs
        self.block_tokens, self.cpt = block_tokens, chars_per_token
        self.capacity_blocks = max(1, kv_capacity_tokens // block_tokens)
        self.t_step, self.t_step_per_seq, self.t_prefill_tok = t_step, t_step_per_seq, t_prefill_tok
        self.policy, self.time_scale = policy, time_scale
        self.cache = OrderedDict()   # block hash -> pin count (LRU order: oldest first)
        self.private_in_use = 0
        self.waiting, self.running = [], []
        self.c = {"prefix_queries": 0, "prefix_hits": 0, "prompt_tokens": 0, "generation_tokens": 0,
                  "ttft_sum": 0.0, "ttft_count": 0, "queue_sum": 0.0, "queue_count": 0, "busy_s": 0.0,
                  "steps": 0, "evictions": 0, "max_running": 0}
        self._ids, self._seq = itertools.count(), itertools.count()
        self._lock = threading.Lock()
        self._cv = threading.Condition(self._lock)
        self._stop = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    # -- requests ------------------------------------------------------------------------
    def _blocks(self, text):
        bc = self.block_tokens * self.cpt
        n_full = len(text) // bc
        out, h = [], b""
        for i in range(n_full):
            h = hashlib.blake2b(h + text[i * bc:(i + 1) * bc].encode("utf-8", "replace"), digest_size=8).digest()
            out.append(h)
        partial = math.ceil((len(text) - n_full * bc) / self.cpt)
        return out, partial

    def submit(self, prompt_text, out_tokens, priority=None):
        blocks, partial = self._blocks(prompt_text)
        r = _Req(next(self._ids), next(self._seq), 0 if priority is None else int(priority), blocks, partial,
                 max(1, math.ceil(len(prompt_text) / self.cpt)), out_tokens)
        with self._cv:
            r.t_submit = time.perf_counter()
            self.waiting.append(r)
            self._cv.notify()
        return r

    def generate(self, prompt_text, out_tokens, priority=None):
        r = self.submit(prompt_text, out_tokens, priority)
        r.event.wait()
        return r

    # -- KV ------------------------------------------------------------------------------
    def _used_blocks(self):
        return len(self.cache) + self.private_in_use

    def _pinned_blocks(self):
        return sum(1 for v in self.cache.values() if v > 0) + self.private_in_use

    def _try_admit(self, r):
        hit = 0
        for h in r.blocks:
            if h in self.cache:
                hit += 1
            else:
                break
        new_blocks = len(r.blocks) - hit
        private = math.ceil((r.partial_tokens + r.out_tokens) / self.block_tokens)
        need = new_blocks + private
        free = self.capacity_blocks - self._used_blocks()
        keep = set(r.blocks[:hit])
        evictable = [h for h, pins in self.cache.items() if pins == 0 and h not in keep]
        if need > free + len(evictable):
            return False
        for h in evictable:
            if free >= need:
                break
            del self.cache[h]
            free += 1
            self.c["evictions"] += 1
        for h in r.blocks:
            self.cache[h] = self.cache.get(h, 0) + 1
            self.cache.move_to_end(h)
        self.private_in_use += private
        r.private_blocks = private
        r.cached_tokens = hit * self.block_tokens
        self.c["prefix_queries"] += r.prompt_tokens
        self.c["prefix_hits"] += r.cached_tokens
        self.c["prompt_tokens"] += r.prompt_tokens
        return True

    def _release(self, r):
        for h in r.blocks:
            if h in self.cache:
                self.cache[h] = max(0, self.cache[h] - 1)
        self.private_in_use -= r.private_blocks

    # -- engine loop ---------------------------------------------------------------------
    def _loop(self):
        while True:
            with self._cv:
                while not self._stop and not self.waiting and not self.running:
                    self._cv.wait(0.5)
                if self._stop:
                    return
                order = sorted(self.waiting, key=(lambda r: r.seq) if self.policy == "fcfs"
                               else (lambda r: (r.priority, r.seq)))
                new, prefill = [], 0
                for r in order:
                    if len(self.running) + len(new) >= self.max_num_seqs or not self._try_admit(r):
                        break
                    new.append(r)
                    prefill += r.prompt_tokens - r.cached_tokens
                now = time.perf_counter()
                for r in new:
                    self.waiting.remove(r)
                    r.t_admit = now
                    self.c["queue_sum"] += now - r.t_submit
                    self.c["queue_count"] += 1
                self.running.extend(new)
                n = len(self.running)
                self.c["max_running"] = max(self.c["max_running"], n)
            if n == 0:
                time.sleep(0.001 * self.time_scale)  # waiting requests that do not fit yet
                continue
            dt = self.t_step + self.t_step_per_seq * n + self.t_prefill_tok * prefill
            time.sleep(dt * self.time_scale)
            with self._cv:
                now = time.perf_counter()
                self.c["busy_s"] += dt * self.time_scale
                self.c["steps"] += 1
                done = []
                for r in self.running:
                    r.generated += 1
                    self.c["generation_tokens"] += 1
                    if r.t_first is None:
                        r.t_first = now
                        self.c["ttft_sum"] += now - r.t_submit
                        self.c["ttft_count"] += 1
                    if r.generated >= r.out_tokens:
                        done.append(r)
                for r in done:
                    self.running.remove(r)
                    self._release(r)
                    r.t_done = now
                    r.event.set()

    def close(self):
        with self._cv:
            self._stop = True
            self._cv.notify_all()

    # -- metrics -------------------------------------------------------------------------
    def metrics_text(self):
        with self._lock:
            c = dict(self.c)
            kv = self._pinned_blocks() / self.capacity_blocks
            run, wait = len(self.running), len(self.waiting)
        lines = [
            f"vllm:num_requests_running{{engine=\"0\"}} {run}",
            f"vllm:num_requests_waiting{{engine=\"0\"}} {wait}",
            f"vllm:kv_cache_usage_perc{{engine=\"0\"}} {kv:.6f}",
            "vllm:num_preemptions_total 0",
            f"vllm:prefix_cache_queries_total {c['prefix_queries']}",
            f"vllm:prefix_cache_hits_total {c['prefix_hits']}",
            f"vllm:prompt_tokens_total {c['prompt_tokens']}",
            f"vllm:generation_tokens_total {c['generation_tokens']}",
            f"vllm:time_to_first_token_seconds_sum {c['ttft_sum']:.6f}",
            f"vllm:time_to_first_token_seconds_count {c['ttft_count']}",
            "vllm:time_to_first_token_seconds_bucket{le=\"+Inf\"} " + str(c["ttft_count"]),
            f"vllm:request_queue_time_seconds_sum {c['queue_sum']:.6f}",
            f"vllm:request_queue_time_seconds_count {c['queue_count']}",
            f"fake:busy_seconds_total {c['busy_s']:.6f}",
            f"fake:evictions_total {c['evictions']}",
        ]
        return "\n".join(lines) + "\n"


class FakeEngineLLM:
    """LLM object: the text comes from text_llm (e.g. MockLLM), the timing, cached tokens and
    queueing from the shared FakeEngine. out_scale stretches the completion length (MockLLM's
    turns are shorter than real Thought turns); probes (max_tokens <= 4) stay short."""

    def __init__(self, engine, text_llm, out_scale=3.0):
        self.engine, self.text_llm, self.out_scale = engine, text_llm, out_scale

    def chat(self, messages, **kw):
        resp = self.text_llm.chat(messages, **kw)
        mt = kw.get("max_tokens")
        out = max(1, round((resp.completion_tokens or 1) * (1.0 if (mt is not None and mt <= 4) else self.out_scale)))
        if mt is not None:
            out = min(out, mt)
        msgs = list(messages) + ([{"role": "assistant", "content": kw["prefill"]}] if kw.get("prefill") else [])
        prio = (kw.get("extra") or {}).get("priority")
        r = self.engine.generate(serialize(msgs), out, prio)
        resp.prompt_tokens, resp.cached_tokens, resp.completion_tokens = r.prompt_tokens, r.cached_tokens, out
        resp.latency_s = r.latency_s
        resp.ttft_s = r.ttft_s
        return resp


class FixedTextLLM:
    """Text LLM for tests: answers 'Action: submit' with out_tokens completion tokens (or
    max_tokens if smaller)."""

    def __init__(self, out_tokens=50):
        self.out_tokens = out_tokens

    def chat(self, messages, **kw):
        n = self.out_tokens if kw.get("max_tokens") is None else min(self.out_tokens, kw["max_tokens"])
        pt = sum(len(m.get("content") or "") for m in messages) // 4
        return LLMResponse("Thought: done.\nAction: submit\nAction Input: SELECT 1", pt, n, 0, 0.0, "stop")


class FakeServer:
    """HTTP front end of a FakeEngine: OpenAI-style /v1/chat/completions (honours 'priority'
    and max_tokens; completion length = min(max_tokens, body 'rr_fake_out' or default_out)),
    /metrics and /v1/models. port=0 picks a free port. bodies keeps the received request bodies."""

    def __init__(self, engine, port=0, default_out=32):
        self.engine, self.default_out = engine, default_out
        self.bodies = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def _send(self, code, payload, ctype="application/json"):
                data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
                self.send_response(code)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path.startswith("/metrics"):
                    self._send(200, outer.engine.metrics_text().encode(), "text/plain")
                elif self.path.startswith("/v1/models"):
                    self._send(200, {"data": [{"id": "fake"}]})
                else:
                    self._send(404, {"error": "not found"})

            def do_POST(self):
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n) or b"{}")
                outer.bodies.append(body)
                if not self.path.startswith("/v1/chat/completions"):
                    return self._send(404, {"error": "not found"})
                out = int(body.get("rr_fake_out", outer.default_out))
                if body.get("max_tokens") is not None:
                    out = min(out, int(body["max_tokens"]))
                r = outer.engine.generate(serialize(body.get("messages") or []), max(1, out), body.get("priority"))
                self._send(200, {
                    "id": f"fake-{r.rid}", "object": "chat.completion", "model": body.get("model", "fake"),
                    "choices": [{"index": 0, "finish_reason": "stop",
                                 "message": {"role": "assistant",
                                             "content": "Thought: done.\nAction: submit\nAction Input: SELECT 1"}}],
                    "usage": {"prompt_tokens": r.prompt_tokens, "completion_tokens": r.out_tokens,
                              "total_tokens": r.prompt_tokens + r.out_tokens,
                              "prompt_tokens_details": {"cached_tokens": r.cached_tokens}}})

        self.httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
        self.httpd.daemon_threads = True
        self.port = self.httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}/v1"
        self._t = threading.Thread(target=self.httpd.serve_forever, daemon=True)

    def start(self):
        self._t.start()
        return self

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()
