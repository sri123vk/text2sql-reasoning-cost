"""Minimal OpenAI-compatible chat client (works with vLLM's server).

Uses only the standard library so the harness has no client dependency.
Records the token usage the server reports, including prefix-cache hits when
vLLM runs with --enable-prompt-tokens-details.

Reasoning models (Qwen3; see docs/qwen3_notes.md). Everything below is inactive unless a
request uses one of the new options or the server returns a reasoning field, so a
non-reasoning model (Qwen2.5-Coder) sends and receives exactly what it did before.
  - chat_template_kwargs (per request, or a client default): e.g. {"enable_thinking": False}.
  - thinking_token_budget (per request): vLLM's per-request cap on reasoning tokens
    (documented for vLLM 0.31; needs --reasoning-parser on the server).
  - The reasoning text is read from message.reasoning (current vLLM) or
    message.reasoning_content (older vLLM and other OpenAI-style servers), or, when the server
    runs without a reasoning parser and the request could think, split off a
    '<think>...</think>' block in the content. LLMResponse.reasoning holds it; LLMResponse.text
    stays the content only (what the ReAct parser reads and what goes into the history).
  - reasoning_tokens: usage.completion_tokens_details.reasoning_tokens if the server reports
    it ("server"), else completion_tokens split in proportion to characters ("estimate").
  - stop_mode="client": for requests that may think (no prefill, enable_thinking not False)
    the stop strings are not sent; the content is cut at the first stop string here. vLLM
    matches stop strings on the whole generated text, reasoning included, so 'Observation:'
    written while thinking would end the turn inside the think block. The default "server"
    keeps sending them and flags a turn that ended inside reasoning
    (LLMResponse.stop_in_reasoning).
"""
import http.client
import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass


@dataclass
class LLMResponse:
    text: str
    prompt_tokens: int
    completion_tokens: int
    cached_tokens: int | None
    latency_s: float
    finish_reason: str | None = None
    top_logprobs: list | None = None  # per generated token: [(token, logprob), ...]
    raw: dict | None = None           # the server's full JSON response
    reasoning: str | None = None      # thinking text, kept out of `text` (reasoning models only)
    reasoning_tokens: int | None = None
    reasoning_tokens_source: str | None = None  # "server" | "estimate" | "sum"
    thinking: bool | None = None      # None: not a reasoning request; else whether it could think
    stop_in_reasoning: bool = False   # the turn ended inside the think block with no content
    client_stopped: bool = False      # stop_mode="client" cut the content at a stop string


_THINK_OPEN, _THINK_CLOSE = "<think>", "</think>"


def split_think(content: str):
    """(reasoning, content) from text that may hold a '<think>...</think>' block (a server
    without a reasoning parser). An unclosed '<think>' means the turn ended while thinking: all
    of it is reasoning and the content is empty. No think tag: (None, content)."""
    if not content:
        return None, content
    if _THINK_CLOSE in content:
        r, _, c = content.partition(_THINK_CLOSE)
        r = r.split(_THINK_OPEN, 1)[-1]
        return r.strip("\n"), c.lstrip("\n")
    head = content.lstrip()
    if head.startswith(_THINK_OPEN):
        return head[len(_THINK_OPEN):].strip("\n"), ""
    return None, content


def estimate_reasoning_tokens(completion_tokens, reasoning, content):
    """Split the server's completion_tokens between reasoning and content by characters."""
    if not reasoning:
        return 0
    total = len(reasoning) + len(content or "")
    if not completion_tokens or not total:
        return max(1, len(reasoning) // 4)
    return int(round(completion_tokens * len(reasoning) / total))


def thinking_requested(chat_template_kwargs, prefill, default=True):
    """Whether a request lets a Qwen3-style model think. A prefilled assistant turn never
    thinks: the Qwen3 template renders the last assistant message after an empty think block."""
    if prefill:
        return False
    if chat_template_kwargs and "enable_thinking" in chat_template_kwargs:
        return bool(chat_template_kwargs["enable_thinking"])
    return default


class OpenAICompatLLM:
    def __init__(self, base_url, model, api_key="EMPTY", temperature=0.0,
                 max_tokens=768, seed=None, timeout_s=300, retries=3, top_p=None,
                 chat_template_kwargs=None, stop_mode="server", thinking_default=True):
        """chat_template_kwargs: sent with every request (a request's own keys win).
        stop_mode: "server" (default, unchanged) or "client" (module docstring).
        thinking_default: whether the served model thinks when enable_thinking is not given
        (Qwen3: True). Used only for reasoning requests (stop_mode="client", LLMResponse.thinking)."""
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.api_key = api_key
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.seed = seed
        self.timeout_s = timeout_s
        self.retries = retries
        self.top_p = top_p
        self.chat_template_kwargs = dict(chat_template_kwargs) if chat_template_kwargs else None
        if stop_mode not in ("server", "client"):
            raise ValueError(f"stop_mode must be 'server' or 'client', not {stop_mode!r}")
        self.stop_mode = stop_mode
        self.thinking_default = thinking_default

    def chat(self, messages, stop=None, seed=None, prefill=None, temperature=None,
             max_tokens=None, top_logprobs=None, stop_override=None, extra=None,
             chat_template_kwargs=None, thinking_token_budget=None) -> LLMResponse:
        """prefill: the assistant turn starts with this text and the model continues it
        (vLLM continue_final_message); the returned text is the continuation only.
        chat_template_kwargs / thinking_token_budget: reasoning-model options (module docstring)."""
        ctk = None
        if self.chat_template_kwargs or chat_template_kwargs:
            ctk = dict(self.chat_template_kwargs or {})
            ctk.update(chat_template_kwargs or {})
        reasoning_req = ctk is not None or thinking_token_budget is not None
        may_think = thinking_requested(ctk, prefill, self.thinking_default)
        if prefill:
            messages = list(messages) + [{"role": "assistant", "content": prefill}]
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature if temperature is None else temperature,
            "max_tokens": self.max_tokens if max_tokens is None else max_tokens,
        }
        if top_logprobs:
            body["logprobs"] = True
            body["top_logprobs"] = int(top_logprobs)
        if prefill:
            body["continue_final_message"] = True
            body["add_generation_prompt"] = False
        stop = stop_override if stop_override is not None else stop
        client_stop = None
        if stop and self.stop_mode == "client" and may_think:
            client_stop, stop = list(stop), None  # matched on the content below, never on reasoning
        if stop:
            body["stop"] = stop
        if ctk is not None:
            body["chat_template_kwargs"] = ctk
        if thinking_token_budget is not None:
            body["thinking_token_budget"] = int(thinking_token_budget)
        if extra:
            body.update(extra)
        s = self.seed if seed is None else seed
        if s is not None:
            body["seed"] = s
        if self.top_p is not None:
            body["top_p"] = self.top_p
        data = json.dumps(body).encode()
        last_err = None
        for attempt in range(self.retries):
            req = urllib.request.Request(self.url, data=data, headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}"})
            t0 = time.perf_counter()
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_s) as r:
                    out = json.loads(r.read())
                lat = time.perf_counter() - t0
                choice = out["choices"][0]
                usage = out.get("usage") or {}
                details = usage.get("prompt_tokens_details") or {}
                msg = choice["message"]
                reasoning = msg.get("reasoning")
                if reasoning is None:
                    reasoning = msg.get("reasoning_content")
                resp = LLMResponse(
                    text=msg.get("content") or "",
                    prompt_tokens=usage.get("prompt_tokens", 0),
                    completion_tokens=usage.get("completion_tokens", 0),
                    cached_tokens=details.get("cached_tokens"),
                    latency_s=lat,
                    finish_reason=choice.get("finish_reason"),
                    raw=out,
                    top_logprobs=[[(t["token"], t["logprob"]) for t in (c.get("top_logprobs") or [])]
                                  for c in ((choice.get("logprobs") or {}).get("content") or [])] or None,
                )
                if reasoning is not None or reasoning_req or client_stop:
                    apply_reasoning_fields(resp, reasoning, usage, reasoning_req, may_think, client_stop)
                return resp
            except urllib.error.HTTPError as e:
                body = e.read().decode("utf-8", errors="replace")[:1000]
                last_err = RuntimeError(f"HTTP {e.code}: {body}")
                if 400 <= e.code < 500 and e.code not in (408, 429):
                    break  # bad request (e.g. context too long): retrying gives the same answer
                time.sleep(2 ** attempt)
            except (OSError, http.client.HTTPException, KeyError, json.JSONDecodeError) as e:
                # OSError covers URLError, timeouts, refused and reset connections
                last_err = e
                time.sleep(2 ** attempt)
        raise RuntimeError(f"LLM request failed after {attempt + 1} tries: {last_err}")


def apply_reasoning_fields(resp, reasoning, usage, reasoning_req, may_think, client_stop):
    """Fill resp's reasoning fields from a response (shared by OpenAICompatLLM and MockLLM).
    Called only for reasoning requests or when the server returned a reasoning field."""
    content = resp.text
    if reasoning is None and may_think and (_THINK_OPEN in content or _THINK_CLOSE in content):
        reasoning, content = split_think(content)  # server without --reasoning-parser
    if reasoning and not content.strip() and not may_think:
        # thinking was off (or the turn was prefilled), yet the parser put the whole output in the
        # reasoning field (a parser that reads a missing </think> as "still thinking")
        content, reasoning = reasoning, None
    if reasoning is not None and not reasoning.strip():
        reasoning = None
    if client_stop:
        cut = min((j for j in (content.find(st) for st in client_stop) if j >= 0), default=-1)
        if cut >= 0:
            content = content[:cut]
            resp.client_stopped = True
            resp.finish_reason = "stop"
    if resp.finish_reason == "stop" and reasoning and not content.strip() and not resp.client_stopped:
        resp.stop_in_reasoning = True  # ended inside the think block (a stop string fired there)
    resp.text = content
    resp.reasoning = reasoning
    resp.thinking = may_think if (reasoning_req or reasoning) else None
    ctd = usage.get("completion_tokens_details") if isinstance(usage, dict) else None
    n = ctd.get("reasoning_tokens") if isinstance(ctd, dict) else None
    if n is not None:
        resp.reasoning_tokens, resp.reasoning_tokens_source = int(n), "server"
    else:
        resp.reasoning_tokens = estimate_reasoning_tokens(resp.completion_tokens, reasoning, content)
        resp.reasoning_tokens_source = "estimate"
    return resp
