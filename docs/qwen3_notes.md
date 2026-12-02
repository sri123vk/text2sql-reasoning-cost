# Qwen3-8B reasoning arms: setup, risks, expected costs

Companion to `docs/research/generality.md` section 2.4. The code is in `rr/thinking_mechs.py`, with
reasoning support in `rr/llm.py` and `rr/mock.py`. Tests are in `tests/test_thinking.py`. The runs
are listed in `chtc/runs_v7_qwen3.txt`. The vLLM facts below were checked against the vLLM docs on
2026-12-01. Facts marked "unverified" must be checked on the pilot.

## 1. Server setup (vLLM 0.31, the `vllm/vllm-openai:v0.31.0` image in `chtc/run.sub`)

| Setting | Value | Source |
|---|---|---|
| Model | `Qwen/Qwen3-8B-FP8`: fine-grained FP8, block size 128 | <https://huggingface.co/Qwen/Qwen3-8B-FP8> |
| Hardware | Block-wise FP8 needs compute capability ≥ 8.9. L4, L40S and H100 qualify; A100 and T4 do not, so use `Qwen/Qwen3-8B` (bf16) there. | <https://huggingface.co/Qwen/Qwen3-14B-FP8> (same FP8 format) |
| Reasoning parser | `--reasoning-parser qwen3`. The model card still shows the older `--enable-reasoning --reasoning-parser deepseek_r1`. `--enable-reasoning` is gone in current vLLM; do not pass it. | <https://docs.vllm.ai/en/v0.31.0/features/reasoning_outputs/>, model card |
| Thinking switch | Per request, `chat_template_kwargs: {"enable_thinking": false}`. A request-level value overrides the server default. Thinking is on by default for Qwen3. | same vLLM page |
| Thinking budget | Per request, `thinking_token_budget: N`, a top-level body field. Optional server flag `--reasoning-config '{"reasoning_start_str":"<think>","reasoning_end_str":"</think>"}'`; if it is unset, vLLM takes the strings from the parser. At the budget, vLLM forces `reasoning_end_str`. Qwen3 is listed as supported. | same vLLM page, "Thinking Budget Control" |
| Response field | `message.reasoning`. It was renamed from `reasoning_content`, and a client that reads only the old name silently gets nothing. `rr/llm.py` reads both. | same vLLM page |
| Usage | vLLM documents no `reasoning_tokens` usage field. `rr/llm.py` uses `usage.completion_tokens_details.reasoning_tokens` if present, else splits `completion_tokens` by characters (`reasoning_tokens_source = "estimate"`). | same vLLM page (absence) |
| Context | 32,768 tokens native (131K with YaRN, which is not needed here). `run_job.sh` already passes `--max-model-len 32768`. | model card |

Launcher environment (`run_all.sh` does not set the model per line):

```bash
export MODEL=Qwen/Qwen3-8B-FP8
export VLLM_EXTRA='--reasoning-parser qwen3'
# optional, explicit budget strings (no spaces: VLLM_EXTRA is word-split unquoted in run_job.sh):
# export VLLM_EXTRA='--reasoning-parser qwen3 --reasoning-config {"reasoning_start_str":"<think>","reasoning_end_str":"</think>"}'
```

A `reasoning_end_str` with a transition phrase, such as "...so I will act now.</think>", contains
spaces. It cannot go through `VLLM_EXTRA` as it stands; it would need a `REASONING_CONFIG` variable
that `run_job.sh` passes quoted.

## 2. How the harness uses thinking

- The ReAct text protocol is unchanged. Thinking is a hidden block before the visible
  `Thought:/Action:/Action Input:` turn.
- `LLMResponse.text` is the content only. The parser and the conversation history see only that.
  The reasoning is in `LLMResponse.reasoning` and in `step["reasoning"]` (first 4,000 characters).
- Dropping reasoning from the history matches Qwen's own template: earlier assistant turns are
  rendered without their think block. Prompt sizes are therefore the same with thinking on or off.
  The mock test checks this: identical prompt tokens per step.
- **Prefill means no thinking.** The Qwen3 template renders the final assistant message, the
  prefill, as `<think>\n\n</think>\n\n` followed by the prefill. Any prefill therefore runs with
  thinking off, regardless of `enable_thinking`. This affects UGT's `Action:` probe, `no_thoughts`,
  `adaptive_thoughts`, `submit_draft` and `submit_gate`. `rr.llm.thinking_requested` encodes this.
  (Template behaviour read from the Qwen3 `tokenizer_config.json` chat template; unverified on the
  served model. Check one `prompt` in `--record-llm` on the pilot.)
- Consequence for `ugt_think`:
  - The probe prompt equals the thinking-off generation prompt plus `Action:`, so a confident
    (thinking-off) step reuses the probe's whole prefix.
  - The thinking-on prompt differs only in the last few template tokens, so it reuses all but at
    most one KV block.
  - The prefix-cache loss feared in generality.md section 2.4 should be small. Measure it with
    `cached_tokens` on the pilot.
- `thinking_budget` client fallback: when the server refuses `thinking_token_budget` (HTTP 4xx),
  the step runs with `max_tokens = budget`. If it runs out, the turn is continued from a prefill
  `<think>\n<reasoning>\n\nI have reached my thinking budget, so I will act now with what I have.\n</think>\n\n`.
  The template re-renders the closed think block, so the model writes the turn next.

## 3. Risks and how each is handled

1. **Stop strings inside thinking (main risk).**
   - vLLM matches `stop` strings in the engine on the generated text. As far as the docs show,
     this is independent of the reasoning parser; the reasoning page says nothing about stop
     strings (unverified).
   - Qwen3 often rehearses the format while thinking ("then I'll see the Observation:..."). That
     would end the turn inside the think block, with no content, which the agent records as a
     format error.
   - Detection: `LLMResponse.stop_in_reasoning`, `step["think"]["stop_in_reasoning"]` and
     `record["think_summary"]["stop_in_reasoning"]`.
   - Fix: `stop_mode="client"` (proposed flag `--llm-stop-mode client`). For requests that may
     think, the stop strings are not sent, and the content is cut at the first `Observation:`
     client-side.
   - Cost of the fix: the server generates past the action, a hallucinated observation, until the
     model ends the turn or hits `max_tokens`. Those tokens are counted. The pilot runs both modes
     (`v7q_pilot_on`, `v7q_pilot_on_cstop`).
   - If client mode wastes many tokens, the alternative is a two-phase call: stop at `</think>`,
     then continue from the closed block with the ReAct stops. It is not implemented.
2. **`max_tokens` 768 is far too small.**
   - `max_tokens` covers reasoning and content. A turn that runs out while thinking has no
     content: `finish_reason` is "length" and the agent records a format error.
   - All v7 lines use `--max-tokens 8192`. Report the "length" rate per arm.
3. **Parser drift.** Qwen3 parser behaviour has changed between vLLM releases.
   - A thinking-off output may land in `reasoning` instead of `content`. `rr/llm.py` moves it back
     when the request could not think and the content is empty.
   - A server without the parser returns `<think>...</think>` inline. `rr/llm.py` splits it when
     the request used a reasoning option.
   - Check `reasoning_tokens_source` and the content of thinking-off steps on the pilot.
   - v0.14 parser source: with no `<think>` or no `</think>`, the whole output is content
     (<https://docs.vllm.ai/en/v0.14.0/api/vllm/reasoning/qwen3_reasoning_parser/>). A turn cut
     inside thinking then comes back as content `<think>...`. `rr/llm.py` splits that and flags it.
4. **Greedy decoding with thinking.**
   - Qwen recommends temperature 0.6, top-p 0.95 and top-k 20 for thinking, and says "DO NOT use
     greedy decoding" (model card). Greedy decoding can loop until `max_tokens`.
   - The arms keep temperature 0 for comparability with v3–v6. The loop rate is visible as
     "length" finishes and `loop_stop`.
   - One check run uses `--temperature 0.6`. `run_agent.py` does not expose top-p or top-k, so that
     run is temperature only.
   - `presence_penalty` (0–2) is the card's remedy for repetition. Not used.
5. **`thinking_token_budget` silently ignored.** If the server accepts the field but does not cap,
   `think_budget` records `budget_ignored`: reasoning above 1.2 × budget + 16 tokens. Use mode
   `client` if that happens.
6. **Reasoning token counts are estimated.** Without a server count, `reasoning_tokens` is
   `completion_tokens × reasoning_chars / (reasoning_chars + content_chars)`. Report it as an
   estimate. `completion_tokens`, the cost, is exact either way.
7. **Combinations.**
   - Use one thinking mechanism per run, first in the list.
   - `submit_draft` relies on `include_stop_str_in_output` and is not meant for thinking-on runs.
     Its prefill turns are thinking-off anyway.
   - `rr/submit_mechs._sum` does not add `reasoning_tokens` across calls. `rr/thinking_mechs._sum`
     does.
8. **Replay.** `--record-llm` stores `raw`, which holds the reasoning. `rr/replay.response_from_dict`
   does not rebuild the new `LLMResponse` fields, so a replayed thinking run has
   `reasoning=None`. Extend `_RESP_FIELDS` before replaying v7 runs.
9. **FP8 numerics.** Greedy FP8 outputs differ from bf16 and with batch composition. That is the
   same caveat as the existing repeats, and it is not specific to thinking.

## 4. Expected costs

These are estimates to be replaced by the pilot; nothing here is measured.

- Thinking-on turns: Qwen3 commonly writes 500–2,000+ reasoning tokens per step (generality.md 2.4).
- With about 6 steps per question, that is about 3–12K output tokens per question, against about
  0.4K for thinking-off turns.
- At the v5 L4 throughput, 8 workers and an 8B FP8 model:
  - each thinking-on arm on 300 held-out questions is about 1.5–3 L4-h;
  - think_off is about 0.4 h;
  - the memory, budget and gated arms should land in between.
- Pilot: about 1.5–2.5 L4-h, i.e. 5 runs with at most 98 design questions each.
- Full list in `runs_v7_qwen3.txt`: 9 runs, about 8–12 L4-h. That is **about $3.5–5 at spot**
  ($0.42/h) or $6–9 on-demand (us-central1 L4 prices from generality.md).
- Model download: about 9 GB per fresh `HF_HOME`.

## 5. Measurements to report

- Reasoning tokens per step:
  - by step role: list, describe, run_sql or submit;
  - by question position in the database (does memory shorten thinking? T1 vs T2);
  - by gate decision.
- Accuracy against LLM time and output tokens, the Pareto set over T0–T5.
- Thinking rate per arm.
- `ugt_think`: agreement of the no-think probe with the thinking-on action, from the design-split
  calibration.
- `think_mem_gate`:
  - draft-kept rate by gate reason (`explore`, `tables_in_memory_and_runs`, `resubmit_seen_rows`);
  - wasted draft tokens;
  - accuracy of kept vs thought steps.
- Health of the setup: stop-in-reasoning rate, "length" rate and format-error rate per arm.
