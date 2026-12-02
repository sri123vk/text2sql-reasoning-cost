"""vLLM /metrics polling, the congestion signal, and an optional nvidia-smi sampler.

Metric names differ across vLLM versions (v0 `gpu_cache_usage_perc`, v1
`kv_cache_usage_perc`; prefix-cache `queries`/`hits` counters in tokens). parse_prometheus
sums every labelled series of a metric, drops histogram buckets, and `snapshot()` maps the
known aliases to stable names:
  running, waiting, kv_usage (0..1), preemptions, prefix_queries, prefix_hits,
  prompt_tokens, generation_tokens, ttft_sum, ttft_count, queue_time_sum, queue_time_count
"""
import json
import re
import shutil
import subprocess
import threading
import time
import urllib.request

ALIASES = {
    "running": ("vllm:num_requests_running",),
    "waiting": ("vllm:num_requests_waiting",),
    "kv_usage": ("vllm:kv_cache_usage_perc", "vllm:gpu_cache_usage_perc"),
    "preemptions": ("vllm:num_preemptions_total", "vllm:num_preemptions"),
    "prefix_queries": ("vllm:prefix_cache_queries_total", "vllm:prefix_cache_queries",
                       "vllm:gpu_prefix_cache_queries_total"),
    "prefix_hits": ("vllm:prefix_cache_hits_total", "vllm:prefix_cache_hits",
                    "vllm:gpu_prefix_cache_hits_total"),
    "prompt_tokens": ("vllm:prompt_tokens_total",),
    "generation_tokens": ("vllm:generation_tokens_total",),
    "ttft_sum": ("vllm:time_to_first_token_seconds_sum",),
    "ttft_count": ("vllm:time_to_first_token_seconds_count",),
    "queue_time_sum": ("vllm:request_queue_time_seconds_sum",),
    "queue_time_count": ("vllm:request_queue_time_seconds_count",),
    "busy_s": ("fake:busy_seconds_total",),  # FakeEngine only (GPU-busy proxy)
}
_LINE = re.compile(r"^([A-Za-z_:][A-Za-z0-9_:]*)(\{[^}]*\})?\s+([-+0-9.eEinfNa]+)")


def parse_prometheus(text):
    """{metric_name: value summed over label sets}; histogram buckets are skipped."""
    out = {}
    for ln in text.splitlines():
        if not ln or ln.startswith("#"):
            continue
        m = _LINE.match(ln)
        if not m or m.group(1).endswith("_bucket"):
            continue
        try:
            v = float(m.group(3))
        except ValueError:
            continue
        out[m.group(1)] = out.get(m.group(1), 0.0) + v
    return out


def snapshot(raw):
    snap = {}
    for k, names in ALIASES.items():
        for n in names:
            if n in raw:
                snap[k] = raw[n]
                break
    if "kv_usage" in snap and snap["kv_usage"] > 1.0:  # some versions report percent
        snap["kv_usage"] /= 100.0
    return snap


def metrics_url(base_url):
    return re.sub(r"/v1/?$", "", base_url.rstrip("/")) + "/metrics"


class MetricsPoller(threading.Thread):
    """Polls /metrics every interval_s, appends {"t", "tag", "s": snapshot, "raw": selected}
    to path, and keeps the latest snapshot for the dispatcher's congestion control."""

    def __init__(self, base_url, path=None, interval_s=1.0, fetch=None):
        super().__init__(daemon=True)
        self.url = metrics_url(base_url) if base_url else None
        self.path, self.interval = path, interval_s
        self.fetch = fetch  # callable returning Prometheus text (FakeEngine); else HTTP GET
        self.stop_ev = threading.Event()
        self.latest = {}
        self.ok = None
        self._lock = threading.Lock()

    def _get(self):
        if self.fetch is not None:
            return self.fetch()
        with urllib.request.urlopen(self.url, timeout=5) as r:
            return r.read().decode("utf-8", errors="replace")

    def sample(self, tag="tick"):
        try:
            raw = parse_prometheus(self._get())
        except Exception:  # noqa: BLE001 - no metrics endpoint (mock LLM): congestion stays unknown
            self.ok = False
            return None
        snap = snapshot(raw)
        self.ok = True
        with self._lock:
            self.latest = dict(snap, t=time.time())
        if self.path:
            keep = {k: v for k, v in raw.items() if k.startswith(("vllm:", "fake:"))}
            with open(self.path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps({"t": round(time.time(), 3), "tag": tag, "s": snap, "raw": keep}) + "\n")
        return snap

    def get(self):
        with self._lock:
            return dict(self.latest)

    def run(self):
        while not self.stop_ev.wait(self.interval):
            self.sample()

    def stop(self):
        self.stop_ev.set()


class GPUSampler:
    """nvidia-smi utilization/memory every interval_ms into a CSV (no-op without nvidia-smi)."""

    def __init__(self, path, interval_ms=1000):
        self.path, self.interval_ms = path, interval_ms
        self.proc = None

    def start(self):
        exe = shutil.which("nvidia-smi")
        if not exe:
            return False
        self._f = open(self.path, "w", encoding="utf-8", newline="\n")
        self._f.write("timestamp, utilization.gpu [%], memory.used [MiB]\n")
        self._f.flush()
        self.proc = subprocess.Popen(
            [exe, "--query-gpu=timestamp,utilization.gpu,memory.used", "--format=csv,noheader,nounits",
             f"--loop-ms={self.interval_ms}"], stdout=self._f, stderr=subprocess.DEVNULL)
        return True

    def stop(self):
        if self.proc:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self._f.close()
