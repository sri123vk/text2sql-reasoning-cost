"""Minimal OpenAI-compatible chat client (works with vLLM's server).

Uses only the standard library so the harness has no client dependency.
Records the token usage the server reports, including prefix-cache hits when
vLLM runs with --enable-prompt-tokens-details.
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


class OpenAICompatLLM:
    def __init__(self, base_url, model, api_key="EMPTY", temperature=0.0,
                 max_tokens=768, seed=None, timeout_s=300, retries=3, top_p=None):
        self.url = base_url.rstrip("/") + "/chat/completions"
        self.model = model
        self.api_key = api_key
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.seed = seed
        self.timeout_s = timeout_s
        self.retries = retries
        self.top_p = top_p

    def chat(self, messages, stop=None, seed=None, prefill=None, temperature=None,
             max_tokens=None, top_logprobs=None, stop_override=None, extra=None) -> LLMResponse:
        """prefill: the assistant turn starts with this text and the model continues it
        (vLLM continue_final_message); the returned text is the continuation only."""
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
        if stop:
            body["stop"] = stop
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
                return LLMResponse(
                    text=choice["message"].get("content") or "",
                    prompt_tokens=usage.get("prompt_tokens", 0),
                    completion_tokens=usage.get("completion_tokens", 0),
                    cached_tokens=details.get("cached_tokens"),
                    latency_s=lat,
                    finish_reason=choice.get("finish_reason"),
                    raw=out,
                    top_logprobs=[[(t["token"], t["logprob"]) for t in (c.get("top_logprobs") or [])]
                                  for c in ((choice.get("logprobs") or {}).get("content") or [])] or None,
                )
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
