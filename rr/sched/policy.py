"""Request metadata and the admission-order policies.

Every agent LLM call becomes a RequestMeta. A policy turns it into a sort key (lower =
admitted earlier) and, optionally, a vLLM `priority` value (lower = handled earlier; vLLM
docs, SchedulerConfig.policy="priority"; ties broken by arrival time).

Signals a key can use
  program service  attained service of the question (Autellix PLAS: cumulative service of a
                   program, discretised into levels so short programs overtake long ones)
  prefix warmth    whether the request's shared prefix (system prompt + this database's memory
                   block, keyed by database and memory version) is in flight or recently used
                   and likely still in the KV cache (PrefixTracker)
  predicted length predicted output tokens from the step role (LengthPredictor; a 1-token UGT /
                   submit-gate probe is ~1, a Thought turn ~100)
  deadline         question SLO; a request whose slack is gone is served earliest-deadline-first
  waiting time     anti-starvation (max_wait_s) and the bounded grouping delay (group_delay_s)

Policies (POLICIES)
  fcfs           no client queue; today's behaviour (vLLM FCFS)
  vllm_priority  no client queue; every request carries vLLM `priority` = LAS level and
                 predicted length (needs --scheduling-policy priority on the server)
  las            client queue ordered by program LAS level, then arrival
  aff_las        + database/prefix affinity: hot-prefix requests get one LAS level of credit,
                 but a cold request that has waited group_delay_s gets the same credit, so
                 grouping can delay a request by at most group_delay_s
  aff_las_len    + shortest predicted output first inside a level
"""
import hashlib
import math
import threading
import time
from collections import OrderedDict
from dataclasses import dataclass, field

ROLE_PRIORS = {  # predicted completion tokens before any observation (Qwen2.5-Coder ReAct turns)
    "probe": 1, "action": 40, "first": 35, "after_ok_sql": 70, "after_error": 110,
    "thought": 100, "aux": 100,
}


def est_tokens(text):
    return max(1, len(text) // 4)


def infer_role(messages, kw, step):
    """Step role from what the agent sends. Probes (UGT, submit gate) ask for <= 4 tokens;
    a prefilled 'Action:' turn skips the Thought; the previous observation tells whether the
    next turn is likely a short submit (after a successful query) or a repair (after an error)."""
    mt = kw.get("max_tokens")
    if (mt is not None and mt <= 4) or kw.get("top_logprobs"):
        return "probe"
    if kw.get("prefill"):
        return "action"
    if len(messages) < 2 or messages[0].get("role") != "system":
        return "aux"  # reflection / judge calls made by mechanisms, not ReAct turns
    if step == 0 or messages[-1].get("role") != "user" or len(messages) <= 2:
        return "first"
    last = messages[-1].get("content", "")
    if last.startswith("Observation:"):
        head = last[:200].lower()
        if "error" in head or "format error" in head:
            return "after_error"
        prev = messages[-2].get("content", "") if len(messages) >= 3 else ""
        if "Action: run_sql" in prev:
            return "after_ok_sql"
    return "thought"


def prefix_key(db_id, messages, mem_version=None):
    """Shared-prefix identity: database + system message (which holds the memory block when
    placement=prefix) + memory version. Different databases never share it."""
    sys_txt = messages[0]["content"] if messages and messages[0].get("role") == "system" else ""
    h = hashlib.blake2b(sys_txt.encode("utf-8", "replace"), digest_size=8).hexdigest()
    return f"{db_id}|v{mem_version if mem_version is not None else '-'}|{h}", est_tokens(sys_txt)


@dataclass
class RequestMeta:
    req_id: int
    db_id: str
    qid: str
    step: int
    role: str
    prefix_key: str
    prefix_tokens: int
    prompt_tokens: int
    pred_out: float
    arrival: float
    seq: int
    deadline: float | None = None
    mem_version: int | None = None
    worker: int | None = None
    # filled by the dispatcher
    admit: float | None = None
    hot_at_admit: bool | None = None
    priority: int | None = None
    extra: dict = field(default_factory=dict)

    def kv_tokens(self):
        return self.prompt_tokens + self.pred_out


class LengthPredictor:
    """Online EWMA of completion tokens per role, starting from ROLE_PRIORS."""

    def __init__(self, alpha=0.2, priors=None):
        self.alpha = alpha
        self.mean = dict(priors or ROLE_PRIORS)
        self.n = {}
        self._lock = threading.Lock()

    def predict(self, role):
        with self._lock:
            return float(self.mean.get(role, ROLE_PRIORS["thought"]))

    def observe(self, role, completion_tokens):
        if completion_tokens is None:
            return
        with self._lock:
            m = self.mean.get(role, ROLE_PRIORS["thought"])
            self.mean[role] = (1 - self.alpha) * m + self.alpha * float(completion_tokens)
            self.n[role] = self.n.get(role, 0) + 1


class PrefixTracker:
    """Estimates which shared prefixes are resident in the server's prefix cache.

    A prefix is hot while a request using it is in flight, or if it was used within ttl_s and
    the prefixes used more recently fit in capacity_tokens (an LRU model of the KV pool; the
    per-request suffixes are ignored, so this is optimistic under pressure)."""

    def __init__(self, capacity_tokens=None, ttl_s=60.0):
        self.capacity = capacity_tokens
        self.ttl = ttl_s
        self.inflight = {}
        self.lru = OrderedDict()  # key -> (last_use, tokens)
        self._lock = threading.Lock()

    def hot(self, key, now=None):
        now = time.monotonic() if now is None else now
        with self._lock:
            if self.inflight.get(key, 0) > 0:
                return True
            if key not in self.lru:
                return False
            last, _ = self.lru[key]
            if now - last > self.ttl:
                return False
            if self.capacity is None:
                return True
            newer = 0
            for k in reversed(self.lru):
                if k == key:
                    break
                newer += self.lru[k][1]
            return newer + self.lru[key][1] <= self.capacity

    def start(self, key, tokens, now=None):
        now = time.monotonic() if now is None else now
        with self._lock:
            self.inflight[key] = self.inflight.get(key, 0) + 1
            self.lru[key] = (now, tokens)
            self.lru.move_to_end(key)

    def end(self, key, now=None):
        now = time.monotonic() if now is None else now
        with self._lock:
            self.inflight[key] = max(0, self.inflight.get(key, 0) - 1)
            if key in self.lru:
                self.lru[key] = (now, self.lru[key][1])
                self.lru.move_to_end(key)

    def n_inflight_keys(self):
        with self._lock:
            return sum(1 for v in self.inflight.values() if v > 0)


class Policy:
    name = "base"
    client_hold = True      # requests wait in the client queue for a window slot
    send_priority = False   # attach vLLM `priority` to the request body
    use_affinity = False
    use_length = False
    use_las = True

    def __init__(self, las_quantum=64.0, aff_credit=1.0, group_delay_s=2.0, max_wait_s=60.0,
                 len_scale=100.0, use_deadline=True):
        self.las_quantum = las_quantum
        self.aff_credit = aff_credit
        self.group_delay_s = group_delay_s
        self.max_wait_s = max_wait_s
        self.len_scale = len_scale
        self.use_deadline = use_deadline

    def las_level(self, service):
        return math.floor(math.log2(1.0 + max(0.0, service) / self.las_quantum))

    def key(self, r: RequestMeta, service, hot, now):
        waited = now - r.arrival
        if self.max_wait_s is not None and waited > self.max_wait_s:
            return (0, r.seq, 0.0, 0.0, r.seq)  # starving: oldest first, before everything
        if self.use_deadline and r.deadline is not None and now + self.pred_service_s(r) >= r.deadline:
            return (1, r.deadline, 0.0, 0.0, r.seq)  # slack gone: earliest deadline first
        level = float(self.las_level(service)) if self.use_las else 0.0
        if self.use_affinity and (hot or waited >= self.group_delay_s):
            level -= self.aff_credit
        ln = r.pred_out / (r.pred_out + self.len_scale) if self.use_length else 0.0
        return (2, 0.0, level, ln, r.seq)

    def pred_service_s(self, r, s_per_tok=0.05):
        return r.pred_out * s_per_tok

    def vllm_priority(self, r, service, hot, now):
        """Integer for vLLM's priority scheduler (lower first)."""
        k = self.key(r, service, hot, now)
        if k[0] < 2:
            return 0
        return int(max(0, min(10_000, round((k[2] + self.aff_credit + 1) * 1000 + k[3] * 999))))


class FCFS(Policy):
    name = "fcfs"
    client_hold = False
    use_las = False

    def key(self, r, service, hot, now):
        return (2, 0.0, 0.0, 0.0, r.seq)


class VLLMPriority(Policy):
    name = "vllm_priority"
    client_hold = False
    send_priority = True
    use_length = True


class LAS(Policy):
    name = "las"


class AffLAS(Policy):
    name = "aff_las"
    use_affinity = True


class AffLASLen(Policy):
    name = "aff_las_len"
    use_affinity = True
    use_length = True


POLICIES = {c.name: c for c in (FCFS, VLLMPriority, LAS, AffLAS, AffLASLen)}


def make_policy(name, **kw):
    if name not in POLICIES:
        raise ValueError(f"unknown policy {name!r}; choose from {sorted(POLICIES)}")
    return POLICIES[name](**kw)
