# Reducing and Reusing LLM-Agent Reasoning for Text-to-SQL and Data Agents: A Literature Survey

*CS 839 (UW–Madison) project survey. Compiled Oct 28, 2026.*
*Project setting: a ReAct-style agent running Qwen2.5-Coder-7B on vLLM, answering BIRD questions against DuckDB.*

**Verification note.** Every paper below was found by web search, and its arXiv/venue page (or full text) was fetched. When a number is marked "abstract only", the full paper was not read and the result is quoted as the authors state it. Venues are given only where a conference page or proceedings listing was seen. Everything else is labelled as an arXiv preprint. All text is paraphrased.

---

## 0. TL;DR

- **The closest prior work to this project is the CIDR 2026 "agent-first data systems" paper (Liu et al.).** It used exactly our stack (BIRD, DuckDB, Qwen2.5-Coder-7B and GPT-4o-mini) and found heavy redundancy across attempts: distinct sub-plans are often only 10–20% of all sub-plans issued. It also found that hints cut SQL query counts by about 18%. It proposes mechanisms (probes, sleeper agents, an agentic memory store) but does not build or evaluate most of them. That leaves a clear opening for a course project.
- **Most cross-question (scope-2) text-to-SQL memory work reports accuracy, not efficiency.** Three papers stand out:
  - **AgentSM** (Spider 2.0) reports fewer steps and lower latency, but uses *more* input tokens.
  - **MERIT** (BIRD-Interact) reports fewer turns, and its total token use barely moves.
  - **Crystallization** (BIRD) shows that same-database memory captures about 44% of the repair headroom. It measures tokens only for amortization.

  None of them breaks down *where* the agent's reasoning tokens go, or how redundant that reasoning is across questions on the same database.
- **Within-question (scope-1) efficiency work is mostly generic or systems-level**, built for SWE, web or terminal agents. Examples: observation masking and ACON (context), Continuum and prompt caching (KV), PASTE, Speculative Actions and AOSpec (speculation), LLMCompiler (parallel tools). Very little of it has been evaluated on text-to-SQL agents. The text-to-SQL-specific scope-1 work focuses on accuracy: probing, verification and repair (PV-SQL, SafeQL, SDE-SQL, ReFoRCE, PExA).
- **The gaps are:**
  1. A per-phase characterization of where reasoning goes in a BIRD agent, and how redundant it is across questions on the same database.
  2. Composing scope-1 and scope-2 mechanisms, which nobody has measured.
  3. Tool-side mechanisms that live in the database or tool layer and work with an unmodified agent, such as result caching, schema/value-probe memoization, error hints and sleeper-agent grounding. These are proposed (CIDR'26) but not evaluated.

---

## 1. Paper-by-paper notes

Format: **(1) what is reused or saved · (2) mechanism · (3) scope · (4) benchmarks · (5) metrics · (6) headline results · (7) limitations and relevance to us**

### A. Text-to-SQL and data-agent specific

#### A1. Supporting Our AI Overlords: Redesigning Data Systems to be Agent-First
Liu, Ponnapalli, Shankar, Zeighami, Zhu, Agarwal, Chen, Suwito, Yuan, Stoica, Zaharia, Cheung, Crooks, Gonzalez, Parameswaran. **CIDR 2026**; arXiv [2509.00997](https://arxiv.org/abs/2509.00997). [CIDR page](https://vldb.org/cidrdb/2026/supporting-our-ai-overlords-redesigning-data-systems-to-be-agent-first.html)

1. **Reused/saved:** redundant exploratory queries and sub-plans ("agentic speculation"); grounding information shared across queries.
2. **Mechanism:** a workload characterization plus a vision. Proposed pieces:
   - *Probes*: queries plus a natural-language "brief" stating goal, phase and accuracy needs.
   - Approximate or partial answers, and k-of-n completion.
   - *Sleeper agents* that return extra grounding: related tables, why-not feedback, cost estimates, reuse suggestions.
   - A probe optimizer: multi-query optimization, caching, dropping redundant probes.
   - A persistent *agentic memory store*, a semantic cache of grounding facts.
   - Branched, copy-on-write updates.
3. **Scope:** 2 and 3, with tool-side mechanisms.
4. **Benchmarks:** BIRD on DuckDB, with GPT-4o-mini and Qwen2.5-Coder-7B-Instruct. Also a two-database case study (44 o3 traces over PostgreSQL, SQLite, MongoDB and DuckDB).
5. **Metrics:** success rate vs. number of attempts; distinct vs. total sub-plans; SQL queries per trace by phase.
6. **Results:**
   - Success rises 14–70% with more attempts.
   - With 50 attempts per problem, distinct sub-plans are often under 10–20% of the total.
   - Hints cut SQL queries per trace from 12.67 to 10.38 (−18.1%). By phase: −14% table exploration, −28% column exploration, −37% partial queries, −17% full queries.
   - Agent phases are metadata exploration → statistics → partial queries → full queries, and they interleave.
7. **Gaps:** this is a vision paper; most mechanisms are not built or evaluated. The redundancy measured is *within a problem across attempts*, not across different questions on the same database. LLM-side tokens and reasoning are not broken down. **This is the most direct anchor for the project**, since it uses the same stack.

#### A2. AgentSM: Semantic Memory for Agentic Text-to-SQL
Biswal, Lei, Qin, Li, Narayanaswamy, Kraska. arXiv [2601.15709](https://arxiv.org/abs/2601.15709) (Jan 2026).

1. **Reused:** exploration, execution and validation trajectories from prior or synthetic runs on the same database; frequently co-occurring tool sequences.
2. **Mechanism:**
   - *Offline*: an LLM generates synthetic questions per database, and an agent answers them to collect exploration traces. Correctness is not graded.
   - Steps are tagged as exploration, execution or validation with regexes. Traces are stored as structured markdown.
   - *Retrieval*: filter to the same database, then take the most similar question (MiniLM + FAISS).
   - *Composite tools*: frequent tool sequences within a phase are merged into one tool, which cuts LLM steps.
   - Built on smolagents, with a planner plus a schema-linking sub-agent.
3. **Scope:** 2, with a scope-1 effect from composite tools.
4. **Benchmarks:** Spider 2.0-Lite (547 questions) and Spider 2.0. No BIRD.
5. **Metrics:** execution accuracy (EX), average steps, input tokens, latency.
6. **Results:**
   - EX: 44.8% (Claude 4) vs. 28.7% for SpiderAgent.
   - Steps: 16.4 vs. 18.9. Latency: 247 s vs. 363 s.
   - Input tokens: about 300K vs. 200K, i.e. *higher*. The abstract claims 25% fewer tokens and 35% shorter trajectories, which the full text does not clearly support.
   - Ablations on 75 questions: removing trajectory memory or composite tools sharply lowers accuracy and adds steps.
   - Raw logs as memory did not help; structured markdown did.
7. **Gaps:**
   - Retrieval uses question similarity only; plan- and schema-level retrieval is left as future work.
   - Memory increases the prompt.
   - Uses closed models only (Claude); small open models are untested.
   - Ablation samples are small.
   - Does not measure how much reasoning is redundant.
   - **This is a natural scope-2 baseline**: composite tools plus trajectory memory.

#### A3. MERIT — Learning to Retrieve: Dual-Level Long-Term Memory for Text-to-SQL Agents
Wang, Kuang, Yu, Yao, He. arXiv [2606.00547](https://arxiv.org/abs/2606.00547) (v2 Oct 2026).

1. **Reused:** two kinds of memory.
   - *Episode-level*: request, trajectory, outcome, distilled insights, resolved facts and constraints.
   - *Turn-level*: a state signature mapped to an abstracted action (an SQL skeleton) and an observation snippet.
2. **Mechanism:** retrieval policies trained with RL. Turn-level selection gets dense rewards from a 7B process reward model (PRM). Selectors are LoRA-tuned Qwen3-4B.
3. **Scope:** 2, with turn-level retrieval injected mid-trajectory.
4. **Benchmarks:** BIRD-Interact-Full (in-domain), Spider2-Snow (transfer).
5. **Metrics:** success rate (phase 1 and 2), average turns, total tokens.
6. **Results (GPT-5 agent):**
   - Phase-1 success 33.0% vs. 23.3% with no memory and 29.0% for MemRL.
   - Average turns 7.84 vs. 8.93.
   - Total tokens about 100M, similar to the ablations (95–108M), so the memory gives **no large token savings**.
   - Memory built from successes only beat memory that mixed in failures (33.0 vs. 29.2).
7. **Gaps:** heavy training (PRM plus RL on B200s). Proprietary backbone. Token cost is roughly flat. Turn-level memory is the closest published idea to "reuse reasoning mid-trajectory". **Note the contrast**: ReasoningBank (C2) finds failure memory *helps*, while MERIT finds it *hurts*.

#### A4. From Test-Time Scaling to Reusable Memory: Measuring Crystallization in Text-to-SQL
Wang, Qi, Hou, Che, Wen. arXiv [2608.07213](https://arxiv.org/abs/2608.07213) (Aug 2026).

1. **Reused:** verified corrected SQL from execution-guided repair episodes, stored in a per-database "card" bank.
2. **Mechanism:**
   - Repair with K=3 attempts, with database probing between attempts.
   - A card is stored only if verification passes (on the benchmark, a gold-execution match).
   - Retrieval: top-k same-database cards by question embedding (Qwen3-Embedding-0.6B).
   - The paper separates three effects: replay, cross-question retention and held-out same-database transfer.
3. **Scope:** 2 (same database over time).
4. **Benchmarks:** BIRD dev (1,534 questions, 11 databases, per-database 70/30 split, 3 seeds); Spider dev as a preliminary check.
5. **Metrics:** held-out first-attempt EX; "crystallization ratio" (the share of on-demand-repair headroom captured); prompt tokens; bank-building cost.
6. **Results (Qwen3.5-27B):**
   - Held-out EX 62.0% → 66.4% (+4.34 pp), capturing 44.4% of the repair headroom.
   - Replay accuracy 96%; cross-question retention 56%.
   - Same-database cards beat other-database cards by 6.7 pp. Deliberately mispairing questions and SQL keeps most of the gain, so the gain comes from **database-specific content**.
   - Verified storage beats unverified by 4.85 pp; an unverified bank does worse than no memory.
   - Richer formats (traces, diffs, summaries) gave no supported gain.
   - Cost: about 600 extra prompt tokens per query. Building the bank costs about 6M tokens and pays for itself after roughly 7.5–9.9K queries.
7. **Gaps:**
   - The solver is single-shot, not agentic, so it does not measure savings in agent steps or reasoning.
   - Verification relies on gold results.
   - **It is the best evidence that same-database knowledge drives reuse on BIRD**, and it directly motivates measuring how redundant agent reasoning is per database.

#### A5. Continual Learning of Domain Knowledge from Human Feedback in Text-to-SQL
Cook, Patel, Vellaichamy, Sehwag, Rahimi, Zeng, Ganesh. arXiv [2511.10674](https://arxiv.org/abs/2511.10674). Listed on the NeurIPS 2025 virtual site, probably as a workshop paper.

1. **Reused:** natural-language feedback distilled into memory at four levels: question-SQL pairs, tacit knowledge, subtask SQL snippets, and database facts.
2. **Mechanism:** an agent with retrieval over structured memory. The "Procedural Agent" chooses its own steps and memory granularity.
3. **Scope:** 2.
4. **Benchmarks:** BIRD dev. Feedback comes from an LLM human-proxy.
5. **Metrics:** EX. No per-query token or latency figures.
6. **Results (GPT-4o):** on new questions, the Procedural Agent improves from 32.4 to 51.3 EX; the non-procedural agent from 34.1 to 47.0. Development and experiments cost about $7–8K in API fees.
7. **Gaps:** about accuracy, not efficiency. Needs a feedback oracle. Memory can go stale when schemas change.

#### A6. PV-SQL: Synergizing Database Probing and Rule-based Verification for Text-to-SQL Agents
Tian, Zhang. **Findings of ACL 2026**. [ACL Anthology](https://preview.aclanthology.org/ingest-acl/2026.findings-acl.1286/), arXiv [2604.17653](https://arxiv.org/abs/2604.17653).

1. **Saved:** wasted generations from wrong value formats and missed constraints.
2. **Mechanism:** probing queries fetch concrete records (formats, column semantics). A rule-based checklist of checkable conditions then drives SQL refinement.
3. **Scope:** 1.
4. **Benchmarks:** BIRD.
5. **Metrics:** EX, valid efficiency score (VES), tokens.
6. **Results:** +5% EX and +20.8% VES over the strongest baseline, *using fewer tokens* (abstract).
7. **Gaps:** probes are recomputed for every question. **Caching probe results across questions is an obvious scope-2 extension.**

#### A7. SafeQL: Search-based Refinement for Safe and Efficient LLM-based Text-to-SQL
Lee, Kim. arXiv [2608.09260](https://arxiv.org/abs/2608.09260).

1. **Saved:** full SQL regeneration after an error.
2. **Mechanism:** the DBMS acts as an active participant. Using its feedback, the system searches over a "safe query space" and repairs only the faulty fragments.
3. **Scope:** 1, tool-side.
4. **Benchmarks:** BIRD, Spider.
5. **Metrics:** EX and efficiency. No specific numbers in the abstract.
6. **Results:** claims significant gains in accuracy and efficiency over regeneration-based repair.
7. **Gaps:** this is a **database-layer repair mechanism**, close to our "early validation and error-repair hints" idea. It has not been tested inside a ReAct agent loop.

#### A8. ErrorLLM: Modeling SQL Errors for Text-to-SQL Refinement
Hong et al. arXiv [2603.03742](https://arxiv.org/abs/2603.03742).

1. **Saved:** blind self-correction iterations.
2. **Mechanism:** static detection of execution failures and surface mismatches, plus learned "error tokens" for semantic errors. The detected errors guide refinement.
3. **Scope:** 1.
4. **Benchmarks:** not named in the abstract.
5. **Metrics:** detection F1.
6. **Results:** no numbers in the abstract.
7. **Gaps:** needs fine-tuning. Useful as related work for an early-validation hint tool.

#### A9. SDE-SQL: Self-Driven Exploration with SQL Probes
Xie, Dai, Jiang. arXiv [2506.07245](https://arxiv.org/abs/2506.07245).

1. **Spent:** extra probe queries to explore the database during inference.
2. **Mechanism:** zero-shot iterative probing.
3. **Scope:** 1.
4. **Benchmarks:** BIRD.
5. **Metrics:** EX.
6. **Results:** +8.02% relative EX with Qwen2.5-72B.
7. **Gaps:** probing is redone per question, which illustrates the cross-question redundancy we want to measure.

#### A10. ReFoRCE: A Text-to-SQL Agent with Self-Refinement, Consensus Enforcement, and Column Exploration
Deng, Ramachandran, Xu, Hu, Yao, Datta, Zhang. arXiv [2502.00675](https://arxiv.org/abs/2502.00675).

1. **Saved:** schema tokens through database compression.
2. **Mechanism:** table-pattern grouping, self-refinement, majority-vote consensus, and column exploration for ambiguous cases.
3. **Scope:** 1.
4. **Benchmarks:** Spider 2.0-Snow and Spider 2.0-Lite.
5. **Metrics:** score only.
6. **Results:** 35.83 (Snow) and 36.56 (Lite), state of the art at the time.
7. **Gaps:** cost is not reported, and consensus multiplies LLM calls.

#### A11. PExA: Parallel Exploration Agent for Complex Text-to-SQL
Parekh et al. **ACL 2026 (short)**. [ACL Anthology](https://aclanthology.org/2026.acl-short.48/), arXiv [2604.22934](https://arxiv.org/abs/2604.22934).

1. **Saved:** wall-clock time, by running simple "test-case" SQL queries in parallel.
2. **Mechanism:** a test-coverage framing. The question is decomposed into atomic SQL test cases that run in parallel, and the final SQL is grounded on their results.
3. **Scope:** 1 (batching and parallel tool calls).
4. **Benchmarks:** Spider 2.0.
5. **Metrics:** EX. The abstract gives no latency numbers.
6. **Results:** 70.2% EX on Spider 2.0.
7. **Gaps:** efficiency is the motivation but is not quantified in the abstract. Test-case results could be cached across questions.

#### A12. Agentic NL2SQL to Reduce Computational Costs (Datalake Agent)
Jehle, Purucker, Hutter. arXiv [2510.14808](https://arxiv.org/abs/2510.14808). Listed on the NeurIPS 2025 virtual site, probably a workshop paper.

1. **Saved:** metadata and schema tokens in the prompt.
2. **Mechanism:** an interactive loop where the LLM requests only the metadata it needs.
3. **Scope:** 1.
4. **Benchmarks:** 100 table-QA tasks over 23 databases.
5. **Metrics:** tokens, cost.
6. **Results:** up to 87% fewer tokens at competitive accuracy.
7. **Gaps:** a small benchmark. The trade-off between lazy schema loading and more agent steps is not characterized.

#### A13. TableCache: Primary-Foreign-Key-Guided KV Cache Precomputation for Low-Latency Text-to-SQL
Su et al. arXiv [2601.08743](https://arxiv.org/abs/2601.08743).

1. **Reused:** precomputed KV caches for each table's schema.
2. **Mechanism:**
   - KV caches are computed offline per table and keep PK-FK relationships.
   - A Table Trie handles lookup; query reranking raises the hit rate.
   - Cache loading is pipelined with inference.
   - Fixes vLLM/SGLang's redundant prefix copies when the same tables appear in a different order.
3. **Scope:** 2 (cross-question KV reuse of schema).
4. **Benchmarks:** not named in the abstract.
5. **Metrics:** time to first token (TTFT), accuracy.
6. **Results:** up to 3.62× faster TTFT with negligible accuracy loss.
7. **Gaps:** targets prefill of single-shot prompts, not multi-step agents. **Directly relevant to vLLM prefix caching** on our stack.

#### A14. Agentar-Scale-SQL: Orchestrated Test-Time Scaling
Wang et al. arXiv [2509.24403](https://arxiv.org/abs/2509.24403).

- An accuracy-first counterpoint: RL-enhanced reasoning plus iterative refinement plus parallel candidates with tournament selection.
- 81.67% EX on the BIRD test set (leaderboard #1). Cost is not reported.
- Shows how expensive top BIRD systems are, which motivates the efficiency question.

#### A15. Knowing When to Stop: Predicting Execution-Consistency Convergence in Text-to-SQL
Anavi et al. arXiv [2607.03991](https://arxiv.org/abs/2607.03991).

1. **Saved:** extra self-consistency runs.
2. **Mechanism:** small 1-D models read the running consistency trajectory and predict convergence, which allows early stopping.
3. **Scope:** 1 (early stopping).
4. **Benchmarks:** BIRD plus two production datasets.
5. **Metrics:** sample savings (no numbers in the abstract).
6. **Results:** stopping adapts to how quickly consistency converges.
7. **Gaps:** applies to repeated runs, not ReAct steps, but the idea transfers to "stop exploring".

#### A16. Are These Modules Worth Their Cost? A Paradigm-Level Accuracy-Cost Analysis of In-Context-Learning Text-to-SQL
Lin et al. arXiv [2608.28432](https://arxiv.org/abs/2608.28432).

- Builds 17 paradigm configurations from 5 modules × 4 backbones, with token accounting split into input and output.
- Key finding: **execution-feedback refinement is the only module that helps on every backbone at consistently low cost**.
- Input tokens are driven by pipeline structure; output tokens by the backbone.
- A methodology template for cost-aware ablations. It covers pipelines, not agents.

#### A17. Enterprise Text-to-SQL: Are Agents Ready to Scale?
Akbaş, Nehrozoğlu, Karagoz, Tatbul. **VLDB 2026 Workshop (NOVAS)**. [PDF](https://www.vldb.org/2026/Workshops/VLDB-Workshops-2026/NOVAS/NOVAS26_15.pdf)

- Compares FewShot, DAIL-SQL, DIN-SQL and MAC-SQL on Spider, BIRD and BEAVER using **Qwen2.5-Coder-32B (Ollama)** and GPT-5-mini.
- Metrics: EX, tokens, latency, GPU energy (joules), dollar cost, prompt-cache miss rate.
- Less agentic methods sit on the efficiency frontier. On BIRD, MAC-SQL reaches 53.5% vs. 50.7% for DAIL-SQL. MAC-SQL latency reaches 176 s per query on BEAVER.
- **A good model for the measurement methodology** (energy plus tokens plus latency) on a similar open model.

#### A18. Rethinking Agentic Workflows: Evaluating Inference-Based Test-Time Scaling Strategies in Text2SQL Tasks
Guo, Patel, Ono, He, Ren. arXiv [2510.10885](https://arxiv.org/abs/2510.10885).

- Six lightweight scaling strategies × 4 LLMs on BIRD Mini-Dev, measuring accuracy, latency and tokens.
- Divide-and-conquer prompting and few-shot examples help; adding workflow steps has mixed effects.

#### A19. Both Ends Count! Just How Good are LLM Agents at "Text-to-Big SQL"?
Eizaguirre, Tissen, Sánchez-Artigas. arXiv [2602.21480](https://arxiv.org/abs/2602.21480); has an ACM DOI.

- Argues that text-to-SQL metrics should include execution cost and latency at data scale, not just the LLM side.
- Example: GPT-4o is about 7% less accurate than the newest models but up to 12× faster end to end.
- **Relevant if we report DuckDB execution time alongside LLM time.**

### B. Benchmarks (text-to-SQL and data agents)

| Benchmark | Ref | What it is | Efficiency metric? |
|---|---|---|---|
| **BIRD** | Li et al., NeurIPS 2023 D&B ([page](https://neurips.cc/virtual/2023/poster/73529)) | 12.7K+ question/SQL pairs over 95 databases; dev = 1,534 questions over 11 databases | **VES** (valid efficiency score) measures *SQL execution* efficiency, not agent cost |
| **Spider 2.0** (-Lite, -Snow) | Lei et al., **ICLR 2025 Oral**, [2411.07763](https://arxiv.org/abs/2411.07763) | 632 enterprise workflow tasks (BigQuery, Snowflake, 1000+ columns); an o1-preview agent solved 21.3% | None built in; papers report steps and tokens ad hoc |
| **BIRD-Interact** | Huo et al., **ICLR 2026 Oral**, [2510.05318](https://arxiv.org/abs/2510.05318) | Interactive, with a user simulator; c-Interact and a-Interact modes; Full (600 tasks) and Lite (300) | Success rate; MERIT adds turns; GPT-5 scores 8.67% (c) and 17% (a) |
| **DAB (Data Agent Benchmark)** | Ma, Shankar, … Parameswaran, arXiv [2603.20576](https://arxiv.org/abs/2603.20576) | 104 queries, 17 datasets, 4 DBMSes, heterogeneous and multi-source; best agent 57% pass@1 | pass@1 only (per abstract) |
| **BEAVER** | used in A17 | Enterprise data warehouses, 621 queries | — |

**How efficiency is usually measured in this area:** there is no standard. Papers report a mix of:
- average agent steps, turns or trajectory length (AgentSM, MERIT, ReasoningBank, AWM);
- input/output tokens per query (AgentSM, A16, A17, Datalake);
- end-to-end latency per query and TTFT (AgentSM, A17, TableCache);
- dollar cost (APC, A17) and GPU energy (A17);
- number of SQL queries issued (CIDR'26);
- for repair or self-consistency: number of samples (A15).

BIRD's VES measures the speed of the *generated SQL*, not the agent's reasoning cost. The survey *Toward Efficient Agents* (below) recommends two framings: Pareto curves, or effectiveness at a fixed budget vs. cost at fixed effectiveness.

### C. General agent memory and reuse (scope 2)

#### C1. Agentic Plan Caching (APC): Test-Time Memory for Fast and Cost-Efficient LLM Agents
Zhang, Wornow, Wan, Olukotun. **NeurIPS 2025** ([poster](https://neurips.cc/virtual/2025/poster/116166)); arXiv [2506.14852](https://arxiv.org/abs/2506.14852).

1. **Reused:** plan templates from earlier runs.
2. **Mechanism:**
   - GPT-4o-mini extracts an intent keyword (e.g., "mean calculation") as the cache key, using exact dictionary matching.
   - On a hit, a small LM adapts the stored template to the new task; on a miss, the large planner runs and the cache is filled.
   - Uses a plan-act setup (GPT-4o planner, Llama-3.1-8B actor).
3. **Scope:** 2.
4. **Benchmarks:** FinanceBench, QASPER, TabMWP, AIME 24/25, GAIA.
5. **Metrics:** cost ($), latency, accuracy, hit rate.
6. **Results:**
   - 50.3% lower cost and 27.3% lower latency on average, keeping 96.6% of the accuracy of the accuracy-optimal setup.
   - GAIA cost: $69 → $16.
   - Hit rate about 46% on FinanceBench. Fuzzy matching raises hits but lowers accuracy.
7. **Gaps:** cold start; heterogeneous tasks rarely hit; needs a plan-act split. **A clean scope-2 baseline that is easy to re-implement** for a ReAct text-to-SQL agent (key = intent plus database).

#### C2. ReasoningBank: Scaling Agent Self-Evolving with Reasoning Memory
Ouyang et al. (Google Cloud AI Research / UIUC). **ICLR 2026**; arXiv [2509.25140](https://arxiv.org/abs/2509.25140).

1. **Reused:** reasoning strategies distilled from successes *and* failures, with outcomes self-judged by an LLM.
2. **Mechanism:** retrieve relevant strategy items, act, judge the outcome, distill new items, and add them to memory. MaTTS uses extra test-time compute to produce contrasting experiences.
3. **Scope:** 2.
4. **Benchmarks:** WebArena, Mind2Web, SWE-Bench-Verified.
5. **Metrics:** success rate and average steps.
6. **Results:**
   - +4.6 to +8.3 SR points on WebArena.
   - Up to 1.4 fewer steps on WebArena and 2.8 fewer on SWE-bench (up to about 16% fewer steps).
   - Adding failures helped ReasoningBank (46.5 → 49.7) but hurt AWM.
   - Judge accuracy between 70% and 90% made little difference.
7. **Gaps:** not evaluated on text-to-SQL. Failure memory conflicts with MERIT's finding. Tokens are not reported.

#### C3. Agent Workflow Memory (AWM)
Wang, Mao, Fried, Neubig. arXiv [2409.07429](https://arxiv.org/abs/2409.07429).

1. **Reused:** recurring sub-routines ("workflows") induced from trajectories.
2. **Mechanism:** induce workflows offline or online and add them to the prompt.
3. **Scope:** 2.
4. **Benchmarks:** Mind2Web and WebArena.
5. **Metrics:** success rate and steps.
6. **Results:** +24.6% relative SR on Mind2Web and +51.1% on WebArena, with fewer steps on successful WebArena tasks.
7. **Gaps:** learns from successes only; web domain only. **A standard memory baseline used by ReasoningBank.**

#### C4. Buffer of Thoughts (BoT)
Yang, Yu, Zhang, Cao, Xu, Zhang, Gonzalez, Cui. **NeurIPS 2024 Spotlight**; arXiv [2406.04271](https://arxiv.org/abs/2406.04271).

1. **Reused:** high-level "thought-templates" kept in a meta-buffer.
2. **Mechanism:** retrieve a template, instantiate it for the problem, and have a buffer manager update the store.
3. **Scope:** 2.
4. **Benchmarks:** 10 reasoning tasks (Game of 24, Geometric Shapes, Checkmate-in-One, …).
5. **Metrics:** accuracy; cost relative to Tree-of-Thoughts and Graph-of-Thoughts.
6. **Results:** about 12% of the cost of multi-query methods, with large accuracy gains.
7. **Gaps:** single-turn reasoning, not tool-using agents.

#### C5. Agentic Context Engineering (ACE)
Zhang, Hu, … Olukotun. **ICLR 2026**; arXiv [2510.04618](https://arxiv.org/abs/2510.04618).

1. **Reused:** an evolving "playbook" context.
2. **Mechanism:** generate → reflect → curate, with incremental delta updates to avoid "context collapse".
3. **Scope:** 2.
4. **Benchmarks:** AppWorld and a finance benchmark.
5. **Metrics:** accuracy; adaptation latency and rollout cost.
6. **Results:** +10.6% on agents and +8.6% on finance; matches the top AppWorld agent using a smaller open model.
7. **Gaps:** the playbook grows, so prompt tokens increase.

#### C6. Optimizing Agentic Workflows using Meta-tools (AWO)
Abuzakuk, Kermarrec, Sharma, Veski, de Vos. arXiv [2601.22037](https://arxiv.org/abs/2601.22037).

1. **Saved:** LLM calls for recurring tool sequences.
2. **Mechanism:** mine traces for frequent tool-call sequences and compile them into deterministic "meta-tools".
3. **Scope:** 2 (reduces scope-1 LLM calls).
4. **Benchmarks:** two agent benchmarks (not named in the abstract).
5. **Metrics:** LLM calls, success rate.
6. **Results:** up to 11.9% fewer LLM calls and +4.2 pp success.
7. **Gaps:** close to AgentSM's composite tools. **This maps directly onto "skip LLM calls for deterministic steps"**, e.g., always running `list_tables → describe(table) → sample(table)` together.

#### C7. vCache: Verified Semantic Prompt Caching
Schroeder, Desai, Cuadron, Chu, Liu, Zhao, Krusche, Kemper, Zaharia, Gonzalez. **ICLR 2026**; arXiv [2502.03771](https://arxiv.org/abs/2502.03771).

- Learns a similarity threshold per cache entry online, with a user-set bound on the error rate.
- Up to 12.5× higher hit rate and 26× lower error rate than static-threshold caches.
- **A principled way to gate semantic answer or SQL caching** so we do not return wrong cached SQL.

#### C8. Semantic Caching for OLAP via LLM-Based Query Canonicalization
Bindschaedler. arXiv [2602.19811](https://arxiv.org/abs/2602.19811) (extends a DOLAP 2026 short paper).

- Maps both natural language and SQL to an "OLAP Intent Signature" (measures, groupings, filters, time). Exact match plus roll-up and filter-down derivations.
- 82% hit rate (vs. 28% text-keyed, 56% AST-keyed) with zero false hits on TPC-DS, SSB and NYC TLC (1,395 queries).
- **A good design for a tool-side result cache keyed on canonical intent.**

#### C9. Evaluating Temporal Semantic Caching and Workflow Optimization in Agentic Plan-Execute Pipelines
Merchant et al. (IBM). arXiv [2605.20630](https://arxiv.org/abs/2605.20630).

- MCP tool-discovery caching plus dependency-aware parallel plan steps: 1.67× speedup, about 40% lower median latency.
- Temporal semantic cache: median 30.6× speedup on hits.
- Shows that pure semantic caching fails on queries with many parameters, a caution for caching SQL answers.

### D. Within-question efficiency (scope 1), general agents

#### D1. The Complexity Trap: Simple Observation Masking Is as Efficient as LLM Summarization for Agent Context Management
Lindenbauer, Slinko, Felder, Bogomolov, Zharov. arXiv [2508.21433](https://arxiv.org/abs/2508.21433). Listed on the NeurIPS 2025 virtual site, probably a workshop paper.

- Compares *observation masking* (dropping old tool outputs) with LLM summarization.
- On SWE-bench Verified with SWE-agent: masking roughly halves cost and matches summarization's solve rate. A hybrid saves a further 7–11%.
- **The strongest cheap scope-1 baseline for context compaction.** On BIRD, old `SELECT … LIMIT` result tables are natural candidates for masking.

#### D2. ACON: Optimizing Context Compression for Long-horizon LLM Agents
Kang et al. (Microsoft). arXiv [2510.00615](https://arxiv.org/abs/2510.00615). Has an ICML 2026 / PMLR v306 listing.

- Compression guidelines in natural language are optimized from failure analysis, then distilled into a small compressor.
- AppWorld, OfficeBench, multi-objective QA: 26–54% lower peak tokens, keeping or improving success. Small models gain up to 46%.

#### D3. The Danger of Overthinking: Examining the Reasoning-Action Dilemma in Agentic Tasks
Cuadron, Li, … Stoica, Klimovic, Neubig, Gonzalez. arXiv [2502.08235](https://arxiv.org/abs/2502.08235).

- 4,018 SWE-bench Verified trajectories; three failure patterns: analysis paralysis, rogue actions, premature disengagement.
- Choosing the run with the lower overthinking score gives about 30% better performance and 43% lower cost.
- Relevant if we try a reasoning model; less so for Qwen2.5-Coder-7B, which is not a reasoning model.

#### D4. Brief Is Better: Non-Monotonic Chain-of-Thought Budget Effects in Function-Calling Language Agents
Qi. arXiv [2604.02155](https://arxiv.org/abs/2604.02155).

- On BFCL v3 with Qwen2.5-1.5B: 32-token CoT raises accuracy from 44% to 64%, while 256-token CoT drops it to 25%.
- A structured "Function: …/Key args: …" template matches 32-token CoT with no hallucinated functions.
- **Suggests capping the "Thought:" length in ReAct for small Qwen models.**

#### D5. Budget-Aware Value Tree Search for LLM Agents (BAVT)
Li, Deng, Li, Li. arXiv [2603.12634](https://arxiv.org/abs/2603.12634).

- Budget-conditioned node selection plus a residual value predictor that prunes redundant tool calls.
- At low budget it beats parallel-sampling baselines that use 4× the resources.
- Tested on multi-hop QA.

#### D6. Continuum: Efficient and Robust Multi-Turn LLM Agent Scheduling with KV Cache Time-to-Live
Li, He, Mang, Zhang, Mao, Chen, Zhou, Zhang, Cheung, Gonzalez, Stoica. arXiv [2511.02230](https://arxiv.org/abs/2511.02230).

- Pins an agent's KV cache in GPU memory for a time-to-live across tool calls, plus program-level FCFS scheduling.
- SWE-Bench, BFCL, OpenHands on Llama-3.1-8B/70B and others: more than 8× better average job completion time.
- **Built for vLLM-style engines.** In our setting DuckDB calls are short, so the value of KV TTL is an empirical question.

#### D7. Don't Break the Cache: An Evaluation of Prompt Caching for Long-Horizon Agentic Tasks
Lumer et al. arXiv [2601.06007](https://arxiv.org/abs/2601.06007).

- On DeepResearch Bench (500+ sessions): strategic cache-block placement cuts API cost by 41–80% and improves TTFT by 13–31%.
- Naive full-context caching can increase latency.
- Practical rules for laying out ReAct prompts so vLLM's automatic prefix caching gets hits: static content first, and dynamic tool output kept out of the cached prefix.

#### D8. LLMCompiler: An LLM Compiler for Parallel Function Calling
Kim, Moon, Tabrizi, Lee, Mahoney, Keutzer, Gholami. arXiv [2312.04511](https://arxiv.org/abs/2312.04511) (ICML 2024).

- A planner builds a DAG of tool calls; an executor runs them in parallel.
- Up to 3.7× faster, 6.7× cheaper and about 9% more accurate than ReAct.
- **The canonical baseline for batching or parallelizing tool calls.**

#### D9. Speculative execution of actions and tools

- **PASTE** — Sui et al. (Microsoft Research and others). arXiv [2603.18897](https://arxiv.org/abs/2603.18897).
  - Mines recurring tool-call patterns, speculatively runs predicted tools while the LLM is still decoding, and keeps the results isolated until confirmed.
  - Joint scheduling of tools and LLM work.
  - 43.5% lower task completion time and 1.8× lower tool latency (deep research, coding, science agents).
- **Speculative Actions** — Ye, Ahuja, Liargkovas, Lu, Kaffes, Peng. arXiv [2510.04371](https://arxiv.org/abs/2510.04371); **ICLR 2026** (oral listing on iclr.cc).
  - A fast model guesses the next action and executes it in parallel; the result is committed only if it matches the real action (lossless).
  - Up to 55% next-action accuracy and up to 20% lower latency (gaming, e-commerce, web search).
- **AOSpec** — Chen, Guo, Luk, Fan. arXiv [2608.00881](https://arxiv.org/abs/2608.00881).
  - Speculates on both actions and observations. Expected Value Decoding, forked execution for side effects, and joint action-state verification.
  - Terminal-Bench: 11.8–32.5% lower mean latency and up to 42.8% lower p99.
- **Speculate with Memory** — Li, Ye, Choubey, Zhang, Wu (Salesforce). arXiv [2607.12236](https://arxiv.org/abs/2607.12236).
  - The speculator learns online from past trajectories (transition table, episodic memory, confusion tracker).
  - 19–39% relative gains in action-prediction accuracy; up to 2.5× on observation prediction. **This bridges scope 1 and scope 2.**

**Relevance:** DuckDB queries on BIRD-sized data take milliseconds, so the latency they hide is small. Speculation matters more for *LLM* steps. Read-only SQL is side-effect-free, which makes speculative SQL safe to run, but the payoff is limited unless queries are slow.

#### D10. Toward Efficient Agents: Memory, Tool Learning, and Planning (survey)
Yang et al. arXiv [2601.14192](https://arxiv.org/abs/2601.14192).

- Organizes agent efficiency by memory, tools and planning.
- Shared principles: bound the context, reward fewer tool calls, control search.
- Recommends reporting effectiveness at a fixed budget, cost at fixed effectiveness, and Pareto frontiers.

#### D11. Helium — Efficient LLM Serving for Agentic Workflows: A Data Systems Perspective
Wadlom, Shen, Lu. arXiv [2603.16104](https://arxiv.org/abs/2603.16104).

- Treats an agentic workflow as a query plan with LLM calls as operators; proactive caching plus cache-aware scheduling.
- Up to 1.56× faster than other agent-serving systems.
- A database-style framing that fits a CS 839 project.

### E. Scope 3 (across concurrent agents). Brief only.

- **KVCOMM** — Ye et al., arXiv [2510.12872](https://arxiv.org/abs/2510.12872), NeurIPS 2025 poster. Reuses KV caches across agents whose prefixes differ, using an anchor pool of offset corrections. Over 70% reuse rate; up to 7.8× faster prefill.
- **RelayCaching** — Geng et al., arXiv [2603.13289](https://arxiv.org/abs/2603.13289), ICML 2026 listing. Reuses one agent's decode-phase KV cache in the next agent's prefill, recomputing only sparse positions. Over 80% reuse; up to 4.7× faster TTFT.
- **MemCollab** — Chang, Wu, Wu, Lin, arXiv [2603.23234](https://arxiv.org/abs/2603.23234). Shared memory across agents with *different backbones*, built by contrasting trajectories on the same task to keep model-agnostic constraints. Math and code tasks; no numbers in the abstract.
- **CIDR'26 agent-first** (A1) covers concurrent field agents, the shared agentic memory store and multi-query optimization across probes.
- **Helium** (D11) handles reuse across workflows at the serving layer.

---

## 2. Taxonomy

### Scope 1: within one question

| Category | Mechanism | Representative work | Saves |
|---|---|---|---|
| **1a. KV / prefix reuse** | Automatic prefix caching across ReAct steps; cache-aware prompt layout; KV TTL pinning across tool calls; per-table schema KV precompute | vLLM APC, Don't Break the Cache (D7), Continuum (D6), TableCache (A13) | prefill time, TTFT |
| **1b. Context compaction** | Observation masking; LLM summarization; learned compression guidelines; lazy schema/metadata loading | Complexity Trap (D1), ACON (D2), Datalake Agent (A12), ReFoRCE database compression (A10) | input tokens, peak context |
| **1c. Early validation and repair hints** | DBMS-guided partial repair; static error detection; rule-based checklists; execution-feedback refinement | SafeQL (A7), ErrorLLM (A8), PV-SQL (A6), A16 finding | wasted steps and regenerations |
| **1d. Skipping LLM calls for deterministic steps** | Composite or meta-tools; scripted exploration macros | AgentSM composite tools (A2), AWO meta-tools (C6) | LLM calls and steps |
| **1e. Batching and parallel tools** | DAG planning; parallel atomic test-case SQL | LLMCompiler (D8), PExA (A11), MCP parallel steps (C9) | wall-clock time, LLM calls |
| **1f. Reasoning-length control** | Overthinking detection; brief CoT / function-routing CoT; budget-aware search | Danger of Overthinking (D3), Brief Is Better (D4), BAVT (D5) | output tokens |
| **1g. Early stopping** | Convergence prediction for self-consistency; k-of-n completion; satisficing partial results | Knowing When to Stop (A15), CIDR'26 probes (A1) | samples, steps |
| **1h. Speculation** | Predict and pre-run the next tool or action; co-speculate observations; memory-augmented speculators | PASTE, Speculative Actions, AOSpec, Speculate with Memory (D9) | latency (tokens often *increase*) |
| **1i. Grounding from the tool side** | The database returns extra hints (related tables, value formats, why-not explanations, cost estimates) | CIDR'26 sleeper agents (A1), PV-SQL probing (A6) | exploration steps |

### Scope 2: across questions (same agent or database)

| Category | What is stored | Representative work | Key design axis |
|---|---|---|---|
| **2a. Database knowledge memory** | Schema/value facts, encodings, date ranges, join paths, verified SQL cards | Crystallization (A4), Continual Learning (A5, levels 2–3), CIDR'26 agentic memory store (A1) | per-database scoping; verification gate; staleness |
| **2b. Trajectory / workflow memory** | Full or structured trajectories; induced workflows; plan templates | AgentSM (A2), AWM (C3), APC (C1), MERIT episode-level (A3) | format (raw vs. structured); retrieval key |
| **2c. Distilled strategy memory** | Abstract strategies and insights; thought templates; playbooks | ReasoningBank (C2), BoT (C4), ACE (C5) | abstraction level; growth and curation |
| **2d. Failure memory** | Pitfalls and guardrails from failed trajectories; error-mode labels | ReasoningBank (helps), MERIT (hurts), Crystallization (labels no gain) | **contested** |
| **2e. Step-level (turn-level) memory** | State signature → SQL skeleton or action | MERIT turn-level (A3), Speculate with Memory (D9) | when to inject mid-trajectory |
| **2f. Semantic caching of answers or plans** | NL/SQL → result; intent signature → result; keyword → plan | vCache (C7), OLAP intent cache (C8), APC (C1), temporal cache (C9) | correctness guarantee vs. hit rate |
| **2g. Compiled tools from history** | Frequent tool sequences → deterministic macros | AgentSM composite tools, AWO (C6) | support threshold; generality |
| **2h. Cross-request KV reuse** | Schema/table KV caches; shared system-prompt prefix | TableCache (A13), vLLM APC | ordering sensitivity |
| **2i. Weight-level continual learning** | Fine-tuning on accumulated traces | (out of scope; Crystallization lists it as future work) | — |

---

## 3. How efficiency is measured, and which benchmarks are used

- **Benchmarks used for memory and efficiency in text-to-SQL:**
  - BIRD dev (Crystallization, Continual Learning, PV-SQL, SafeQL, CIDR'26, A15, A17, A18)
  - Spider 2.0-Lite/Snow (AgentSM, ReFoRCE, PExA, MERIT transfer)
  - BIRD-Interact (MERIT)
  - DAB (accuracy only so far)
  - BEAVER (A17)
- **Typical efficiency metrics** (no standard exists):
  - average agent steps or turns per question
  - input and output tokens per question, or total
  - end-to-end latency per question; TTFT for serving work
  - dollar cost (API) or GPU energy (local)
  - number of SQL or tool calls issued (CIDR'26 Table 1)
  - for memory: cache hit rate, bank-building cost, break-even point (Crystallization: about 7.5–9.9K queries)
- **Accuracy:** execution accuracy (EX); VES on BIRD (measures SQL execution efficiency, not agent cost); success rate on BIRD-Interact; pass@1 on DAB.
- **Common pitfalls seen in the literature:**
  - Memory methods often *raise* input tokens while lowering steps (AgentSM: 300K vs. 200K). Report both.
  - Abstract claims sometimes disagree with the tables (AgentSM). Verify any number used.
  - Splits that let a question replay its own stored answer inflate gains. Crystallization's split into replay, retention and held-out transfer is the right protocol.
  - Bank-building cost is rarely amortized explicitly.

---

## 4. Open gaps a course project could fill

1. **Where does a text-to-SQL agent's reasoning go?** No paper gives a per-phase token, step and latency breakdown for a ReAct agent on BIRD.
   - Phases: schema exploration, value probing, draft SQL, error repair, verification, final answer.
   - CIDR'26 counts SQL queries per phase for o3 traces; AgentSM tags phases with regexes but reports only totals.
   - *Contribution:* instrument Qwen2.5-Coder-7B + DuckDB and attribute prompt, completion and wall-clock time to each phase and tool.
2. **How redundant is reasoning across questions on the same database?** CIDR'26 measured redundancy *across attempts at one problem*. Crystallization measured *accuracy* transfer within a database. Nobody has measured how often different questions on the same database re-derive the same facts and sub-queries: the same `DESCRIBE`, `SELECT DISTINCT col`, join-path discovery, date-format probes, or identical sub-plans.
   - *Contribution:* a redundancy profile per BIRD database (e.g., the share of tool calls or SQL sub-plans already seen on that database), plus an upper bound on achievable savings.
3. **Combining scope 1 and scope 2.** Papers evaluate memory (AgentSM, MERIT, ReasoningBank, APC) or within-question tricks (masking, prefix caching, composite tools), never both together. Open questions:
   - Does memory make compaction safer?
   - Does a warm database-knowledge cache remove most exploration steps, so prefix caching matters less?
   - Do the savings add up, overlap, or interfere?
4. **Tool-side mechanisms for an unmodified agent.** Most memory work changes the agent's prompt or policy. CIDR'26 proposes database-side support (probe caching, sleeper-agent grounding, an agentic memory store) but does not evaluate it. A DuckDB middleware or MCP layer could add:
   - (a) memoization of exploration queries per database, keyed on canonicalized SQL (as in C8);
   - (b) attaching cached grounding to tool results (value formats, join hints, "these columns were useful for similar questions");
   - (c) pre-execution validation (binder errors, empty-result explanations, suggested fixes, as in SafeQL and ErrorLLM);
   - (d) answer or SQL caching gated by verification (vCache-style bounds);
   - (e) composite tools mined from logs (AWO, AgentSM).

   Measure how much of the gain from agent-side memory you get with zero agent changes.
5. **Small open models.** Nearly all memory results use GPT-5, Claude or GPT-4o (MERIT, AgentSM, ReasoningBank, A5). Crystallization uses Qwen3.5 but not as an agent. Behaviour with a 7B coder model in a ReAct loop is largely untested; A17 and D4 suggest small models are sensitive to context length and CoT length.
6. **Verification-gated memory without gold labels.** Crystallization shows unverified memory can hurt. Cheap verifiers for deployment (execution consistency, self-judgment as in ReasoningBank, result-shape checks) are not well studied for text-to-SQL.
7. **Failure memory for SQL.** The evidence conflicts (ReasoningBank helps, MERIT hurts). Error memory specific to a database ("column X is TEXT dates in MM/DD/YYYY") may behave differently from generic failure strategies.

---

## 5. Recommended baselines

All are cheap enough for a course project on Qwen2.5-Coder-7B + vLLM + DuckDB/BIRD.

1. **Vanilla ReAct agent with vLLM automatic prefix caching on, and the prompt laid out cache-friendly** (static system prompt and schema first; per D7). This is the floor; report steps, tokens, latency and EX.
2. **Observation masking** (D1: keep the last N tool outputs and replace older ones with a placeholder). This is the strongest simple scope-1 baseline. Optionally compare an LLM-summarization variant.
3. **Agentic Plan Caching adapted to text-to-SQL** (C1): key = (database, LLM-extracted intent keyword); value = plan/SQL template; adapted by the same 7B model. This is the canonical scope-2 "skip reasoning" baseline, and it has published cost and latency numbers.
4. **Per-database verified memory** (Crystallization A4-style or AgentSM A2-style): retrieve top-k same-database cards or trajectories by question embedding. Ideally include AgentSM's composite tools as a variant, since it is the text-to-SQL-specific memory reference.
5. **ReasoningBank-style strategy memory** (C2), and/or **AWM** (C3) as the general agent-memory baseline. Also try LLMCompiler-style batching of exploration calls (D8) if scope-1 parallelism is in the plan.

**Suggested reporting:** EX together with steps, LLM calls, prompt and completion tokens, wall-clock time (split into LLM and DuckDB), memory-building cost and break-even point. Use Crystallization's protocol (replay vs. retention vs. held-out same-database transfer) for any scope-2 result, and show Pareto plots of accuracy vs. cost (per D10).

---

## 6. Reference list (all fetched and checked)

- Liu et al., *Supporting Our AI Overlords*, CIDR 2026 — https://arxiv.org/abs/2509.00997
- Biswal et al., *AgentSM*, arXiv 2601.15709 — https://arxiv.org/abs/2601.15709
- Wang et al., *MERIT / Learning to Retrieve*, arXiv 2606.00547 — https://arxiv.org/abs/2606.00547
- Wang et al., *Measuring Crystallization in Text-to-SQL*, arXiv 2608.07213 — https://arxiv.org/abs/2608.07213
- Cook et al., *Continual Learning of Domain Knowledge from Human Feedback in Text-to-SQL*, arXiv 2511.10674 — https://arxiv.org/abs/2511.10674
- Tian & Zhang, *PV-SQL*, Findings ACL 2026 — https://arxiv.org/abs/2604.17653
- Lee & Kim, *SafeQL*, arXiv 2608.09260 — https://arxiv.org/abs/2608.09260
- Hong et al., *ErrorLLM*, arXiv 2603.03742 — https://arxiv.org/abs/2603.03742
- Xie et al., *SDE-SQL*, arXiv 2506.07245 — https://arxiv.org/abs/2506.07245
- Deng et al., *ReFoRCE*, arXiv 2502.00675 — https://arxiv.org/abs/2502.00675
- Parekh et al., *PExA*, ACL 2026 short — https://aclanthology.org/2026.acl-short.48/
- Jehle et al., *Agentic NL2SQL to Reduce Computational Costs*, arXiv 2510.14808 — https://arxiv.org/abs/2510.14808
- Su et al., *TableCache*, arXiv 2601.08743 — https://arxiv.org/abs/2601.08743
- Wang et al., *Agentar-Scale-SQL*, arXiv 2509.24403 — https://arxiv.org/abs/2509.24403
- Anavi et al., *Knowing When to Stop*, arXiv 2607.03991 — https://arxiv.org/abs/2607.03991
- Lin et al., *Are These Modules Worth Their Cost?*, arXiv 2608.28432 — https://arxiv.org/abs/2608.28432
- Akbaş et al., *Enterprise Text-to-SQL: Are Agents Ready to Scale?*, VLDB 2026 NOVAS workshop — https://www.vldb.org/2026/Workshops/VLDB-Workshops-2026/NOVAS/NOVAS26_15.pdf
- Guo et al., *Rethinking Agentic Workflows (Text2SQL TTS)*, arXiv 2510.10885 — https://arxiv.org/abs/2510.10885
- Eizaguirre et al., *Text-to-Big SQL*, arXiv 2602.21480 — https://arxiv.org/abs/2602.21480
- Li et al., *BIRD*, NeurIPS 2023 — https://arxiv.org/abs/2305.03111
- Lei et al., *Spider 2.0*, ICLR 2025 — https://arxiv.org/abs/2411.07763
- Huo et al., *BIRD-Interact*, ICLR 2026 — https://arxiv.org/abs/2510.05318
- Ma et al., *DAB: Can AI Agents Answer Your Data Questions?*, arXiv 2603.20576 — https://arxiv.org/abs/2603.20576
- Zhang et al., *Agentic Plan Caching*, NeurIPS 2025 — https://arxiv.org/abs/2506.14852
- Ouyang et al., *ReasoningBank*, ICLR 2026 — https://arxiv.org/abs/2509.25140
- Wang et al., *Agent Workflow Memory*, arXiv 2409.07429 — https://arxiv.org/abs/2409.07429
- Yang et al., *Buffer of Thoughts*, NeurIPS 2024 — https://arxiv.org/abs/2406.04271
- Zhang et al., *Agentic Context Engineering*, ICLR 2026 — https://arxiv.org/abs/2510.04618
- Abuzakuk et al., *Meta-tools (AWO)*, arXiv 2601.22037 — https://arxiv.org/abs/2601.22037
- Schroeder et al., *vCache*, ICLR 2026 — https://arxiv.org/abs/2502.03771
- Bindschaedler, *Semantic Caching for OLAP*, arXiv 2602.19811 — https://arxiv.org/abs/2602.19811
- Merchant et al., *Temporal Semantic Caching in Plan-Execute Pipelines*, arXiv 2605.20630 — https://arxiv.org/abs/2605.20630
- Lindenbauer et al., *The Complexity Trap*, arXiv 2508.21433 — https://arxiv.org/abs/2508.21433
- Kang et al., *ACON*, arXiv 2510.00615 — https://arxiv.org/abs/2510.00615
- Cuadron et al., *The Danger of Overthinking*, arXiv 2502.08235 — https://arxiv.org/abs/2502.08235
- Qi, *Brief Is Better*, arXiv 2604.02155 — https://arxiv.org/abs/2604.02155
- Li et al., *BAVT*, arXiv 2603.12634 — https://arxiv.org/abs/2603.12634
- Li et al., *Continuum*, arXiv 2511.02230 — https://arxiv.org/abs/2511.02230
- Lumer et al., *Don't Break the Cache*, arXiv 2601.06007 — https://arxiv.org/abs/2601.06007
- Kim et al., *LLMCompiler*, arXiv 2312.04511 — https://arxiv.org/abs/2312.04511
- Sui et al., *PASTE*, arXiv 2603.18897 — https://arxiv.org/abs/2603.18897
- Ye et al., *Speculative Actions*, ICLR 2026 — https://arxiv.org/abs/2510.04371
- Chen et al., *AOSpec*, arXiv 2608.00881 — https://arxiv.org/abs/2608.00881
- Li et al., *Speculate with Memory*, arXiv 2607.12236 — https://arxiv.org/abs/2607.12236
- Yang et al., *Toward Efficient Agents (survey)*, arXiv 2601.14192 — https://arxiv.org/abs/2601.14192
- Wadlom et al., *Helium*, arXiv 2603.16104 — https://arxiv.org/abs/2603.16104
- Ye et al., *KVCOMM*, NeurIPS 2025 — https://arxiv.org/abs/2510.12872
- Geng et al., *RelayCaching*, arXiv 2603.13289 — https://arxiv.org/abs/2603.13289
- Chang et al., *MemCollab*, arXiv 2603.23234 — https://arxiv.org/abs/2603.23234
