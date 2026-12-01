"""interpretive_memory: question-wording -> SQL mappings, published only after a statistical
trust gate (contribution C3).

Factual memory (db_memory_v5) stores things a probe query can check exactly: a join is a key
join or it is not, a column holds these values or it does not. Interpretive facts cannot be
checked that way: "'female' means gender = 'F'", "'Wisconsin' means state = 'WI'", "'most
recent' means ORDER BY order_date DESC", "'at least N' is written as >= N". Whether the
mapping is right is a property of how questions on this database are phrased, not of the data.
So this mechanism treats each mapping as a hypothesis and only shows it to the agent after it
has been observed consistently on later questions.

Pipeline (per database; built only from the agent's own question text and its own final SQL,
never from gold SQL or BIRD evidence):

1. Extraction. When a question ends in a submit that ran and returned rows, the final SQL is
   parsed into atoms (column predicates with literals, LIKE date prefixes, numeric comparisons,
   ORDER BY directions and MAX/MIN) and question n-grams are aligned to them by rules:
     literal   the literal itself appears in the question ("Physics" -> student.major = 'Physics')
     abbrev    the literal is a code for a question word: prefix ('F' <- "female"), initials
               ('CS' <- "Computer Science"), or subsequence with the same first letter
               ('WI' <- "Wisconsin")
     date      "<Month> <YYYY>" -> col LIKE 'YYYY-MM%', "<YYYY>" -> col LIKE 'YYYY%'
     cmp       "more than / at least / under ... N" -> the operator used with N
     dir       a superlative ("most recent", "highest", "oldest") -> ORDER BY col DESC/ASC or MAX/MIN
   Optionally (llm_extract=True) one short LLM call proposes further "phrase => condition"
   pairs (e.g. "urgent" -> priority = 1); a pair is kept only if the phrase is in the question
   and the condition parses to an atom of the final SQL. Its cost goes to record['interp_build'].
2. Shadow mode. A new (phrase -> fragment) pair is a candidate with s = n = 1. Every later
   question on the database that contains the phrase and ends in a submit with rows is evidence:
     confirmation  the final SQL contains the fragment
     refutation    it does not, and either it has another value / the opposite direction /
                   another operator in the same slot (same column, same comparator), or the
                   extraction on that question maps the phrase to a different fragment
     neutral       otherwise (the question mentions the phrase but the SQL does not touch the slot)
   trust = Wilson lower bound of s/n at z (default 1.645: one-sided 95%). A candidate is
   published when n >= min_n and trust >= tau_publish; a published one is retracted when trust
   falls below tau_retract (hysteresis, so one refutation after 3/3 does not flip it).
3. The published block. Publishing appends a line to a per-database, append-only list placed at
   the end of the system message (like DBMemory placement='prefix'). Retraction in the default
   'tombstone' mode appends a correction line, so the block stays append-only and the cached
   prefix of earlier questions is never rewritten; retract_mode='drop' removes the line instead
   (stops showing it, at the cost of a prefix-cache break, logged as such). Entries that do not
   fit the budget are skipped, which depends only on earlier entries (append-stable).
4. Every candidate, confirmation, refutation, neutral observation, publish and retraction is
   written to <out>/interp_log.jsonl.

Combining with db_memory_v5: both append to the system message. List db_memory_v5 first
(e.g. "db_memory_v5+interpretive_memory"); each block is append-only, so growth of either one
changes the system message only from its own end onwards (v5 growth also shifts the interp
block, which sits after it, as any v5 growth already does for everything after it).
"""
import json
import math
import os
import re
import threading
import time

from . import sqlutil
from .mechanisms import Mechanism

_ID = sqlutil._IDENT
_STR = r"'(?:[^']|'')*'"
_NUM = r"-?\d+(?:\.\d+)?"
_PRED = re.compile(rf"(?:({_ID})\s*\.\s*)?({_ID})\s*(<>|!=|>=|<=|=|>|<|\bnot\s+like\b|\blike\b)\s*({_STR}|{_NUM})(?![\w.])",
                   re.I)
_INLIST = re.compile(rf"(?:({_ID})\s*\.\s*)?({_ID})\s+in\s*\(\s*({_STR}(?:\s*,\s*{_STR})*)\s*\)", re.I)
_ORDER = re.compile(r"\border\s+by\s+", re.I)
_MINMAX = re.compile(rf"\b(max|min)\s*\(\s*(?:({_ID})\s*\.\s*)?({_ID})\s*\)", re.I)
_SIMPLE_COL = re.compile(rf"^(?:({_ID})\s*\.\s*)?({_ID})$")
_SQL_KW = {"and", "or", "not", "where", "on", "then", "else", "when", "case", "select", "from", "having",
           "limit", "by", "is", "null", "as", "end", "in", "between"}

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september",
          "october", "november", "december"]
_MONTH_YEAR = re.compile(r"\b(" + "|".join(MONTHS) + r")\s*,?\s+((?:19|20)\d{2})\b", re.I)
_YEAR = re.compile(r"\b((?:19|20)\d{2})\b")
COMPARATORS = {"no more than": "<=", "no less than": ">=", "not more than": "<=", "not less than": ">=",
               "more than": ">", "greater than": ">", "higher than": ">", "larger than": ">", "over": ">",
               "above": ">", "exceeding": ">", "at least": ">=", "less than": "<", "fewer than": "<",
               "lower than": "<", "smaller than": "<", "under": "<", "below": "<", "at most": "<=",
               "after": ">", "before": "<", "since": ">=", "older than": ">", "younger than": "<"}
_CMP = re.compile(r"\b(" + "|".join(sorted(map(re.escape, COMPARATORS), key=len, reverse=True))
                  + r")\s+\$?(\d+(?:\.\d+)?)\b", re.I)
SUPERLATIVES = {"highest", "lowest", "largest", "smallest", "biggest", "greatest", "oldest", "youngest",
                "newest", "latest", "earliest", "recent", "longest", "shortest", "fewest", "maximum",
                "minimum", "top", "best", "worst", "cheapest", "heaviest", "lightest", "fastest", "slowest"}
STOP = {"a", "an", "the", "of", "in", "on", "at", "to", "for", "from", "by", "with", "and", "or", "is", "are",
        "was", "were", "be", "how", "many", "much", "what", "which", "who", "whom", "whose", "when", "where",
        "list", "name", "names", "give", "show", "find", "among", "all", "any", "each", "that", "this",
        "these", "those", "their", "there", "it", "its", "as", "do", "does", "did", "has", "have", "had",
        "not", "no", "number", "count", "total", "average", "please", "state", "indicate", "provide",
        "more", "most", "less", "least", "than", "per", "between", "into", "out", "up", "if", "his", "her",
        "they", "them", "she", "he", "we", "you", "i", "me", "my", "our", "your", "first", "last", "one",
        "same", "other", "also", "only", "about", "whether", "both", "either", "neither", "via", "s"}


def wilson_lb(s, n, z=1.645):
    """Lower end of the Wilson score interval for s successes in n trials."""
    if n <= 0:
        return 0.0
    p = s / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    r = z * math.sqrt(max(0.0, p * (1 - p) / n + z * z / (4 * n * n)))
    return (c - r) / d


# ------------------------------------------------------------------------------------------
# SQL atoms
# ------------------------------------------------------------------------------------------
def _resolve(qual, col, amap, tables, db, cache):
    """(key 'table.col' lowercased, display 'table.col') for a column reference."""
    c = sqlutil.unquote(col)
    t = None
    if qual:
        q = sqlutil.unquote(qual)
        t = amap.get(q.lower(), q)
    elif len(tables) == 1:
        t = tables[0]
    elif db is not None:
        homes = []
        for tt in tables:
            cols = cache.get(tt)
            if cols is None:
                try:
                    rt = db.resolve_table(tt)
                    cols = {x.lower() for x, _ in db.columns(rt)} if rt else set()
                except Exception:  # noqa: BLE001
                    cols = set()
                cache[tt] = cols
            if c.lower() in cols:
                homes.append(tt)
        if len(homes) == 1:
            t = homes[0]
    if db is not None and t:
        try:
            t = db.resolve_table(t) or t
        except Exception:  # noqa: BLE001
            pass
    t = t or "?"
    return f"{t}.{c}".lower(), f"{t}.{c}"


def _first_order_item(rest):
    """The first ORDER BY item: up to a top-level ',' / LIMIT / ';' or an unbalanced ')'."""
    depth, i, quote = 0, 0, None
    while i < len(rest):
        ch = rest[i]
        if quote:
            quote = None if ch == quote else quote
        elif ch in "'\"":
            quote = ch
        elif ch == "(":
            depth += 1
        elif ch == ")":
            if depth == 0:
                break
            depth -= 1
        elif depth == 0 and (ch in ",;" or re.match(r"limit\b", rest[i:i + 6], re.I)
                             and (i == 0 or not (rest[i - 1].isalnum() or rest[i - 1] == "_"))):
            break
        i += 1
    return rest[:i].strip()


def _lit(v):
    if v.startswith("'"):
        return v[1:-1].replace("''", "'"), "str"
    return v, "num"


def parse_atoms(sql, db=None):
    """Atoms of one SQL query: list of dicts with key (fragment id), slot, and fields."""
    if not sql:
        return []
    amap = sqlutil.alias_map(sql)
    tables = sqlutil.tables_in(sql)
    cache, atoms, seen = {}, [], set()

    def add(a):
        if a["key"] not in seen:
            seen.add(a["key"])
            atoms.append(a)

    def pred(qual, col, op, val, vtype):
        if sqlutil.unquote(col).lower() in _SQL_KW:
            return
        ck, cd = _resolve(qual, col, amap, tables, db, cache)
        op = " ".join(op.lower().split())
        if vtype == "str":
            add({"type": "pred", "col": ck, "col_disp": cd, "op": op, "val": val, "vtype": vtype,
                 "key": f"pred|{ck}|{op}|{val}", "slot": f"pred|{ck}"})
            if op == "like" and re.fullmatch(r"(?:19|20)\d{2}-\d{2}%", val):
                add({"type": "like_ym", "col": ck, "col_disp": cd, "val": val,
                     "key": f"like_ym|{ck}", "slot": f"pred|{ck}"})
            elif op == "like" and re.fullmatch(r"(?:19|20)\d{2}%", val):
                add({"type": "like_y", "col": ck, "col_disp": cd, "val": val,
                     "key": f"like_y|{ck}", "slot": f"pred|{ck}"})
        else:
            add({"type": "pred", "col": ck, "col_disp": cd, "op": op, "val": val, "vtype": vtype,
                 "key": f"pred|{ck}|{op}|{val}", "slot": f"pred|{ck}"})
            if op in (">", "<", ">=", "<="):
                add({"type": "cmpn", "op": op, "num": float(val), "key": f"cmpn|{op}|{float(val)}",
                     "slot": f"cmpn|{float(val)}"})

    for m in _PRED.finditer(sql):
        val, vtype = _lit(m.group(4))
        pred(m.group(1), m.group(2), m.group(3), val, vtype)
    for m in _INLIST.finditer(sql):
        for v in re.findall(_STR, m.group(3)):
            pred(m.group(1), m.group(2), "=", _lit(v)[0], "str")
    for m in _ORDER.finditer(sql):
        first = _first_order_item(sql[m.end():])
        if not first:
            continue
        d = "low"
        mm = re.match(r"(.*?)\s+(asc|desc)\s*$", first, re.I | re.S)
        if mm:
            first, d = mm.group(1).strip(), ("high" if mm.group(2).lower() == "desc" else "low")
        sm = _SIMPLE_COL.match(first)
        if sm and sqlutil.unquote(sm.group(2)).lower() not in _SQL_KW:
            ck, cd = _resolve(sm.group(1), sm.group(2), amap, tables, db, cache)
        else:
            cd = " ".join(first.split())
            ck = "expr:" + cd.lower()
        add({"type": "dir", "col": ck, "col_disp": cd, "dir": d, "src": "order",
             "key": f"dir|{ck}|{d}", "slot": f"dir|{ck}"})
    for m in _MINMAX.finditer(sql):
        ck, cd = _resolve(m.group(2), m.group(3), amap, tables, db, cache)
        d = "high" if m.group(1).lower() == "max" else "low"
        add({"type": "dir", "col": ck, "col_disp": cd, "dir": d, "src": m.group(1).upper(),
             "key": f"dir|{ck}|{d}", "slot": f"dir|{ck}"})
    return atoms


# ------------------------------------------------------------------------------------------
# Phrases in questions
# ------------------------------------------------------------------------------------------
def _tokens(q):
    return re.findall(r"[A-Za-z][A-Za-z0-9'\-]*|\d+(?:\.\d+)?", q)


def _has_phrase(q_lower, phrase):
    return re.search(r"(?<![A-Za-z0-9])" + re.escape(phrase) + r"(?![A-Za-z0-9])", q_lower) is not None


def phrase_present(phrase_key, question):
    """True (or the list of numbers, for comparator phrases) if the question contains it."""
    ql = question.lower()
    kind, _, p = phrase_key.partition(":")
    if kind == "w":
        return _has_phrase(ql, p)
    if kind == "t" and p == "month_year":
        return bool(_MONTH_YEAR.search(question))
    if kind == "t" and p == "year":
        return bool(_YEAR.search(question)) and not _MONTH_YEAR.search(question)
    if kind == "c":
        return [float(m.group(2)) for m in _CMP.finditer(question) if m.group(1).lower() == p]
    return False


def _superlatives(question):
    toks = [t.lower() for t in _tokens(question)]
    out = []
    for i, t in enumerate(toks):
        if t in ("most", "least") and i + 1 < len(toks) and toks[i + 1] not in STOP and not toks[i + 1][0].isdigit():
            out.append(f"{t} {toks[i + 1]}")
        elif t in SUPERLATIVES and not (i > 0 and toks[i - 1] in ("most", "least")):
            out.append(t)
    return list(dict.fromkeys(out))


def _is_subseq(short, word):
    it = iter(word)
    return all(ch in it for ch in short)


def _abbrev_phrase(code, question):
    """The single question n-gram that `code` abbreviates, or None (none or ambiguous)."""
    c = code.lower()
    if not re.fullmatch(r"[a-z]{1,5}", c):
        return None
    toks = _tokens(question)
    low = [t.lower() for t in toks]
    # initials of consecutive words: 'CS' <- 'Computer Science'
    if len(c) >= 2:
        hits = {" ".join(low[i:i + len(c)]) for i in range(len(low) - len(c) + 1)
                if "".join(w[0] for w in low[i:i + len(c)]) == c
                and not any(w in STOP for w in (low[i], low[i + len(c) - 1]))}
        if len(hits) == 1:
            return hits.pop()
    content = [w for w in low if w not in STOP and w.isalpha() and len(w) > len(c)]
    hits = {w for w in content if w.startswith(c)}  # prefix: 'F' <- 'female'
    if len(hits) == 1:
        return hits.pop()
    if hits:
        return None
    if len(c) >= 2:
        hits = {w for w in content if w[0] == c[0] and _is_subseq(c, w)}  # 'WI' <- 'wisconsin'
        if len(hits) == 1:
            return hits.pop()
    return None


def _dir_disp(a):
    if a["src"] == "order":
        return f"ORDER BY {a['col_disp']} {'DESC' if a['dir'] == 'high' else 'ASC'}"
    return f"{a['src']}({a['col_disp']})"


def extract(question, atoms, include_literal=True):
    """Candidate (phrase -> fragment) pairs aligned between a question and its final SQL."""
    out, seen = [], set()
    ql = question.lower()

    def add(pk, frag, slot, kind, disp):
        if (pk, frag) not in seen:
            seen.add((pk, frag))
            out.append({"phrase_key": pk, "frag": frag, "slot": slot, "kind": kind, "display": disp})

    months_years = [(MONTHS.index(m.group(1).lower()) + 1, m.group(2)) for m in _MONTH_YEAR.finditer(question)]
    years = set(_YEAR.findall(question))
    for a in atoms:
        if a["type"] == "like_ym":
            y, mo = a["val"][:4], int(a["val"][5:7])
            if (mo, y) in months_years:
                add("t:month_year", a["key"], a["slot"], "date",
                    f'"<Month> <YYYY>" (e.g. "{MONTHS[mo - 1].title()} {y}") -> {a["col_disp"]} LIKE \'YYYY-MM%\'')
        elif a["type"] == "like_y":
            if a["val"][:4] in years and not months_years:
                add("t:year", a["key"], a["slot"], "date",
                    f'a year "<YYYY>" (e.g. "{a["val"][:4]}") -> {a["col_disp"]} LIKE \'YYYY%\'')
    for a in atoms:
        if a["type"] != "pred" or a["vtype"] != "str" or a["op"] not in ("=", "like"):
            continue
        if a["op"] == "like" and re.fullmatch(r"(?:19|20)\d{2}(?:-\d{2})?%", a["val"]):
            continue  # date prefixes are handled by the templates above
        core = a["val"].strip("%").strip()
        if not core:
            continue
        frag_disp = f"{a['col_disp']} {a['op'].upper() if a['op'] == 'like' else '='} '{a['val']}'"
        if _has_phrase(ql, core.lower()):
            # a one-letter or stopword literal ("A", a grade) would match the article in every question
            if include_literal and len(core) >= 2 and core.lower() not in STOP:
                add("w:" + core.lower(), a["key"], a["slot"], "literal", f'"{core}" -> {frag_disp}')
            continue
        p = _abbrev_phrase(core, question)
        if p:
            add("w:" + p, a["key"], a["slot"], "abbrev", f'"{p}" -> {frag_disp}')
    for m in _CMP.finditer(question):
        phrase, n = m.group(1).lower(), float(m.group(2))
        ops = {a["op"] for a in atoms if a["type"] == "cmpn" and a["num"] == n}
        if len(ops) == 1:
            op = ops.pop()
            add("c:" + phrase, f"cmp|{op}", f"cmp|{phrase}", "cmp", f'"{phrase} N" -> column {op} N')
    sup = _superlatives(question)
    dirs = [a for a in atoms if a["type"] == "dir"]
    if len(sup) == 1 and len({(a["col"], a["dir"]) for a in dirs}) == 1:
        a = dirs[0]
        add("w:" + sup[0], a["key"], a["slot"], "dir", f'"{sup[0]}" -> {_dir_disp(a)}')
    return out


def judge(cand, question, atoms, ext):
    """'confirm', 'refute' or None for one candidate on one question that ended with rows."""
    present = phrase_present(cand["phrase_key"], question)
    if not present:
        return None
    keys = {a["key"] for a in atoms}
    if cand["kind"] == "cmp":
        op = cand["frag"].split("|", 1)[1]
        ops = {a["op"] for a in atoms if a["type"] == "cmpn" and a["num"] in present}
        if op in ops:
            return "confirm"
        return "refute" if ops else None
    if cand["frag"] in keys:
        return "confirm"
    if any(a["slot"] == cand["slot"] and a["key"] != cand["frag"]
           and (a["type"] != "pred" or a["op"] in ("=", "like")) for a in atoms):
        return "refute"
    if any(e["phrase_key"] == cand["phrase_key"] and e["frag"] != cand["frag"] for e in ext):
        return "refute"
    return None


def _ended_with_rows(record):
    steps = record["steps"]
    last = steps[-1] if steps else None
    return bool(last and last["action"] == "submit" and not last["tool"]["error"] and last["tool"]["n_rows"])


# ------------------------------------------------------------------------------------------
# Mechanism
# ------------------------------------------------------------------------------------------
class InterpretiveMemory(Mechanism):
    name = "interpretive_memory"
    HEADER = ("\n\nHow earlier questions on this database worded conditions (learned from earlier answers and "
              "kept only after later questions agreed; may still be wrong):\n")
    LLM_PROMPT = ("Question: {q}\n\nFinal SQL: {sql}\n\n"
                  "List the words of the question that the SQL expresses with a different literal, code or "
                  "construct (for example a word written as a code value, or an adjective written as ORDER BY). "
                  "One per line, exactly as: phrase => condition copied from the SQL. At most 4 lines. "
                  "Write nothing else.")

    def __init__(self, store_dir, log_path, min_n=3, tau_publish=0.5, tau_retract=0.3, z=1.645,
                 budget_chars=1500, retract_mode="tombstone", include_literal=True, llm_extract=False,
                 mode="online", load_dir=None):
        assert retract_mode in ("tombstone", "drop")
        self.store_dir, self.log_path, self.load_dir = store_dir, log_path, load_dir
        self.min_n, self.tau_publish, self.tau_retract, self.z = min_n, tau_publish, tau_retract, z
        self.budget_chars, self.retract_mode = budget_chars, retract_mode
        self.include_literal, self.llm_extract, self.mode = include_literal, llm_extract, mode
        self._stores = {}
        self._lock = threading.RLock()
        os.makedirs(store_dir, exist_ok=True)

    # -- storage ---------------------------------------------------------------------------
    def _store(self, db_id):
        with self._lock:
            if db_id not in self._stores:
                p = os.path.join(self.load_dir or self.store_dir, f"{db_id}.json")
                st = {"cands": {}, "block": []}
                if os.path.exists(p):
                    with open(p, encoding="utf-8") as f:
                        st = json.load(f)
                self._stores[db_id] = st
            return self._stores[db_id]

    def _save(self, db_id):
        if self.mode != "online":
            return
        with self._lock:
            with open(os.path.join(self.store_dir, f"{db_id}.json"), "w", encoding="utf-8", newline="\n") as f:
                json.dump(self._stores[db_id], f, indent=1)

    def _log(self, ev):
        with self._lock:
            with open(self.log_path, "a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(ev) + "\n")

    # -- block -----------------------------------------------------------------------------
    def block_entries(self, db_id):
        """(lines, cids) of the block as shown now: entries in order, skip-if-no-room."""
        st = self._store(db_id)
        lines, cids, used, shown = [], [], 0, set()
        for e in st["block"]:
            if e.get("dropped"):
                continue
            if e["type"] == "retract" and e["pub_idx"] not in shown:
                continue  # never shown: no need to retract it
            t = "- " + e["text"]
            if used + len(t) > self.budget_chars:
                continue
            lines.append(t)
            used += len(t)
            if e["type"] == "publish":
                shown.add(e["idx"])
                cids.append(e["cid"])
        return lines, cids

    def task_context(self, task, state):
        with self._lock:
            lines, cids = self.block_entries(task["db_id"])
        state["interp_block"] = (self.HEADER + "\n".join(lines)) if lines else ""
        return "", ["interp:" + c for c in cids]

    def transform_messages(self, messages, task, state):
        block = state.get("interp_block")
        if not block:
            return messages
        return [{"role": "system", "content": messages[0]["content"] + block}] + messages[1:]

    # -- learning --------------------------------------------------------------------------
    def _llm_candidates(self, task, sql, atoms, record, state):
        llm = state.get("llm")
        if llm is None:
            return []
        try:
            r = llm.chat([{"role": "system", "content": "You compare a question with the SQL that answered it."},
                          {"role": "user", "content": self.LLM_PROMPT.format(q=task["question"], sql=sql)}],
                         max_tokens=120)
        except Exception as e:  # noqa: BLE001
            record["interp_build"] = {"error": repr(e)[:200]}
            return []
        text = r.text or ""
        record["interp_build"] = {"latency_s": round(r.latency_s, 4), "prompt_tokens": r.prompt_tokens,
                                  "completion_tokens": r.completion_tokens, "text": text[:400]}
        keys = {a["key"]: a for a in atoms}
        ql = task["question"].lower()
        out = []
        for ln in text.splitlines():
            if "=>" not in ln:
                continue
            phrase, _, cond = ln.partition("=>")
            phrase = " ".join(phrase.strip().strip("-*\"'` ").lower().split())
            if not phrase or len(phrase.split()) > 4 or not _has_phrase(ql, phrase):
                continue
            # the condition must be an atom of the final SQL (parsed with that query's aliases)
            tabs = sqlutil.tables_in(sql)
            probe = f"SELECT * FROM {tabs[0] if tabs else 't'} WHERE {cond.strip()}"
            for a in parse_atoms(probe, state.get("backend")):
                if a["key"] in keys and a["type"] == "pred":
                    a = keys[a["key"]]
                    out.append({"phrase_key": "w:" + phrase, "frag": a["key"], "slot": a["slot"], "kind": "llm",
                                "display": f'"{phrase}" -> {a["col_disp"]} {a["op"].upper()} '
                                           + (f"'{a['val']}'" if a["vtype"] == "str" else a["val"])})
                    break
        return out

    def _gate(self, db_id, c, qid, events):
        st = self._store(db_id)
        lb = wilson_lb(c["s"], c["n"], self.z)
        c["lb"] = round(lb, 4)
        if c["state"] != "published" and c["n"] >= self.min_n and lb >= self.tau_publish:
            c["state"] = "published"
            idx = len(st["block"])
            st["block"].append({"idx": idx, "type": "publish", "cid": c["cid"], "qid": qid,
                                "text": c["display"]})
            c["pub_idx"] = idx
            events.append(("publish", c))
        elif c["state"] == "published" and lb < self.tau_retract:
            c["state"] = "retracted"
            if self.retract_mode == "drop":
                st["block"][c["pub_idx"]]["dropped"] = True
                events.append(("retract", c))
            else:
                st["block"].append({"idx": len(st["block"]), "type": "retract", "cid": c["cid"], "qid": qid,
                                    "pub_idx": c["pub_idx"],
                                    "text": f"RETRACTED: disregard the earlier note {c['display']} "
                                            "(later questions on this database did not follow it)"})
                events.append(("retract", c))

    def task_end(self, task, record, state):
        if state.get("interp_block") is not None:
            record["interp_block"] = state["interp_block"]
        if self.mode != "online" or not _ended_with_rows(record):
            return
        db_id, qid, q, sql = task["db_id"], task["question_id"], task["question"], record["pred_sql"]
        atoms = parse_atoms(sql, state.get("backend"))
        ext = extract(q, atoms, include_literal=self.include_literal)
        if self.llm_extract:
            have = {(e["phrase_key"], e["frag"]) for e in ext}
            ext += [e for e in self._llm_candidates(task, sql, atoms, record, state)
                    if (e["phrase_key"], e["frag"]) not in have]
        events, summary = [], {"candidates": 0, "confirm": 0, "refute": 0, "publish": 0, "retract": 0}
        with self._lock:
            st = self._store(db_id)
            for c in list(st["cands"].values()):
                if c["first_qid"] == qid:
                    continue
                v = judge(c, q, atoms, ext)
                if v is None:
                    if phrase_present(c["phrase_key"], q):
                        events.append(("neutral", c))
                    continue
                c["n"] += 1
                c["s"] += v == "confirm"
                c["history"].append([qid, v])
                events.append((v, c))
                self._gate(db_id, c, qid, events)
            for e in ext:
                cid = f"{e['phrase_key']} => {e['frag']}"
                if cid in st["cands"]:
                    continue
                c = dict(e, cid=cid, s=1, n=1, first_qid=qid, state="shadow", history=[[qid, "extract"]])
                st["cands"][cid] = c
                events.append(("candidate", c))
                self._gate(db_id, c, qid, events)
            for ev, c in events:
                summary[ev] = summary.get(ev, 0) + 1
                self._log({"t": time.strftime("%Y-%m-%d %H:%M:%S"), "db_id": db_id, "question_id": qid,
                           "event": ev, "cid": c["cid"], "kind": c["kind"], "display": c["display"],
                           "s": c["s"], "n": c["n"], "lb": round(wilson_lb(c["s"], c["n"], self.z), 4),
                           "state": c["state"],
                           "cache_break": ev == "retract" and self.retract_mode == "drop"})
            summary["candidates"] = summary.pop("candidate", 0)
            record["interp"] = summary
            self._save(db_id)


def build(out_dir, args):
    """Factory used by build_mechanisms; reads optional --interp-* args with defaults."""
    g = lambda k, d: getattr(args, k, None) if getattr(args, k, None) is not None else d  # noqa: E731
    return InterpretiveMemory(
        os.path.join(out_dir, "interp"), os.path.join(out_dir, "interp_log.jsonl"),
        min_n=g("interp_min_n", 3), tau_publish=g("interp_tau_publish", 0.5),
        tau_retract=g("interp_tau_retract", 0.3), z=g("interp_z", 1.645),
        budget_chars=g("interp_budget_chars", 1500), retract_mode=g("interp_retract_mode", "tombstone"),
        include_literal=not g("interp_no_literals", False), llm_extract=g("interp_llm_extract", False),
        mode=g("memory_mode", "online"),
        load_dir=g("interp_load_dir", None) or (args.memory_load_dir and os.path.join(args.memory_load_dir, "..", "interp")
                                                if getattr(args, "memory_load_dir", None) else None))
