# Serving-Side Acceleration for the Text-to-SQL Agent: Speculation, Quantization, Constrained Decoding, and Cache Systems

Scope: what the serving stack (not the agent) can still remove from LLM time for the best
configurations (`v5_nothink_mem_ngram`, 6.3 s/q; `v5_ugt_ngram`, 11.5 s/q). Setup as in
`results.md`: vLLM 0.31.0 OpenAI server, Qwen2.5-Coder-7B-Instruct (bf16), one L4, 8 agent
workers, prefix caching on, temperature 0, `SPEC=ngram` (k = 5, lookup 2..5).

Status: planning document. Nothing here has been run on a GPU. Speedups marked "est." are
projections. Projections from the offline replay come from `scripts/spec_replay.py` run on
the v5 GPU trajectories; they count verification passes, not seconds (Section 0).

---

## 0. Where the time goes, and what that implies

**Decode is bandwidth-bound on the L4, and the numbers close.**
- Qwen2.5-Coder-7B has 28 layers, 4 KV heads × 128 dims and a 152,064-entry untied
  `lm_head` (configs: https://huggingface.co/Qwen/Qwen2.5-Coder-7B-Instruct/blob/main/config.json).
- KV cache: 2 × 28 × 4 × 128 × 2 B = 56 KiB per token.
- Bytes read per decode step:
  - weights: about 13.1 GB (non-embedding) + 1.1 GB (`lm_head`) ≈ 14.2 GB in bf16;
  - KV: 8 sequences × ~1.5k tokens (average prompt per call: 9313 tok/q ÷ 6.65 steps)
    ≈ 0.7 GB.
- That is about 15 GB per step. The L4 moves 300 GB/s
  (https://www.nvidia.com/en-us/data-center/l4/), so the floor is about 50 ms per step.
- We measure 63 ms per output token (REPORT.md §1), which is 80% of the floor. An
  independent L4 study found about 81% of the floor for Qwen2.5-7B at batch 1, and
  62.3 ms/step in bf16 (https://arxiv.org/abs/2605.30571).

**What this implies:**
1. Anything that cuts **bytes per step** (FP8 or INT4 weights) cuts per-token time almost
   proportionally.
2. Anything that cuts **steps per output token** (speculation) is nearly free to verify at
   batch 8. Verifying 8 × 6 tokens is about 0.7 TFLOP per step, against ≥121 dense bf16
   TFLOPS. Very long drafts at batch 8 (8 × 33 tokens) start to approach the compute
   roofline.
3. KV is only about 5% of bytes per step, so an FP8 KV cache is worth little.
4. Prefill and per-call overhead are now a visible share in the cheapest config. For
   `v5_nothink_mem_ngram`:
   - decode: 122 tok × 37.4 ms ≈ 4.6 s;
   - fixed per-call cost: 4.44 calls × 0.21 s ≈ 0.9 s;
   - uncached prefill: 828 tok × 0.96 ms ≈ 0.8 s.

   So that config is about 73% decode. `v5_ugt_ngram` is about 89% decode.

**The prefix cache is already perfect for our workload.** I checked every heldout step of
`v5_baseline` and `v5_nothink_mem_ngram`:
- No step had a previous prompt that was not fully cached (0 of 1,699 and 0 of 1,016
  steps; ugt is excluded because its probe and main call are summed into one record).
- The first step of a question has only 55–94 uncached tokens per question. The memory
  block is reused across questions.
- All remaining uncached tokens are new observations, which no cache can supply.

This bounds Sections 4 and 5.

**Offline speculation replay.** Command:
`python scripts/spec_replay.py results/v5/<run> --k K` (deterministic; tokenizer only).
- Under greedy decoding, a drafted token is accepted exactly when it equals the saved
  output token.
- Each cell is output tokens per verification pass (higher is better):
  - "prompt" ≈ today's vLLM n-gram (it matches only within the request);
  - "prompt+global" ≈ suffix decoding with its cross-request corpus.

| Config (heldout 300) | prompt k=5 (≈ current) | prompt k=16 | prompt+db k=16 | prompt+global k=5 | prompt+global k=16 | prompt+global k=32 |
|---|---|---|---|---|---|---|
| v5_baseline | 1.73 | 1.87 | 2.69 | 2.53 | 2.91 | 3.00 |
| v5_mem_ngram | 1.65 | 1.77 | 2.57 | 2.41 | 2.75 | 2.82 |
| v5_ugt_ngram | 1.61 | 1.72 | 2.43 | 2.30 | 2.60 | 2.67 |
| v5_nothink_mem_ngram | 1.80 | 1.99 | 2.93 | 2.59 | 3.05 | 3.17 |

**Calibration against measured times.** Measured n-gram speedup over 63.1 ms/token, compared
with the replay's prompt k=5 column:

| Config | Measured | Replay | Realized fraction |
|---|---|---|---|
| nothink | 1.69× | 1.80 | 0.94 |
| ugt | 1.47× | 1.61 | 0.92 |
| v4 baseline (LLM s/q) | 1.47× | 1.73 | 0.85 |

So replay tokens per pass × 0.85–0.94 predicts realized speedup at batch 8.

**Reading of the replay:**
- Longer drafts alone gain little: k = 5 → 16 is −7 to −10% passes.
- The win is the **cross-question corpus**: −38 to −41% passes against current n-gram.
  Most of it is within-database. For the baseline, prompt+db reaches 2.69 of
  prompt+global's 2.91.
- Speculating from earlier questions' outputs is cross-question reasoning reuse at the
  token level. It is the decoding-side counterpart of the memory work.

---

## 1. Speculative decoding options for Qwen2.5-Coder-7B

### 1.1 What exists

| Option | Available on 0.31? | Newer vLLM | Notes |
|---|---|---|---|
| n-gram (CPU) | yes (in use) | yes | per-request prompt lookup only |
| `ngram_gpu` | **yes, already in 0.31's `SpeculativeConfig`** | 0.32 adds variable-length drafts ("a GPU n-gram speculator with variable-length drafts", https://github.com/vllm-project/vllm/releases) | same drafts as n-gram, GPU-side; lower CPU overhead per step |
| Suffix decoding | needs `arctic-inference==0.1.1` (sdist only, compiles extensions; this is what failed on our driver-only VM) | **native in v0.34.0**: "Suffix decoding runs on MRV2 with a GPU speculator; Arctic Inference is no longer needed" (https://newreleases.io/project/github/vllm-project/vllm/release/v0.34.0) | GPU corpus of finished responses, shared across requests (https://docs.vllm.ai/en/stable/features/speculative_decoding/suffix/) |
| `custom_class` proposer | **yes in 0.31** (`speculative_config.model = "pkg.MyProposer"`, a class with `propose(sampled_token_ids, num_tokens_no_spec, token_ids_cpu, ...)`; see `tests/spec_decode/test_custom_proposer.py` at v0.31.0) | 0.34 adds a declarative `register_speculative_method` plugin API | route to a cross-question corpus **without upgrading** (§1.3) |
| EAGLE-3 | Qwen2 implements `SupportsEagle3` in 0.31 (`vllm/model_executor/models/qwen2.py`) | yes | **no head exists for Qwen2.5-Coder-7B** (HF hub search, Dec 2026). Heads for the *non-Coder* Qwen2.5-7B-Instruct do exist: `ruipeterpan/Qwen2.5-7B-Instruct_EAGLE3_UltraChat` (vLLM `LlamaForCausalLMEagle3` format), `thoughtworks/Qwen2.5-7B-Instruct-Eagle3` (SpecJAX; its card says SGLang needs a Qwen2 patch: https://huggingface.co/thoughtworks/Qwen2.5-7B-Instruct-Eagle3), `duckhoi/qwen2.5-7b-eagle3.1-speculator`. They were trained on another model's hidden states, so acceptance on Coder is unknown and probably low. |
| Draft model Qwen2.5-Coder-0.5B / 1.5B | method `draft_model` | same | **vocab mismatch**: 0.5B/1.5B have `vocab_size` 151,936 vs 152,064 for 7B (both configs checked). vLLM requires a shared vocabulary by default (https://docs.vllm.ai/en/v0.27.0/features/speculative_decoding/draft_model/). Editing `config.json` fails on weight shapes (https://huggingface.co/Qwen/Qwen2.5-Coder-32B-Instruct/discussions/18). Newer docs mention `use_heterogeneous_vocab` (Token-Level Intersection, greedy only). |
| MTP | no: Qwen2.5 has no MTP heads | – | – |
| Medusa / MLP speculator | method names exist in 0.31 | not listed in stable docs | no published heads for Qwen2.5-Coder-7B |

### 1.2 Expected speedups on the L4 (decode time per output token vs no speculation)

| Method | Batch 1 | Batch 8 | Basis |
|---|---|---|---|
| n-gram k=5 (current) | 1.74× (measured) | 1.41× (measured) | HANDOFF caveats |
| n-gram / ngram_gpu k=10 | est. 1.8–1.9× | est. 1.45–1.5× | replay: −7 to −10% passes |
| **Suffix, cross-question corpus, k=8–16** | **est. 2.4–2.8×** | **est. 1.9–2.3×** | replay 2.6–3.2 tokens/pass × 0.85–0.94. Paper: 5.3× on AgenticSQL at batch 1 on H100, and 1.8–4.5× in vLLM at 8 concurrent SWE-Bench tasks (https://arxiv.org/abs/2411.04975, https://www.cs.cmu.edu/~csd-phd-blog/2025/suffix-decoding/) |
| EAGLE-3, head trained for Coder-7B on our traces | est. 1.6–2.0× | est. 1.2–1.5× | Red Hat: up to 1.8× for Llama-3.1-8B at low load on an A100, worse at high load (https://developers.redhat.com/articles/2025/07/01/fly-eagle3-fly-faster-inference-vllm-speculative-decoding). On AgenticSQL, suffix beat EAGLE-2/3 by 2.8×. |
| EAGLE-3, off-the-shelf Qwen2.5-7B-Instruct head | est. 1.0–1.4× | est. ≤1.2× | hidden-state mismatch with the Coder fine-tune; a 1-hour test only |
| Draft model, 0.5B | est. 1.3–1.6× (if the vocab issue is solved) | est. ≤1.2× | sequential draft passes cost time on a launch-bound small model |

**Ranking for this workload:** suffix with a cross-question corpus, then n-gram k=10 or
`ngram_gpu`, then a self-trained EAGLE-3 (research item, §8), then the rest.

### 1.3 Exact flags

On vLLM 0.31 (no upgrade):
```bash
# n-gram, longer drafts
--speculative-config '{"method": "ngram", "num_speculative_tokens": 10, "prompt_lookup_max": 5, "prompt_lookup_min": 2}'
# GPU n-gram (same drafts, less CPU per step); confirm it starts and logs acceptance
--speculative-config '{"method": "ngram_gpu", "num_speculative_tokens": 8, "prompt_lookup_max": 5, "prompt_lookup_min": 2}'
# EAGLE-3 sanity check with the non-Coder head (expect low acceptance)
--speculative-config '{"method": "eagle3", "model": "ruipeterpan/Qwen2.5-7B-Instruct_EAGLE3_UltraChat", "num_speculative_tokens": 3}'
# cross-question corpus without upgrading: a custom proposer on PYTHONPATH
--speculative-config '{"method": "custom_class", "model": "rr_spec.GlobalSuffixProposer", "num_speculative_tokens": 8}'
```

About the `custom_class` proposer:
- It would be about 100 lines, ported from the `Pool` class in `scripts/spec_replay.py`:
  longest-suffix lookup over the request's own tokens, then over a global pool of earlier
  outputs.
- The 0.31 `propose()` receives no request IDs. The proposer must notice a new request when
  a batch row's token prefix changes, and add a finished row's output to the global pool.
- It runs in Python on the critical path, so profile it. The vLLM n-gram proposer is
  numba-compiled.

On vLLM ≥ 0.34 (native suffix):
```bash
--speculative-config '{"method": "suffix", "num_speculative_tokens": 8, "suffix_decoding_max_tree_depth": 24}'
# ablation: suffix without the cross-request corpus (isolates "reuse from earlier questions")
--speculative-config '{"method": "suffix", "num_speculative_tokens": 8, "suffix_decoding_max_tree_depth": 24, "suffix_decoding_corpus_tokens": 0}'
```
- The 0.34 config says the GPU suffix speculator "always drafts `num_speculative_tokens`
  tokens". `suffix_decoding_max_spec_factor` is deprecated (`vllm/config/speculative.py`
  at v0.34.0).
- So use k = 8 at batch 8, and sweep 8 and 16. Do not use the docs' 32: 8 × 33 tokens per
  step nears the L4 compute roofline.
- `enable_adaptive_verification` needs full CUDA graphs and TRITON_ATTN or FA3
  (https://docs.vllm.ai/en/stable/features/speculative_decoding/suffix/). FA3 is
  Hopper-only, so on the L4 this means TRITON_ATTN. Try it only as a second step.

**Harness change needed (not made here).** `chtc/run_job.sh`'s `suffix` preset runs
`pip install arctic-inference` and dies if that fails. On 0.34 that step must be skipped.
Suggested presets:
```bash
ngram10)      SPEC_ARGS=(--speculative-config '{"method": "ngram", "num_speculative_tokens": 10, "prompt_lookup_max": 5, "prompt_lookup_min": 2}') ;;
ngram_gpu)    SPEC_ARGS=(--speculative-config '{"method": "ngram_gpu", "num_speculative_tokens": 8, "prompt_lookup_max": 5, "prompt_lookup_min": 2}') ;;
suffix)       # vLLM >= 0.34: native; older: needs arctic-inference
              python3 -c "import vllm,sys; v=tuple(map(int,vllm.__version__.split('.')[:2])); sys.exit(v<(0,34))" \
                || python3 -c "import arctic_inference" 2>/dev/null || pip install ${PIPUSER:-} -q arctic-inference \
                || die "suffix decoding needs vLLM >= 0.34 or arctic-inference"
              SPEC_ARGS=(--speculative-config '{"method": "suffix", "num_speculative_tokens": 8, "suffix_decoding_max_tree_depth": 24}') ;;
suffix_local) SPEC_ARGS=(--speculative-config '{"method": "suffix", "num_speculative_tokens": 8, "suffix_decoding_max_tree_depth": 24, "suffix_decoding_corpus_tokens": 0}') ;;
```

**Losslessness.** At temperature 0 the standard rejection sampler is exact up to
floating-point effects. Batch shape and draft length change kernel shapes, so expect
the same small trajectory flips that n-gram already causes. vLLM's docs say logprobs and
outputs are not guaranteed stable across batch and speculation settings
(https://docs.vllm.ai/en/stable/features/speculative_decoding/). The docs also say seeded
*sampling* with suffix is reproducible only with the corpus off. That does not matter for
greedy decoding, but the corpus makes results depend on question order, like memory does.
Report it that way.

---

## 2. Quantization on the L4 (Ada, SM 8.9)

vLLM's hardware table marks llm-compressor FP8 W8A8, AWQ, GPTQ and Marlin as supported on
Ada (https://docs.vllm.ai/en/stable/features/quantization/).

**Ready checkpoints:**
- `RedHatAI/Qwen2.5-Coder-7B-Instruct-FP8-dynamic` (compressed-tensors, F8_E4M3; the model
  card is empty, so check whether `lm_head` was kept in bf16);
- `Qwen/Qwen2.5-Coder-7B-Instruct-AWQ`;
- `Qwen/Qwen2.5-Coder-7B-Instruct-GPTQ-Int8` and `-GPTQ-Int4`;
- or quantize online with `--quantization fp8`.

| Format | Bytes/step (est., §0 model) | Decode speedup vs bf16 (est.) | Accuracy risk | Caveats |
|---|---|---|---|---|
| FP8 W8A8 (dynamic, per-channel/per-token) | 6.5 + 1.1 (`lm_head`) + 0.7 ≈ 8.3 GB | **1.6–1.8×** | low: "effectively lossless across all model scales" for FP8 W8A8 (https://arxiv.org/abs/2411.02355) | Use per-channel or per-tensor checkpoints. *Block*-quantized FP8 on the L4 falls back to weight-only Marlin (https://levelup.gitconnected.com/blockwise-fp8-on-ada-gpus-why-your-l4-falls-back-to-marlin-measured-e74a0dfa3024). FP8 W8A8 keeps tensor-core math for spec-verify batches. |
| AWQ / GPTQ INT4 W4A16 (Marlin) | ≈ 3.4 + 1.1 + 0.7 ≈ 5.2 GB | est. 1.4–2.4× (kernel-dependent) | medium: W4A16 "competitive" on benchmarks, but SQL exactness and greedy trajectories are fragile | The L4 study measured AutoAWQ+Marlin at only 1.38× over bf16 at batch 1 outside vLLM (45.2 vs 62.3 ms/step; https://arxiv.org/abs/2605.30571). W4A16 gains shrink as the verify batch grows (https://arxiv.org/abs/2611.04380). |
| GPTQ INT8 W8A16 | ≈ 8.3 GB | est. 1.4–1.7× | low–medium | weight-only; no FP8 math |
| FP8 KV cache (`--kv-cache-dtype fp8`) | −0.35 GB | ≤ 1.03–1.05× | low–medium (uncalibrated scales default to 1.0: https://docs.vllm.ai/en/stable/features/quantization/quantized_kvcache/) | KV is ~5% of bytes; only useful if we raise concurrency |

**Recommendation:** FP8 W8A8 only. It composes with speculation, since it shortens each pass
and speculation removes passes.
- Estimated stacked effect on `v5_ugt_ngram`: decode 10.2 s → about 6.1 s, giving about
  7.4 s/q (−36%).
- With suffix on top: about 5.0 s/q (−55%).

**Accuracy protocol:** greedy trajectories will flip, and our EX noise across question
orders is ±3–4 points. FP8 is a new serving stack, not a mechanism:
- re-run the baseline and the headline configs under FP8 with ≥2 question orders;
- report a TOST equivalence test at ±3 points against bf16;
- never mix FP8 rows into the bf16 tables.

**Flags:**
```bash
VLLM_EXTRA="--quantization fp8"                          # online FP8 from the bf16 checkpoint (simplest)
MODEL=RedHatAI/Qwen2.5-Coder-7B-Instruct-FP8-dynamic      # or the pre-quantized checkpoint
MODEL=Qwen/Qwen2.5-Coder-7B-Instruct-AWQ                  # INT4 (vLLM picks awq_marlin on Ada)
```
`run_job.sh` passes `$MODEL` to both vLLM and `run_agent.py`, so the `MODEL=` form needs no
code change.

---

## 3. Structured / constrained decoding of the ReAct format

**What vLLM provides.** Structured outputs go in the request body (in `extra` in
`rr/llm.py`) as `{"structured_outputs": {"regex": ...}}`. The `choice`, `json`, `grammar`
and `structural_tag` keys also work. Backends are xgrammar and guidance; the server flag is
`--structured-outputs-config.backend`
(https://docs.vllm.ai/en/stable/features/structured_outputs/).

**vLLM has no jump-forward.** Its xgrammar backend exposes `accept_tokens`,
`validate_tokens`, `rollback`, `fill_bitmask`, `is_terminated` and `reset`. The only
jump-forward reference is a comment linking xgrammar's `find_jump_forward_string`
(https://docs.vllm.ai/en/stable/api/vllm/v1/structured_output/backend_xgrammar/). Forced
tokens are still decoded one pass each, unless a drafter proposes them.

**Compatibility with speculation.** The V1 structured-output manager allocates a bitmask
per speculative position plus the bonus token, and rolls the matcher back on rejection
(https://docs.vllm.ai/en/v0.9.2/api/vllm/v1/structured_output/index.html; matcher built
with `max_rollback_tokens = num_speculative_tokens`). v0.34 fixes "grammar-invalid
drafts". Treat 0.31 + n-gram + grammar as needing a smoke test.

**How much is there to skip?** Measured on v5 heldout steps with the Qwen tokenizer.
Grammar-forced tokens are `Thought:`, `\nAction:`, tool-name tokens after the first, and
`\nAction Input:`.

| Run | Forced tokens, % of generated | Forced per step | Steps with the argument inline on the `Action:` line (no `Action Input:`) |
|---|---|---|---|
| v5_baseline | 9.4% | 8.1 | 860 / 1999 |
| v5_ugt_ngram | 11.7% | 8.3 | 247 / 993 |
| v5_nothink_mem_ngram | 11.1% | 3.0 | 335 / 1316 |
| v5_mem_ngram | 11.6% | 8.3 | 221 / 991 |

**Conclusion: ≤ about 5% at best, and not lossless.**
- n-gram already drafts these highly repetitive tokens, so jump-forward on top saves less
  than the 9–12% token share.
- Forcing `\nAction Input:` changes the model's natural greedy output on 25–43% of steps,
  so accuracy can drift.
- The v5 runs had **0 format errors** (the parser is lenient), so there is no robustness
  gain either.
- The `no_thoughts` / UGT `"Action:"` prefill is already the lossless client-side form of
  jump-forward.

**If tried anyway**, the regex is (Rust-style syntax for xgrammar; the stop strings still
apply):
```python
REACT = r"Thought: [^\n]*\nAction: ?(list_tables|describe_table|run_sql|submit)[\s\S]*"
AFTER_ACTION_PREFILL = r" ?(list_tables|describe_table|run_sql|submit)[\s\S]*"   # when prefill="Action:"
extra = {"structured_outputs": {"regex": REACT}}
```
This keeps the inline-argument form legal, so it constrains only the tool name and costs
almost no fidelity. It also forces almost nothing, so it saves almost nothing. The real
upside is Grammar-as-a-Drafter: grammar-forced tokens merged into n-gram drafts raised
acceptance length from 1.30 to 3.64 on grammar-heavy outputs
(https://arxiv.org/abs/2611.28349). Our outputs are mostly free-form SQL and text, so that
is a research item (§8).

---

## 4. SGLang (RadixAttention, cache-aware scheduling) as the server

**What it would *not* change at 8 agents:**
- Radix-tree reuse equals vLLM APC for us. §0 shows zero within-trajectory misses, and
  cross-question memory blocks already hit.
- Token-granular matching saves at most one block remainder per call: about 8 tokens on
  average at block 16, worth about 3 ms.
- LPM / cache-aware ordering acts only when requests queue. With 8 concurrent requests and
  free batch slots there is no queue. The same holds for vLLM 0.34's opt-in
  `--cache-aware-admission-window`.
- The 8 workers serve different databases, so only the about 300-token system prompt is
  shared across agents.

**What it *would* change:**
1. **Prompt-logprob verification with the cache** (`logprob_start_len`; §6). This is the
   one capability we cannot get from the vLLM 0.31 HTTP API.
2. **NGRAM speculation from a trie of previously generated tokens.**
   - Flags: `--speculative-algorithm NGRAM --speculative-ngram-max-trie-depth 18
     --speculative-num-draft-tokens 12`
     (https://docs.sglang.io/advanced_features/speculative_decoding.html).
   - It is suffix-like, but the docs do not say whether the cache spans requests.
   - It disables the overlap scheduler.
3. **EAGLE3** via `--speculative-algorithm EAGLE3 --speculative-draft-model-path ...`.
   Qwen2.5 heads may need a Qwen2 patch, per the thoughtworks card.

**Porting cost** (1–2 days plus a full re-baseline):
- the `continue_final_message` prefill used by no_thoughts and UGT;
- `prompt_tokens_details.cached_tokens` (SGLang `--enable-cache-report`), which
  `run_job.sh`'s cache probe requires;
- `top_logprobs` for the UGT probe.

Numerics differ too, so every headline row must be re-run.

**Verdict:** not worth it for speed at 8 agents. It is worth it only as a research
comparison (§8) or to revive verified drafts (§6).

---

## 5. LMCache / KV offload for cross-question memory blocks

- **Measured headroom is about 0.** There are no prefix-cache evictions within
  trajectories, and the per-database memory block (≤ 4000 chars, about 1k tokens, about
  56 MB of KV) is reused from question 2 onward. First-step uncached tokens are 55–94 per
  question.
- What remains uncached is fresh observations, which offload cannot supply.
- Prefill is 3–13% of LLM time. So even perfect non-prefix reuse is capped there:
  CacheBlend, which reuses KV at any position with selective recompute
  (https://docs.lmcache.ai/), is approximate and would carry accuracy risk.

**When it would matter:**
1. Many more databases or agents than the about 5–6 GB KV pool holds. FP8 weights free
   about 7 GB more.
2. Persisting KV across vLLM restarts. Every condition restarts vLLM by design: a cold
   cache is part of the protocol, so do not do this for the main tables.
3. Placing per-question selected facts after the question (CacheBlend).

**Flags, for completeness:**
```bash
# vLLM native CPU offload
--kv-transfer-config '{"kv_connector": "OffloadingConnector", "kv_role": "kv_both", "kv_connector_extra_config": {"cpu_bytes_to_use": 16000000000}}'
# LMCache
--kv-transfer-config '{"kv_connector": "LMCacheConnectorV1", "kv_role": "kv_both"}'
```
The OffloadingConnector form is documented at
https://docs.vllm.ai/en/latest/features/kv_offloading_usage/ (it recommends a CPU tier
larger than the GPU KV pool). The LMCache form follows
https://docs.nvidia.com/dynamo/v1.3.0/integrations/kv-cache-integrations/lm-cache; check
LMCache's vLLM compatibility page for the version.

---

## 6. Verifying a draft (prompt_logprobs-style) without bypassing the prefix cache

**Why it bypasses today.** In both 0.31 and 0.34, `SamplingParams.__post_init__` sets
`skip_reading_prefix_cache = True` whenever `prompt_logprobs` (or
`prompt_logprob_token_ids`) is set. The source comment reads "the output of prompt
logprobs may less than n_prompt_tokens"
(https://docs.vllm.ai/en/v0.31.0/api/vllm/sampling_params/).

The OpenAI chat and completions protocols do **not** expose `skip_reading_prefix_cache` or
`prompt_logprob_start` in either 0.31 or 0.34. I grepped
`entrypoints/openai/chat_completion/protocol.py` at both tags.

Options, best first:

1. **Do not verify; let speculation copy the draft.** `submit_draft`'s draft is the last
   successful SQL, which is already in context. With n-gram k=5 the copy takes about
   len/6 passes. With suffix and k=8–16 it takes 2–4 passes for a typical query.
   - Greedy rejection sampling *is* lossless verification at decode speed. It needs no
     extra request and never touches the cache.
   - Submit tokens are 30–33% of output in the best configs (REPORT.md roles table), so
     this is where suffix pays most.
   - **Recommended.** Retire `submit_draft`.
2. **vLLM ≥ 0.34, token-in endpoint.**
   - `prompt_logprob_start` now works with plain `prompt_logprobs`, and the docstring says
     "Set skip_reading_prefix_cache=False to reuse local cached rows before it"
     (`vllm/sampling_params.py` at v0.34.0).
   - Over HTTP this is reachable through `POST /inference/v1/generate`. It needs
     `--enable-scale-out` and takes `token_ids` plus any SamplingParams field
     (https://docs.vllm.ai/en/latest/serving/online_serving/token_in_token_out/;
     https://docs.vllm.ai/en/stable/training/prompt_token_id_logprobs/).
   - Request:
     `{"token_ids": <chat-templated prompt + draft>, "sampling_params": {"max_tokens": 1, "temperature": 0, "prompt_logprobs": 0, "prompt_logprob_start": <len(prefix) - 1>, "skip_reading_prefix_cache": false}}`
   - Unverified: whether it coexists with `/v1/chat/completions` on the same server, and
     whether it works with speculative decoding. `prompt_logprobs` + n-gram crashed
     `v4_all_ngram` on 0.31. Smoke-test both before any run.
3. **SGLang `/generate` with `return_logprob: true, logprob_start_len: len(prefix)`.**
   - The scheduler computes `resolved_start = max(logprob_start_len, prefix_len)`, with the
     comment "logprob_start_len should be at least the length of the prefix indices"
     (`python/sglang/srt/managers/schedule_batch.py`, main). So the cached history is
     reused and only the draft rows are scored.
   - Verify with the cache report.
4. **Patch 0.31 locally.** Pass `skip_reading_prefix_cache=False` through
   `to_sampling_params`. Row alignment then becomes "uncached rows only".
   `SubmitDraft._draft_accepted` already walks from the end, so it would still work.
   This is fragile and not recommended.

---

## 7. Ranked "free speedups" to stack on the best configs

Baselines are `v5_nothink_mem_ngram` (6.3 s/q) and `v5_ugt_ngram` (11.5 s/q). Gains are
estimated additional LLM-time reductions at 8 workers, each relative to the line above it
when stacked.

| # | Change | Est. extra gain | Accuracy risk | Upgrade/effort |
|---|---|---|---|---|
| 1 | **Suffix decoding with cross-question corpus** (k=8, depth 24) | **−25 to −35%** (nothink about 6.3 → 4.4–4.9; ugt about 11.5 → 7.6–8.6) | none beyond FP flips (lossless greedy); order-dependent like memory | vLLM 0.34 upgrade (below) **or** a ~100-line `custom_class` proposer on 0.31 |
| 2 | **FP8 W8A8 weights** (`--quantization fp8`) | **−30 to −38%** of what remains | low, but must be re-baselined (TOST ±3 pts) | flag only, on 0.31 or 0.34 |
| 3 | n-gram k=10 / `ngram_gpu` (only if #1 is not done) | −5 to −8% | none | flag only, 0.31 |
| 4 | `--async-scheduling` (if accepted with the chosen speculator) | −2 to −5% (hides per-step CPU gaps; per-call overhead is 15% of nothink time) | none | flag; 0.34 docs say suffix works with async scheduling |
| 5 | UGT: merge the 1-token probe into the no-thought generation (stream with `top_logprobs`, abort when uncertain) | −1 to −2% (ugt only: 170 no-thought steps / 300 q) | none (same greedy text) | client code |
| 6 | FP8 KV cache | ≤ −3% | low–medium | flag |
| – | Structured outputs / jump-forward, SGLang, LMCache/offload, off-the-shelf EAGLE-3, 0.5B draft model | ≈ 0 to −5%, or negative | see §§1, 3–5 | not recommended for headline runs |

**Stacked estimate for #1 + #2** (a projection that needs measuring):
- `v5_nothink_mem_ngram`: about 6.3 → 3.1–3.6 s/q (about −90 to −92% vs the 37.9 s
  baseline);
- `v5_ugt_ngram`: about 11.5 → 5.0–6.0 s/q.

At that point per-call overhead plus prefill (about 1.5 s/q for nothink) is a third of the
remaining time. That is the next target, on the agent side: fewer calls.

### 7.1 Run lists (format: `name, mechanisms, prefix_cache, evidence, spec, extra`)

**`chtc/runs_v7a.txt`.** On vLLM 0.31; needs the `ngram10` / `ngram_gpu` presets from
§1.3.
```
v7_nothink_mem_ngram10, no_thoughts+loop_stop+db_memory_v5+trust_memory, 1, yes, ngram10
v7_ugt_ngram10, short_thoughts+loop_stop+db_memory_v5+trust_memory+ugt, 1, yes, ngram10, --ugt-taus-file runs_v5/v5_ugt_probe/taus.json
v7_nothink_mem_ngramgpu, no_thoughts+loop_stop+db_memory_v5+trust_memory, 1, yes, ngram_gpu
```

**`chtc/runs_v7_fp8.txt`.** Same code; run as
`VLLM_EXTRA="--quantization fp8" RUNS_DIR=runs_v7_fp8 bash reasonreuse/scripts/run_all.sh reasonreuse/chtc/runs_v7_fp8.txt`.
```
v7fp8_baseline, none, 1, yes
v7fp8_baseline_o1, none, 1, yes, none, --order-seed 1
v7fp8_nothink_mem_ngram, no_thoughts+loop_stop+db_memory_v5+trust_memory, 1, yes, ngram
v7fp8_nothink_mem_ngram_o1, no_thoughts+loop_stop+db_memory_v5+trust_memory, 1, yes, ngram, --order-seed 1
v7fp8_ugt_ngram, short_thoughts+loop_stop+db_memory_v5+trust_memory+ugt, 1, yes, ngram, --ugt-taus-file runs_v5/v5_ugt_probe/taus.json
v7fp8_ugt_ngram_o1, short_thoughts+loop_stop+db_memory_v5+trust_memory+ugt, 1, yes, ngram, --ugt-taus-file runs_v5/v5_ugt_probe/taus.json --order-seed 1
```

**`chtc/runs_v7b_034.txt`.** On vLLM 0.34 in a separate venv, with
`VLLM_EXTRA="--block-size 16"` to keep v4–v6 cache granularity. The first two lines
re-anchor the stack: the version is a factor.
```
v7b_baseline, none, 1, yes
v7b_nothink_mem_ngram, no_thoughts+loop_stop+db_memory_v5+trust_memory, 1, yes, ngram
v7b_nothink_mem_suffix, no_thoughts+loop_stop+db_memory_v5+trust_memory, 1, yes, suffix
v7b_nothink_mem_suffix_local, no_thoughts+loop_stop+db_memory_v5+trust_memory, 1, yes, suffix_local
v7b_ugt_suffix, short_thoughts+loop_stop+db_memory_v5+trust_memory+ugt, 1, yes, suffix, --ugt-taus-file runs_v5/v5_ugt_probe/taus.json
v7b_baseline_suffix, none, 1, yes, suffix
v7b_w1_nothink_mem_suffix, no_thoughts+loop_stop+db_memory_v5+trust_memory, 1, yes, suffix, --workers 1 --split heldout --limit 60
v7b_w1_ugt_suffix, short_thoughts+loop_stop+db_memory_v5+trust_memory+ugt, 1, yes, suffix, --ugt-taus-file runs_v5/v5_ugt_probe/taus.json --workers 1 --split heldout --limit 60
```
Then the same file under `VLLM_EXTRA="--block-size 16 --quantization fp8"` as
`v7bfp8_*`. The `suffix` vs `suffix_local` pair is the paper-relevant ablation: how much
decode speedup comes from *earlier questions' outputs*.

### 7.2 Risks

**Accuracy drift.**
- Speculation is lossless in exact arithmetic. In practice batch and draft shapes flip
  some greedy trajectories, which we already see with n-gram.
- FP8 adds real numeric change.
- Treat each serving stack as a separate block of rows, with its own baseline and ≥2
  orders. Claim "no detectable change" only with TOST.

**Order dependence.** The suffix corpus, like memory, makes per-question time depend on
what ran before. Report it with question orders, and note that `suffix_local` removes it.

**Version-upgrade effort for 0.34** (release notes:
https://github.com/vllm-project/vllm/releases):
- Python ≥ 3.11; PyTorch 2.14.
- `transformers>=5.16.1,<5.20.0`, `tokenizers>=0.23.2`, `huggingface_hub>=2.0`.
- Model Runner V2 only.
- Default `--block-size` is 64; pass `--block-size 16`.
- The PyPI wheel is CUDA 13.0. CUDA 12.9 wheels exist. Check `nvidia-smi` against the
  driver CUDA 13 needs before upgrading, given the DKMS history on the VMs (HANDOFF).
- Keep 0.31 in its own venv so v4–v6 stay reproducible.
- 0.34.0 is about two weeks old (0.34.1rc0 is out), so pin the exact version.
- `--enable-prompt-tokens-details` still exists (`entrypoints/common/cli_args.py`), so
  `run_job.sh`'s probe works.

**Other risks:**
- **Long drafts at batch 8.** k ≥ 16 × 8 sequences approaches the L4 compute roofline.
  Sweep k ∈ {8, 16}.
- **Batch-1 vs batch-8 claims.** The v6 `*_w1_*` runs (running now) give batch-1 anchors.
  Report speedups at both loads, as HANDOFF requires.

---

## 8. No-deadline research agenda: serving side

The most ambitious experiments if time were unlimited, with expected gain and cost.
Gains are relative to the stacked suffix + FP8 configuration unless stated.

1. **EAGLE-3 head trained on our agent traces (Qwen2.5-Coder-7B target), hybrid with
   suffix.**
   - Method: train with the vLLM `speculators` library, offline hidden states
     (https://docs.vllm.ai/projects/speculators/en/latest/user_guide/tutorials/train/).
   - Data: agent trajectories on BIRD *train* databases only, to avoid dev leakage, plus
     generic chat.
   - Serve as a hybrid: suffix when its match is long, EAGLE-3 otherwise (the SuffixDecoding
     paper's hybrid; in vLLM through a `register_speculative_method` plugin).
   - Expected gain: suffix misses on fresh Thought text and novel SQL, where EAGLE helps.
     Est. −10 to −20% further decode passes at batch 1, less at batch 8.
   - Cost: 1–2 A100/H100-days, because hidden states are about 268 MB per 8k-token sample
     (an L4 is impractical), plus about 1 week of engineering.
2. **Speculation as reasoning reuse.** Seed the suffix corpus deliberately: verified memory
   facts, the database's earlier successful SQL, gold-free canonical query skeletons.
   Then measure passes per token as a function of memory state, invalidation, and database
   changes.
   - Ties the decoding-side speedup to the materialized-view thesis. Stale corpus entries
     cost only rejected drafts, never correctness.
   - Expected gain: replay says prompt+db already captures most of it; a curated corpus
     might add −5 to −10% passes.
   - Cost: low with a custom proposer (days); CPU-only replay first.
3. **SGLang RadixAttention head-to-head.**
   - Run the same agent and headline configs on SGLang (radix cache, NGRAM trie
     speculation, EAGLE3) vs vLLM (APC, suffix), at 8, 32 and 64 agents per GPU.
   - Expected gain: about parity at 8 agents, since there is no queue and no misses. At 32+
     agents, LPM scheduling and token-granular reuse may matter (unknown; that is the
     point).
   - Revives verified drafts via `logprob_start_len`.
   - Cost: 2–3 days to port, plus about 10 GPU-hours per load level.
4. **Reasoning-aware KV and request scheduling across agents.**
   - Priority classes: 1-token UGT probes and commit/submit turns first (shortest remaining
     work); Thought turns last.
   - Pin KV of memory blocks for databases with queued questions.
   - Preempt or cap runaway loops early.
   - Start with vLLM's existing request `priority` field and `--scheduling-policy priority`.
   - Expected gain: ≈0 at 8 agents. At high agent counts, makespan and tail latency gains
     are plausible but unmeasured. Measure p50/p95 question latency, not only the mean.
   - Cost: a load generator with 32–128 agents, about 1 week, and GPU-days for the load
     sweep.
5. **Structured decoding of the ReAct format with grammar-forced drafting.**
   - Option A: emit tool calls as a strict grammar (JSON or EBNF) and merge grammar-forced
     tokens into n-gram/suffix drafts (Grammar-as-a-Drafter,
     https://arxiv.org/abs/2611.28349).
   - Option B: change the action format so more of it is forced (typed slots), and measure
     the accuracy cost.
   - Expected gain: ≤5% with today's format (forced tokens are 9–12%, mostly already
     drafted). Up to 15–25% if the action format becomes grammar-heavy, at unknown accuracy
     cost.
   - Cost: a custom speculator plus grammar plumbing, about 1–2 weeks.
6. **Quantization ladder with equivalence testing.** bf16 / FP8 W8A8 / GPTQ-Int8 / AWQ-Int4
   / FP8 KV, × 3 question orders, × batch {1, 8, 32}, with TOST on EX and per-run passes per
   token.
   - Expected: FP8 ≈ lossless and −35% time. INT4 −45 to −55% at batch 1 with a measurable
     EX risk.
   - Cost: about 30 L4-hours.
7. **Lossy verification (FLy) and acceptance relaxation.** vLLM's FLy verification accepts
   near-miss drafts and is not distribution-preserving
   (https://docs.vllm.ai/en/stable/features/speculative_decoding/fly/).
   - Measure the EX–speed frontier, since agent trajectories may tolerate paraphrased
     Thoughts but not altered SQL.
   - Restrict relaxation to Thought spans; keep SQL exact.
   - Expected gain: −10 to −20% passes on thinking configs.
   - Cost: about 1 week; needs equivalence testing.
8. **Speculation × load curve.** Sweep 1, 2, 4, 8, 16 and 32 workers × {n-gram, suffix,
   suffix+FP8} to publish speedup as a function of load. The 1.74× → 1.41× n-gram drop is
   the current caveat.
   - Cost: about 15 L4-hours.
   - Gain: no speedup; it buys the paper a defensible serving claim.
9. **Persistent cross-run KV (LMCache with a disk tier) and CacheBlend for non-prefix
   facts.** Expected gain is ≤3–10% (prefill share only), and it breaks the cold-cache
   protocol. Worth it only if we move to per-question fact selection placed after the
   question. Cost: about 1 week.
10. **A matched-vocab small draft model.** Distil Qwen2.5-Coder-0.5B on our traces and pad
    its vocab to 152,064, or use `use_heterogeneous_vocab`. This gives a third
    speculator family for the comparison table. Expected gain is below suffix on this
    workload. Cost: about 1 GPU-day plus engineering.
