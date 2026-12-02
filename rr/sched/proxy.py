"""Optional HTTP proxy: puts the Dispatcher in front of a vLLM server for clients that cannot
use the in-process ScheduledLLM (other harnesses, other languages).

  python -m rr.sched.proxy --upstream http://localhost:8000/v1 --port 8100 \
      --policy aff_las_len --window 24 [--adaptive]

Clients point --base-url at http://localhost:8100/v1 and describe each request with an "rr"
object in the body (removed before forwarding) or X-RR-* headers:
  rr: {"db_id": "...", "qid": "...", "step": 3, "deadline_s": 120, "mem_version": 2,
       "done": false}
"done": true on the last call of a question resets its attained service (or POST
/rr/program_end {"qid": ...}). /metrics and other GET paths are forwarded unchanged.
"""
import argparse
import json
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .dispatcher import Dispatcher
from .metrics import MetricsPoller
from .policy import make_policy


class _Resp:
    def __init__(self, usage, latency):
        d = usage.get("prompt_tokens_details") or {}
        self.prompt_tokens = usage.get("prompt_tokens", 0)
        self.completion_tokens = usage.get("completion_tokens", 0)
        self.cached_tokens = d.get("cached_tokens")
        self.latency_s = latency


def make_proxy(upstream, dispatcher, port=0, timeout_s=600):
    root = upstream.rstrip("/")
    if root.endswith("/v1"):
        root = root[:-3]

    class H(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):
            pass

        def _reply(self, code, data, ctype="application/json"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            try:
                with urllib.request.urlopen(root + self.path, timeout=30) as r:
                    self._reply(r.status, r.read(), r.headers.get("Content-Type", "text/plain"))
            except urllib.error.HTTPError as e:
                self._reply(e.code, e.read())

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}")
            if self.path.startswith("/rr/program_end"):
                dispatcher.program_end(body.get("qid"))
                return self._reply(200, b"{}")
            rr = body.pop("rr", None) or {}
            for k in ("db_id", "qid", "step", "deadline_s", "mem_version"):
                hv = self.headers.get("X-RR-" + k.replace("_", "-"))
                if hv is not None and k not in rr:
                    rr[k] = hv
            kw = {k: body[k] for k in ("max_tokens", "top_logprobs") if k in body}
            if body.get("continue_final_message"):
                kw["prefill"] = (body.get("messages") or [{}])[-1].get("content", "")
            dl = rr.get("deadline_s")
            meta = dispatcher.new_meta(str(rr.get("db_id", "?")), str(rr.get("qid", "?")), int(rr.get("step", 0)),
                                       body.get("messages") or [], kw,
                                       deadline=(time.monotonic() + float(dl)) if dl else None,
                                       mem_version=rr.get("mem_version"))
            prio = dispatcher.acquire(meta)
            if prio is not None:
                body["priority"] = int(prio)
            data = json.dumps(body).encode()
            req = urllib.request.Request(root + self.path, data=data,
                                         headers={"Content-Type": "application/json",
                                                  "Authorization": self.headers.get("Authorization", "Bearer EMPTY")})
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=timeout_s) as r:
                    out = r.read()
                    code = r.status
                usage = json.loads(out).get("usage") or {}
                dispatcher.release(meta, _Resp(usage, time.perf_counter() - t0))
            except urllib.error.HTTPError as e:
                out, code = e.read(), e.code
                dispatcher.release(meta, None, e)
            except Exception as e:  # noqa: BLE001
                dispatcher.release(meta, None, e)
                out, code = json.dumps({"error": repr(e)}).encode(), 502
            if rr.get("done"):
                dispatcher.program_end(meta.qid)
            self._reply(code, out)

    httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
    httpd.daemon_threads = True
    return httpd


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--upstream", default="http://localhost:8000/v1")
    p.add_argument("--port", type=int, default=8100)
    p.add_argument("--policy", default="aff_las_len")
    p.add_argument("--window", type=int, default=None)
    p.add_argument("--kv-budget-tokens", type=int, default=None)
    p.add_argument("--adaptive", action="store_true")
    p.add_argument("--group-delay-s", type=float, default=2.0)
    p.add_argument("--log", default=None, help="per-request JSONL log")
    a = p.parse_args(argv)
    poller = MetricsPoller(a.upstream, None, 1.0) if a.adaptive else None
    if poller:
        poller.start()
    disp = Dispatcher(make_policy(a.policy, group_delay_s=a.group_delay_s), window=a.window,
                      kv_budget_tokens=a.kv_budget_tokens, adaptive=a.adaptive, poller=poller,
                      log_path=a.log).start()
    httpd = make_proxy(a.upstream, disp, a.port)
    print(f"rr.sched proxy on http://127.0.0.1:{httpd.server_address[1]}/v1 -> {a.upstream} "
          f"(policy {a.policy})", flush=True)
    t = threading.Thread(target=httpd.serve_forever, daemon=True)
    t.start()
    try:
        t.join()
    except KeyboardInterrupt:
        httpd.shutdown()


if __name__ == "__main__":
    main()
