"""reasoning_graph: reusable knowledge per database as a typed graph, with composed facts
(join paths), contradiction detection and dependency-aware retraction (Idea 2).

Why. Join path is the largest residual error class in every configuration
(docs/failure_taxonomy.md section 6: 57-76 wrong answers per 300 have a join-edge difference as
primary cause). db_memory_v5 stores verified joins as isolated lines; it never says which
chain of joins connects the tables a new question needs. This mechanism keeps the same verified
facts as a graph and composes them: a path A -> B -> C found by graph search over joins verified
on earlier questions, offered with the edges it rests on, checked by a one-row probe first.

Graph (per database, JSON in <out>/graph/<db>.json; built only from the agent's own tool results
and its own final SQL, never from gold SQL or BIRD evidence):

  nodes  table      t:<t>                 a table seen in a describe or a verified join
         column     c:<t>.<c>             a column of a described table
         value      v:<t>.<c>=<val>       a value listed by a DISTINCT probe
         interp     i:<phrase => frag>    a phrase -> predicate pair (from InterpretiveMemory)
  edges  join       join:<a.x = b.y>      a key join (memory_v5 key check) between two tables, with
                                          direction (fk -> pk) and cardinality (N:1 / 1:1) from
                                          the uniqueness and containment queries of the check
         column_of  col:<t>.<c>           column -> table (describe_table)
         loc        loc:<c>:<homes>       column -> its tables (binder error "no column c")
         value_of   val:<t>.<c>=<val>     value -> column
         interp_of  interp:<cid>          interp -> column, once the trust gate published it
         contradicts contra:<n>           between two items that cannot both hold (see below)

Every edge has a status (verified | refuted | retracted), the dependency keys of
rr/maintained_memory(_v5) (catalog, table:<t>, col:<t>.<c>, rows:<t> via col:), the edges it
requires (a join requires the column_of edges of its two columns when they are known) and a
use count (questions whose final SQL, ending with rows, used it).

Composed facts (a). For a new question, tables are scored by question words against table
and column names, against listed values, and against published interpretations whose phrase is
in the question. The top relevant tables that lie in the join graph are connected by graph
search over verified join edges (simple paths up to max_hops; a third table is attached to the
tree by its best path). Candidates are ranked by: relevance covered, fewer edges, more earlier
uses, then name. Each candidate is a composed fact {tables, edges, supports, deps} with
supports = the interpretation edges that made a table relevant and deps = the union of the
dependency keys of its edges and supports.

Alternatives (b). Parallel join keys between the same tables and different bridging tables give
different edge sets; the top max_paths after the probe are shown, ranked.

Contradictions (c), each recorded as a 'contradicts' edge and logged:
  join_refuted        a join that was verified fails the key check now (re-check after a change);
                      the edge is retracted
  join_alternative    a join between two tables that already have a verified join fails the key
                      check (e.g. badges.UserId = users.AccountId next to badges.UserId = users.Id);
                      recorded, nothing to retract (the refuted join was never admitted)
  interp_conflict     two published interpretations of the same phrase with different fragments;
                      the one with the lower Wilson bound is retracted
  column_location     a binder error says table T has no column c while the graph has
                      column_of(c, T) (and the catalog agrees with the error), or a column-location
                      fact names other tables than a newer binder error: the old edge is retracted
Selective retraction: retracting an edge retracts, transitively, only the edges that require it
and the composed facts that list it among their edges or supports. Nothing else changes.

Maintenance. on_change(db_id, change, db) uses the dependency keys of maintained memory:
an edge whose deps are touched is re-checked (refresh: key check for joins, catalog for
column_of/loc, value existence for value_of/interp_of) or dropped (invalidate); a dropped edge
retracts its dependents as above. A composed fact whose deps are touched but whose edges survive
keeps its place but loses its probe result (it is probed again before it is next shown).
policy none: nothing happens; flush: the whole graph is dropped.

Probe (d). Before a candidate is shown it is tested on the current database with one query,
SELECT 1 FROM a JOIN b ON .. JOIN c ON .. LIMIT 1. A candidate whose probe returns no row is not
shown (status probe_failed until a change touches its deps).

Prompt layout (cache-friendly).
  system message, appended at its end: the verified graph facts (joins with direction, column
      locations, published interpretations), append-only in learned order; a retraction appends
      a 'RETRACTED: ...' line (tombstone) instead of rewriting the block, so the cached prefix of
      earlier questions is never rewritten; an entry that does not fit the budget is skipped
      (depends only on earlier entries, so append-stable). policy flush resets the block.
  first user message (after the question): the top candidate path(s) for this question, which
      differ per question and so sit after the question anyway.

Combining: list it after db_memory_v5 / maintained_memory_v5 (e.g.
"db_memory_v5+reasoning_graph"); the graph block then follows the memory block. With
kinds=("join",) and db_memory_v5 the joins are shown twice; the default kinds leave joins in, so
use --graph-kinds loc,interp when combined if that matters.
"""
import json
import os
import threading
import time
from collections import defaultdict

from . import sqlutil
from .db import qident
from .maintained_memory import affected
from .mechanisms import Mechanism, _UNKNOWN_PATTERNS, _sql_name, _words

EDGE_TYPES = ("join", "column_of", "loc", "value_of", "interp_of", "contradicts")


# ------------------------------------------------------------------------------------------
# key-join check with direction and cardinality
# ------------------------------------------------------------------------------------------
def canon_join(cond, db):
    """'a.x = b.y' (any case/quoting) -> (eid, (ta, ca), (tb, cb)) with real names, or None."""
    left, _, right = cond.partition(" = ")
    ta, _, ca = left.strip().rpartition(".")
    tb, _, cb = right.strip().rpartition(".")
    ta, ca, tb, cb = (sqlutil.unquote(x) for x in (ta, ca, tb, cb))
    try:
        ra, rb = db.resolve_table(ta), db.resolve_table(tb)
        if not (ra and rb and ca and cb) or ra.lower() == rb.lower():
            return None
        xa = next((c for c, _ in db.columns(ra) if c.lower() == ca.lower()), None)
        xb = next((c for c, _ in db.columns(rb) if c.lower() == cb.lower()), None)
    except Exception:  # noqa: BLE001
        return None
    if not (xa and xb):
        return None
    sides = sorted([(ra, xa), (rb, xb)], key=lambda s: f"{s[0]}.{s[1]}".lower())
    eid = "join:" + " = ".join(f"{t}.{c}" for t, c in sides).lower()
    return eid, sides[0], sides[1]


def key_join_info(a, b, db):
    """The key-join check of DBMemoryV5._key_join (same queries, same verdict), returning also
    which side is the key: {'ok', 'card' ('N:1' | '1:1'), 'fk': (t, c), 'pk': (t, c)}."""
    (ra, ca), (rb, cb) = a, b

    def uniq(t, c):
        r = db.execute(f"SELECT COUNT({qident(c)}) = COUNT(DISTINCT {qident(c)}) FROM {qident(t)}",
                       max_rows=1, timeout_s=10)
        return (not r.error) and bool(r.rows and r.rows[0][0])

    def contained(t_from, c_from, t_to, c_to):
        r = db.execute(
            f"SELECT AVG(CASE WHEN x IN (SELECT {qident(c_to)} FROM {qident(t_to)}) THEN 1.0 ELSE 0 END) "
            f"FROM (SELECT DISTINCT {qident(c_from)} AS x FROM {qident(t_from)} "
            f"WHERE {qident(c_from)} IS NOT NULL)", max_rows=1, timeout_s=10)
        return bool((not r.error) and r.rows and r.rows[0][0] is not None and float(r.rows[0][0]) >= 0.9)

    out = {"ok": False, "card": None, "fk": None, "pk": None}
    try:
        ua, ub = uniq(ra, ca), uniq(rb, cb)
        if ua and ub:
            if ca.lower() == "id" and cb.lower() == "id":
                return out
            if contained(ra, ca, rb, cb):
                out.update(ok=True, card="1:1", fk=a, pk=b)
            elif contained(rb, cb, ra, ca):
                out.update(ok=True, card="1:1", fk=b, pk=a)
        elif ub and contained(ra, ca, rb, cb):
            out.update(ok=True, card="N:1", fk=a, pk=b)
        elif ua and contained(rb, cb, ra, ca):
            out.update(ok=True, card="N:1", fk=b, pk=a)
    except Exception:  # noqa: BLE001
        pass
    return out


def join_text(e):
    fk, pk = e["fk"], e["pk"]
    s = f"join {_sql_name(fk[0])}.{_sql_name(fk[1])} = {_sql_name(pk[0])}.{_sql_name(pk[1])}"
    if e["card"] == "1:1":
        return s + " (one-to-one; verified key join)"
    return s + f" (many {_sql_name(fk[0])} rows per {_sql_name(pk[0])} row; {_sql_name(pk[1])} is a key)"


def _tl(t):
    return t.lower()


def _join_deps(a, b):
    return sorted({f"col:{_tl(a[0])}.{a[1].lower()}", f"table:{_tl(a[0])}",
                   f"col:{_tl(b[0])}.{b[1].lower()}", f"table:{_tl(b[0])}"})


# ------------------------------------------------------------------------------------------
# the mechanism
# ------------------------------------------------------------------------------------------
class ReasoningGraph(Mechanism):
    name = "reasoning_graph"
    HEADER = ("\n\nVerified facts about this database from earlier questions (joins are key joins checked "
              "on the data, with the key side named; may be incomplete):\n")
    PATH_HEADER = ("Candidate join path(s) for this question, composed from joins verified on earlier "
                   "questions; a one-row test of the whole path returned a row. Use one only if it fits "
                   "the question:")
    POLICIES = ("none", "flush", "invalidate", "refresh")

    def __init__(self, store_dir, log_path, budget_chars=3000, kinds=("join", "loc", "interp"),
                 max_paths=2, max_hops=3, max_anchors=2, min_rel=2.0, probe=True, max_probes=4, policy="refresh",
                 interp=True, interp_kw=None, mode="online", load_dir=None, key_join_fn=None):
        assert policy in self.POLICIES
        self.store_dir, self.log_path, self.load_dir = store_dir, log_path, load_dir
        self.budget_chars, self.kinds = budget_chars, set(kinds)
        self.max_paths, self.max_hops, self.max_anchors, self.min_rel = max_paths, max_hops, max_anchors, min_rel
        self.probe, self.max_probes, self.policy, self.mode = probe, max_probes, policy, mode
        self.key_join_fn = key_join_fn or key_join_info
        self._stores, self._locks, self._kj = {}, defaultdict(threading.RLock), {}
        self._glock = threading.Lock()
        os.makedirs(store_dir, exist_ok=True)
        self._interp = None
        if interp:
            from .interpretive_memory import InterpretiveMemory
            kw = dict(interp_kw or {})
            self._interp = InterpretiveMemory(os.path.join(store_dir, "interp"),
                                              (os.path.join(os.path.dirname(log_path) or ".", "graph_interp_log.jsonl")
                                               if log_path else os.devnull),
                                              mode=mode, load_dir=load_dir and os.path.join(load_dir, "interp"),
                                              **kw)

    # -- storage -----------------------------------------------------------------------------
    @staticmethod
    def empty():
        return {"nodes": {}, "edges": {}, "composed": {}, "block": [], "n_contra": 0}

    def lock(self, db_id):
        with self._glock:
            return self._locks[db_id]

    def store(self, db_id):
        with self.lock(db_id):
            if db_id not in self._stores:
                p = os.path.join(self.load_dir or self.store_dir, f"{db_id}.json")
                st = self.empty()
                if os.path.exists(p):
                    with open(p, encoding="utf-8") as f:
                        st = json.load(f)
                self._stores[db_id] = st
            return self._stores[db_id]

    def save(self, db_id):
        if self.mode != "online":
            return
        with self.lock(db_id):
            with open(os.path.join(self.store_dir, f"{db_id}.json"), "w", encoding="utf-8", newline="\n") as f:
                json.dump(self._stores[db_id], f, indent=1)

    def log(self, ev):
        if not self.log_path:
            return
        with self._glock:
            with open(self.log_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(ev) + "\n")

    # -- graph primitives ----------------------------------------------------------------------
    @staticmethod
    def _node(st, nid, **attrs):
        st["nodes"].setdefault(nid, attrs)
        return nid

    @staticmethod
    def _in_block(st, eid):
        """True if the block's last entry about eid is a fact line (shown, not retracted)."""
        last = next((b for b in reversed(st["block"]) if b["ref"] == eid), None)
        return bool(last and last["type"] == "fact")

    def _block_add(self, st, eid, text):
        if not self._in_block(st, eid):
            st["block"].append({"idx": len(st["block"]), "type": "fact", "ref": eid, "text": text})

    def _add_edge(self, st, eid, etype, src, dst, deps, qid, text=None, requires=(), status="verified",
                  show_kind=None, **attrs):
        e = st["edges"].get(eid)
        if e is not None and e["status"] == status:
            return e, False
        if e is not None and e["status"] == "retracted" and status == "verified":
            e.update(status="verified", reverified=e.get("reverified", 0) + 1, **attrs)
            if text:
                e["text"] = text
        else:
            e = {"type": etype, "src": src, "dst": dst, "status": status, "deps": sorted(deps),
                 "requires": sorted(set(requires)), "uses": 0, "first_qid": qid, "text": text, **attrs}
            st["edges"][eid] = e
        if status == "verified" and text and show_kind in self.kinds:
            self._block_add(st, eid, text)
        return e, True

    def _contradiction(self, st, kind, a, b, qid, retracted, note=""):
        st["n_contra"] += 1
        cid = f"contra:{st['n_contra']}"
        st["edges"][cid] = {"type": "contradicts", "src": a, "dst": b, "status": "verified", "deps": [],
                            "requires": [], "uses": 0, "first_qid": qid, "kind": kind, "note": note,
                            "retracted": sorted(retracted), "text": None}
        return cid

    def retract(self, st, eid, reason, qid=None):
        """Retract edge eid and, transitively, only what depends on it. Returns (edges, composed)."""
        edges_out, comp_out, todo = [], [], [eid]
        while todo:
            x = todo.pop()
            e = st["edges"].get(x)
            if e is None or e["status"] == "retracted":
                continue
            e["status"], e["retract_reason"], e["retract_qid"] = "retracted", reason, qid
            edges_out.append(x)
            if e.get("text") and self._in_block(st, x):
                st["block"].append({"idx": len(st["block"]), "type": "retract", "ref": x,
                                    "text": f"RETRACTED: disregard the earlier note '{e['text']}' ({reason})"})
            for y, f in st["edges"].items():
                if x in f.get("requires", ()) and f["status"] != "retracted":
                    todo.append(y)
        gone = set(edges_out)
        for cid, c in st["composed"].items():
            if c["status"] != "retracted" and gone & (set(c["edges"]) | set(c["supports"])):
                c["status"], c["retract_reason"] = "retracted", reason
                comp_out.append(cid)
        return edges_out, comp_out

    def verified(self, st, etype):
        return {k: e for k, e in st["edges"].items() if e["type"] == etype and e["status"] == "verified"}

    # -- admission (observation hooks) -------------------------------------------------------
    def _kjinfo(self, db_id, eid, a, b, db):
        key = (db_id, eid)
        if key not in self._kj:
            self._kj[key] = self.key_join_fn(a, b, db)
        return self._kj[key]

    def admit_join(self, db_id, st, cond, db, qid, events):
        cj = canon_join(cond, db)
        if cj is None:
            return None
        eid, a, b = cj
        e = st["edges"].get(eid)
        if e is not None and e["status"] in ("verified", "refuted"):
            return eid
        info = self._kjinfo(db_id, eid, a, b, db)
        ta, tb = self._node(st, f"t:{_tl(a[0])}", type="table", name=a[0]), \
            self._node(st, f"t:{_tl(b[0])}", type="table", name=b[0])
        req = [r for r in (f"col:{_tl(a[0])}.{a[1].lower()}", f"col:{_tl(b[0])}.{b[1].lower()}") if r in st["edges"]]
        if info["ok"]:
            attrs = {"fk": list(info["fk"]), "pk": list(info["pk"]), "card": info["card"]}
            _, new = self._add_edge(st, eid, "join", f"t:{_tl(info['fk'][0])}", f"t:{_tl(info['pk'][0])}",
                                    _join_deps(a, b), qid, text=join_text(attrs), requires=req, show_kind="join",
                                    **attrs)
            if new:
                events.append(("join_verified", eid))
        else:
            self._add_edge(st, eid, "join", ta, tb, _join_deps(a, b), qid, requires=req, status="refuted")
            events.append(("join_refuted", eid))
            pair = {ta, tb}
            for oid, o in self.verified(st, "join").items():
                if {o["src"], o["dst"]} == pair:
                    self._contradiction(st, "join_alternative", eid, oid, qid, [],
                                        note="refuted alternative key between the same tables")
                    events.append(("contradiction:join_alternative", eid))
                    break
        return eid

    def observe_step(self, task, step, state):
        if self.mode != "online":
            return
        db, db_id, qid = state["backend"], task["db_id"], task["question_id"]
        a, arg, tool, obs = step["action"], step.get("arg", "") or "", step["tool"], step.get("obs", "") or ""
        events = state.setdefault("graph_events", [])
        with self.lock(db_id):
            st = self.store(db_id)
            if a == "describe_table" and not tool["error"]:
                t = db.resolve_table(arg)
                if t:
                    tn = self._node(st, f"t:{_tl(t)}", type="table", name=t)
                    cols = db.columns(t)
                    for c, ty in cols:
                        cn = self._node(st, f"c:{_tl(t)}.{c.lower()}", type="column", table=t, name=c, dtype=ty)
                        self._add_edge(st, f"col:{_tl(t)}.{c.lower()}", "column_of", cn, tn, [f"table:{_tl(t)}"], qid)
                    if "schema" in self.kinds and f"schema:{_tl(t)}" not in st["edges"]:
                        self._add_edge(st, f"schema:{_tl(t)}", "schema", tn, tn, [f"table:{_tl(t)}"], qid,
                                       text=f"{_sql_name(t)}(" + ", ".join(_sql_name(c) for c, _ in cols) + ")",
                                       show_kind="schema")
            elif a in ("run_sql", "submit") and tool["error"]:
                self._binder_error(st, arg, obs, db, qid, events)
            elif a in ("run_sql", "submit") and tool["n_rows"]:
                for cond in sqlutil.join_conditions(arg):
                    self.admit_join(db_id, st, cond, db, qid, events)
                probe = sqlutil.distinct_probe(arg)
                if probe:
                    self._values(st, probe, obs, db, qid)

    def _binder_error(self, st, sql, obs, db, qid, events):
        for p in _UNKNOWN_PATTERNS:
            m = p.search(obs)
            if not m or "table" in p.pattern.lower():
                continue
            raw = m.group(1)
            bad = sqlutil.unquote(raw.split(".")[-1])
            amap = sqlutil.alias_map(sql)
            qual = sqlutil.unquote(raw.split(".")[0]) if "." in raw else None
            used = [amap.get(qual.lower(), qual)] if qual else sqlutil.tables_in(sql)
            # (1) column_location: the graph says T has c, the error (and the catalog) say no
            for t in used:
                rt = db.resolve_table(t)
                eid = f"col:{_tl(rt or t)}.{bad.lower()}"
                e = st["edges"].get(eid)
                if e and e["status"] == "verified" and rt and \
                        bad.lower() not in {c.lower() for c, _ in db.columns(rt)}:
                    gone = self.retract(st, eid, "the column is no longer in this table", qid)
                    self._contradiction(st, "column_location", eid, f"error:{qid}", qid, gone[0] + gone[1])
                    events.append(("contradiction:column_location", eid))
            # (2) the location fact, from the catalog
            homes = [t for t in db.tables() if bad.lower() in {c.lower() for c, _ in db.columns(t)}]
            if 1 <= len(homes) <= 3:
                eid = f"loc:{bad.lower()}:" + ",".join(_tl(h) for h in homes)
                for oid, o in self.verified(st, "loc").items():
                    if oid.split(":")[1] == bad.lower() and oid != eid:
                        gone = self.retract(st, oid, "the column moved", qid)
                        self._contradiction(st, "column_location", oid, eid, qid, gone[0] + gone[1])
                        events.append(("contradiction:column_location", oid))
                name = next(c for c, _ in db.columns(homes[0]) if c.lower() == bad.lower())
                self._add_edge(st, eid, "loc", f"c:*.{bad.lower()}", [f"t:{_tl(h)}" for h in homes], ["catalog"],
                               qid, text=f"column {_sql_name(name)} is in table(s) "
                                         + ", ".join(_sql_name(h) for h in homes), show_kind="loc",
                               column=name, homes=homes)
            return

    def _values(self, st, probe, obs, db, qid, max_values=12):
        t, c = probe
        rt = db.resolve_table(t)
        if not rt:
            return
        body = obs.splitlines()
        if body and body[0].startswith("Submitted"):
            body = body[1:]
        vals = [ln.strip() for ln in body[1:] if ln and not ln.startswith(("(", "...", "Submitted"))][:max_values]
        cn = f"c:{_tl(rt)}.{c.lower()}"
        self._node(st, cn, type="column", table=rt, name=c)
        for v in vals:
            if not v or v in ("NULL", "None") or len(v) > 60:
                continue
            vn = self._node(st, f"v:{_tl(rt)}.{c.lower()}={v.lower()}", type="value", value=v)
            self._add_edge(st, f"val:{_tl(rt)}.{c.lower()}={v.lower()}", "value_of", vn, cn,
                           [f"col:{_tl(rt)}.{c.lower()}", f"table:{_tl(rt)}"], qid, value=v,
                           table=rt, column=c)

    # -- interpretations ----------------------------------------------------------------------
    def _sync_interp(self, db_id, st, qid, events):
        if self._interp is None:
            return
        from .interpretive_memory import wilson_lb
        ist = self._interp._store(db_id)
        pub = {}
        for cid, c in ist["cands"].items():
            eid = f"interp:{cid}"
            e = st["edges"].get(eid)
            if c["state"] == "published":
                col = c["frag"].split("|")[1] if c["frag"].split("|")[0] in ("pred", "dir", "like_ym", "like_y") else ""
                t, _, cc = col.rpartition(".")
                deps = [f"col:{t}.{cc}", f"table:{t}"] if t and t != "?" and not t.startswith("expr") else ["catalog"]
                nid = self._node(st, f"i:{cid}", type="interp", phrase=c["phrase_key"], frag=c["frag"])
                if e is None or e["status"] == "retracted" and not e.get("conflict_loser"):
                    self._add_edge(st, eid, "interp_of", nid, f"c:{col}" if col else "c:?", deps, qid,
                                   text=c["display"], show_kind="interp", phrase=c["phrase_key"], frag=c["frag"],
                                   table=t, column=cc)
                    events.append(("interp_published", eid))
                if st["edges"][eid]["status"] == "verified":
                    pub.setdefault(c["phrase_key"], []).append((wilson_lb(c["s"], c["n"], self._interp.z), cid))
            elif c["state"] == "retracted" and e is not None and e["status"] == "verified":
                self.retract(st, eid, "later questions on this database did not follow it", qid)
                events.append(("interp_retracted", eid))
        for phrase, lst in pub.items():  # two published readings of one phrase: keep the stronger
            if len(lst) < 2:
                continue
            lst.sort(key=lambda x: (-x[0], x[1]))
            keep = f"interp:{lst[0][1]}"
            for _, cid in lst[1:]:
                eid = f"interp:{cid}"
                gone = self.retract(st, eid, "conflicts with a stronger reading of the same phrase", qid)
                st["edges"][eid]["conflict_loser"] = True
                self._contradiction(st, "interp_conflict", eid, keep, qid, gone[0] + gone[1])
                events.append(("contradiction:interp_conflict", eid))

    # -- composition -----------------------------------------------------------------------------
    def table_relevance(self, st, text):
        """{table_lower: (score, [support edge ids])} from question words."""
        from .interpretive_memory import phrase_present
        words, ql = _words(text), text.lower()
        names = {}
        for nid, n in st["nodes"].items():
            if n["type"] == "table":
                names[nid[2:]] = n["name"]
        cols = defaultdict(set)
        for eid, e in self.verified(st, "column_of").items():
            cols[e["dst"][2:]].add(st["nodes"][e["src"]]["name"])
        score, sup = defaultdict(float), defaultdict(list)
        tname_words = set().union(*[_words(n) for n in names.values()]) if names else set()
        for t, name in names.items():
            score[t] += 3 * len(words & _words(name))
            # a column counts if all its words are in the question, except key-like columns that
            # name another table (raceId in laptimes would make every table with raceId relevant)
            hits = sum(1 for c in cols.get(t, ()) if _words(c) and _words(c) <= words
                       and not (_words(c) & tname_words))
            score[t] += min(2, hits)
        for eid, e in self.verified(st, "value_of").items():
            v = e["value"].lower()
            if len(v) >= 3 and not v.replace(".", "").isdigit() and f" {v} " in f" {ql} ":
                score[_tl(e["table"])] += 2
        for eid, e in self.verified(st, "interp_of").items():
            if e.get("table") and phrase_present(e["phrase"], text):
                score[e["table"]] += 3
                sup[e["table"]].append(eid)
        return {t: (s, sup[t]) for t, s in score.items() if s > 0}

    def _adj(self, st):
        adj = defaultdict(list)
        for eid, e in self.verified(st, "join").items():
            a, b = e["src"][2:], e["dst"][2:]
            adj[a].append((eid, b))
            adj[b].append((eid, a))
        for k in adj:
            adj[k].sort()
        return adj

    def _paths(self, adj, s, t, avoid=frozenset()):
        out = []

        def dfs(node, seen, path):
            if len(path) > self.max_hops:
                return
            if node == t and path:
                out.append(list(path))
                return
            for eid, nxt in adj.get(node, ()):
                if nxt in seen or (nxt in avoid and nxt != t):
                    continue
                seen.add(nxt)
                path.append((eid, nxt))
                dfs(nxt, seen, path)
                path.pop()
                seen.discard(nxt)
        dfs(s, {s}, [])
        return out

    def compose(self, st, text):
        """Ranked candidate trees for a question: list of dicts (not yet probed)."""
        rel = self.table_relevance(st, text)
        adj = self._adj(st)
        ranked = sorted([t for t in rel if t in adj], key=lambda t: (-rel[t][0], t))
        if not ranked:
            return []
        # anchors: tables at least half as relevant as the best one (and >= min_rel), at most max_anchors
        top = rel[ranked[0]][0]
        anchors = [t for t in ranked if rel[t][0] >= max(self.min_rel, 0.5 * top)][: self.max_anchors]
        if len(anchors) < 2:
            return []
        uses = {k: e["uses"] for k, e in self.verified(st, "join").items()}
        trees = {}
        pairs = [(anchors[i], anchors[j]) for i in range(len(anchors)) for j in range(i + 1, len(anchors))]
        for s, t in pairs:
            for p in self._paths(adj, s, t):
                edges = [eid for eid, _ in p]
                tabs = [s] + [n for _, n in p]
                for extra in [x for x in anchors if x not in tabs]:  # attach the other anchor(s)
                    best = None
                    for start in tabs:
                        for q in self._paths(adj, start, extra, avoid=frozenset(tabs)):
                            k = (len(q), -sum(uses.get(e, 0) for e, _ in q), [e for e, _ in q])
                            if best is None or k < best[0]:
                                best = (k, q)
                    if best:
                        edges += [e for e, _ in best[1]]
                        tabs += [n for _, n in best[1]]
                key = tuple(sorted(set(edges)))
                if key in trees:
                    continue
                covered = [x for x in anchors if x in tabs]
                trees[key] = {"edges": list(key), "tables": list(dict.fromkeys(tabs)),
                              "covered": covered, "rel": sum(rel[x][0] for x in covered),
                              "supports": sorted({s for x in covered for s in rel[x][1]}),
                              "uses": sum(uses.get(e, 0) for e in key)}
        return sorted(trees.values(), key=lambda c: (-c["rel"], len(c["edges"]), -c["uses"], c["edges"]))

    def probe_sql(self, st, edges, tables):
        es = [st["edges"][e] for e in edges]
        names = {k[2:]: n["name"] for k, n in st["nodes"].items() if n["type"] == "table"}
        start = tables[0]
        alias, parts, where, pending = {start: "g0"}, [f"{qident(names[start])} AS g0"], [], list(es)
        while pending:
            progressed = False
            for e in list(pending):
                (ta, ca), (tb, cb) = e["fk"], e["pk"]
                la, lb = _tl(ta), _tl(tb)
                if la in alias and lb in alias:
                    where.append(f"{alias[la]}.{qident(ca)} = {alias[lb]}.{qident(cb)}")
                elif la in alias or lb in alias:
                    new, (nt, nc), (ot, oc) = (lb, (tb, cb), (ta, ca)) if la in alias else (la, (ta, ca), (tb, cb))
                    alias[new] = f"g{len(alias)}"
                    parts.append(f"JOIN {qident(nt)} AS {alias[new]} ON {alias[_tl(ot)]}.{qident(oc)} = "
                                 f"{alias[new]}.{qident(nc)}")
                else:
                    continue
                pending.remove(e)
                progressed = True
            if not progressed:
                return None
        return "SELECT 1 FROM " + " ".join(parts) + (" WHERE " + " AND ".join(where) if where else "") + " LIMIT 1"

    def candidates(self, db_id, text, db=None, qid=None):
        """Top composed facts for a question, probed (if enabled) and registered in the store."""
        out, probes, probe_s = [], 0, 0.0
        if self.max_paths <= 0:
            return out, {"n_probes": 0, "probe_s": 0.0}
        with self.lock(db_id):
            st = self.store(db_id)
            for c in self.compose(st, text):
                cid = "path:" + "|".join(c["edges"])
                rec = st["composed"].get(cid)
                deps = sorted({d for e in c["edges"] + c["supports"] for d in st["edges"][e]["deps"]})
                if rec is None or rec["status"] == "retracted":
                    rec = {"edges": c["edges"], "supports": c["supports"], "tables": c["tables"], "deps": deps,
                           "status": "active", "probe": None, "offered": 0, "used": 0, "first_qid": qid,
                           **({"reactivated": True} if rec else {})}
                    st["composed"][cid] = rec
                rec["supports"] = sorted(set(rec["supports"]) | set(c["supports"]))
                if self.probe and db is not None and rec["probe"] is None:
                    if probes >= self.max_probes:
                        continue
                    sql = self.probe_sql(st, c["edges"], c["tables"])
                    t0 = time.perf_counter()
                    r = db.execute(sql, max_rows=1, timeout_s=10) if sql else None
                    probe_s += time.perf_counter() - t0
                    probes += 1
                    rec["probe"] = bool(r is not None and not r.error and r.rows)
                    rec["status"] = "active" if rec["probe"] else "probe_failed"
                if rec["status"] != "active":
                    continue
                out.append(dict(c, cid=cid))
                if len(out) >= self.max_paths:
                    break
        return out, {"n_probes": probes, "probe_s": round(probe_s, 5)}

    def render_path(self, st, c, i):
        es = [st["edges"][e] for e in c["edges"]]
        names = {k[2:]: n["name"] for k, n in st["nodes"].items() if n["type"] == "table"}
        chain = " -> ".join(_sql_name(names[t]) for t in c["tables"])
        conds = ", ".join(f"{_sql_name(e['fk'][0])}.{_sql_name(e['fk'][1])} = {_sql_name(e['pk'][0])}."
                          f"{_sql_name(e['pk'][1])}" for e in es)
        u = sum(e["uses"] for e in es)
        tag = "" if i == 0 else " (alternative)"
        return f"{i + 1}. {chain}{tag}: join on {conds}" + (f" [its joins were used in {u} earlier answers]" if u else "")

    # -- block -------------------------------------------------------------------------------------
    def block_lines(self, st):
        lines, refs, used, shown = [], [], 0, set()
        for b in st["block"]:
            if b["type"] == "retract" and b["ref"] not in shown:
                continue
            t = "- " + b["text"]
            if used + len(t) > self.budget_chars:
                continue
            lines.append(t)
            used += len(t)
            if b["type"] == "fact":
                shown.add(b["ref"])
                refs.append(b["ref"])
        return lines, refs

    # -- hooks -------------------------------------------------------------------------------------
    def task_context(self, task, state):
        db_id = task["db_id"]
        with self.lock(db_id):
            st = self.store(db_id)
            lines, refs = self.block_lines(st)
        state["graph_block"] = (self.HEADER + "\n".join(lines)) if lines else ""
        text = task["question"] + " " + (task.get("evidence") or "")
        cands, pstat = self.candidates(db_id, text, state.get("backend"), task["question_id"])
        state["graph_offered"] = [c["cid"] for c in cands]
        state["graph_probe"] = pstat
        if not cands:
            return "", ["graph:" + r for r in refs]
        with self.lock(db_id):
            for c in cands:
                st["composed"][c["cid"]]["offered"] += 1
            notes = self.PATH_HEADER + "\n" + "\n".join(self.render_path(st, c, i) for i, c in enumerate(cands))
        return notes, ["graph:" + r for r in refs] + [c["cid"] for c in cands]

    def transform_messages(self, messages, task, state):
        block = state.get("graph_block")
        if not block:
            return messages
        return [{"role": "system", "content": messages[0]["content"] + block}] + messages[1:]

    def task_end(self, task, record, state):
        db_id, qid = task["db_id"], task["question_id"]
        events = state.setdefault("graph_events", [])
        rec = {"offered": state.get("graph_offered", []), **state.get("graph_probe", {}), "used_offered": []}
        steps = record.get("steps") or []
        last = steps[-1] if steps else None
        ended = bool(last and last["action"] == "submit" and not last["tool"]["error"] and last["tool"]["n_rows"])
        if self.mode == "online" and ended and self._interp is not None:
            shadow = dict(record)
            self._interp.task_end(task, shadow, state)
            rec["interp"] = shadow.get("interp")
        with self.lock(db_id):
            st = self.store(db_id)
            if self.mode == "online" and ended:
                db = state.get("backend")
                final = set()
                for cond in sqlutil.join_conditions(record.get("pred_sql") or ""):
                    cj = canon_join(cond, db) if db is not None else None
                    if cj:
                        final.add(cj[0])
                for eid in final:
                    e = st["edges"].get(eid)
                    if e and e["status"] == "verified":
                        e["uses"] += 1
                for cid in rec["offered"]:
                    c = st["composed"].get(cid)
                    if c and set(c["edges"]) <= final:
                        c["used"] += 1
                        rec["used_offered"].append(cid)
                self._sync_interp(db_id, st, qid, events)
            rec["events"] = [list(e) for e in events]
            for ev in events:
                self.log({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "db_id": db_id, "question_id": qid,
                          "event": ev[0], "ref": ev[1]})
        record["graph"] = rec
        if state.get("graph_block"):
            record["graph_block"] = state["graph_block"]
        self.save(db_id)

    # -- maintenance -------------------------------------------------------------------------------
    def _recheck(self, db_id, eid, e, db):
        t = e["type"]
        try:
            if t == "join":
                (ta, ca), (tb, cb) = e["fk"], e["pk"]
                cj = canon_join(f"{ta}.{ca} = {tb}.{cb}", db)
                return bool(cj) and self._kjinfo(db_id, eid, cj[1], cj[2], db)["ok"]
            if t == "column_of":
                n = e["src"][2:]
                tt, _, c = n.rpartition(".")
                rt = db.resolve_table(tt)
                return bool(rt) and c in {x.lower() for x, _ in db.columns(rt)}
            if t == "loc":
                col = eid.split(":")[1]
                homes = sorted(_tl(x) for x in db.tables() if col in {c.lower() for c, _ in db.columns(x)})
                return homes == sorted(eid.split(":")[2].split(","))
            if t in ("value_of", "interp_of"):
                tt, c = e.get("table"), e.get("column")
                rt = tt and db.resolve_table(tt)
                col = rt and next((x for x, _ in db.columns(rt) if x.lower() == (c or "").lower()), None)
                if not col:
                    return t == "interp_of" and not tt  # no column to check (e.g. a comparator)
                if t == "interp_of":
                    parts = e["frag"].split("|")
                    if parts[0] != "pred" or parts[2] not in ("=", "like") or "%" in parts[3]:
                        return True
                    val = parts[3]
                else:
                    val = e["value"]
                lit = "'" + val.replace("'", "''") + "'"
                r = db.execute(f"SELECT 1 FROM {qident(rt)} WHERE CAST({qident(col)} AS VARCHAR) = {lit} LIMIT 1",
                               max_rows=1, timeout_s=10)
                return bool(not r.error and r.rows)
        except Exception:  # noqa: BLE001
            return False
        return True

    def on_change(self, db_id, change, db):
        t0 = time.perf_counter()
        touched = {k.lower() for k in change.get("touched", [])}
        for k in [k for k in self._kj if k[0] == db_id]:
            del self._kj[k]  # key checks were computed on the old state
        rec = {"db_id": db_id, "change_id": change.get("id"), "policy": self.policy, "touched": sorted(touched),
               "n_affected": 0, "edges_retracted": [], "composed_retracted": [], "composed_reprobe": [],
               "contradictions": []}
        if self.policy == "none":
            self.log(rec)
            return
        with self.lock(db_id):
            st = self.store(db_id)
            if self.policy == "flush":
                rec["n_affected"] = len(st["edges"])
                self._stores[db_id] = self.empty()
                if self._interp is not None:
                    self._interp._store(db_id).update(cands={}, block=[])
            else:
                hit = [eid for eid, e in st["edges"].items()
                       if e["status"] == "verified" and e["type"] != "contradicts" and affected(set(e["deps"]), touched)]
                rec["n_affected"] = len(hit)
                for eid in hit:
                    e = st["edges"][eid]
                    if e["status"] != "verified":
                        continue  # retracted by an earlier cascade in this loop
                    if self.policy == "refresh" and self._recheck(db_id, eid, e, db):
                        continue
                    gone_e, gone_c = self.retract(st, eid, "the database changed", change.get("id"))
                    rec["edges_retracted"] += gone_e
                    rec["composed_retracted"] += gone_c
                    if self.policy == "refresh" and e["type"] == "join":
                        rec["contradictions"].append(self._contradiction(st, "join_refuted", eid,
                                                                         f"change:{change.get('id')}",
                                                                         change.get("id"), gone_e + gone_c))
                    if e["type"] == "interp_of" and self._interp is not None:
                        c = self._interp._store(db_id)["cands"].get(eid[len("interp:"):])
                        if c:
                            c["state"] = "retracted"
                for cid, c in st["composed"].items():
                    if c["status"] != "retracted" and affected(set(c["deps"]), touched):
                        c["probe"], c["status"] = None, "active"
                        rec["composed_reprobe"].append(cid)
        rec["maint_s"] = round(time.perf_counter() - t0, 5)
        self.log(rec)
        self.save(db_id)


def build(out_dir, args):
    """Factory used by build_mechanisms; reads optional --graph-* args with defaults."""
    g = lambda k, d: getattr(args, k, None) if getattr(args, k, None) is not None else d  # noqa: E731
    kinds = g("graph_kinds", "join,loc,interp")
    return ReasoningGraph(
        os.path.join(out_dir, "graph"), os.path.join(out_dir, "graph_log.jsonl"),
        budget_chars=g("graph_budget_chars", 3000), kinds=tuple(k for k in kinds.split(",") if k),
        max_paths=g("graph_max_paths", 2), max_hops=g("graph_max_hops", 3),
        probe=not g("graph_no_probe", False), policy=g("graph_policy", g("maintain_policy", "refresh")),
        interp=not g("graph_no_interp", False), mode=g("memory_mode", "online"),
        load_dir=g("graph_load_dir", None))


__all__ = ["ReasoningGraph", "canon_join", "key_join_info", "join_text", "build"]
