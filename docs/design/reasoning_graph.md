# Semantic reasoning graph (Idea 2)

Code: `rr/reasoning_graph.py` (mechanism `reasoning_graph`). Tests: `tests/test_reasoning_graph.py`.
Offline analysis: `scripts/analysis/graph_offline.py` → `results/analysis/graph_offline/`.
Run list: `chtc/runs_v8_graph.txt`.

## 1. Motivation

- **Join path is the largest residual error class** in every configuration
  (`docs/failure_taxonomy.md` §3 item 6).
  - Key-join verification (`rr/memory_v5.py`) removed *poisoned* joins.
  - It did not help the agent *choose* a path.
- `db_memory_v5` stores verified joins as isolated lines. It never says:
  - which chain of joins connects the tables a question needs;
  - which side of a join is the key;
  - which of several verified joins between two tables was used before.
- The reasoning graph keeps the same verified facts as a typed graph, so it can:
  - **compose** them: a path A → B → C is a fact derived from several edges;
  - **detect contradictions** between them;
  - **retract selectively**: only what depends on a refuted piece.

## 2. Graph model (per database)

All of it is built from the agent's own tool results and final SQL, never from gold SQL or
BIRD evidence.

| Element | Id | Created by | Dependency keys (`rr/maintained_memory*.py` vocabulary) |
|---|---|---|---|
| table node | `t:<t>` | describe, verified join | — |
| column node | `c:<t>.<c>` | describe, DISTINCT probe | — |
| value node | `v:<t>.<c>=<val>` | DISTINCT probe | — |
| interpretation node | `i:<phrase => frag>` | InterpretiveMemory candidate | — |
| **join** edge | `join:<a.x = b.y>` | a query that returned rows + the key-join check | `col:a.x, table:a, col:b.y, table:b` (rows:a / rows:b reach it through `col:`) |
| column_of edge | `col:<t>.<c>` | describe_table | `table:t` |
| loc edge | `loc:<c>:<homes>` | binder error "no column c" + catalog lookup | `catalog` |
| value_of edge | `val:<t>.<c>=<val>` | DISTINCT probe | `col:t.c, table:t` |
| interp_of edge | `interp:<cid>` | interpretation published by the Wilson trust gate | `col:t.c, table:t` (or `catalog`) |
| contradicts edge | `contra:<n>` | a detected contradiction (§4) | — |

### Join edges: direction and cardinality

They come from the same queries as `DBMemoryV5._key_join`, and the verdict is identical
(tested):
- uniqueness of each side;
- ≥ 90% containment.

The check also records:
- `fk` → `pk`: the many side and the key side;
- `card`: `N:1` or `1:1`.

It is rendered as `join enrollment.student_id = student.student_id (many enrollment rows per
student row; student_id is a key)`. A join that returns rows but fails the check is kept as
`refuted`. It is never shown and never used in composition.

### Requires-links

An edge can require other edges. A join requires the `column_of` edges of its two columns,
when those were known first. Retraction follows these links (§4).

### Uses

`uses` counts the questions whose final SQL, ending with rows, used the edge. It ranks
alternatives ("most-used verified path").

## 3. Composed facts: candidate join paths

### (a) Composition

1. **Table relevance** comes from the question (plus the evidence, if the run uses it):
   - +3 for each question word in the table name;
   - +1 for each column whose words are all in the question, at most 2. Key-like columns
     that name another table do not count: `raceId` must not make every table relevant;
   - +2 for each listed value that appears in the question;
   - +3 for a published interpretation whose phrase is in the question. That interpretation
     edge becomes a *support* of the composed fact.
2. **Anchors** are the most relevant tables that lie in the join graph:
   - score ≥ max(`min_rel`=2, half of the best score);
   - at most `max_anchors` of them (default 2, chosen offline; 3 is supported).
3. **Search** enumerates simple paths over verified join edges between the anchors, up to
   `max_hops`=3, so bridging tables that the question never names are found. A third anchor
   is attached to the tree by its shortest, most-used path.
4. **Composed fact** = `{tables, edges, supports, deps}`:
   - id `path:<sorted edge ids>`;
   - `deps` is the union of the dependency keys of its edges and supports;
   - stored with `offered` and `used` counters.

### (b) Alternatives

Different bridging tables, and parallel keys between the same tables, give different edge
sets. They are ranked by:
1. relevance covered;
2. fewer edges;
3. more earlier uses;
4. name.

The top `max_paths` (2) are shown; the second is marked "(alternative)".

### (d) Validation

Before a candidate is shown, it is probed once on the current database:
`SELECT 1 FROM a AS g0 JOIN b AS g1 ON … JOIN c AS g2 ON … LIMIT 1`.

- **Probe returns no row.** The fact becomes `probe_failed` and is not shown. This happens
  when two key joins meet at a shared key table with disjoint values (A → K ← C).
- **Caching.** The result is cached in the composed fact until a database change touches its
  deps.
- **Limit.** At most `max_probes` (4) probes per question; the time goes to
  `record["graph"]["probe_s"]`.

## 4. Contradictions and selective retraction (c)

| Kind | Detected when | Resolution |
|---|---|---|
| `join_refuted` | a verified join fails the key check on re-check after a change | retract the join edge |
| `join_alternative` | a join between two tables that already have a verified join fails the check (the `badges.UserId = users.AccountId` vs `users.Id` case) | record only; the refuted join was never admitted |
| `interp_conflict` | two published interpretations of the same phrase with different fragments | retract the one with the lower Wilson bound |
| `column_location` | a binder error says T has no column c, the catalog agrees, and the graph has `column_of(c, T)`; or a binder error locates c in tables other than an earlier `loc` edge | retract the old edge |

### What `retract(edge)` touches

1. The edge itself, and transitively every edge that `requires` it (e.g. a join on a
   column that was renamed away).
2. The composed facts that list a retracted edge among their edges or supports.
3. Nothing else. Composed facts over other edges stay active.

The test `test_selective_retraction_on_change_and_append_only` deletes a course row:
- `enrollment.course_id` stops being contained, so the join is retracted;
- the enrollment path is retracted;
- the waitlist path survives and is only re-probed.

## 5. Maintenance under database change

`on_change(db_id, change, db)` uses `affected()` from `rr/maintained_memory.py` on each
edge's dependency keys.

| Policy | What happens |
|---|---|
| `refresh` (default) | Each affected edge is re-checked by its defining query: the key check for a join (the key-check cache of that database is cleared first), the catalog for `column_of` / `loc`, value existence for `value_of` / `interp_of` (pred with `=` / `like`). If the re-check fails, the edge is retracted with its dependents. |
| `invalidate` | Affected edges are retracted with their dependents, without a re-check. |
| `none` | Stale graph: nothing happens. Used as the evo control. |
| `flush` | Everything is dropped, including the interpretation store and the block (a cache break). |

A composed fact whose deps are touched but whose edges all survive keeps its id. Its probe
result is reset, so it is probed again before it is next shown. Every change writes one
line to `<out>/graph_log.jsonl` with:
- the affected count;
- the retracted edges and composed facts;
- the re-probe list;
- the contradictions;
- the maintenance time.

## 6. Prompt layout (cache-friendly)

- **System message, at its end.** The verified graph facts, append-only in learned order:
  - joins with key side;
  - column locations;
  - published interpretations;
  - optionally `schema` lines.

  The header is `Verified facts about this database from earlier questions …`. Retraction
  appends a `RETRACTED: disregard the earlier note '…' (reason)` tombstone, so the block of
  an earlier question is always a prefix of a later one (tested; also end-to-end with
  MockLLM). An entry that does not fit `budget_chars` is skipped, which depends only on
  earlier entries. The block is identical for all questions on a database at a given time,
  so it is a shared prefix.
- **First user message, after the question.** The candidate path(s) of §3, e.g.
  `1. student -> enrollment -> course: join on enrollment.student_id = student.student_id,
  enrollment.course_id = course.course_id [its joins were used in 3 earlier answers]`.
  These differ per question and sit after the question, which already differs.
- **Combining with other memories.** List it after `db_memory_v5` /
  `maintained_memory_v5`. To avoid showing joins twice, run the memory with
  `--memory-kinds tables,schema,values,failure` and the graph with
  `--graph-kinds join,interp`. `db_memory_v5` keeps its own `loc` facts.

## 7. Per-question record

`record["graph"]` holds:
- `offered`: the composed ids;
- `n_probes`, `probe_s`;
- `used_offered`: offered paths whose edges are all in the final SQL;
- `interp`: the summary of InterpretiveMemory;
- `events`: joins verified or refuted, contradictions, interpretations published or
  retracted.

`record["graph_block"]` holds the system block. Events also go to
`<out>/graph_log.jsonl`, and the interpretation log to `<out>/graph_interp_log.jsonl`.

## 8. Offline analysis (`scripts/analysis/graph_offline.py`)

### Replay

The script replays recorded trajectories through the mechanism, in question order per
database:
- **Inputs.** `results/v5/*` and `results/v4/*`. The `evo_*` runs are skipped: their
  databases changed during the run.
- **What is replayed.** The same observation hooks, real key checks and probes on the local
  DuckDB files. No LLM and no GPU are involved.
- **Before each question,** it records:
  - whether the gold's join edge set is **composable** from edges verified on *earlier*
    questions of that run (the upper bound of benefit);
  - whether the gold's tables are **connected** by such edges;
  - whether every gold edge passes the key check;
  - what the graph **offered** (top-1 and any offered candidate equal to the gold edge set);
  - how often the top-1 candidate differs from gold on a question the run answered correctly
    (exposure to a misleading suggestion).
- **Wrong-join errors** are counted two ways:
  - join-edge set ≠ gold, the multi-label `wrong_join` of the failure taxonomy;
  - for runs in `results/analysis/failure_taxonomy/per_question.csv`, the held-out answers
    whose primary label is `wrong_join`.

  For each, the script reports how many had a composable gold path and how many the graph
  would have suggested.
- **The `gold-learned` row** learns the gold join edges of earlier questions, key-checked,
  instead of the agent's queries. It is the bound if every earlier answer had been right.
  Gold is used only for scoring and for this bound row, never in the mechanism.

### Parameter choice

The relevance parameters (`max_anchors`=2, `min_rel`=2, the column-hit rule) were chosen on
this replay, over three runs (v5_mem_ngram, v5_baseline, v4_combo), by top-1 precision among
offered paths. They are therefore not held-out estimates.

### Outputs

The script writes these files:
- `per_question.csv`;
- `summary.csv`, with `all` and `heldout` rows per run;
- `summary.json`, with the pooled numbers;
- `SUMMARY.md`;
- `join_info_cache.json`.

The run takes under a minute on a laptop once the cache exists.

## 9. Limits

- **Relevance is lexical** (names, listed values, interpretation phrases). Questions that
  name neither table get no candidate. Questions whose words match a wrong table get a wrong
  candidate, so the prompt says "use one only if it fits the question".
- **The key check is strict on dirty foreign keys** (≥ 90% containment). Gold joins that
  fail it are never composable; the `gold_key` column counts them.
- **Composition uses only column-equality key joins.** Self-joins, non-equality joins and
  joins through subqueries are out of scope.
- **The probe shows that the path is non-empty, not that it is right.**
- **Interpretation relevance needs the interpretive trust gate to publish** (min_n = 3
  observations). On short streams it rarely fires.

## 10. Registration (not yet applied; shared files)

`rr/mechanisms.py`, in `build_mechanisms`:
```python
        elif n == "reasoning_graph":
            from .reasoning_graph import build as build_graph
            mechs.append(build_graph(out_dir, args))
```

`scripts/run_agent.py`, in the argument parser:
```python
    p.add_argument("--graph-budget-chars", type=int, default=3000)
    p.add_argument("--graph-kinds", default="join,loc,interp", help="reasoning_graph: block kinds (join,loc,interp,schema)")
    p.add_argument("--graph-max-paths", type=int, default=2, help="reasoning_graph: candidate paths shown (0 = block only)")
    p.add_argument("--graph-max-hops", type=int, default=3)
    p.add_argument("--graph-no-probe", action="store_true")
    p.add_argument("--graph-policy", default=None, choices=["none", "flush", "invalidate", "refresh"],
                   help="reasoning_graph maintenance policy (default: --maintain-policy)")
    p.add_argument("--graph-no-interp", action="store_true")
    p.add_argument("--graph-load-dir", default=None)
```
