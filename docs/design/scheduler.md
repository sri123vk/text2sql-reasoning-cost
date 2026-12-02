# Reasoning-Aware Client-Side Scheduling of Agent LLM Requests (Idea 4)

Status: design and implementation. Nothing here has run on a GPU. Every gain below is an
estimate ("est."), derived from numbers in `docs/research/serving.md`, `results.md` and
`docs/FULL_REPORT.md`. The tests check that the ordering logic is correct on a latency model.
They do not measure speed.

Code: `rr/sched/` (package), `scripts/run_sched_bench.py` (benchmark),
`scripts/analysis/sched_report.py` (report), `tests/test_sched.py` (tests),
`chtc/runs_v8_sched.txt` (GPU run list).

---

## 1. Problem

**The midterm scope-3 finding.** With 8 concurrent agents, LLM time per question dropped
(shared board 32.0 s vs 38.7 s with no memory), but total wall time did not improve.
`docs/FULL_REPORT.md` §5.2 gives two causes: the GPU was not saturated, and agents waited at a
barrier at the end of each database.

**Cause 1: the barrier caps concurrency.**
- `scripts/run_concurrent.py` runs databases one at a time (`--parallel-dbs 1`), with N
  agents per database. A database ends only when its slowest question ends.
- The 398-question subset has 16 to 50 questions per database (mean 36).
- So at N = 32 or 64, a database never keeps N agents busy:
  - concurrency is at most min(N, questions left);
  - each database ends with a tail wave where most agents idle while one runaway question
    (up to 15 steps) finishes.
- With N at or above the database's question count, each database takes about as long as its
  slowest question. Makespan is then roughly the sum, over 11 databases, of a high quantile
  of question time. Adding agents cannot fix this.

**Cause 2: at 8 agents there is no queue to schedule.**
- `serving.md` §0 and §4 measured no queue at 8 agents: free batch slots and no prefix-cache
  evictions within trajectories. Admission order is therefore irrelevant at that load.
- Scheduling matters only once requests compete for the KV pool. The arithmetic:

| Quantity | Value |
|---|---|
| L4 KV pool after bf16 weights (`serving.md` §5) | about 5–6 GB |
| KV per token, Qwen2.5-Coder-7B (2 × 28 layers × 4 heads × 128 dims × 2 B) | 56 KiB |
| Tokens the pool holds | about 90–110k |
| Typical context of an in-flight call (mean 1.4k from 9313 tok/q ÷ 6.65 steps; late steps 3–5k) | about 1.5–2.5k tokens |
| Requests that fit at once | about 40–60 |

- Shared memory prefixes are stored once, so a database's ~1k-token memory block is shared
  by its in-flight requests.
- **At 16 agents:** no queue is expected.
- **At 32 agents:** close to the limit.
- **At 64 agents:** the pool overflows.
  - vLLM then queues requests and preempts running ones. In V1, preemption recomputes the
    victim's KV.
  - The prefix cache starts evicting the memory blocks of databases whose questions are
    still pending.
  - This is where admission order decides tail latency, cache hits and wasted prefill.

**Implication.** Two separate fixes are needed:
1. remove the barrier, so the GPU always has work;
2. order and limit admissions once the KV pool is the bottleneck.

The first is a large, nearly certain gain at N ≥ 32. The second is a second-order gain that
appears only at high load. The benchmark measures both separately.

## 2. Related work

- **vLLM priority scheduling.**
  - `--scheduling-policy priority` serves requests by the request's `priority` field (lower
    value means earlier). Ties go to arrival order.
  - The OpenAI-compatible API takes `priority` as an extra body field.
  - Sources: vLLM `SchedulerConfig` docs
    (https://docs.vllm.ai/en/latest/api/vllm/config/scheduler/) and the vLLM forum
    (https://discuss.vllm.ai/t/priority-in-batch-api/2376).
  - The forum answer is bot-written. Check the field on 0.31 with the cache probe before
    block A (§8).
  - Whether priority also preempts running requests is not documented on the pages read. The
    benchmark reports preemptions per run.
- **Autellix** (Luo et al., arXiv 2502.13965, NSDI '26).
  - Treats an agent program, not a single call, as the unit of scheduling.
  - PLAS prioritizes calls by the program's cumulative attained service. Autellix discretizes
    it into queues to avoid starvation.
  - ATLAS extends PLAS to multi-threaded programs.
  - Reports 4–15× program throughput at equal latency vs vLLM.
  - Our `las` policy is PLAS on the client side, with one ReAct question as one program.
- **SGLang cache-aware scheduling.**
  - RadixAttention (arXiv 2312.07104) keeps KV in a radix tree. The scheduler can order the
    waiting queue by longest prefix match (`--schedule-policy lpm`, also `dfs-weight`).
  - Later analyses describe LPM as greedy for cache reuse and starvation-prone
    (arXiv 2502.04677). They also report that it falls back to FCFS for long queues
    (arXiv 2605.06046).
  - Our affinity credit is a bounded version of LPM at the granularity of database and memory
    version.
- **Preble** (arXiv 2407.00023, ICLR 2025).
  - E2 scheduling sends a request to the GPU that caches its longest prefix (exploit), or to
    the least-loaded GPU, where cached tokens count as free (explore).
  - We use the single-GPU analogue: the KV-budget check counts an in-flight shared prefix once.
- **KVFlow** (arXiv 2507.07400, NeurIPS 2025).
  - Workflow-aware eviction uses each agent's "steps to execution" to keep the KV of agents
    about to run, and prefetches from CPU.
  - Reports up to 1.83× on single workflows and 2.19× with many concurrent workflows over
    SGLang's hierarchical radix cache.
  - Our prefix-warmth tracker plus database affinity is the admission-side half of this idea.
    We do not control eviction.
- **Continuum** (arXiv 2511.02230).
  - Pins a multi-turn agent's KV for a time-to-live across a tool call. The TTL comes from
    reload cost and queueing delay.
  - Combines this with program-level FCFS. Built on vLLM.
  - Our agents pause for DuckDB queries between turns, which is exactly Continuum's setting.
  - Pinning needs server changes, so it is out of scope here. It is the natural next step if
    block A shows prefix-cache misses between turns at N = 64.
- **Prefix homogeneity vs batch size** (arXiv 2605.06046).
  - Studies the tension that the affinity credit trades off: batching similar prefixes vs a
    large batch.
  - Cited only through a search snippet; not read in full.

## 3. Architecture

```
agent thread ── Agent.run ── ScheduledLLM.chat ──┐
agent thread ── Agent.run ── ScheduledLLM.chat ──┤  acquire(meta): enqueue, block until admitted
   ...                                           ▼
                                          Dispatcher (one per run)
                                   policy key · window · KV budget
                                   PrefixTracker · LengthPredictor
                                   attained service per question
                                                 │ admitted: forward (+ vLLM priority)
                                                 ▼
                                   OpenAICompatLLM ──► vLLM 0.31
                                                 ▲
                         MetricsPoller (/metrics, 1 s) ── AIMD window
QuestionPool (driver): workers pull questions from all databases (work stealing)
```

- **`ScheduledLLM`** (`rr/sched/dispatcher.py`).
  - A drop-in wrapper for any `.chat()` client, so no agent or mechanism code changes.
  - Mechanisms that call `state["llm"].chat` directly (reflection baselines, UGT probes) also
    pass through it.
  - The driver calls `set_context(db_id, qid, deadline)` before each question.
- **`Dispatcher`.**
  - `acquire(meta)` blocks until admitted; `release(meta, resp)` records service.
  - Whenever a slot frees, the waiting request with the lowest policy key is admitted.
  - Admission limits:
    - `window`: maximum in-flight requests;
    - optional `kv_budget_tokens`: estimated KV of the in-flight set, where each in-flight
      shared prefix is counted once.
  - A request that does not fit the KV budget may be backfilled past by a smaller one, unless
    it is starving.
- **Congestion control** (`adaptive`, the default `--window auto`).
  - AIMD on the window, starting at N, so there is no client queue until the server shows
    congestion.
  - Shrink by 15% on any of:
    - vLLM `num_requests_waiting` ≥ max(1, running/4) in two consecutive samples (a single
      sample often shows requests caught between arrival and the next engine step);
    - `kv_cache_usage_perc` above 0.90;
    - new preemptions.
  - Grow by 1 when KV usage is below 0.70 and the client queue is not empty.
- **`proxy.py`.** The same dispatcher behind an HTTP endpoint, for clients outside this
  process. Per-request metadata goes in an `rr` body field (stripped before forwarding) or in
  `X-RR-*` headers.
- **`fake.py`.** A continuous-batching latency model with block-hashed automatic prefix
  caching, LRU eviction, a KV pool and an FCFS or priority server queue. Used by the tests and
  by `--llm fake` dry runs. It is not a performance model of the L4.

## 4. Signals and policies

Every request becomes a `RequestMeta` with these signals:

- **Database identity and shared prefix.**
  - `prefix_key` = database + memory version + hash of the system message.
  - With `--placement prefix`, the system message holds the database's memory block.
  - A new board version (`SharedBoard._version`) makes a new key, so after a publish the
    prefix is cold.
- **Warmth.** A prefix is hot if either:
  - a request with that prefix is in flight; or
  - it was used within `prefix_ttl_s` (60 s), and the prefixes used since then fit in
    `--prefix-capacity-tokens` (an LRU model of the pool; unlimited by default).
- **Predicted output length.**
  - Step role is inferred from the call:
    - `probe`: `max_tokens` ≤ 4 or `top_logprobs` (UGT, submit gate);
    - `action`: a prefilled `Action:` turn;
    - `first`;
    - `after_ok_sql` (often a short submit);
    - `after_error` (a repair);
    - `thought`;
    - `aux`: mechanism side-calls.
  - Each role starts from a prior and is updated by an online EWMA of actual completion tokens.
- **Program attained service.**
  - Per question: decode tokens + 0.03 × uncached prompt tokens. Prefill costs about 1 ms per
    token against 37–63 ms per decode token (`serving.md` §0).
  - Discretized as level = ⌊log2(1 + service / quantum)⌋ with quantum 64. Level i starts at
    64·(2^i − 1) tokens: about 1, 3 and 7 average turns.
- **Deadline.** Question arrival + `--slo-s`.
- **Congestion.** Comes from vLLM `/metrics` through the window, not through the key.

**Policy key.** The key is a tuple, and a lower key is admitted first:

1. **Starving:** waited > `max_wait_s` (60 s). Oldest first, ahead of everything.
2. **Urgent:** now + predicted service ≥ deadline. Earliest deadline first.
3. **Normal:** (LAS level − affinity credit, length term, arrival).
   - **Affinity credit:** 1 level, given when the prefix is hot. A cold request also gets the
     credit once it has waited `group_delay_s` (2 s). So grouping by database can delay any
     request by at most `group_delay_s` beyond what LAS alone would.
   - **Length term:** pred / (pred + 100), in [0, 1). It orders requests inside a level and
     never crosses levels.

| Policy | Client queue | Key | vLLM `priority` | Server flag |
|---|---|---|---|---|
| `fcfs` (today) | no | arrival | no | none |
| `vllm_priority` | no | (LAS level, length), encoded as an integer | yes | `--scheduling-policy priority` |
| `las` | yes | (LAS level, arrival) | no | none |
| `aff_las` | yes | (LAS level − affinity, arrival) | no | none |
| `aff_las_len` | yes | (LAS level − affinity, length, arrival) | no | none |

`vllm_priority` tests whether the server alone can capture the gain. It needs no client
queue, so it adds no client latency. However, it cannot stop KV overload, because every
request is admitted to vLLM at once.

## 5. Work-stealing driver

`rr/sched/driver.py` provides `QuestionPool` with two modes:

- **`barrier`:** today's behaviour, used as the reference.
- **`steal`:**
  - A worker keeps its current database while it has queued questions. This is database
    affinity: warm memory prefix, warm DuckDB catalog, a shared backend per database.
  - Otherwise the worker moves to the database with the most queued questions per worker
    already on it.
  - `--max-agents-per-db` optionally caps the workers on one database.

Further details:
- Agents are created lazily per (worker, database) and share one DuckDB backend per database
  (the `run_concurrent.py` rule).
- **Open loop:** `--arrival-rate` releases questions in a seeded shuffled order with Poisson
  inter-arrival times. Question latency then includes waiting for a worker.
- **Interaction with the shared board.**
  - `--publish question` freezes a question's memory block at its start. Under work stealing,
    databases run concurrently, so publish order across databases changes, but order within a
    database is unchanged.
  - Questions of one database still see the facts of earlier finished questions.

## 6. Benchmark and metrics

`scripts/run_sched_bench.py` writes:
- `requests.jsonl`: arrival, admit and done times, queue, role, prefix key, hot flag,
  predicted vs actual tokens, cached tokens, priority sent, window;
- `questions.jsonl`: arrival, start, end, latency, worker wait, calls, queue time, deadline met;
- `trajectories.jsonl`: identical schema to `run_concurrent.py`, so `scripts/score.py` works;
- `metrics.jsonl`: vLLM snapshots every 1 s;
- `gpu.csv`: nvidia-smi samples;
- `run_summary.json`.

`scripts/analysis/sched_report.py` computes:

| Metric | Definition |
|---|---|
| Throughput | questions / makespan × 60 |
| Makespan | first question available → last answer |
| Question latency p50 / p95 / p99 | arrival → answer. p95 gets a bootstrap 95% CI. |
| TTFT (est.) | client queue + server TTFT. The client does not stream, so the server part is the mean of vLLM's `time_to_first_token_seconds` histogram over the run. Per-request TTFT needs a streaming client (not done; it would mean touching `rr/llm.py`). |
| Prefix-cache hit share | Δ`prefix_cache_hits` / Δ`prefix_cache_queries` (token counters). Fallback: Σ cached_tokens / Σ prompt_tokens from the responses. |
| KV usage | mean and max of `kv_cache_usage_perc` (v0 name `gpu_cache_usage_perc` is also read) |
| Waiting, preemptions | from `/metrics` |
| GPU utilization | nvidia-smi mean. This is the SM-busy share, not FLOP efficiency. |
| Worker idle | time workers spent blocked in the driver while questions remained (the barrier cost) |
| Accuracy | EX from `scored.jsonl`, paired against FCFS in the same (N, driver) group: discordant counts and an exact McNemar p-value |

Each policy is compared against FCFS at the same N and driver, and every run against
"today" (FCFS + barrier) at the same N.

## 7. Expected gains (est.) and risks

| Change | N = 16 | N = 32 | N = 64 | Basis |
|---|---|---|---|---|
| Work stealing vs barrier (FCFS) | makespan −20 to −40% | −35 to −60% | −50 to −70% | Barrier concurrency is capped at questions left per database (16–50). The tail wave per database waits for its slowest question. |
| `vllm_priority` vs FCFS (steal) | ≈0 | ≈0 to −10% p95 | −5 to −20% p95; throughput ±5% | Acts only when vLLM queues. Cannot prevent KV overload. |
| `las` vs FCFS (steal) | ≈0 (no queue; window stays at N) | −5 to −15% p95 | −10 to −30% p95 and p99; p50 ±5% | PLAS-style. Gains come from short questions not waiting behind runaway ones. Throughput unchanged unless preemptions fall. |
| `aff_las` vs `las` | ≈0 | prefix hit +0 to +3 pp | prefix hit +2 to +10 pp; makespan −0 to −8% | Only memory-prefix misses are recoverable: about 1k tokens per first call, and prefill is 3–13% of LLM time (`serving.md` §5). |
| `aff_las_len` vs `aff_las` | ≈0 | ≈0 | p95 −0 to −5%; larger with UGT (block B) | 1-token probes and short submits jump the queue. UGT issues a probe every step. |
| Accuracy | unchanged | unchanged | unchanged | Order changes neither prompts nor sampling, except as noted under risks. |

**What would falsify the scheduler part.**
- At N = 64, vLLM shows no waiting requests and no preemptions under FCFS + steal. Then there
  is no queue, and only work stealing matters.
- If so, the result is still useful: the KV pool is not the bottleneck at this context
  length, and further gains must come from decode speed (`serving.md`), not scheduling.

**Risks and threats to validity.**
1. **Client hold adds latency at low load.**
   - Mitigation: the AIMD window starts at N and shrinks only on persistent congestion.
   - A static `--window` below the server's real capacity lowers throughput. Block D varies it.
2. **Metrics lag.** Sampling every 1 s, plus AIMD reacting one sample late, can oscillate. The
   window trace is saved in `run_summary.json`.
3. **KV estimates are character-based** (4 chars per token), and the length predictor can be
   wrong. A wrong estimate changes only order, never correctness.
4. **Starvation and fairness.**
   - LAS pushes long questions back, so p99 can rise while p95 falls. Report both.
   - `max_wait_s` bounds the worst case.
   - Affinity can favour large databases. The grouping delay is bounded by `group_delay_s`.
5. **Batch non-invariance.**
   - Even at temperature 0, vLLM output can change with batch composition (bf16 kernels).
   - So "accuracy unchanged" holds only up to this noise. The FCFS vs FCFS-rerun pair in
     block D (`*_rep2`) measures the noise floor for both accuracy and latency.
6. **Shared-board timing.**
   - Order changes which facts are published before a question starts.
   - Any EX difference beyond the rerun noise is a memory effect, not a scheduling bug.
   - Report it via the paired McNemar test.
7. **The vLLM `priority` field on 0.31.**
   - If the server ignores it (wrong flag, or the field is not accepted), `vllm_priority`
     equals FCFS.
   - Check that `vllm.log` shows the policy, and that a request with `priority` is accepted.
     A 400 response fails the run loudly.
8. **Single GPU, single model.**
   - Multi-GPU routing (Preble) and KV pinning (Continuum) are out of scope.
   - So are eviction hints (KVFlow), which need server changes.

## 8. Running it

**Laptop dry run** (no GPU; the numbers mean nothing):

```bash
python scripts/run_sched_bench.py --tasks <tasks.json> --db-dir <duckdb dir> --llm fake \
    --agents 16 --policy aff_las_len --driver steal --out runs_sched/dry_aff
python scripts/analysis/sched_report.py "runs_sched/*"
```

**GPU launcher for `chtc/runs_v8_sched.txt`.** This follows `scripts/run_scope3.sh`. Run it
from the folder that holds `reasonreuse/` and `bird/`:

```bash
RUNS=reasonreuse/chtc/runs_v8_sched.txt; RUNS_DIR=runs_v8; MODEL=Qwen/Qwen2.5-Coder-7B-Instruct
RATE_LO=${RATE_LO:-20}; RATE_HI=${RATE_HI:-30}   # set from sched_fcfs_steal_n64 before block C
mkdir -p "$RUNS_DIR"
grep -v '^\s*\(#\|$\)' "$RUNS" | while IFS='|' read -r name vextra rest; do
  name=$(echo "$name" | xargs); OUT="$RUNS_DIR/$name"
  [ -f "$OUT/scored.jsonl" ] && continue; rm -rf "$OUT"; mkdir -p "$OUT"
  rest=${rest//RATE_LO/$RATE_LO}; rest=${rest//RATE_HI/$RATE_HI}
  for i in $(seq 1 60); do curl -sf localhost:8000/v1/models >/dev/null || break; sleep 2; done
  python3 -m vllm.entrypoints.openai.api_server --model "$MODEL" --port 8000 --max-model-len 32768 \
      --seed 0 --enable-prefix-caching --enable-prompt-tokens-details --generation-config vllm \
      $vextra ${VLLM_EXTRA:-} > "$OUT/vllm.log" 2>&1 &
  PID=$!
  for i in $(seq 1 360); do curl -sf localhost:8000/v1/models >/dev/null && break; kill -0 $PID || break; sleep 5; done
  python3 reasonreuse/scripts/run_sched_bench.py --tasks bird/subset.json --db-dir bird/duckdb \
      --model "$MODEL" --split all --use-evidence --db-threads 2 --memory shared --placement prefix \
      --publish question --verify on --out "$OUT" $rest 2> "$OUT/run.log"
  kill $PID; wait $PID 2>/dev/null
  python3 reasonreuse/scripts/score.py --run "$OUT" --db-dir bird/duckdb --parity bird/parity.json
done
python3 reasonreuse/scripts/analysis/sched_report.py "$RUNS_DIR/*" --out "$RUNS_DIR/sched.md" --csv "$RUNS_DIR/sched.csv"
```

**Order of work.**
1. Block A first.
2. Block B needs `runs_v5/v5_ugt_probe/taus.json`.
3. Block C needs `RATE_LO` and `RATE_HI` set from block A.
4. Run block D only if block A shows a scheduler gain at N = 64.

The tarball is built from git HEAD (`chtc/pack.sh`), so commit `rr/sched` before packing.

## 9. Validation without a GPU

`python tests/test_sched.py` runs on CPU only, in about 30 s (`--no-e2e` skips the
benchmark run). It checks:

- **Order and admission logic,** deterministic, with a fake clock:
  - role inference;
  - the EWMA predictor;
  - warmth (in flight, TTL, LRU capacity);
  - LAS order;
  - affinity overtaking, and its bound: a cold request that waited `group_delay_s` is no
    longer overtaken;
  - a new memory version gives a cold prefix;
  - shortest-predicted-first, and only under `aff_las_len`;
  - anti-starvation and deadline classes;
  - KV-budget accounting (a shared prefix counted once; returns to zero);
  - AIMD steps, including ignoring a one-sample queue;
  - vLLM priority values rise with attained service, and FCFS sends none;
  - Prometheus parsing (labels summed, buckets dropped, v0 percent units).
- **Fake engine:**
  - prefix hits and their prefill saving;
  - LRU eviction under KV pressure;
  - server-side priority order.
- **Closed-loop simulations on the fake engine:**
  - With requests arriving round-robin over 8 databases and a pool holding about 3
    prefixes, `aff_las` gets a much higher prefix-hit share than `las`. This is a
    constructed worst case for FCFS order, chosen to show the mechanism, not to estimate the
    gain.
  - Short questions that arrive while long ones run finish much sooner under LAS than under
    FCFS with the same window.
- **Driver:**
  - the barrier delays the next database until a straggler ends;
  - work stealing finishes sooner with no idle time;
  - database stickiness;
  - open-loop release.
- **HTTP:** `OpenAICompatLLM` → proxy (`vllm_priority`) → fake server. `priority` is
  forwarded, `rr` is stripped, and `/metrics` passes through.
- **End to end:** the benchmark on the toy BIRD data with MockLLM text and fake-engine timing,
  under `fcfs`+barrier, `aff_las_len`+steal and `vllm_priority`+steal. Scored accuracy is
  identical, and the report renders.

## 10. Integration (not yet applied)

- `tests/run_ci.py` already runs every `tests/test_*.py`, so `test_sched.py` is picked up.
- **Optional:** scheduling for `run_concurrent.py`, keeping its barrier semantics. In
  `make_agent`, wrap the LLM:

  ```python
  ScheduledLLM(make_llm(args, tasks, seed), DISPATCHER, worker=i)
  ```

  In `run_one`, before `agent.run`, call:

  ```python
  agent.llm.set_context(task["db_id"], task["question_id"])
  ```

  After it, call:

  ```python
  DISPATCHER.program_end(task["question_id"])
  ```

- `docs/research/serving.md` §8 item 4 can point here.
