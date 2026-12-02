"""Client-side, reasoning-aware scheduling of agent LLM requests (Idea 4).

The layer sits between the agents and an OpenAI-compatible server (vLLM). It decides the
admission order of agent requests and how many are in flight, and it removes the
per-database barrier of scripts/run_concurrent.py. Design: docs/design/scheduler.md.

Modules
  policy      request metadata, length predictor, prefix-warmth tracker, the five policies
  dispatcher  Dispatcher (admission queue + in-flight window/KV budget) and ScheduledLLM
              (a drop-in wrapper around any object with .chat(messages, **kw))
  metrics     vLLM /metrics poller (Prometheus text) and the congestion signal
  driver      work-stealing multi-database driver (closed or open-loop question arrivals)
  fake        FakeEngine: a continuous-batching latency model with an LRU prefix cache, for
              tests and laptop dry runs (in-process LLM and a tiny HTTP server)
  proxy       optional HTTP proxy exposing the dispatcher to any OpenAI-style client
"""
from .policy import POLICIES, LengthPredictor, PrefixTracker, RequestMeta, make_policy  # noqa: F401
from .dispatcher import Dispatcher, ScheduledLLM  # noqa: F401
