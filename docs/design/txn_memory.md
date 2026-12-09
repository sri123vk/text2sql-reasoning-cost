# Transactional Reasoning Memory: Consistency Semantics for Shared Agent Memory under Concurrent Database Change

Code: `rr/txn_memory.py`. Runner: `scripts/run_concurrent_txn.py`. Change streams: `scripts/make_concurrent_change_stream.py`. Tests: `tests/test_txn_memory.py`. Runs: `chtc/runs_v8_txn.txt`.
Theory: `docs/research/theory.md` R1 (no stale fact under announced changes) and R4 (consistency of the shared board, commit-time validation). Agenda: T1 (maintained views) and T3 (concurrency control) in `docs/research/master_agenda.md`.

## 1. Problem

Until now, changes were applied *between* questions (`run_agent.py --change-stream`), and the shared board (`rr/shared_board.py`) was never invalidated. With 8 concurrent agents per database and changes landing *during* reasoning, there is a window that neither design covers:

1. An agent reads a fact at question start.
2. A change lands while the agent is still reasoning.
3. The agent's final SQL then runs on a database that no longer matches the fact.

Maintenance between questions (R1) does not close this window. The maintenance is correct, but the in-flight agent already holds the old fact. Freshness only at admission (the board's verification) does not close it either.

This design treats the reasoning memory as a database-managed object. Each mechanism below has a classical counterpart (Section 2). The design guarantees:

> **Invariant.** Every factual memory item an agent consumed is valid for the database version against which its final SQL executes.

The invariant is checked in the tests and measured per question in runs.

## 2. The DB analogy

| Database mechanism | Here | Where |
|---|---|---|
| Versioned database, commit timestamps | Database version v = state after the first v changes of the stream. A change commits as version v+1 inside the coordinator's commit lock. | `VersionCoordinator.apply` |
| MVCC tuple versions (xmin/xmax) | Each fact version carries `[begin, end)` in database versions. `end=None` means it is live. | `TxnMemory._add` |
| Snapshot isolation | An agent pins version s at question start. All its SQL in that attempt reads s, and its memory block shows the fact versions visible at s. | `SnapshotBackend.begin`, `TxnMemory.task_context` |
| Read committed | Every statement reads the newest version. This is a live database, as in the unversioned baselines. | `SnapshotBackend(isolation="read_committed")` |
| Transaction-private write set | Facts an agent learns are staged per thread. | `TxnMemory._store` (thread-local) |
| Atomic commit of a write set | Staged facts are verified against s, then published under the commit lock with `begin = s`. They are never visible to agents on older snapshots. | `TxnMemory._publish_stage`, `publish` |
| Change data capture, incremental view maintenance | The applier's commit calls `on_version(v, change, backend_at_v)` with the change's touched dependency keys. Affected live versions end (invalidate), or get a successor version computed from the defining query (refresh). This runs in the same critical section as the version bump. | `TxnMemory.on_version` |
| Bitemporal data (valid time vs. transaction time) | `[begin, end)` is valid time. The publication sequence number is transaction time. A reader at s sees the versions valid at s that were published before its question started, so its block is fixed for the question. | `seq`, `state["txn_read"]` |
| OCC validation phase (Kung & Robinson 1981) | `--submit-at head`: at submit, the read set (consumed facts, or only their lineage) is validated against the head. Policies: ignore, restart (abort and retry), reverify (repair and continue). | `TxnSession.wrap_tool` |
| Vacuum, low watermark | Snapshot files that no agent pins and that are not the head are deleted. | `VersionCoordinator._vacuum` |
| Late commit after concurrent updates | A fact verified at s but published when the head is h > s is replayed against the change log (s, h]. If a change in that range touched its keys, the version ends there. Under refresh, a catch-up version is computed at h. | `TxnMemory.publish` |

## 3. Semantics

### Versions and visibility
- Database versions are 0, 1, 2, … per database. Version 0 is the original file.
- Fact version f of fact id F has `begin(f) ≤ end(f)`, and the versions of one F never overlap.
- A reader pinned at s, whose question started at publication sequence q, sees:

  V(s, q) = { f : begin(f) ≤ s < end(f), seq(f) ≤ q }.

- The block shown to the agent is V(s, q) in slot order. A fact id keeps its slot, its first publication sequence, across versions, so a refresh replaces a fact in place (Section 6). The `grouped` layout orders by kind first, so catalog-level facts come before value lists.
- In code, the block is built once in `task_context`, which fixes q.

### Publication (admission)
1. An agent pinned at s stages a fact through the unchanged admission code of `maintained_memory_v5` (rich schema facts, key-join filter, column-location facts).
2. After each step, every staged fact is verified on snapshot s by the oracle (Section 5). Verification can be turned off (`--verify off`), e.g. for the false-fact experiments.
3. The fact is then published under the commit lock with `begin = s`. `end` is set to the first version u in (s, head] whose change touches the fact's dependency keys (`fact_deps_v5`, `affected_v5`), or `None` if there is none.
4. A version of the same id that already covers s is a duplicate (counted in `hits_written`).
5. With `--extend-back`, `begin` becomes the last version ≤ s at which a change touched the keys (0 if none). This uses the same soundness argument as R1. The default is `begin = s`, as the task specifies.

### CDC maintenance (inside the commit of version v)
For each live version whose keys the change touches:

| Policy | Action |
|---|---|
| `invalidate` | `end = v` |
| `refresh` | Re-run the defining query on version v. If it returns nothing, the version ends. If the text is the same (`_same`), the version **stays open**, so no new version and no prefix change. Otherwise `end = v` and a successor `[v, ∞)` takes the same slot. |
| `flush` | End everything. |
| `none` | Never end anything. This is the negative control: a versioned store without CDC. |

Delta-level sparing (`_delta_spared`, theory R1 Corollary 1a) is inherited and applies when `delta=True`.

### Why the commit lock spans "apply, maintain, bump"
- An agent pins the head under the same lock.
- So no agent can pin v+1 before the memory has ended or refreshed every version that change v+1 falsifies.
- Without this, an agent could pin v+1 and read a v-version still marked live: a stale read inside a snapshot.
- The maintained-memory baseline lacks exactly this (Section 4).

### Submit
| `--submit-at` | Where the final SQL runs | Freshness | Stale reads |
|---|---|---|---|
| `snapshot` | s, the pinned version (snapshot isolation) | The answer is as of question start; lag = head − s at submit | Impossible by construction |
| `head` | The head h at submit time | The answer is fresh | Must be detected |

With `--submit-at head`, the session first moves the agent to h. It then checks the consumed facts, or only their lineage L(sql) with `--stale-scope used` (theory R4 Thm 4c).

**Detection** (`--validate`):
- `keys`: a consumed version with `end ≤ h`. This reads the CDC metadata only, with no queries.
- `oracle`: re-run each fact's check on h. This is what an unversioned memory can do; it is R4's commit-time revalidation.

**Policies when stale facts are found:**
- **`ignore`**: run anyway; measured only.
- **`restart`**: raise `RestartQuestion`. The runner re-runs the question from scratch on a new snapshot. The aborted attempt's LLM time and tokens are kept in `aborted` and counted in `llm_s_total`. After `--max-restarts`, the stale answer is accepted and counted.
- **`reverify`**: the submit returns an observation listing each stale fact ("was: … / now: …"), with the successor version or "no longer true". The agent stays on h and must submit again. The memory block in the system prompt is **not** rewritten; the correction is appended to the conversation as a delta. This keeps the cached prefix (Section 6), at the cost that the old text is still in context. The consumed set is updated: stale versions are retracted and successors added. The set read at s is kept in `txn.consumed_history`. If the question then ends without a successful submit, the fallback answer may be a `run_sql` that executed at s. The invariant is then checked with the set the agent held on s (`consumed_for`).

### Invariant: argument
**Case `--submit-at snapshot`.** Let f be consumed by an agent pinned at s, so begin(f) ≤ s < end(f).
- Write-time validity: f was verified on version begin(f) ≤ s, or on some s' with begin(f) ≤ s' (extend-back).
- Every change u in (begin(f), s] did not touch deps(f). Otherwise:
  - if u ≤ the publication head, publication would have set end ≤ u;
  - if u came later, the CDC in commit u would have ended f.
- Under R1's assumptions (dependency soundness, announcement completeness), f is therefore still valid at s.
- This is R1's induction lifted from "the store at each version" to "each version's interval". Synchronous maintenance becomes atomicity with the version bump.

**Case `--submit-at head` under `restart`/`reverify`.** The final SQL runs at h only if no consumed fact (or no lineage fact, with scope `used`) ended at or before h. This is R4 Thm 4c with key-based detection.

**What is not covered.**
- With scope `used`, facts outside the lineage (steering or negative facts, R4 "What breaks it") are not protected.
- After the restart cap, a stale read is accepted.
- Both cases are counted separately (`invariant_violations` vs `invariant_violations_used`).

**How runs check it.** Per question, the runner re-checks every consumed fact with the oracle *on the execution version*. This is independent of the dependency keys, so a violation also exposes unsound keys or incomplete announcements (R1 "What breaks it" 2–3). Each violation is written to `txn_log.jsonl` as `invariant_violation`.

## 4. Conditions

| Condition | Memory | Isolation | Maintenance | Expected |
|---|---|---|---|---|
| `none` | – | read_committed (live DB) | – | No memory, so no stale facts. Answers may straddle a change (exploration on v, submit on v+1). |
| `board` (current) | `SharedBoard`, verify strict | read_committed | None: one version, never invalidated | Stale reads grow with the number of changes. |
| `maintained` (announced between questions) | `maintained_memory_v5` shared by all agents | read_committed | Refresh after the commit (asynchronous announcement). Agents see the result only at their next question. | Agents in flight when a change lands keep stale facts, and their SQL runs on the new data. |
| `txn` | `TxnMemory` | snapshot | CDC inside the commit | No violations with submit-at snapshot. With submit-at head: violations under ignore, none under restart/reverify (up to the cap). |
| `board_occ` | `SharedBoard` | snapshot | Oracle revalidation at submit (R4 Thm 4c without versions) | Isolates what versioning adds over commit-time validation alone. |

The baselines record what they injected (`RecordingBoard`, `RecordingMaintained`), so the stale-read and invariant measurement is the same for every condition.

## 5. The oracle (ground truth for "fact valid at version v")

`Oracle.valid(fid, fact, backend_at_v)` runs on one snapshot:

| Kind | Check |
|---|---|
| values | Every listed value occurs in the column (one IN query). The list is split on ", ", and a value containing ", " is re-segmented by merging up to 3 adjacent tokens. The check is exact; `maintained_memory_v5`'s delta check conservatively fails in this case. |
| join | `check_fact` ("returns a row"), plus the key-join check for v5 or strict memories. |
| failure | Catalog check. |
| schema, tables, loc | Recompute the defining query and compare the text. Schema uses the rich (v5) or plain (board) format, matching the memory that wrote it. |
| echo | Not a factual item. |

Completeness of value lists is **not** checked by default (`complete_lists=False`). DBMemory writes a list without " ..." whenever its probe returned fewer than `max_values` rows. That includes probes with their own LIMIT, so "no ellipsis" does not reliably mean "complete", and checking it would report stale reads with no change at all.

The cost: an INSERT that adds a new value to a "complete" list is not detected. The current change streams contain no inserts (recode, rename, delete).

The tests include a no-change control: with no change stream, the oracle reports 0 stale reads for board, maintained and txn.

## 6. Prefix cache: what versioning costs, and why it stays prefix-friendly

The block sits at the end of the system prompt. vLLM's prefix cache reuses it across all questions that see the same block.

**Same snapshot, same block.**
- All agents pinned at the same version who started after the same publications get byte-identical blocks.
- With `begin = s`, a fact learned at the head is visible to every later question at the head, as on the board.

**Append-only within a version.**
- New publications get new slots at the end.
- Duplicates do not change the block.
- An `unchanged` refresh keeps the version open, so no byte changes.

**A change rewrites only from the first affected slot.**
- A refreshed fact keeps its slot (in-place replacement), so the cached prefix up to that slot survives.
- An ended fact removes its line at that slot.
- This matches `maintained_memory`'s in-place refresh.
- `grouped` layout puts the volatile kinds last: catalog, then failure/loc, then joins, then schema, then values. Data changes then mostly rewrite the tail.

**Divergence across versions.**
- Agents on snapshot s and on s+1 share the block up to the first slot whose version differs.
- At most one block per live version is in use at a time. Older snapshots drain as their questions finish, because each new question pins the head.
- The extra cost is bounded by (number of versions in flight) × (suffix after the first affected slot).

**Reverify appends; it does not rewrite.** The correction goes into the conversation, not the system prompt, so the agent keeps its cached prefix. Restart pays the whole question again, and the summary counts this in LLM s/q and in token totals.

**Measured.**
- `cache_hit_share` = Σ cached_tokens / Σ prompt_tokens over all steps, including aborted attempts.
- vLLM's own prefix-cache counters go to `metrics.jsonl` and are summarized by `scripts/summarize_concurrent.py`.

## 7. Snapshot implementation: why immutable version files (copy mode) by default

DuckDB has real MVCC. A second cursor on a connection is a separate connection and gets its own transaction, and long-running read transactions see a stable snapshot of data *and* catalog: an `ALTER TABLE … RENAME COLUMN` is invisible to them. Two behaviours make per-question transactions unusable for agents (both are asserted in `test_duckdb_semantics`):

1. **Lazy snapshot start.** `BEGIN TRANSACTION` followed by `SELECT 1` does not fix the snapshot. A catalog read (`SELECT count(*) FROM duckdb_tables()`) does. The txn mode therefore pins with BEGIN plus a catalog read, inside the commit lock, so the pinned version number is exact.
2. **Any error aborts the transaction.** This includes binder errors ("column not found") and interrupts (the tool timeout), not only execution errors. After that, every statement fails with "Current transaction is aborted", and the old snapshot cannot be re-acquired. Agents make SQL errors on most questions; mistakes are part of exploration.

For these reasons there are two modes.

**copy (default).**
- The applier owns a private writable head file. After a change commits, it closes the head (on Windows an open DuckDB file cannot be copied, and closing checkpoints the WAL) and copies the file to `v<k>.duckdb`.
- Version 0 is the original BIRD file, opened read-only and never written.
- Agents read only immutable files, through one shared read-only connection per version (a cursor per query, as `run_concurrent.py` does). An agent error therefore never affects its snapshot.
- Unpinned old versions are vacuumed.
- Disk use is the head plus the versions currently pinned. Each change costs one full-file copy, proportional to the database size. That is negligible for most BIRD databases and noticeable for the largest (codebase_community). It runs in the applier thread, outside the commit lock, so agents are not blocked by it.

**txn.**
- Per-question DuckDB transactions on a shared writable head.
- When DuckDB aborts the transaction, the agent is moved to the head and `snapshots_lost` is counted. Its reads in that question are then no longer from one snapshot, so the invariant can fail.
- Kept as a measured ablation (`v8_txn_duckdbtxn`): it quantifies how often a native-transaction design would lose isolation in an agent workload.

**Alternatives not taken.**
- *Temporal tables* (valid-from/valid-to columns in the data itself) would need rewriting agent SQL.
- *`COPY FROM DATABASE` into an attached file* needs external access on the connection and does not preserve rowid order. The rich schema facts' examples use `ORDER BY rowid`, so refresh determinism would break.

## 8. Metrics (per record in `trajectories.jsonl`, aggregated in `run_summary.json`)

**Per record:**
- `txn.snapshot`: the version pinned at question start.
- `exec_version`: the version the final SQL ran at.
- `txn.head_at_end`.
- `online_score`: EX against the gold rewritten for `exec_version` (`VersionCoordinator.gold_at`, cumulative overrides).
- `stale_injected` / `stale_used`: consumed facts that are invalid at `exec_version` (oracle), and those among them in L(pred_sql).
- `invariant_violation` / `invariant_violation_used`.
- `restarts`, `aborted[]`, `llm_s_total` (including aborted attempts).
- `txn.validations[]`: from, to, stale ids, action.
- `txn.reverifies`, `txn.snapshots_lost`.

**Summary:**
- `ex`, `llm_s_per_q`, `cache_hit_share`, `consumed_per_q`.
- `stale_reads`, `stale_reads_used`, `q_with_stale_read`, `invariant_violations(_used)`.
- `restarts`, `reverifies`, `validations_stale`, `snapshots_lost`.
- `q_exec_off_snapshot`, `freshness_lag_mean` (head − exec version at question end).
- Per database: changes applied, apply time, versions vacuumed.
- `memory_stats`: staged, published, dup, rejected, late_ended, catchup, ended, refreshed, unchanged, spared.

**Event log `txn_log.jsonl`:** change, cdc, publish, catchup, reject, validate, invariant_violation, change_failed.

## 9. Hypotheses for the GPU session (`chtc/runs_v8_txn.txt`)

**H1 (consistency).**
- `txn_snap` has 0 invariant violations.
- `board_rc` and `maintained_rc` have more than 0, and the count grows from p4 to p2.
- `txn_nocdc` (versions without CDC) reproduces the board's violations. This shows that the CDC, not the snapshot alone, gives the guarantee.

**H2 (cost of freshness).**
- `txn_head_restart` pays LLM s/q roughly in proportion to its restart rate.
- `txn_head_reverify` is cheaper than restart at similar violation counts.
- Scope `used` restarts less, at the price of unprotected steering facts.

**H3 (cache).**
- `txn_snap`'s `cache_hit_share` is within a few points of `board_rc`.
- `grouped` narrows the gap further.
- A large gap would mean that per-version block divergence matters, and would argue for `extend_back`.

**H4 (accuracy).**
- With version-correct gold, EX(`txn_snap`) ≥ EX(`maintained_rc`) ≥ EX(`board_rc`).
- A tie between `txn_snap` and `maintained_rc` would put T3's value in the guarantee, not in accuracy. That is consistent with the agenda's statement that T3's value is safety and robustness.

**H5 (native transactions).** `txn_duckdbtxn` loses snapshots on a large share of questions, which is the empirical case for copy mode.

**Kill criterion (T3).** Suppose `maintained_rc` already has ≤ 1% of questions with a stale consumed fact at p2, and EX does not differ. Then concurrent changes do not create a measurable window at this contention, and the result becomes one section of P3.1.

## 10. Limitations

- **Inherited R1 assumptions.** The guarantee holds only under sound dependency keys and complete announcements. The change stream writes `touched` itself; silent drift is out of scope. The oracle check per question is the audit that would expose a violation of either assumption.
- **Refresh runs inside the commit lock.** New pins wait for the CDC to finish. Defining queries are a few per affected fact. Heavier maintenance would call for computing refreshes outside the lock and validating at commit.
- **Single applier per database; changes are serialized.** Agents never write data, so there are no write-write conflicts between agents. The only "writes" agents make are fact publications, which are idempotent per (id, version interval).
- **Mock LLM.** It reads the gold of its snapshot and cannot act on a reverify notice, so mock EX under `reverify` means nothing. Mock runs test plumbing only.
- **Not reproducible across runs.** Changes are triggered by queue progress plus a delay, and LLM timing varies, so which questions straddle a change differs between runs. Every record logs its snapshot and execution versions, so analyses condition on them.
