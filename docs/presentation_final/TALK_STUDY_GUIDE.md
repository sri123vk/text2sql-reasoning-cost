# Final Presentation: Study Guide

**Deck:** https://claude.ai/artifact/HYHCVVEKy3SCJBYxPXuBWz (13 slides). The full speaker notes are under each slide.
**Talk length:** 15 minutes.

## 1. Timing plan

| Slides | Who | Time |
|---|---|---|
| 1 Title, 2 Recap | Srimathi | 1.5 min |
| 3–7 (Exp 1–5) | Srimathi | 5 min |
| 8–11 (Exp 6–9) | Soumyadeep | 4 min |
| 12 Takeaways | either | 1 min |
| 13 Questions | both | about 3 min |

On every experiment slide, say three things only: **why**, **what we did**, and **the one number that matters**. Don't read the table aloud.

## 2. The one-sentence story

> A database agent's cost is its *thinking*, not its SQL. We cut that thinking, and we reuse what the agent learned the way a database treats a **materialized view**: verified before it is trusted, maintained when data changes, and shared safely.

## 3. Concepts in plain English

| Term | Simple explanation |
|---|---|
| **Text-to-SQL agent** | An LLM that answers a question about a database by writing SQL. It works in a loop: think → act (list tables, describe a table, run SQL, submit) → read the result → repeat. |
| **ReAct** | The name of this think/act loop. |
| **Thought** | The free text the model writes before each action. 64% of all output tokens. |
| **Output tokens vs prompt tokens** | Writing one output token costs about 63 ms; reading one new prompt token costs about 0.35 ms. So cost is mostly *writing*. |
| **Prefix caching** | The GPU server remembers the start of the prompt it has already processed, so the same start isn't processed again. |
| **N-gram speculative decoding** | The server guesses the next few tokens by copying a matching earlier piece of text, then checks the guess in one step. The output is exactly the same (lossless) but faster. |
| **UGT (uncertainty-gated thinking)** | Before each step, a 1-token probe asks how sure the model is of its next action. Sure (≥ 0.85) means skip the thought; unsure means think. |
| **Memory** | Facts the agent found earlier on the same database (tables, joins, values), put into the cached prompt for later questions. |
| **Verified memory** | A fact is stored only if it is checked on the data. For example, a join must be a real key join. |
| **Materialized view** | A database stores the result of a query and keeps it up to date when the base data changes. Our memory is like that. |
| **Stale fact** | A remembered fact that became false after the data changed. |
| **Refresh / invalidate / flush** | After a change: update only the affected facts / delete only the affected facts / delete everything. |
| **Shared fact board** | One memory that many agents read and write at the same time. |
| **MVCC** | Multi-version concurrency control. Each reader sees one consistent snapshot, and writers create new versions. We apply it to memory (Exp 8). |
| **Work stealing** | An idle worker takes the next job from any queue instead of waiting (Exp 9). |
| **BIRD** | The standard text-to-SQL benchmark. We use its dev set, converted to DuckDB. |
| **Design vs held-out** | 98 design questions for tuning, 300 held-out questions for reporting. Nothing is tuned on held-out questions. |
| **Execution accuracy (EX)** | Correct if our query returns the same rows as the gold query. |
| **Noise floor** | Two identical runs differ on about 27 of 300 answers, because GPU math isn't perfectly deterministic. So small differences (1–2 points) are not real. |

## 4. Numbers to memorise

**Recap (midterm):**
- Within a question: **−52%** LLM time (38.3 → 18.4 s), accuracy 43.3 → 49.0%.
- Across questions: memory gives **−18%** time and about 2 fewer steps; without hints, accuracy **+7.3 points**.
- Across agents: shared board vs private memory gives **−13%** (36.9 → 32.0 s), accuracy 45.7 → 50.0%.
- The database is **0.13%** of agent time.
- **86%** of shared "does not exist" facts were false.

**Exp 1 (thinking only when needed):**
- Baseline: 37.9 s, 42.3%.
- UGT: 11.5 s, 55.3% (repeats 51.0 / 52.0%).
- No thoughts: **6.3 s (−83%)**, 50.0% (repeats 53.5 / 52.8%).
- Output tokens: 584 → 122 per question.
- Cost: $1.50 → $0.22 per 1,000 questions.

**Exp 2 (cost-aware controller):**
- Design accuracy: UGT 43.9%, full controller 48.0% at 1× data.
- The warehouse costs more than the LLM above about **34×** data size.

**Exp 4 (memory under data changes):**
- 96 changes: 21 recodes, 30 renames, 45 deletes.
- No memory: 39.8 s. Never updated: 42.5 s (worse). Refresh: **31.3 s (−21%)**.
- A refresh costs about 10 ms.

**Exp 5 (reasoning graph):**
- Graph vs memory: 51.5 / 53.0 / 53.3% vs 51.3 / 52.8 / 52.8%.
- Graph without interpretations: 55.0%. Graph alone: 44.5%.

**Exp 7 (verified sharing):**
- With verification off, **every** false fact got in (99 of 99 proposed facts admitted).
- Strict admitted 47 of 125.
- Accuracy 52–53% in all modes.
- Strict costs about +1 s per question.

## 5. Honest caveats (say them before someone asks)

1. **UGT's +13 points was partly luck.** Repeats give 51–52%. Our claim is *no accuracy loss at 70–83% less cost*.
2. **The s6 injection was random,** so few false facts touched the questions. A targeted test is next.
3. **One model (Qwen2.5-Coder-7B), one GPU (L4), one benchmark (BIRD).** Generality is future work.
4. **The graph gain is within noise.**

## 6. Likely questions and short answers

- **Why not reuse SQL results instead?** We measured it: the database is 0.13% of time. Even a perfect SQL cache saves at most 0.013 s per question.
- **How is this different from a semantic cache?** A cache reuses whole answers. We reuse verified *pieces* of reasoning and keep them correct when data changes. A semantic-cache baseline scored 48.7%.
- **Why not put the whole schema in the prompt?** We tested that as a fair baseline: 14.4 s and 47.7%. No thoughts with memory is faster (6.3 s) and more accurate. Real schemas are often too large.
- **Is speculative decoding cheating?** No. It's lossless at temperature 0: the output is identical, only faster.
- **Did you tune on the test set?** No. Thresholds and policies are tuned on the 98 design questions only.
- **What about bigger models?** Our methods cut tokens, so they save cost on any model. Testing other models is future work.
- **What happens if a remembered fact is wrong?** Verification blocks it before it enters memory. After data changes, dependency tracking refreshes it.

## 7. Blanks to fill when runs finish

| Slide | Fill in | Run folder (`results/v8/` after the push) |
|---|---|---|
| 4 (Exp 2) | Held-out accuracy and time | `controller/v8_h_*` |
| 5 (Exp 3) | Fast-path share, accuracy, time | SQL pilots (`reasonreuse_fast_sql`, `reasonreuse_sql_pilots` on VM 1) |
| 7 (Exp 5) | Graph under data changes | `graph/evo8_graph_refresh` |
| 8 (Exp 6) | Plan acceptance, steps, time, accuracy | `spec/v8_spec*` (VM 2) |
| 10 (Exp 8) | Stale reads, accuracy, time | `txn/v8_*` |
| 11 (Exp 9) | Makespan, q/min, accuracy | `scheduler/sched_*` |
| 12 | Takeaway 5 | the strongest of the above |
