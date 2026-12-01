# Formal Results for Reused Agent Reasoning as a Materialized View

*Theory notes, 2026-12-01. Branch `maintained-memory`. The document is read-only with respect to code and results. Every number below comes from data already in `results/` (GPU runs analysed offline) or from a computation described next to it.*

This document proposes six formal results the project could state and then prove or validate empirically. Each result gives:
- the model in project terms;
- the statement;
- a proof sketch;
- the assumptions that break it;
- how to validate it (offline where possible);
- the related work it builds on.

Section 7 lists current claims that are stated more strongly than the theory or the data supports.

| # | Result | Type | Can be validated without a GPU? |
|---|---|---|---|
| R1 | Freshness of maintained facts under announced changes, with a delta-level refinement and an audit bound for unannounced changes | theorem (deterministic) + proposition (probabilistic) | yes: maintain logs, fact-truth cache, DuckDB replay |
| R2 | Recompute-optimal ordering of the cached memory block under mutations *and* insertions | theorem (exchange argument) + cost bound | yes: maintain logs, per-call token counts |
| R3 | Risk-controlled thresholds for uncertainty-gated thinking (UGT) | finite-sample guarantee (conformal risk control / Clopper–Pearson) | partly: design split only; a held-out probe run is needed (about 0.5 L4-h) |
| R4 | Consistency model for the shared fact board: bounded staleness, a square-root law for the revalidation period, and commit-time validation | proposition + optimisation result | partly: evo traces; concurrency needs the planned L4 sweep |
| R5 | Relation of `learned_stop` to the optimal stopping rule | theorem (Snell envelope ordering) + empirical gap | yes: `step_dataset.csv.gz` |
| R6 | Anytime-valid certification of interpretive facts under self-confirmation feedback | theorem (confidence sequence) + bias proposition | partly: an offline replay over existing trajectories gives the no-feedback stream |

---

## 0. Common model and notation

**Database and change stream.**
- A database moves through versions D_0, D_1, D_2, …, where D_v = δ_v(D_{v−1}).
- In the evo workload (`bird_meta/changes_v1.json`) there are 96 changes: 45 row deletes (`rowid % 20 = k`), 30 column renames and 21 value recodes. They are applied between questions.

**Dependency keys.**
- The key universe is K = {catalog} ∪ {table:t} ∪ {col:t.c} ∪ {rows:t}.
- Each change announces a touched set T_v ⊆ K (the field `touched`).
- The closure rule is `affected()` in `rr/maintained_memory.py`: a key col:t.c is also touched by rows:t and by table:t.
- For a key κ, write D|κ for the projection of D that κ names:
  - the catalog for `catalog`;
  - the schema of t for `table:t`;
  - the column of values, indexed by row identity, for `col:t.c`;
  - the row set for `rows:t`.

**Facts.**
- A fact f has three parts:
  - a *validity predicate* φ_f(D), for example "every listed value occurs in t.c", "a.x = b.y is a key join", or "no column named X exists";
  - an optional deterministic *defining query* Q_f (the `_recompute` / `check_fact` probe);
  - a dependency set deps(f) ⊆ K (`fact_deps`).
- A fact *shown* at version v is
  - **valid** if φ_f(D_v) holds, and
  - **exact** if its text equals render(Q_f(D_v)).
- The evo safety analysis calls a fact that is not valid "content-invalid".

**Prefix block.**
- The memory block is the token sequence appended to the system message: `memory_prefix` in DBMemory, MaintainedMemory and DBMemoryV5.
- vLLM's automatic prefix cache reuses whole 16-token KV blocks of the longest common prefix. `cache_probe.json` shows 1085 prompt tokens with 1072 cached, i.e. block granularity.
- A change at token position x forces recomputation of every token after x on the next request that shares the prefix.

**Probes.**
- *DB probes* are deterministic SQL checks: the key-join check, value existence, catalog lookup.
- *LLM probes* are the 1-token next-action probes of UGT and `submit_gate`, which return a distribution over {list_tables, describe_table, run_sql, submit}.

**Cost model** (`results/analysis/REPORT.md` §1):

  latency ≈ a + b·(output tokens) + c·(uncached prompt tokens), with b ≈ 63 ms and c ≈ 0.36 ms (no speculation).

So one output token costs about as much as 150–300 recomputed prompt tokens. Several results below use this ratio to bound effect sizes.

---

## R1. Freshness of Dependency-Maintained Facts under Announced Changes

### Model
- **Dependency soundness (locality):** D|deps(f) = D'|deps(f) implies φ_f(D) = φ_f(D'). For exact text this also requires Q_f(D) = Q_f(D').
- **Announcement completeness:** for every change δ_v and every key κ outside closure(T_v), D_{v−1}|κ = D_v|κ.
- **Write-time validity:** a fact enters the store only if φ_f(D_v) holds at its write version v. This is true by construction for catalog-derived facts, and is enforced by the checks in `check_fact` and `_key_join`.
- **Synchronous maintenance:** `on_change` finishes before the next question reads the store, which is what the evo harness does.

### Theorem 1 (no stale fact under announced changes)
Assume dependency soundness, announcement completeness, write-time validity and synchronous maintenance. Then under the policies `invalidate` and `refresh`, every fact shown at any version v is valid.

If, in addition, every Q_f is deterministic, every fact shown under `refresh` that was refreshed or verified unchanged since its last affecting change is exact.

**Proof sketch.** Induction on v.
- Base case: write-time validity.
- Step v−1 → v, for a fact f in the store:
  - If deps(f) ∩ closure(T_v) = ∅, completeness gives D_{v−1}|deps(f) = D_v|deps(f). Soundness then gives φ_f(D_v) = φ_f(D_{v−1}), which is true by the induction hypothesis.
  - Otherwise f is affected. `invalidate` drops it. `refresh` re-evaluates it: it drops f if Q_f fails or is empty; otherwise it rewrites the text from Q_f(D_v), or keeps the text if it is unchanged.
  - Facts written during question v are valid by write-time validity.

This is the classical correctness argument for view maintenance with irrelevant-update filtering (Blakeley, Larson, Tompa 1986). The irrelevance test here is a *static* test on keys, so it is sound but not complete.

### Corollary 1a (finer keys keep the guarantee and reduce false invalidations)
- Let K' refine K, i.e. every key of K' sits inside some key of K, and keep soundness over K'.
- Then the set of facts affected by any change shrinks (weakly), and Theorem 1 still holds.
- The *false-invalidation rate* is the share of affected facts whose φ_f, or exact text, did not change. Refining K is the only way to lower it without losing the guarantee.

Two concrete refinements, both sound:
1. **Counting delta for value facts** (Gupta, Mumick, Subrahmanian 1993).
   - For φ_f = "v ∈ π_c(t)" under a delete Δ⁻, the fact stays valid iff count_v(t) − count_v(Δ⁻) > 0.
   - This is one aggregate over the delta. It replaces "rows:t touches every col:t.c".
2. **Polarity keys.** Split rows:t into rows⁺:t (inserts) and rows⁻:t (deletes).
   - Existential facts (a value exists; a join returns a row) are monotone and cannot be falsified by inserts.
   - Uniqueness facts (the key-join check) and "no column X" facts are anti-monotone and cannot be falsified by deletes or drops, respectively.
   - This is the monotone-query special case of query–update independence (Levy & Sagiv 1993).

### Proposition 1b (unannounced changes with exact audits)
- Suppose a change falsifies φ_f but is not announced.
- Suppose each serve of f (each question whose prompt contains f) is audited independently with probability p, where the audit re-runs Q_f or check_fact (an exact verifier), and an audit failure drops or refreshes f.
- Then the number of stale serves before detection is Geometric, with mean (1−p)/p.
- If every fact in the *lineage* of the submitted SQL is audited at submit (p = 1 on the lineage; see R4), no submitted answer depends on a stale lineage fact.

**Proof sketch.** The verifier is exact, so the first audit after the change detects it with probability 1. Audits are independent Bernoulli(p).

**How this relates to Reasoning Contraction.** Zhou et al. (arXiv 2610.17544) study noisy outcome-level verification. There a CUSUM or betting detector is needed, and the "certification load" Θ = ν·ln(1/δ)/(p·KL) limits reuse.
- For SQL-probe facts the verifier is exact and checks the *fact*, not the downstream answer. Detection is immediate on the first audit, so no sequential test is needed.
- Our reading, to be checked against their Theorem 3's definitions: their limit becomes vacuous for this fact class. The remaining cost is audit DB time, about 4 ms per probe here.
- The CUSUM machinery is needed only for interpretive facts (R6).

### What breaks it
1. **Non-deterministic Q_f.**
   - The refresh query for value facts is `SELECT DISTINCT c FROM t LIMIT k` *without ORDER BY*. The evo runs used `db_threads = 2`.
   - `rr/replay.py` documents that multi-threaded DuckDB returns DISTINCT rows in varying order.
   - Validity survives: the values listed still exist. Exactness does not: a refresh can rewrite the text with no data change. That counts as a spurious "refreshed" event, breaks the prefix cache (R2), and changes what the agent sees.
   - Fix: `ORDER BY c` in the defining query, or compare digests of the sorted set.
2. **Incomplete announcements**: silent drift, or a generator that under-declares `touched`. The evo generator writes `touched` itself, so completeness holds by construction in the current workload.
3. **Unsound deps.**
   - Example: a fact whose meaning depends on a table it does not name. A column-location ("loc") fact depends on *all* tables, which is why it falls back to `catalog`. That fallback is sound but coarse.
   - Example: aggregate or "all values" facts whose validity depends on the absence of other values.
4. **Validity is relative to φ_f, not to intended meaning.**
   - `check_fact` for joins checks only "the join returns a row". The v4 poisoned fact `badges.UserId = users.AccountId` passes it.
   - The key-join check is a heuristic: uniqueness plus ≥ 90% containment, with an id=id exception.
   - Theorem 1 keeps a fact *as valid as it was when admitted*; it does not make it correct.
5. **Asynchronous maintenance under concurrency** (R4).

### Validation
- **Already consistent (offline, done):**
  - REPORT §6 finds zero content-invalid shown facts under flush, invalidate and refresh, against 1.63 per question under `none`.
  - About (12.25 − 2.54) × 96 ≈ 930 (fact, change) pairs were declared unaffected under refresh, and none changed content. By the rule of three, the per-pair miss rate is ≤ 0.3% at 95%.
  - This validates the *implementation* of deps and closure. It does not test robustness, because announcements are complete by construction.
- **Size of the false-invalidation rate (offline, done):**
  - Under column keys, 2.02 of 2.54 affected facts per change were verified unchanged: 80% false invalidations.
  - Under `invalidate` that reuse is lost: 35.9 s/q, against 31.3 s/q for refresh.
- **New, no GPU:**
  - (a) Replay `maintain_log.jsonl` with the counting delta and polarity keys against the DuckDB replay used by `scripts/analysis/evo_safety.py`. Report the false-invalidation rate per refinement; the guarantee predicts zero content-invalid facts for every sound refinement.
  - (b) Determinism audit: run every value fact's defining query twice at `--db-threads 2` on an unchanged database. Count text differences, and the share of logged "refreshed" events on deletes that cannot remove a listed value.
  - (c) Silent-drift simulation: drop `on_change` for a random fraction of changes, sweep p, and check the stale-serve count against (1−p)/p using the fact-truth cache.
- **GPU:** the G1 runs (unannounced variant) in `docs/literature_gaps.md`.

**Builds on.** Gupta & Mumick's view-maintenance taxonomy; Blakeley et al. (irrelevant updates); Gupta, Mumick & Subrahmanian (counting); Levy & Sagiv (query–update independence); Buneman, Khanna & Tan (why-provenance, the "deps" of a query result); Green, Karvounarakis & Tannen (provenance semirings: deps(f) is the support of the fact's provenance polynomial projected to keys); DBToaster (higher-order deltas, for aggregate facts); Tether and Planfence (dependency-tethered agent memory, where an LLM or the application declares the dependencies, rather than deriving them from the SQL).

---

## R2. Recompute-Optimal Layout of the Cached Memory Block

### Model
- The block is an ordered list of facts i = 1..n, where fact i has ℓ_i tokens.
- Between two consecutive questions on a database, three kinds of event occur:
  - a *mutation* of fact i (refresh rewrites its text in place, or a drop removes it), with probability p_i, independently across facts;
  - an *insertion* of new facts, which the layout places at a position determined by its class;
  - nothing.
- The next question's prefill recomputes every block token after the first changed position, rounded to 16-token blocks. The question text after the block is always new and is the same for every layout, so it is ignored.

### Theorem 2a (mutation-only optimum: ratio rule)
With mutations only, the expected recomputed tokens are

  R(σ) = Σ_k ℓ_{σ(k)} · (1 − Π_{j≤k} (1 − p_{σ(j)})).

R is minimised by ordering facts by ascending key p_i / ((1 − p_i)·ℓ_i). In words: stable, long facts come first.

**Proof sketch.** Adjacent interchange.
- Take adjacent facts i, j with survival S of the prefix before them.
- R(…i j…) − R(…j i…) = S·[ℓ_j(1−p_j)p_i − ℓ_i(1−p_i)p_j].
- So i goes first iff p_i/((1−p_i)ℓ_i) ≤ p_j/((1−p_j)ℓ_j).

This is the expected-reward-until-first-failure sequencing problem: reward ℓ_i is kept while facts survive. It is the same exchange argument as Smith's ratio rule; Garey (1973) studies it with precedence constraints. For small p_i the key reduces to Smith's p_i/ℓ_i, which is the rule written in `literature_gaps.md` G5.

### Theorem 2b (insertions change the answer)
- Suppose new facts of class g must be inserted after all facts of classes ≤ g, as in the `grouped` layout.
- Then each insertion of class g recomputes L_{>g}, the total length of all facts of later classes.
- The append layout (learned order) has zero insertion cost.
- Let λ_g be the per-question insertion rate of class g. Grouped beats append only if

  Σ_i p_i · [suffix_append(i) − suffix_grouped(i)] > Σ_g λ_g · E[L_{>g}].

**Proof.** The two terms are the expected mutation and insertion recompute under each layout; append's insertion term is 0.

**The prediction for the evo workload goes the other way.**
- Mutations: (refreshed + dropped) ≈ 0.52 per change × 96 changes / 398 questions ≈ 0.13 facts per question.
- Insertions: memory runs derive about 0.6–1.9 new facts per question (REPORT §4).
- Insertions outnumber mutations by roughly 5–15×, so append should recompute fewer tokens than grouped.

### Corollary 2c (upper bound on what layout can buy)
- The layout changes LLM time only through recomputed prompt tokens, unless it changes behaviour.
- So |ΔLLM s per question| from layout ≤ c · Δ(uncached prompt tokens) ≈ 0.36 ms × Δtokens.
- A full rebuild of a 4000-character block (about 1000 tokens) costs about 0.36 s at most.

### What breaks it
- Facts are not independent: one rename mutates every fact on that table.
  - The exchange argument still holds for *groups* of facts that move together; treat a table's facts as one item with a joint p.
- Prefix-cache eviction under 8 concurrent databases: the cached prefix may be gone anyway.
- Budget truncation. MaintainedMemory *stops* at the budget, while DBMemoryV5 *skips*. Under grouped insertion, stopping pushes tail facts out of the block, which is a mutation of their own.
- Layout changes behaviour, not just cost (next paragraph). This is the main reason the corollary bounds, rather than predicts, measured time.

### Validation
**Done in this analysis**, heldout 300 questions, from `scored.jsonl.gz`:

| run | uncached prompt tok/q | output tok/q | LLM s/q |
|---|---|---|---|
| evo_refresh (append) | 760 | 489 | 31.3 |
| evo_refresh_grouped | 808 | 560 | 36.0 |

- Grouped recomputes +48 prompt tokens per question, which is about 0.02 s at c. That is the direction Theorem 2b predicts and the size Corollary 2c bounds.
- But grouped also decodes +71 output tokens per question, about 4.4 s at b.
- So the 4.7 s gap is **behavioural** (fact order changes what the model writes), not a KV-cache effect.
- The first LLM call of a question has only about 65–70 uncached tokens in both runs. The block is almost always served from cache.

**New, no GPU.** From `maintain_log.jsonl` and the per-database stores:
- reconstruct each block at each question;
- compute R(append), R(grouped) and R(ratio-optimal, with insertions forced at the end);
- compare with measured uncached tokens per question.

Prediction: R(append) < R(grouped). The ratio-optimal order beats both only if facts can be inserted at their optimal positions, which costs insertion recompute (Theorem 2b).

**GPU.** Only worth running at block sizes where c·R matters: long schema blocks, API pricing with cache-write charges, or high change rates. At the current scale the bound says the gain is ≤ 0.4 s/q.

**Builds on.** Smith (1956); Garey (1973); vLLM PagedAttention and its automatic prefix caching (block-hash reuse); SGLang RadixAttention (LRU radix-tree KV reuse); "Optimizing LLM Queries in Relational Data Analytics Workloads" (Liu et al., MLSys 2025: reorders rows and fields to maximise prefix reuse, a static analogue of 2a); "Don't Break the Cache" (Lumer et al., 2026: dynamic content at the end of the system prompt); CacheBlend (non-prefix KV reuse with partial recompute, an alternative to tombstones and rebuilds).

---

## R3. Risk-Controlled Thresholds for Uncertainty-Gated Thinking

### Model
- **Calibration data:** probe records from the always-think reference policy π_ref, run `v5_ugt_probe`. It uses the same mechanisms as `v5_ugt_ngram` minus gating, on the 98 design questions.
- **One record:** at a step, the probe returns the most likely action a and its probability p; the reference then takes action A.
- **Gating with threshold τ_a:** the step is gated (no Thought) iff p ≥ τ_a.
- **Disagreement event:** gated and A ≠ a. For submit, A must also be the same query, as in `calibrate_ugt.py`.
- **Two risks:**
  - *selective* risk: R_sel(τ) = P(A ≠ a | p ≥ τ), which is what `calibrate_ugt.py` targets at 5%;
  - *marginal* risk per question: R_mar(τ) = E[(1/m_q) Σ_steps 1{p ≥ τ, A ≠ a}], where m_q is the number of probes in question q.
- R_mar is non-increasing in τ; R_sel is not monotone in general.

### Theorem 3a (conformal risk control for the marginal risk)
- Assume the calibration questions and a test question are exchangeable, with loss L_q(τ) ∈ [0, 1] non-increasing in τ.
- Let τ̂ = inf{τ on the grid : (n/(n+1))·R̂_n(τ) + 1/(n+1) ≤ α}.
- Then E[L_test(τ̂)] ≤ α.

This is a direct application of Conformal Risk Control (Angelopoulos et al., ICLR 2024).

### Theorem 3b (high-probability selective risk)
- Test τ on a grid in a *fixed sequence* from high to low.
- At each τ, use a one-sided Clopper–Pearson upper bound on R_sel(τ) at level δ, and stop at the first failure.
- Then P(R_sel(τ̂) ≤ α) ≥ 1 − δ.

This is Learn-then-Test (Angelopoulos et al., 2021) with fixed-sequence testing. Geifman & El-Yaniv's selective-classification guarantee has the same form.

### Computed on the design probes (done here)
**Selective view, at the deployed τ = 0.85:**

| action | gated / disagree | one-sided 95% CP upper bound |
|---|---|---|
| run_sql | 1 / 28 | 0.159 |
| describe_table | 1 / 31 | 0.144 |
| pooled non-submit | 2 / 66 | 0.092 |

The 96–97% "agreement" is a point estimate. The certified selective statement at 95% confidence is "disagreement ≤ 9–16%".

**Marginal view (CRC, n = 98 questions, loss = per-question fraction of probes gated and disagreeing):**
- τ = 0.85 satisfies the CRC condition at α = 0.02 for both run_sql and describe_table. Had α = 0.02 been pre-registered, the deployed thresholds would carry E[marginal disagreement] ≤ 2%.
- At α = 0.05, CRC would allow τ = 0.6 (run_sql) and 0.8 (describe/list): more gating, hence fewer thought tokens.
- Submit stays essentially ungated at τ ≥ 0.99, consistent with the calibrated τ_submit = 1.01.

### What breaks it
1. **Feedback covariate shift.**
   - Gating removes a Thought, so every later state of a gated trajectory comes from a different distribution than the always-think calibration states.
   - Across questions, memory is built from the deployed trajectories, not the calibration ones.
   - The guarantee is clean only for the *first* gated step of a question whose memory state matches the reference. Elsewhere it needs a shift-aware method: weighted conformal (Barber et al., 2023) or feedback-covariate-shift conformal (Fannjiang et al., 2022). Both need density ratios we do not have.
   - Practical alternative: a held-out probe run of the *deployed* policy (below).
2. **Clustering.** Probes within a question, and questions within a database (through shared memory), are dependent. Use questions as the exchangeable unit, which is what the CRC loss above does. Database-level dependence remains; there are 11 clusters.
3. **The controlled quantity is action-type fidelity to π_ref, not correctness.**
   - A disagreement can be harmless, and an agreement (the right action type with a different argument) can be harmful.
   - No bound on EX follows without a coupling argument we cannot make, because the text differs once the Thought is removed.
4. **Grid scanned upward on the same data.** `calibrate_ugt.py` picks the *smallest* τ whose empirical agreement is ≥ 0.95, scanning the grid upward. That is a data-dependent selection with no multiplicity control. LTT's fixed-sequence order (high to low) fixes it.

### Validation
- **No GPU:** the computation above can be added to `scripts/calibrate_ugt.py` (output: CRC τ, CP bounds).
- **GPU (about 0.5 L4-h):** run `ugt_probe` on the **held-out** split with the deployed memory configuration.
  - Measure realized marginal and selective disagreement at τ̂, and check it against α (coverage test).
  - Also run the probe in a "shadow" mode *inside* `v5_ugt_ngram`: for a random 10% of gated steps, also generate the thinking turn without using it. This measures disagreement on the deployed state distribution, which is the shift-free check.

**Builds on.** Conformal Risk Control; Learn-then-Test; selective classification with guaranteed risk; conformal abstention for LLMs (Yadkori et al., 2024); KnowNo (Ren et al., CoRL 2023: conformal sets over an LLM planner's next actions, which is the closest analogue of a next-action probe); Conformal Thinking (Wang et al., 2026: risk-controlled stopping of reasoning); feedback covariate shift (Fannjiang et al.); conformal prediction beyond exchangeability (Barber et al.).

---

## R4. A Consistency Model for the Shared Fact Board

### Model
- Agents read the board at a snapshot taken at question start. This is publish policy `question`, which gives *snapshot reads within a question* (monotonic reads in Terry et al.'s session terms).
- Each fact carries the version u_f at which it was last validated.
- **k-bounded staleness:** a read at database version v may use f if v − u_f ≤ k. Otherwise f is revalidated first (re-run Q_f, which costs c_val in DB time).
- Each change touches f's deps with probability π_f. Given a touch, φ_f is falsified with probability q_f.
- Reads happen at rate r per change.

### Proposition 4a (staleness of a k-bounded read)
If changes are independent,

  P(stale read of f) = 1 − (1 − π_f q_f)^a ≤ a·π_f q_f,

where a ≤ k is the read's age in changes. Averaged over a uniform age, the staleness is ≈ π_f q_f (k−1)/2.

This is the same shape as PBS's k-staleness (Bailis et al., PVLDB 2012), with a per-fact touch rate instead of a replica-propagation rate.

### Proposition 4b (square-root law for the revalidation period)
- Charge c_val per revalidation and c_stale per stale read.
- The per-change cost is J(k) ≈ c_val/k + c_stale · r · π_f q_f · k/2, which is minimised at

  k* = sqrt(2 c_val / (c_stale · r · π_f q_f)).

- This is the economic-order-quantity form. TTL-cache analyses (Jung, Berger & Balakrishnan, INFOCOM 2003) and leases (Gray & Cheriton, SOSP 1989) make the same trade in time units.
- **Consequence for this system:**
  - c_val ≈ 4 ms (about 10 ms per change across ~2.5 affected facts).
  - c_stale is at least the cost of a wrong answer. Even if it is valued at only a few LLM-seconds, c_val/c_stale ≈ 10⁻³.
  - So k* < 1 for any realistic r·π_f·q_f, and **strong consistency (k = 0, synchronous invalidate/refresh) is optimal**.
  - Bounded staleness pays only when revalidation is expensive: warehouse-scale defining queries priced in bytes, or interpretive facts that need LLM audits.

### Theorem 4c (commit-time validation, an optimistic-concurrency analogue)
- Let L(sql) be the set of facts in the *lineage* of the submitted SQL: facts whose table, column, join or value literal occurs in it (its why-provenance at key level).
- Suppose that before `submit`, every f ∈ L(sql) is revalidated against the current version. On failure the agent gets one re-plan, as in Planfence.
- Then, whatever k is used during exploration, no submitted SQL depends on a stale positive lineage fact.

**Proof sketch.** This is validation-phase optimistic concurrency control (Kung & Robinson, 1981): reads may be stale during the read phase, but the transaction commits only if its read set validates at commit.

### What breaks it
- **Negative and steering facts are outside L(sql).**
  - "No column X exists" or an old value list can steer the agent *away* from the right SQL, so the fact never appears in the lineage.
  - Commit-time validation cannot see this. Those facts need k = 0, or read-time validation.
- **Independence across changes fails for renames,** which touch catalog, table and column at once. Use per-table joint touch rates.
- **Publish policies `epoch:K` and `immediate`** change what "snapshot" means. `immediate` rebuilds the block mid-question; that is fresher but breaks the prefix cache (R2).
- **Contention** with 8 agents on 11 databases may be too low to observe anything (literature_gaps G3).

### Validation
- **No GPU, from the evo traces and the fact-truth cache** (`results/analysis/evo/fact_truth_cache.json` holds truth per database version):
  - estimate π_f q_f per fact kind. In aggregate, (refreshed + dropped)/affected ≈ 0.52/2.54 ≈ 20% of touched facts actually change, and 5.4 dependency-stale versus 1.63 content-invalid facts are shown per question in `evo_stale`;
  - simulate k ∈ {0, 1, 2, 4, 8, ∞} over `evo_stale`'s shown facts, and compare measured stale reads with Proposition 4a;
  - measure how many of `evo_stale`'s content-invalid exposures fall in L(pred_sql). That gives the share of stale exposure that commit-time validation would catch versus steering-only exposure.
- **GPU:** the G3 sweep (8 agents × 3 change rates × k), plus k = ∞ with commit-time validation.

**Builds on.** PBS; TTL-cache modelling; leases; session guarantees; optimistic concurrency control; semantic caching (Dar et al., VLDB 1996: predicate-described cache regions); Planfence (derivation currency checked before a protected action); Token Coherence (MESI-style invalidation; bounded staleness verified only in TLA+); Tether.

---

## R5. The Learned Stopping Policy as an Approximation to Optimal Stopping

### Model
- One question is run under the base policy π, which ends at its own time T: a submit, `loop_stop`, or the step limit.
- At step t, with history F_t, the fallback answer is the last run_sql without error. Its correctness is c_t, and C_t is the cumulative LLM seconds.
- Stopping at t pays Y_t = λ·c_t − C_t. Not stopping pays Y_T, where c_T is the final correctness.
- `learned_stop` stops at τ_L = inf{t : λ(p_up − p_down) < E[C_T − C_t | F_t]}. Since p_up − p_down = E[c_T − c_t | F_t], this is

  τ_L = inf{t : Y_t ≥ E[Y_T | F_t]}

  — a comparison of "stop now" against "run to the end".
- The optimal rule is τ* = inf{t : Y_t = V_t}, where V_t = ess sup_{τ≥t} E[Y_τ | F_t] is the Snell envelope.

### Theorem 5a (never later than optimal)
With exact conditional probabilities, τ_L ≤ τ* almost surely.

**Proof.** "Run to the end" is one feasible continuation, so V_t ≥ E[Y_T | F_t]. At τ*, Y = V ≥ E[Y_T | F]. Hence the stopping condition of τ_L already holds at or before τ*.

So the rule errs only by stopping too early. With an estimated model it can err either way.

### Theorem 5b (when the rule is optimal, and what replaces it otherwise)
- τ_L = τ* if the problem has the *bang-bang* property: from every state, the optimal continuation is either to stop now or to never stop.
- The classical sufficient condition for a myopic rule is the monotone case (Chow, Robbins & Siegmund 1971): the one-step set {Y_t ≥ E[Y_{t+1} | F_t]} is absorbing. Under it, the **one-step look-ahead** rule is optimal.
- In general, neither condition implies τ_L = τ*.
- The general fix is backward induction on an estimated continuation value Q_t ≈ E[V_{t+1} | F_t], fitted by least-squares regression on the step dataset (Longstaff & Schwartz 2001). Stop iff Y_t ≥ Q_t. The existing features and heads are already the inputs this regression needs.

### Proposition 5c (Lagrangian sweep)
- Sweeping λ (`value`) traces only points on the lower convex hull of achievable (cost, accuracy) pairs.
- A constraint such as "within 0.25 points of LoopStop", which is how value = 631 was chosen, is met exactly only by randomising between two adjacent λ values.

### Measured on `results/analysis/learned_stop/step_dataset.csv.gz` (done here; 19,996 non-evo trajectories)
- 1.3% of trajectories have a correct fallback at some step but a wrong final answer.
- 1.0% go wrong → right at an intermediate step → wrong at the end. These are exactly the paths where "run to the end" undervalues continuing; it is the bang-bang violation mass.
- So the accuracy that the restricted look-ahead can lose is about 1 point at most. The headroom up to the oracle (28.5% saved, REPORT) is mostly *information*: knowing that the fallback already equals the final answer.
- The 28.5% oracle is a **prophet** (hindsight) bound. No non-anticipating policy reaches it, and the gap between the Snell-optimal policy on these 49 features and the prophet is unknown. Estimate it by fitting Q_t (5b) and reporting V̂_0 next to the prophet value.

### What breaks it
- **Off-policy replay.** The labels come from realized trajectories of π. A policy that changes earlier behaviour (for example by stopping other questions, which changes the memory contents) shifts later states.
- **Calibration of p_up and p_down.** Theorem 5a needs them exact. AUC 0.77 for p_up means the rule can stop late as well as early.
- **Batch-dependent latency** makes C_t a noisy cost. Output tokens are the stable unit, so use λ in token units.

### Validation
- **No GPU:**
  - fit Q_t by backward regression on the design split;
  - replay on held-out;
  - compare savings and Δaccuracy with τ_L and with the prophet;
  - report the empirical frequency of the bang-bang violation (1.0%), per run family.
- **GPU:** the proposed `v6_combo_learnedstop_ngram`, plus a Q_t-policy variant.

**Builds on.** Chow, Robbins & Siegmund (monotone case, one-stage look-ahead); Longstaff & Schwartz (regression for continuation values); Howard (1966, value of information: continue iff the expected value of the information gained exceeds its cost); AMV-Guard (verification that is worth its cost only if it can change the action); Conformal Thinking (risk-controlled stopping thresholds).

---

## R6. Anytime-Valid Certification of Interpretive Facts under Self-Confirmation

### Model (`rr/interpretive_memory.py`)
- A candidate mapping m (phrase → SQL fragment) starts at s = n = 1, counting the question it was extracted from.
- Each later question with the phrase that ends in a submit with rows is a Bernoulli observation: confirm or refute.
- The mapping is published when n ≥ 3 and the Wilson lower bound of s/n at z = 1.645 is ≥ 0.5. It is retracted below 0.3.
- Let θ₀ be the confirmation rate while m is in shadow, and θ₁ the rate after publication.

### Proposition 6a (the current gate is not a 95% guarantee)
- The Wilson bound for 3/3 is 0.526, so m is published after **two** later confirmations.
- For a mapping whose true shadow rate is θ₀, the probability of publication at the first opportunity is θ₀². For θ₀ = 0.5 that is 0.25, and it is higher over repeated opportunities.
- The bound is recomputed after every observation, with no correction for optional stopping, and many candidates are tested per database. The nominal one-sided 95% therefore holds for no fixed n.

### Theorem 6b (anytime-valid publication)
- Replace the Wilson bound with a time-uniform confidence sequence for θ₀: the betting confidence sequence of Waudby-Smith & Ramdas, or the boundaries of Howard et al.
- Publish when the lower confidence sequence exceeds τ.
- Then, for each candidate, P(m is ever published while θ₀ < τ) ≤ δ, at any data-dependent stopping time, by Ville's inequality.
- A union bound over candidates with level δ_j = 6δ/(π² j²) controls the whole database. This is the same allocation Reasoning Contraction uses for restarts.

### Proposition 6c (self-confirmation bias)
- Once published, the note steers the agent, so θ₁ ≥ θ₀ in general.
- A retraction test on post-publication data therefore tests θ₁, not θ₀. A wrong mapping with θ₀ < τ_retract ≤ θ₁ is never retracted.
- **Fix:** hide the published note on a random fraction h of the questions where it applies (a holdout), and run the retraction test only on those. The holdout stream is unbiased for θ₀. Inverse-propensity weighting, as in Reasoning Contraction's betting certificate, lets the remaining questions contribute.

### What breaks it
- "Confirmation" means agreement with the agent's own later SQL, which is right only about 50% of the time. θ₀ measures *habit*, not correctness. Certification is meaningful only if the confirmation event is tied to an exact check (execution agreement on BIRD evidence on the design split; see literature_gaps G4).
- Questions are clustered by database and ordered, so they are not exchangeable.

### Validation
- **No GPU:** replay `InterpretiveMemory.task_end` over existing trajectories in question order (it uses only the question and `pred_sql`), for example `v3/db_memory_noev` and the v5 runs.
  - This gives the *no-feedback* stream (θ₀).
  - Measure publication counts, the fraction of published mappings consistent with gold SQL (precision), and how precision changes between the Wilson gate and the confidence-sequence gate.
- **GPU:** one no-evidence run with holdout h = 0.2, to estimate θ₁ − θ₀ directly.

**Builds on.** Reasoning Contraction (sequential certification, betting certificates, restart levels); Howard et al. (confidence sequences); Waudby-Smith & Ramdas (betting confidence sequences); STALE and Tk-Boost (in `literature_gaps.md`) for the problem setting.

---

## 7. Claims stated more strongly than theory or data support

| # | Where | Claim | Issue | Suggested wording or fix |
|---|---|---|---|---|
| 1 | results.md v5 | "UGT thresholds … run_sql and describe 0.85 at 96–97% agreement" | In-sample point estimates on 28 and 31 gated probes (1 disagreement each). The grid was scanned upward on the same data. "Agreement" means action-type agreement with the always-think reference on *its* state distribution. No held-out probe data exists. One-sided 95% CP upper bounds on disagreement: 15.9% and 14.4% (pooled 9.2%). | "τ = 0.85 gave 27/28 and 30/31 agreement on the design probes (95% upper bound on disagreement ≈ 15%); equivalently, per-question marginal disagreement ≤ 2% by conformal risk control." Add a held-out probe run (R3). |
| 2 | results.md v5 Reading | "The thinking-free agent … is as accurate as the combo" | TOST at ±3 points fails (iid 90% CI [−4.8, +4.8]). Single order. | "No detectable difference (Δ 0.0, 90% CI ±4.8)." |
| 3 | literature_gaps §1.4; research_plan C7 | UGT "raises EX (+13.0, … survives Holm)" as a property of gating | The Holm-significant contrast is against the *baseline* and bundles memory, trust, short_thoughts, loop_stop, UGT and n-gram. The gating increment is +4.3 [+0.3, +8.7] over mem_ngram and +5.3 [0.0, +11.0] over nothink_mem, Holm p = 1. Single order. | Attribute +13.0 to the configuration. Report the gating increment separately, as not significant after correction, pending repeats. |
| 4 | literature_gaps header and §1.2 | Stale memory "lowers EX from 31.9% to 25.2%" / "costs 6.7 EX" | This is evo_stale vs evo_refresh on the 226 exposed held-out questions: a subset chosen from evo_stale's prompts, uncorrected (p = 0.017). It compares two different policies, not a stale vs. fresh version of the same trajectories. REPORT itself notes the position confound for within-run contrasts. | "On the 226 questions where never-updated memory showed invalid facts, it was 6.7 points below refreshed memory (paired, uncorrected p = 0.017)." |
| 5 | REPORT §6 | Zero stale facts under maintenance is "a real check, not a tautology" | It does check the implementation. But completeness of announcements holds *by construction*: the generator writes `touched`. So the result is the predicted consequence of Theorem 1, not evidence of robustness. Facts that were wrong at admission are excluded. | Add "under complete announcements"; give the bound (0 of ≈930 unaffected (fact, change) pairs; ≤ 0.3% at 95%); run the silent-drift test (R1c). |
| 6 | maintained_memory docstring; literature_gaps G5 | Grouped layout "rewrites only the tail, so the prefix cache keeps everything before it"; "Layout already moved refresh from 31.3 to 36.0 s/q" | Grouped inserts new facts mid-block, which breaks the cache on every insertion, and insertions outnumber mutations about 5–15×. Measured: grouped adds only +48 uncached prompt tokens/q (≈0.02 s) but +71 output tokens/q (≈4.4 s). The gap is behavioural, not KV recompute. G5's expected gain is bounded at ≲0.4 s/q at current block sizes (Corollary 2c). | Restate G5 around Theorem 2b; report the layout effect as a behavioural effect of fact order. |
| 7 | literature_gaps G1 | "facts served are never stale … provided each Q_f is deterministic"; "probability of serving a stale fact ≤ δ per epoch, with audit cost governed by Θ" | (a) The value-fact refresh query is `SELECT DISTINCT … LIMIT k` with no ORDER BY, run with db_threads = 2. The repo's own replay test shows DuckDB's DISTINCT order varies, so Q_f is not deterministic. (b) With exact SQL verifiers, audits give Geometric exposure with mean (1−p)/p per silent change (Proposition 1b), or zero on the lineage with commit-time checks. Θ comes from a noisy, outcome-level model. | Add ORDER BY to the defining queries. Restate the unannounced-change guarantee as in Proposition 1b. |
| 8 | research_plan Thesis and C3/C5 | "safe sharing between agents"; "exact checks done" | The board verifies *admission* only. There is no invalidation and no stated consistency model. `check_fact`'s join check ("returns a row") admits the poisoned v4 join. The key-join check is a heuristic (uniqueness, ≥ 90% containment, id=id exception). "Exact" holds for the checked predicate, not for the fact's intended meaning. | "Verified at admission; freshness on the shared board is future work (R4)." Say which predicate each check decides. |
| 9 | learned_stop/REPORT.md | "What limits the policy is how well it ranks p_up, not the stopping rule itself" | The 28.5% "best possible" is a prophet (hindsight) bound, not reachable by any non-anticipating policy. The rule compares only stop-now with run-to-end (τ_L ≤ τ*). The data support part of the claim: the restricted look-ahead can cost at most about 1.0% of trajectories. But ranking error is not separated from irreducible uncertainty. | "Most of the gap to the hindsight oracle is not due to the restricted look-ahead (≤ 1 point at risk); how much is reachable by any online policy is open (R5)." |
| 10 | interpretive_memory docstring | Wilson lower bound "one-sided 95%" trust gate | Recomputed after every observation (no anytime validity). The extraction question counts as the first success. Two confirmations publish. There is multiplicity over candidates, and post-publication confirmations are self-reinforcing. | Use a confidence sequence plus holdout-based retraction (R6) before any certification claim. |
| 11 | results.md v3 Reading | Prefix caching saves time "with no accuracy change" | Δ +1.3 with 26 flips; TOST at ±3 fails. Prefix caching is exact in principle, but not bit-identical in floating point. | "No detectable accuracy change." |

---

## 8. References (verified in this session by search or fetch)

**View maintenance, provenance, semantic caching**
- Blakeley, Larson, Tompa. *Efficiently Updating Materialized Views.* SIGMOD 1986, 61–71. https://dsf.berkeley.edu/cs286/papers/mvupdate-sigmod1986.pdf
- Gupta, Mumick, Subrahmanian. *Maintaining Views Incrementally.* SIGMOD 1993, 157–166. https://researchr.org/publication/GuptaMS93
- Levy, Sagiv. *Queries Independent of Updates.* VLDB 1993, 171–181. https://vldb.org/dblp/db/conf/vldb/LevyS93.html
- Ahmad, Kennedy, Koch, Nikolic. *DBToaster: Higher-order Delta Processing for Dynamic, Frequently Fresh Views.* PVLDB 2012 (VLDB J. 2014). https://arxiv.org/abs/1207.0137
- Buneman, Khanna, Tan. *Why and Where: A Characterization of Data Provenance.* ICDT 2001, LNCS 1973, 316–330. https://repository.upenn.edu/cis_papers/210
- Green, Karvounarakis, Tannen. *Provenance Semirings.* PODS 2007, 31–40. https://www.cs.ucdavis.edu/~green/papers/pods07.pdf
- Dar, Franklin, Jónsson, Srivastava, Tan. *Semantic Data Caching and Replacement.* VLDB 1996, 330–341. https://www.vldb.org/conf/1996/P330.PDF

**Consistency, staleness, caching**
- Bailis, Venkataraman, Franklin, Hellerstein, Stoica. *Probabilistically Bounded Staleness for Practical Partial Quorums.* PVLDB 5(8), 2012. https://arxiv.org/abs/1204.6082
- Jung, Berger, Balakrishnan. *Modeling TTL-based Internet Caches.* IEEE INFOCOM 2003, 417–426. https://people.csail.mit.edu/awberger/papers/modeling_ttl_based_internet_caches_infocom2002.pdf
- Gray, Cheriton. *Leases: An Efficient Fault-Tolerant Mechanism for Distributed File Cache Consistency.* SOSP 1989, 202–210. https://courses.cs.duke.edu/spring15/cps210/readings/leases-sosp89.pdf
- Terry, Demers, Petersen, Spreitzer, Theimer, Welch. *Session Guarantees for Weakly Consistent Replicated Data.* PDIS 1994, 140–149. https://pages.cs.wisc.edu/~remzi/Classes/739/Fall2016/Papers/bayou-sessions94.pdf
- Kung, Robinson. *On Optimistic Methods for Concurrency Control.* ACM TODS 6(2), 1981, 213–226. https://www.eecs.harvard.edu/~htk/publication/1981-tods-kung-robinson.pdf

**Scheduling and KV-cache layout**
- Smith. *Various Optimizers for Single-Stage Production.* Naval Research Logistics Quarterly 3(1–2), 1956, 59–66. https://econpapers.repec.org/RePEc:wly:navlog:v:3:y:1956:i:1-2:p:59-66
- Garey. *Optimal Task Sequencing with Precedence Constraints.* Discrete Mathematics 4, 1973. https://portal.mardi4nfdi.de/wiki/Publication:2558248 (bibliographic record only; the ratio rule in R2 is derived here).
- Kwon et al. *Efficient Memory Management for Large Language Model Serving with PagedAttention.* SOSP 2023. https://arxiv.org/abs/2309.06180 — automatic prefix caching: vLLM docs, https://docs.vllm.ai/en/v0.7.1/design/automatic_prefix_caching.html
- Zheng et al. *SGLang: Efficient Execution of Structured Language Model Programs* (RadixAttention). arXiv 2312.07104. https://arxiv.org/abs/2312.07104
- Liu et al. *Optimizing LLM Queries in Relational Data Analytics Workloads.* MLSys 2025, arXiv 2403.05821. https://arxiv.org/abs/2403.05821
- Lumer et al. *Don't Break the Cache: An Evaluation of Prompt Caching for Long-Horizon Agentic Tasks.* arXiv 2601.06007, 2026. https://arxiv.org/abs/2601.06007
- Yao et al. *CacheBlend: Fast Large Language Model Serving for RAG with Cached Knowledge Fusion.* EuroSys 2025, arXiv 2405.16444. https://arxiv.org/abs/2405.16444

**Risk control and conformal methods**
- Angelopoulos, Bates, Fisch, Lei, Schuster. *Conformal Risk Control.* ICLR 2024, arXiv 2208.02814. https://arxiv.org/abs/2208.02814
- Angelopoulos, Bates, Candès, Jordan, Lei. *Learn then Test: Calibrating Predictive Algorithms to Achieve Risk Control.* arXiv 2110.01052, 2021. https://arxiv.org/abs/2110.01052
- Geifman, El-Yaniv. *Selective Classification for Deep Neural Networks.* NeurIPS 2017, arXiv 1705.08500. https://arxiv.org/abs/1705.08500
- Abbasi Yadkori et al. *Mitigating LLM Hallucinations via Conformal Abstention.* arXiv 2405.01563, 2024. https://arxiv.org/abs/2405.01563
- Ren et al. *Robots That Ask For Help: Uncertainty Alignment for Large Language Model Planners.* CoRL 2023, PMLR 229. https://arxiv.org/abs/2307.01928
- Wang et al. *Conformal Thinking: Risk Control for Reasoning on a Compute Budget.* arXiv 2602.03814; ICML 2026 (PMLR 306). https://arxiv.org/abs/2602.03814
- Fannjiang, Bates, Angelopoulos, Listgarten, Jordan. *Conformal Prediction under Feedback Covariate Shift for Biomolecular Design.* PNAS 119(43), 2022. https://arxiv.org/abs/2202.03613
- Barber, Candès, Ramdas, Tibshirani. *Conformal Prediction beyond Exchangeability.* Annals of Statistics 51(2), 2023. https://arxiv.org/abs/2202.13415
- Howard, Ramdas, McAuliffe, Sekhon. *Time-uniform, Nonparametric, Nonasymptotic Confidence Sequences.* Annals of Statistics 49(2), 2021. https://arxiv.org/abs/1810.08240
- Waudby-Smith, Ramdas. *Estimating Means of Bounded Random Variables by Betting.* JRSS-B 86(1), 2024, arXiv 2010.09686. https://arxiv.org/abs/2010.09686

**Optimal stopping and value of information**
- Chow, Robbins, Siegmund. *Great Expectations: The Theory of Optimal Stopping.* Houghton Mifflin, 1971 (book; monotone case and one-stage look-ahead as summarised in Ferguson's notes, https://www.math.ucla.edu/~tom/Stopping/sr5.pdf).
- Longstaff, Schwartz. *Valuing American Options by Simulation: A Simple Least-Squares Approach.* Review of Financial Studies 14(1), 2001, 113–147. https://econpapers.repec.org/RePEc:oup:rfinst:v:14:y:2001:i:1:p:113-47
- Howard. *Information Value Theory.* IEEE Trans. Systems Science and Cybernetics SSC-2(1), 1966, 22–34. (bibliographic record only)

**Agent memory, reuse and freshness**
- Zhou, Rong, Lin, Zhang. *Many Steps into One: Reasoning Contraction and the Limits of Safe Memory Reuse for LLM Agents.* arXiv 2610.17544, 2026. https://arxiv.org/abs/2610.17544 — the HTML version was read for Θ = ν ln(1/δ)/(p·KL), the Zipf bound κ_s Θ^{1−1/s} − Θ ≤ F_π(Θ) ≤ κ_s Θ^{1−1/s}, the betting certificate and the restart levels δ_j = 6δ/(π² j²). Its notices track answer changes and it assumes exact verifiers.
- Wang et al. *Memories That Outlive Their Reasons: Dependency-Tethered Memory for Tool-Using LLM Agents* (Tether). arXiv 2610.25123. https://arxiv.org/abs/2610.25123
- Chen, Wang, Brinton. *Fresh Memory, Stale Plans: Derivation Currency for Distributed LLM-Agent Memory* (Planfence). arXiv 2609.03340. https://arxiv.org/abs/2609.03340
- Wang et al. *When Is a Memory Safe Enough to Act On? Action-Conditioned Verification for Long-Lived Agents* (AMV-Guard). arXiv 2610.31446. https://arxiv.org/abs/2610.31446
- Parakhin. *Token Coherence: Adapting MESI Cache Protocols to Minimize Synchronization Overhead in Multi-Agent LLM Systems.* arXiv 2603.15183. https://arxiv.org/abs/2603.15183
