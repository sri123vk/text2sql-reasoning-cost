# Literature Map and Research Gaps: Reused Agent Reasoning as a Materialized View

*CS 839 project, reasonreuse. Compiled 2026-12-01. This document complements `docs/reasoning_reuse_survey.md`, which has paper-by-paper notes. This one focuses on positioning and gaps.*

**How citations were checked.**
- **[F]**: the arXiv abstract page or proceedings page was fetched and read.
- **[S]**: the paper was found by search, and the title, authors and venue were confirmed from search-result text only; the abstract page was not opened.
- **[P]**: verified (fetched) in the earlier survey, `docs/reasoning_reuse_survey.md`.
- Every number quoted is the authors' own (abstract-level unless stated).
- Two different 2026 papers are both called **MERIT**: a text-to-SQL memory paper (arXiv 2606.00547) and a cost-aware memory-evaluation benchmark (arXiv 2609.05441). They are kept apart below.

**Our numbers used throughout** (held-out 300 BIRD questions, Qwen2.5-Coder-7B, one L4):
- **Baseline:** 37.9 s of LLM time per question at 42.3% execution accuracy (EX).
- **Fast configuration** (no thoughts + verified memory + n-gram speculative decoding): 6.3 s/q at 50.0% EX.
- **Accurate configuration** (uncertainty-gated thinking, UGT): 11.5 s/q at 55.3% EX.
- **Database changes:** refreshing memory incrementally saves 8.5 s/q. Memory that is never updated exposes 75% of questions to stale facts and lowers EX from 31.9% to 25.2%.
- **Shared board:** −13% LLM time vs private memory.
- **Cost structure:** LLM time ≈ 62 ms × output tokens (R² 0.98). Thoughts are about 73% of output tokens.
- **Redundancy:** 85% of context is re-read and 91.5% of exploration facts are re-derived.

---

## 1. Map of the closest literature (2023–2026)

### 1.1 Agent memory and experience reuse

| Work | What it reuses | Efficiency reported? | Staleness handled? |
|---|---|---|---|
| Reflexion (Shinn et al., NeurIPS 2023, arXiv 2303.11366) [S] | verbal self-reflections | no | no |
| Agent Workflow Memory (Wang et al., arXiv 2409.07429) [P] | induced workflows | steps | no |
| ReasoningBank (Ouyang et al., ICLR 2026, arXiv 2509.25140) [P] | strategies from successes and failures | steps (up to about 16% fewer) | no |
| Agentic Plan Caching (Zhang et al., NeurIPS 2025, arXiv 2506.14852) [P] | plan templates keyed by intent | −50% cost, −27% latency | no |
| Mem0 (Chhikara et al., arXiv 2504.19413) [S] | extracted conversational facts | −91% p95 latency vs full context | update operations only |
| Zep/Graphiti (arXiv 2501.13956) [S] | bi-temporal knowledge graph with validity intervals | retrieval latency | **validity intervals**, conflicts resolved by the LLM |
| AgentSM (Biswal et al., arXiv 2601.15709) [P] | same-database trajectories, composite tools | fewer steps and lower latency, *more* input tokens | no |
| Crystallization (Wang et al., arXiv 2608.07213) [P] | verified SQL cards per database | amortization only | no; verification uses gold |
| Tk-Boost, "Arming Data Agents with Tribal Knowledge" (Agarwal, Biswal, Zeighami, Cheung, Gonzalez, Parameswaran, arXiv 2602.13521) [F] | misconception-correcting knowledge, indexed with applicability conditions | no (up to +13.7 EX on BIRD) | no |
| MEM-SQL (Wang et al., arXiv 2611.18338) [F] | templates, SQL blocks, concept→schema maps; on-demand schema linking | −76.6% input tokens, −68.8% latency (HARE) | **not addressed** |
| SDAM (Xu et al., arXiv 2608.12338) [F] | schema-anchored rules | no | no |
| **Reasoning Contraction** (Zhou, Rong, Lin, Zhang, arXiv 2610.17544) [F] | multi-step derivations folded into one-step macros | fewer calls | **yes**: sequential certification plus a CUSUM retirement test |
| LIMBO (Sharma et al., ICTAI'26, arXiv 2609.14138) [F] | bandit choice of memory strategy and budget per task | −53% average cost | no |

**What is solved.**
- Experience reuse improves accuracy and usually cuts steps. This holds for web agents (AWM, ReasoningBank) and text-to-SQL (AgentSM, Crystallization, Tk-Boost, MEM-SQL).
- Verified storage beats unverified storage (Crystallization: +4.85 pp).
- Reasoning Contraction gives the first formal account of *when reuse is safe*. Counter-based trust (ExpeL/ACE style) served 7–13.5× more stale answers than certified memory on edited multi-hop QA. It also proves a "certification load" Θ = ν·ln(1/δ)/(p·KL), which under Zipf demand sets the share of queries that must still be reasoned out live.

**What the authors leave open.**
- **Reasoning Contraction**, in its "Scope" and "Future work" sections:
  - results cover exact verifiers only;
  - noisy or LLM-judge verifiers (needed for text memories) are future work;
  - its change "notices" mark *answer* changes and do not track the facts a macro depends on;
  - it has no text-to-SQL, tool or multi-agent experiments.
- **MEM-SQL:** reuse that spans several queries is weak (accuracy falls from 56.7% to 29.7%). It does not discuss staleness.
- **AgentSM:** retrieval is by question similarity only; plan- or schema-level retrieval is listed as future work.

**Where we stand.**
- *Already done by others:* per-database verified memory as such (Crystallization, AgentSM, Tk-Boost).
- *Ours is incremental but distinct:*
  - memory lives in a **cached prompt prefix**, so the efficiency comes from KV reuse rather than retrieval;
  - facts are checked by **execution** (key-join check), with no gold labels;
  - we have the **negative result** that echoing earlier turns makes a 7B model anchor on earlier answers (37–49% EX across question orders). This is in line with Crystallization's finding that richer formats gave no gain.
- *Novel:* the combination of reuse with dependency-keyed maintenance on a database change stream (§1.2).

### 1.2 Memory staleness and invalidation (the most active area in late 2026)

| Work | Mechanism | Evaluation | Gap relevant to us |
|---|---|---|---|
| **STALE** (Chao et al., arXiv 2605.06527) [F] | benchmark of *implicit* conflicts; CUPMem prototype | 400 scenarios; best model 55.2% | conversational, not database |
| **PACMI** (Wang et al., arXiv 2610.05732) [F] | provenance graph with typed dependency edges, 4 validity states, cascading invalidation | 100 cases / 300 queries; cascade ablation not significant at the answer level | small synthetic benchmark; no cost |
| **Tether** (Wang et al., arXiv 2610.25123) [F] | records at write time the exact versions each verdict depends on; withdraws a verdict whose support fails | stale publication 0.3% vs Mem0 42%; 37% fewer checks than checking everything | breaks when dependencies arrive in other sessions (9.4–22.1% unsafe) |
| **Invalidation Contracts** (Wu & Canedo, arXiv 2609.00243) [F] | version stamps on cached recovery hints | row-level invalidation recovers 29–33% of token cost; **table-level drops post-drift first-try success to 0%** on 5 of 7 models | API errors, not data |
| **Planfence** (Chen, Wang, Brinton, arXiv 2609.03340) [F] | "derivation currency": a plan keeps links to its input versions, which are checked before acting | stale-plan conflicts detected 30/30 vs 0/30 | multi-agent workflows, not reasoning cost |
| Memory Trust Gap (Hu & Ramachandran, NeurIPS'26 PALM workshop, arXiv 2609.01852) [F] | measures how much agents rely on stale notes | Qwen3 0.6–8B rely on stale values 0.92–1.00 of the time | — |
| AMV-Guard, action-conditioned verification (Wang et al., arXiv 2610.31446) [F] | verify a premise only if the check could change the action (VOI stopping) | −33.9% verification cost on ToolSandbox | not database; not reasoning cost |
| Concord (Liu, Fang, Qian, SOSP'26 AgenticOS workshop, arXiv 2610.05281) [F] | ties each observation to its source; update, annotate or suppress when the source changes | −46.4% tokens | file edits only |
| PLACEMEM (Ganguly, arXiv 2607.04089) [F] | versioned memory "capsules" with KV-aware routing and cascading invalidation in vLLM | **no results reported** | roadmap only |
| ToolCacheAgent (OpenReview submission) [S] | per-tool cacheability and inter-tool invalidation rules | up to 1.69× latency gain | snippet only |
| When Evidence Changes (Chu, arXiv 2610.03902) [F] | repair vs. re-read when evidence changes | every memory pipeline costs ≥2× re-reading on short records | shows that maintenance can cost more than recomputing |

**What is solved.**
- Dependency-tracked invalidation beats relevance-only retrieval (PACMI, Tether).
- Coarse invalidation is actively harmful (Invalidation Contracts).
- Small models trust stale notes almost unconditionally (Memory Trust Gap). This makes invalidation *mandatory*, not optional.

**What is open.**
- None of these papers uses a **database change stream**, where dependencies can be *derived mechanically* from the probe SQL rather than captured by an LLM writer. Tether's failure mode is exactly the case where the LLM misses a dependency.
- None measures **reasoning-cost savings** under maintenance.
- "When Evidence Changes" warns that maintenance can cost more than recomputing.

**Where we stand.**
- *Novel:* our 96-change workload with rewritten gold answers that were checked by execution. Results:
  - refresh saves 8.5 s/q;
  - stale memory saves nothing and costs 6.7 EX;
  - maintenance costs about 10 ms per change.

  As far as we found, this is the first measurement of maintained vs. stale reasoning memory in a text-to-SQL agent with a real cost accounting.
- *Not yet done:* the formal side (certification guarantees) and finer-than-column granularity.

### 1.3 Agent-first data systems

**Main paper.** Liu et al., "Supporting Our AI Overlords", CIDR 2026, arXiv 2509.00997 [P].
- It uses our stack (BIRD, DuckDB, Qwen2.5-Coder-7B).
- It proposes probes, sleeper agents, a probe optimizer (MQO and caching) and an "agentic memory store" as a *pseudo-index*.
- It is a vision paper; the memory store and probe optimizer are not evaluated.

**Follow-ups and neighbours.**
- **Tk-Boost** [F], from the same group, is the first evaluated knowledge layer; it has no maintenance.
- **Query Optimization Beyond Data Systems: The Case for Multi-Agent Systems** (Kaoudi & Giurgiu, arXiv 2512.11001) [S]: a vision for optimizers over multi-agent workflows, with caching as a first-class component.
- **Halo** (Shen, Wadlom, Lu, arXiv 2509.02121) [F] and **Helium** (arXiv 2603.16104) [P] treat agent workflows as query plans for serving.
- **Cost Trade-offs of Reasoning and Non-Reasoning LLMs in Text-to-SQL** (Deochake & Mukhopadhyay, arXiv 2512.22364) [F]: on BigQuery, reasoning models scan 44.5% fewer bytes; time and cost correlate weakly (r = 0.16).

**Where we stand.** *Novel:* the project is a concrete, evaluated instance of CIDR'26's memory store. It adds verification, maintenance and multi-agent sharing, with thinking time as the metric.

### 1.4 Text-to-SQL agents and their efficiency

**Accuracy-first systems.** DIN-SQL (Pourreza & Rafiei, NeurIPS 2023, arXiv 2304.11015) [S], CHESS (Talaei et al., arXiv 2405.16755) [S], ReFoRCE, Agentar-Scale-SQL [P].
- CHESS v3 claims about 83% fewer LLM calls than the leading method. That is an efficiency claim for a pipeline, not an agent.

**Efficiency-first work.**
- **EllieSQL** (COLM 2025, arXiv 2503.22402) [S]: routes questions by complexity and defines *Token Elasticity of Performance* (TEP). "TEP" is this metric, not a separate paper.
- **Ada-SQL** (Shen, Ling, Liu, Findings of EMNLP 2026) [F]: RL-learned reasoning mode plus a token budget, >65% fewer output tokens.
- Datalake Agent, MEM-SQL, and the accuracy–cost studies (arXiv 2608.28432, NOVAS'26) [P].

**Benchmarks.** Spider 2.0 (ICLR 2025) and BIRD-Interact (ICLR 2026) [P]. BIRD-Interact's agentic mode is the natural second benchmark.

**What is open.**
- Efficiency methods for text-to-SQL are single-question: routing, budgets, lazy schema loading.
- None reuses reasoning *across* questions while the database changes.
- None reports thinking time on a ReAct agent split by step role.

**Where we stand.**
- *Incremental relative to Ada-SQL/EllieSQL* on "think less": we are training-free and they use RL or SFT.
- *Novel:*
  - per-step uncertainty gating in a SQL agent that *raises* EX (+13.0, the only gain that survives Holm correction);
  - the evidence that thoughts can be removed entirely once verified memory is present (6.3 s/q, no detectable EX loss vs the combo).

### 1.5 Efficient reasoning

**Surveys and model-level methods.**
- "Stop Overthinking" survey (Sui et al., TMLR 2025, arXiv 2503.16419) [S].
- DEER early exit (Yang et al., arXiv 2504.15895) [S].
- Coconut latent reasoning (Hao et al., COLM 2025, arXiv 2412.06769) [S].

**Agent-step granularity.**
- **ARES** (Yang et al., arXiv 2603.07915) [F]: a trained router picks a reasoning effort per step; up to −52.7% reasoning tokens.
- **CogRouter** (Yang et al., arXiv 2602.12662) [F]: step-level cognitive depth, trained with SFT and RL; −62% tokens.
- **STEPGATE** (Younesi, NeurIPS'26 SLM workshop, arXiv 2610.07816) [F]: calibrated uncertainty gate per step, escalating to a cloud model; Qwen2.5-1.5B/7B.
- Conformal Thinking (arXiv 2602.03814) [S]: risk-controlled stopping.
- "Brief Is Better" (arXiv 2604.02155) [P].

**What is solved.** Gating reasoning per step on confidence works, and the papers use calibrated thresholds.

**What is open.**
- STEPGATE: one model family, scripted tasks.
- ARES and CogRouter need training.
- None of them conditions the gate on **memory state**, i.e. "think only if the facts I need are not already certified".

**Where we stand.**
- UGT is *incremental as a mechanism*: it is close to STEPGATE and CogRouter.
- *Novel* in three ways:
  - a training-free 1-token next-action probe;
  - calibration on a design split;
  - the interaction with verified memory and speculative decoding.

  Accuracy and cost improve together.
- Latent reasoning is out of scope (it needs training).

### 1.6 Agent serving systems

**Scheduling.**
- **Autellix** (arXiv 2502.13965, NSDI'26 preprint listing) [S]: program-level scheduling, 4–15× throughput.
- **Continuum** [P]: KV time-to-live across tool calls.

**KV sharing.**
- **KVFlow** (Pan et al., arXiv 2507.07400) [F]: eviction ordered by steps-to-execution, up to 2.19×.
- **KVCOMM** (NeurIPS 2025) [P], **TokenDance** (arXiv 2604.03143) [S], RelayCaching [P].
- **Leyline** (Ma et al., arXiv 2606.01065) [F]: KV "splice" directives to remove or replace a span without re-prefilling the suffix; +11.2 pp replay hit rate.

**Speculation.**
- **SuffixDecoding** (Oliaro et al., NeurIPS 2025, arXiv 2411.04975) [S], Speculative Actions, PASTE, AOSpec [P].

**What is solved.** The serving layer reuses KV across turns and across agents, and speculates on tokens and actions.

**What is open.**
- Every system treats cached content as *immutable text*.
- None knows that a cached span is a *fact with a validity state*.
- PLACEMEM's capsule idea is the only bridge, and it reports no results.

**Where we stand.**
- *Already done:* prefix caching and n-gram speculation (we use them).
- *Novel to measure:* that layout matters under invalidation. Refresh with an append layout took 31.3 s/q; refresh with a grouped layout took 36.0 s/q. Also, verification through prompt-logprobs bypasses the prefix cache in vLLM, which killed submit_draft (a negative result worth reporting).
- Tool speculation is irrelevant here (tools are 0.1% of time), which agrees with the survey's prediction.

### 1.7 Semantic caching with freshness

**Work found.**
- **vCache** (ICLR 2026) [P]: an error bound per entry, but no freshness.
- OLAP intent cache (arXiv 2602.19811) [P]: zero false hits, but static data.
- Temporal semantic cache (IBM, arXiv 2605.20630) [P].
- **CacheSense** [S, ResearchGate snippet only]: invalidation coupled to change detection in the source.

**What is open.** We found no text-to-SQL result or reasoning cache that is invalidated from table deltas.

**Where we stand.** The semantic-cache baseline is implemented (`rr/baselines.py`). Answer caching is the coarsest point on our reuse-granularity axis.

### 1.8 Shared memory consistency across agents

**Work found.**
- **Multi-Agent Memory from a Computer Architecture Perspective** (Yu et al., arXiv 2603.10062) [F]: a position paper that names *multi-agent memory consistency the most pressing open challenge*.
- **Token Coherence** (Parakhin, arXiv 2603.15183) [F]: MESI-style invalidation of shared artifacts, verified in TLA+; *simulation only*.
- **CoAgent** (Lyu et al., arXiv 2606.15376) [F]: MTPO concurrency control for tool *writes*, within 5% of serial correctness at 1.4× speed.
- Khan, "Verified Detection and Prevention of Concurrency Anomalies…" (arXiv 2606.17182) [S]: bounded staleness as a special case, citing Bailis et al.
- Planfence [F].
- MemCollab [P].
- **MINJA** memory injection (arXiv 2503.03704, NeurIPS 2025) [S]: 98.2% injection success.

**What is open.**
- No evaluated system measures the **hit-rate vs. staleness vs. accuracy** trade-off of a shared *knowledge* store under real data changes.
- Token Coherence is simulated; CoAgent covers write conflicts, not stale reads of derived facts.

**Where we stand.**
- *Partly novel:* a verified shared board with 8 concurrent agents (−13%); false-fact injection with strict key-join verification.
- *Missing:* invalidation on the shared board and a stated consistency model.

### 1.9 Database analogies we can borrow (classical, verified bibliographically [S])

- **View maintenance:** Gupta & Mumick, "Maintenance of Materialized Views: Problems, Techniques, and Applications", IEEE Data Eng. Bull. 18(2), 1995. This is the taxonomy we follow: view class × resources × modification type.
- **Higher-order delta processing:** DBToaster (PVLDB 2012; VLDB J. 2014), the model for delta-based fact refresh.
- **Provenance:** Provenance Semirings (Green, Karvounarakis, Tannen, PODS 2007). Fact lineage as a polynomial over input tuples or predicates.
- **Semantic caching:** Semantic Data Caching and Replacement (Dar et al., VLDB 1996). Cache regions described by predicates, with *remainder queries*. This maps onto "verify only the part of a fact not covered by the delta".
- **Reuse of intermediates:** Recycler (Ivanova et al., SIGMOD 2009; TODS 2010), reuse of intermediates by benefit and cost.
- **Bounded staleness:** Probabilistically Bounded Staleness (Bailis et al., PVLDB 2012). A predictive model of staleness against latency.

---

## 2. Summary positioning

| Area | Novel | Incremental | Already done elsewhere |
|---|---|---|---|
| Thinking-time reduction | no-thoughts + verified memory: −83% with no detectable EX loss | UGT (close to STEPGATE/CogRouter) | prefix caching, n-gram speculative decoding, short CoT |
| Memory reuse | prefix-resident verified facts in a 7B ReAct agent; the echo/anchoring negative result | AWM / ReasoningBank baselines | per-database verified memory (Crystallization, AgentSM) |
| Invalidation | maintenance on a database change stream with a cost and EX evaluation | — | provenance-based invalidation in general (PACMI, Tether) |
| Sharing | verified shared board under poisoning | — | KV-level sharing (KVCOMM, TokenDance) |
| Theory | — | — | certification limits (Reasoning Contraction): use it, don't redo it |

---

## 3. Ranked research gaps

Each gap gives:
- why it is open;
- the mechanism, with our harness hooks;
- the expected effect;
- the experiment;
- the novelty claim, the risk and the GPU budget.

**GPU budget basis.** One full 300-question run takes about 0.5–0.8 L4-hours (14 runs in about 11 h in v3).

### G1. Invalidation by provenance at predicate level, with a staleness guarantee under announced changes and a statistical one under unannounced changes

**Why it is open.**
- Reasoning Contraction's notices track answers, not dependencies, and it handles exact verifiers only.
- PACMI and Tether need an LLM writer to state dependencies, and they fail when it misses one (Tether: 9.4–22.1% unsafe).
- Invalidation Contracts shows coarse invalidation destroys reuse.

**Mechanism.**
- Every factual memory entry is the result of a **deterministic probe query** Q_f. Examples: a key-join check, `SELECT DISTINCT col`, or a value-location lookup.
- **Store.** In `observe_step`, store Q_f, its result digest, and a lineage set: the columns plus the predicate region, extracted with sqlglot.
- **On a change.** In `on_change(db_id, change)`:
  - (i) do predicate-overlap pruning, à la semantic caching: if the delta's rows cannot satisfy Q_f's predicates, the fact is untouched;
  - (ii) otherwise re-run Q_f *restricted to the delta*, as a DBToaster-style delta query, and compare digests;
  - (iii) on a mismatch, refresh or retract the fact.
- **Unannounced drift.** Add the Reasoning Contraction safety net: audit served facts at rate p (re-run Q_f in `wrap_tool` before `submit`) and retire them with a CUSUM test.
- **Theorem to state.** Facts served are never stale for announced changes, provided each Q_f is deterministic and the delta query is exact (a classical IVM correctness argument). For unannounced changes, the probability of serving a stale fact is ≤ δ per epoch, with audit cost governed by Θ.

**Expected effect.**
- The current column-level refresh already reaches 0 stale facts. Predicate-level invalidation should cut *false invalidations*, i.e. reuse lost needlessly. That should recover part of the 4.6 s/q gap between refresh (31.3 s) and the earlier no-change memory runs.
- Auditing should make stale exposure under *silent* drift drop from 75% to under 1%, at a few probes per question (each probe takes milliseconds of DB time and no LLM tokens).

**Experiment.**
- **Workloads:**
  - the 96-change workload;
  - a new *unannounced* variant, where changes are applied without `on_change`;
  - a mixed-selectivity variant: updates touching 0.1%, 1% or 10% of rows.
- **Baselines:** never-update; flush; table-level; column-level (current); a Reasoning-Contraction-style counter; a PACMI-style LLM-declared cascade.
- **Metrics:**
  - stale facts served per 10k questions;
  - false-invalidation rate;
  - s/q, EX, and maintenance time per change.
- **No-GPU part:** precision and recall of invalidation can be computed by **replaying** the existing evo traces.

**Novelty claim.** The first agent memory whose dependencies are *derived from executed SQL* rather than stated by an LLM, with a staleness guarantee that holds deterministically for announced changes and statistically for unannounced ones.

**Risk.** Interpretive facts have no Q_f (see G4). Delta queries for aggregate facts need care.

**GPU.** About 4 runs ≈ 3 L4-h.

### G2. A cost-based optimizer that chooses, per step, between reuse, verify, think and explore

**Why it is open.**
- CIDR'26 proposes a probe optimizer but does not evaluate it.
- LIMBO chooses per *task*.
- ARES and STEPGATE choose effort or model, not *reuse*.
- AMV-Guard's VOI rule targets safety, not reasoning cost.
- Kaoudi & Giurgiu call for this optimizer in a vision paper.

**Mechanism.**
- At each step, in `prefill`/`wrap_llm`, enumerate the plans:
  - (a) act from certified memory without a thought;
  - (b) run a verification probe, then act;
  - (c) gated thinking (UGT);
  - (d) free exploration.
- **Cost model.** Cost = predicted output tokens × 62 ms + DB cost.
  - Token "cardinality" is estimated by a small regressor trained on design-split traces.
  - Features: step role, probe margin, memory hit/miss, question difficulty, step index.
- **Benefit model.** A calibrated P(correct | plan, features), learned like a selectivity estimate.
- **Rule.** Choose the plan with the lowest cost + λ·(1 − P), and sweep λ to trace the Pareto frontier.

**Expected effect.**
- Both endpoints were measured on the same 300 questions: 6.3 s / 50.0% and 11.5 s / 55.3%.
- A per-question **oracle** that picks the cheaper correct configuration gives an upper bound that can be computed *now, without GPU*.
- Target: ≥55% EX at ≤8 s/q.

**Experiment.**
- **Offline:** oracle routing and learned routing between existing v5 runs.
- **Online:** a per-step optimizer, at 3 λ values.
- **Baselines:** UGT alone; nothink_mem; an EllieSQL-style per-question router; a LIMBO-style bandit.
- **Report:** Pareto plots and token elasticity of performance (TEP).

**Novelty claim.** Reasoning-step planning treated as query optimization, with learned cardinality-like estimates of reasoning cost. This is the professor's "thinking-time" focus in DB form.

**Risk.** Estimator error. With only 98 design questions, overfitting is likely, so use cross-validation and report the accuracy of the estimates.

**GPU.** 3–4 runs ≈ 3 L4-h.

### G3. A consistency model for the shared fact board: bounded staleness vs. hit rate under concurrent change

**Why it is open.**
- Yu et al. call consistency the most pressing open problem.
- Token Coherence is simulation only.
- CoAgent handles tool write conflicts, not stale reads of derived facts.
- Planfence checks freshness at action time but does not measure the cost trade-off.

**Mechanism.**
- Facts carry a valid-from/valid-to change sequence number (bi-temporal, as in Zep).
- Each agent reads the board at a snapshot sequence number taken at `task_context`.
- Three policies:
  - **(i) strong:** `on_change` invalidates synchronously and blocks readers;
  - **(ii) k-bounded staleness:** facts up to k changes old may be read, and are re-verified lazily at `submit` (a "derivation currency" check, as in Planfence, on the facts actually used);
  - **(iii) eventual:** no checks.
- Predict stale-read probability from the change rate with a PBS-style model, and validate the prediction.

**Expected effect.** The sharing gain (−13%) should degrade gracefully with k. We expect most of the gain to remain at small k, with stale-induced errors near zero because of submit-time verification.

**Experiment.**
- 8 concurrent agents, with the change stream interleaved at 3 rates.
- k ∈ {0, 2, 8, ∞}.
- **Metrics:** board hit rate, stale reads per 10k, EX, s/q, and blocking time.
- **Also:** false-fact injection under each policy.

**Novelty claim.** The first measured consistency/efficiency trade-off for shared agent *reasoning* memory over a live database.

**Risk.** With 8 agents on 11 databases, contention may be low. Mitigate by concentrating agents on 2–3 databases.

**GPU.** 4–6 runs ≈ 4 L4-h.

### G4. Certifying interpretive facts with a noisy verifier

**Why it is open.**
- Reasoning Contraction lists noisy and LLM-judge verifiers as its future work.
- Crystallization verifies against gold.
- Tk-Boost mines misconceptions but never certifies or retires them.
- STALE shows implicit conflicts are hard (best model 55.2%).

**Mechanism.**
- An interpretive fact is a mapping such as "urgent ⇒ priority = 1" or "eligible free rate = col_a / col_b".
- **Shadow mode.** On a sampled fraction p of the questions where the fact applies, `wrap_llm` runs a cheap paired check: the SQL with and without the fact, compared by execution agreement and by consistency with BIRD evidence on the design split.
- **Admission.** An e-value (betting) sequential test admits the fact. A CUSUM test retires it.
- **Accounting.** Each audit is charged at our measured token cost.

**Expected effect.**
- Targets the no-evidence setting, where memory already gave +7.3 EX (27.0 → 34.3%).
- Certified interpretive facts should add accuracy there without poisoning, unlike uncertified ones.

**Experiment.**
- **Setting:** no-evidence BIRD.
- **Conditions:** facts only; facts + uncertified interpretive facts; facts + certified interpretive facts.
- **Plus:** a poisoning test with injected wrong mappings.

**Novelty claim.** The first sequential certification of *non-executable* reasoning artifacts, in a database agent.

**Risk.** Shadow runs cost tokens, so p must be small. Questions are not i.i.d. (the error is clustered by database).

**GPU.** 3 runs ≈ 2.5 L4-h.

### G5. A memory prefix laid out for invalidation

**Why it is open.**
- Serving systems treat cached spans as immutable: KVFlow, Continuum, Don't Break the Cache.
- Leyline offers splicing but no policy for *knowledge* invalidation.
- PLACEMEM has no results.

**Mechanism.** In `transform_messages`, compare three ways to apply an invalidation:
- **(a) rebuild** the block;
- **(b) tombstone-append:** "fact #12 retracted; now X". This keeps the prefix intact.
- **(c) ordering by change rate:** place facts so as to minimize expected re-prefill tokens, Σ_i p_i · (tokens after i). With per-fact invalidation probability p_i and length ℓ_i, this is a single-machine weighted-completion problem; order facts by ascending p_i/ℓ_i (Smith's rule).

Estimate p_i from the table's change rate in the stream.

**Expected effect.**
- Layout already moved refresh from 31.3 to 36.0 s/q.
- We expect (b) and (c) to recover most of the cost of a prefix rebuild.
- Risk to measure: tombstones may confuse a 7B model, given the anchoring result.

**Experiment.**
- Evo workload, conditions (a), (b), (c).
- **Metrics:** prefix-hit share, recomputed prompt tokens per change, s/q, EX.

**Novelty claim.** Treating KV-cache layout as part of view maintenance, with a provably optimal order under a simple cost model.

**Risk.** Prefill is a small share of time (decoding is about 95%), so the gain is bounded. Report the bound honestly.

**GPU.** 3 runs ≈ 2 L4-h.

### G6. An empirical test of the certification-load scaling law on a Zipf text-to-SQL workload

**Why it is open.** Reasoning Contraction predicts that the share of queries needing live reasoning scales as κ_s·Θ^(1−1/s) under Zipf(s) demand. It tests this only on knowledge-base QA and code.

**Mechanism.**
- Build a Zipf sampler over BIRD questions plus execution-checked paraphrases (in progress).
- Vary s, the change rate ν and the audit rate p.
- Use a question-level reuse cache certified per G1, so whole answers are reused.

**Expected effect.**
- On heavy-head workloads, many questions are served with almost no LLM time.
- Measure the fraction served from memory and compare it with the predicted curve.

**Experiment.**
- 3 s-values × 2 change rates.
- **Baselines:** semantic cache (vCache-style threshold), AWM, and our fact memory.

**Novelty claim.** The first validation of a formal reuse limit on a database workload with real data changes.

**Risk.** Paraphrase quality.

**GPU.** About 6 short runs ≈ 3 L4-h. Answer-level cache hits need no GPU.

### G7. A two-sided cost model: thinking tokens plus warehouse bytes

**Why it is open.**
- Deochake & Mukhopadhyay show bytes scanned and time are nearly uncorrelated (r = 0.16).
- No agent-efficiency paper charges exploration *probes* in warehouse dollars.
- Our verification probes shift cost from the LLM to the warehouse.

**Mechanism.**
- Estimate BigQuery-style bytes for each executed query: column widths × rows scanned after pruning, from DuckDB `EXPLAIN ANALYZE`.
- Feed this into G2's cost term.

**Expected effect.**
- Memory removes exploration probes (−2.3 steps in evo refresh), so it should also cut bytes.
- Verification probes add bytes, which shifts the optimizer's break-even.

**Experiment.** Entirely offline over existing traces: per-config $/1k questions, split into LLM and warehouse cost.

**Novelty claim.** The first joint LLM + warehouse cost account for agent reasoning reuse.

**Risk.** BIRD tables are small, so the cost model must be scaled to stated warehouse sizes.

**GPU.** 0.

### G8. Single-flight deduplication of concurrent derivations

**Why it is open.**
- Search found only practitioner single-flight libraries and serving-level sharing (Halo, Helium, TokenDance).
- No evaluated system coalesces in-flight *reasoning subgoals* across agents.

**Mechanism.**
- Fact keys are canonical subgoals, e.g. `joinpath(T1,T2)`, `valueloc('X')`, `schema(T)`.
- When an agent starts deriving key k, the board registers k as in-flight (`wrap_tool`/`observe_step`).
- Another agent about to derive k waits up to τ ms, or proceeds speculatively.

**Expected effect.**
- 91.5% of exploration is re-derived across questions. Under concurrency, the cold-start window duplicates work.
- We expect a modest 3–8% on top of the board, mostly in the first questions of each database.

**Experiment.** 8 agents, board vs. board + single-flight, across τ values.

**Novelty claim.** Classical MQO and single-flight applied to agent reasoning subgoals.

**Risk.** The gain may be within noise. It should be paired with G3, not stand alone.

**GPU.** 2 runs ≈ 1.5 L4-h.

### G9. Matched-budget comparison of reuse granularity: facts vs. workflows vs. strategies vs. traces

**Why it is open.** The evidence conflicts:
- ReasoningBank: failure memory helps;
- MERIT (text-to-SQL): failure memory hurts;
- Crystallization: richer formats give no gain;
- our echo result: traces anchor a 7B model.

No study holds the token budget fixed with a small model.

**Mechanism.** The same prefix budget (1k, 2k or 4k characters) filled with each kind of artifact: verified facts, AWM workflows, ReasoningBank strategies, Reflexion reflections, or raw traces.

**Expected effect.** Verified facts dominate for a 7B model; trace-like artifacts anchor.

**Experiment.** Conditions already partly queued in v6. Add Reflexion. Report EX, s/q, and an anchoring rate (the share of answers copying an earlier SQL skeleton).

**Novelty.** Incremental but needed as baselines. The anchoring analysis is the new part.

**GPU.** 2–3 runs.

### G10. Transferring verified facts across databases with similar schemas

**Why it is open.**
- AgentSM and SDAM are tied to one database.
- In Crystallization, cards from another database were 6.7 pp worse.
- MERIT's cross-benchmark transfer does not isolate schema similarity.
- Our search found no work on this.

**Mechanism.**
- Translate *structural* facts (date formats, key-join patterns, code-to-label tables) to a new database through schema matching on names, types and value profiles.
- Admit a translated fact only after the same execution check passes on the target database.

**Expected effect.** Lower first-question cost on a new database. Memory pays for itself by question 1–3 today, and transfer could make that question 0.

**Experiment.**
- BIRD dev has few similar pairs. Use schema-perturbed clones (renamed columns, recoded values) plus BIRD train databases.

**Novelty claim.** High.

**Risk.** High, because of the benchmark. Keep this as future work unless time allows.

**GPU.** 2 runs.

---

## 4. Recommended paper framing

**Title options.**
1. *Materialized Reasoning: Verified, Dependency-Tracked, and Maintained Reuse of Agent Reasoning in Text-to-SQL*
2. *Reducing Reasoning Cost in Text-to-SQL Agents through Verified and Incrementally Maintained Reasoning Reuse*
3. *Reused Agent Reasoning as a Materialized View: Verification, Invalidation, and Concurrent Sharing for Text-to-SQL Agents*

**Contributions.**
1. **Characterization of where a ReAct text-to-SQL agent spends its thinking.**
   - Decoding is about 95% of LLM time; thoughts are about 73% of output.
   - 85% of context is re-read and 91.5% of facts are re-derived.
2. **The abstraction.** Reasoning artifacts as views: defining probe query, lineage, validity state, and the maintenance operations refresh, invalidate and flush.
3. **Thinking-time mechanisms built on verified memory.**
   - −83% LLM time (37.9 → 6.3 s/q) with no detectable EX loss vs the combo.
   - Uncertainty-gated thinking at 55.3% EX, +13.0 and Holm-significant.
4. **Maintenance under data change.**
   - Refresh saves 8.5 s/q.
   - Stale memory saves nothing and costs EX.
   - New: predicate-level invalidation with stated staleness guarantees (G1).
5. **Concurrent sharing.** A verified shared board, robust to injected false facts, under a stated consistency model (G3).
6. **Full cost accounting.** $ per 1k questions, break-even, and the two-sided LLM + warehouse cost (G7). Plus negative results, each with its cause:
   - submit_draft: prompt-logprob requests bypass the prefix cache;
   - echo anchoring;
   - typed thoughts;
   - tool speculation (tools are 0.1% of time).

**Venue fit.**
- **Best fit:** a DB venue that welcomes agent-data systems work: a SIGMOD 2027 or VLDB 2027 workshop (AI-for-data and data-for-AI workshops, e.g. aiDM, or VLDB's NOVAS, which already hosted agent text-to-SQL cost work).
- **Longer term:** CIDR, as a direct follow-up to Liu et al.
- **ML side:** NeurIPS/ICLR workshops on efficient reasoning or agent memory. The 2026 PALM and SLM-for-agents workshops hosted closely related work.
- Check current CFPs and deadlines; none was verified here.
- A full research-track paper (VLDB/SIGMOD) needs G1 + G3 plus a second benchmark (BIRD-Interact or Spider 2.0-Lite) and a second model.

---

## 5. The three highest-value next experiments

1. **Predicate-level provenance invalidation with an unannounced-drift audit (G1).**
   - First: offline replay of the evo traces for invalidation precision/recall. No GPU.
   - Then: 4 L4 runs (column vs. predicate vs. counter vs. audit under silent drift).
   - Why first: it turns the thesis's strongest claim ("invalidated on data change") into a guarantee, and answers PACMI, Tether and Reasoning Contraction directly.
2. **The cost-based per-step optimizer (G2), with G7's warehouse cost term.**
   - First: per-question oracle and learned routing between the existing `v5_nothink_mem_ngram` and `v5_ugt_ngram` runs. No GPU; this immediately shows the possible gain.
   - Then: one per-step optimizer run at 3 λ values.
   - Why: it is the professor's thinking-time focus and the most DB-native idea (reasoning cardinality estimation).
3. **The consistency sweep on the shared board under concurrent change (G3), with false-fact injection.**
   - 8 agents × 3 change rates × k ∈ {0, 2, 8, ∞}.
   - Why: it closes the "shared safely among concurrent agents" part of the thesis, which is the least covered by prior work.

**Prerequisite.** Repeat the two headline configurations over two more question orders each, before any of these claims.

---

## References (status: [F] fetched, [S] search-confirmed, [P] verified in the earlier survey)

- Agarwal et al., Arming Data Agents with Tribal Knowledge, arXiv 2602.13521 [F] — https://arxiv.org/abs/2602.13521
- Bailis et al., Probabilistically Bounded Staleness for Practical Partial Quorums, PVLDB 5, 2012 [S] — https://vldb.org/pvldb/vol5/p776_peterbailis_vldb2012.pdf
- Biswal et al., AgentSM, arXiv 2601.15709 [P] — https://arxiv.org/abs/2601.15709
- Chao et al., STALE, arXiv 2605.06527 [F] — https://arxiv.org/abs/2605.06527
- Chen, Wang, Brinton, Fresh Memory, Stale Plans (Planfence), arXiv 2609.03340 [F] — https://arxiv.org/abs/2609.03340
- Chhikara et al., Mem0, arXiv 2504.19413 [S] — https://arxiv.org/abs/2504.19413
- Chu, When Evidence Changes, arXiv 2610.03902 [F] — https://arxiv.org/abs/2610.03902
- Dar et al., Semantic Data Caching and Replacement, VLDB 1996 [S] — https://www.vldb.org/conf/1996/P330.PDF
- Deochake & Mukhopadhyay, Cost Trade-offs of Reasoning and Non-Reasoning LLMs in Text-to-SQL, arXiv 2512.22364 [F] — https://arxiv.org/abs/2512.22364
- Ganguly, PLACEMEM, arXiv 2607.04089 [F] — https://arxiv.org/abs/2607.04089
- Green, Karvounarakis, Tannen, Provenance Semirings, PODS 2007 [S] — https://www.cs.ucdavis.edu/~green/papers/pods07.pdf
- Gupta & Mumick, Maintenance of Materialized Views, IEEE Data Eng. Bull. 1995 [S] — https://dblp.uni-trier.de/rec/journals/debu/GuptaM95.html
- Hao et al., Coconut, arXiv 2412.06769 (COLM 2025) [S] — https://arxiv.org/abs/2412.06769
- Hu & Ramachandran, The Memory Trust Gap, arXiv 2609.01852 (NeurIPS'26 PALM) [F] — https://arxiv.org/abs/2609.01852
- Ivanova et al., An Architecture for Recycling Intermediates in a Column-Store, SIGMOD 2009 [S] — https://ir.cwi.nl/pub/14287
- Kaoudi & Giurgiu, Query Optimization Beyond Data Systems: The Case for Multi-Agent Systems, arXiv 2512.11001 [S] — https://arxiv.org/abs/2512.11001
- Khan, Verified Detection and Prevention of Concurrency Anomalies in Multi-Agent LLM Systems, arXiv 2606.17182 [S] — https://arxiv.org/abs/2606.17182
- Liu et al., Supporting Our AI Overlords, CIDR 2026 [P] — https://arxiv.org/abs/2509.00997
- Liu, Fang, Qian, When Agent Context Goes Stale (Concord), arXiv 2610.05281 [F] — https://arxiv.org/abs/2610.05281
- Lyu et al., CoAgent, arXiv 2606.15376 [F] — https://arxiv.org/abs/2606.15376
- Ma, Eitzinger, Koestler, Leyline, arXiv 2606.01065 [F] — https://arxiv.org/abs/2606.01065
- Mishra & Mishra, When Does Memory Help? (MERIT benchmark), arXiv 2609.05441 [F] — https://arxiv.org/abs/2609.05441
- DBToaster: Higher-order Delta Processing for Dynamic, Frequently Fresh Views, PVLDB 2012 / VLDB J. 2014 [S] — https://arxiv.org/abs/1207.0137
- Memory Injection Attacks on LLM Agents via Query-Only Interaction (MINJA), arXiv 2503.03704 [S] — https://arxiv.org/abs/2503.03704
- Oliaro et al., SuffixDecoding, arXiv 2411.04975 (NeurIPS 2025) [S] — https://arxiv.org/abs/2411.04975
- Ouyang et al., ReasoningBank, ICLR 2026 [P] — https://arxiv.org/abs/2509.25140
- Pan et al., KVFlow, arXiv 2507.07400 [F] — https://arxiv.org/abs/2507.07400
- Parakhin, Token Coherence, arXiv 2603.15183 [F] — https://arxiv.org/abs/2603.15183
- Pourreza & Rafiei, DIN-SQL, NeurIPS 2023 [S] — https://arxiv.org/abs/2304.11015
- Zep: A Temporal Knowledge Graph Architecture for Agent Memory, arXiv 2501.13956 [S] — https://arxiv.org/abs/2501.13956
- Sharma et al., LIMBO, arXiv 2609.14138 (ICTAI'26) [F] — https://arxiv.org/abs/2609.14138
- Shen, Ling, Liu, Ada-SQL, Findings of EMNLP 2026 [F] — https://aclanthology.org/2026.findings-emnlp.1533/
- Shen, Wadlom, Lu, Batch Query Processing and Optimization for Agentic Workflows (Halo), arXiv 2509.02121 [F] — https://arxiv.org/abs/2509.02121
- Shinn et al., Reflexion, NeurIPS 2023 [S] — https://arxiv.org/abs/2303.11366
- Sui et al., Stop Overthinking (survey), TMLR 2025 [S] — https://arxiv.org/abs/2503.16419
- Talaei et al., CHESS, arXiv 2405.16755 [S] — https://arxiv.org/abs/2405.16755
- TokenDance, arXiv 2604.03143 [S] — https://arxiv.org/abs/2604.03143
- Luo et al., Autellix, arXiv 2502.13965 (NSDI'26 preprint listing) [S] — https://arxiv.org/abs/2502.13965
- Wang, Qi, Hou, Che, Wen, Measuring Crystallization in Text-to-SQL, arXiv 2608.07213 [P] — https://arxiv.org/abs/2608.07213
- Wang et al., Learning to Retrieve (MERIT, text-to-SQL), arXiv 2606.00547 [P] — https://arxiv.org/abs/2606.00547
- Wang et al., PACMI, arXiv 2610.05732 [F] — https://arxiv.org/abs/2610.05732
- Wang et al., Memories That Outlive Their Reasons (Tether), arXiv 2610.25123 [F] — https://arxiv.org/abs/2610.25123
- Wang et al., When Is a Memory Safe Enough to Act On? (AMV-Guard), arXiv 2610.31446 [F] — https://arxiv.org/abs/2610.31446
- Wang, Pei et al., MEM-SQL, arXiv 2611.18338 [F] — https://arxiv.org/abs/2611.18338
- Wang, Mao, Fried, Neubig, Agent Workflow Memory, arXiv 2409.07429 [P] — https://arxiv.org/abs/2409.07429
- Wu & Canedo, Invalidation Contracts for Cross-Episode Agent Memory, arXiv 2609.00243 [F] — https://arxiv.org/abs/2609.00243
- Xu et al., SDAM, arXiv 2608.12338 [F] — https://arxiv.org/abs/2608.12338
- Yang C. et al., Dynamic Early Exit in Reasoning Models (DEER), arXiv 2504.15895 [S] — https://arxiv.org/abs/2504.15895
- Yang J. et al., ARES, arXiv 2603.07915 [F] — https://arxiv.org/abs/2603.07915
- Yang R. et al., Think Fast and Slow (CogRouter), arXiv 2602.12662 [F] — https://arxiv.org/abs/2602.12662
- Younesi, Do I Need the Cloud? (STEPGATE), arXiv 2610.07816 [F] — https://arxiv.org/abs/2610.07816
- Yu et al., Multi-Agent Memory from a Computer Architecture Perspective, arXiv 2603.10062 [F] — https://arxiv.org/abs/2603.10062
- Zhang et al., Agentic Plan Caching, NeurIPS 2025 [P] — https://arxiv.org/abs/2506.14852
- Zhou, Rong, Lin, Zhang, Many Steps into One: Reasoning Contraction and the Limits of Safe Memory Reuse, arXiv 2610.17544 [F] — https://arxiv.org/abs/2610.17544
- EllieSQL, arXiv 2503.22402 (COLM 2025) [S] — https://arxiv.org/abs/2503.22402
- Snippet only, not cited for claims: CacheSense (ResearchGate), ToolCacheAgent (OpenReview PDF), MemClaw (alphaXiv 2606.24535), Conformal Thinking (arXiv 2602.03814).
