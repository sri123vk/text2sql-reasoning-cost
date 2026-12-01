#!/usr/bin/env python3
"""Build a realistic repeated-question workload: Zipf popularity, exact repeats and paraphrases.

From the held-out questions of a task file (bird_meta/subset.json), draw N queries in arrival
order. Each query picks a database with probability proportional to its number of source
questions, then a question of that database with Zipf(s) popularity: the questions of a
database are put in a random rank order (seeded) and rank r is drawn with p ~ 1 / r^s.

The first time a source question is drawn it is asked as written. A later draw is either an
exact repeat or, with probability --paraphrase-frac, one of up to --max-variants paraphrases
of it (the same paraphrase can recur, as a user would re-send it).

Paraphrases see only the question text, never the evidence or the SQL, so nothing leaks:
  rule  rule-based rewrites (clause moves, leading-verb templates, synonyms; quoted values,
        numbers and capitalised names are never touched)
  llm   an OpenAI-compatible endpoint (the vLLM server on the GPU VM) rewrites the question;
        a candidate must keep every number, quoted value and capitalised name, else it is
        retried and finally replaced by a rule rewrite (paraphrase_method says which)
  none  repeats are always exact

Each instance: question_id = source_id * 1000 + k (k = occurrence of that source, 0 for the
first; source ids are >= 4, so ids never collide with BIRD's 0..1533), source_id, kind
(first | exact | paraphrase), variant, arrival. Gold SQL is the source's: gold_sql is set to the
source's DuckDB-checked gold_sql_target (so score.py's fallback, which runs gold_sql when the
question_id is not in parity.json, works for transpiled questions); the BIRD original is
kept as gold_sql_bird. A parity companion (<out>.parity.json: BIRD parity plus each new id
mapped to its source's entry) gives exact parity scoring:
  python scripts/score.py --run RUN --db-dir bird/duckdb --parity bird_meta/zipf_..parity.json

Also writes <out>.stats.json: the expected hit rates of an exact-text cache and of a
word-Jaccard semantic cache (rr/baselines.py SemanticCache, threshold 0.8) on this stream.

Examples:
  python scripts/make_zipf_workload.py --n 600 --s 1.0 --seed 0 --paraphrase rule
  python scripts/make_zipf_workload.py --n 600 --s 1.0 --seed 0 --paraphrase llm \\
      --base-url http://localhost:8000/v1 --model Qwen/Qwen2.5-Coder-7B-Instruct
"""
import argparse
import json
import os
import random
import re
import sys
from collections import Counter, OrderedDict
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))

from rr.mechanisms import _words  # noqa: E402  (the semantic cache's own tokenizer)


# ---------------------------------------------------------------------------
# rule-based paraphrase
# ---------------------------------------------------------------------------
_PROTECT = re.compile(r"'[^']*'|\"[^\"]*\"|`[^`]*`|\d[\d,./:-]*")
SYN = {
    "highest": "greatest", "greatest": "highest", "lowest": "smallest", "smallest": "lowest",
    "largest": "biggest", "biggest": "largest", "average": "mean", "calculate": "compute",
    "compute": "calculate", "indicate": "state", "provide": "give", "identify": "find",
    "show": "display", "percentage": "percent", "among": "of", "number of": "count of",
    "how many": "what number of", "what is": "what's", "please list": "list",
    "list out": "list", "list down": "list", "mention": "state", "determine": "find",
}
_VERB = re.compile(r"^(List|Name|Give|Show|Provide|Indicate|State|Identify|Find|Calculate|Compute|"
                   r"Determine|Mention|Describe|Tell)\b(.*)$", re.S)
_WH = re.compile(r"^(What|Which|Who|When|Where|How)\b(.*)$", re.S)
_HOWMANY = re.compile(r"^How many\b(.*?)[?.]?$", re.S | re.I)
_LEAD_CLAUSE = re.compile(r"^(Among|In|For|Of)\s+([^,]{3,80}),\s+(.+)$", re.S)


def _mask(q):
    spans = []

    def sub(m):
        spans.append(m.group(0))
        return f"\u0001{len(spans) - 1}\u0002"
    return _PROTECT.sub(sub, q), spans


def _unmask(q, spans):
    return re.sub("\u0001(\\d+)\u0002", lambda m: spans[int(m.group(1))], q)


def _cap(s):
    return s[:1].upper() + s[1:] if s else s


def _end(q):
    return (q[:-1].rstrip(), q[-1]) if q and q[-1] in "?." else (q, "")


def _t_please(q, rng):
    m = re.match(r"^(?:Please|Kindly),?\s+(.+)$", q, re.S | re.I)
    return _cap(m.group(1)) if m else None


def _t_clause(q, rng):
    m = _LEAD_CLAUSE.match(q)
    if not m:
        return None
    body, p = _end(m.group(3))
    return f"{_cap(body)}, {m.group(1).lower()} {m.group(2)}{p or '?'}"


def _t_howmany(q, rng):
    m = _HOWMANY.match(q)
    if not m:
        return None
    rest = m.group(1).strip()
    return rng.choice([f"Count how many {rest}.", f"Tell me how many {rest}.",
                       f"Find out how many {rest}."])


def _t_verb(q, rng):
    m = _VERB.match(q)
    if not m:
        return None
    body, _ = _end(m.group(1) + m.group(2))
    return rng.choice([f"Could you {body[:1].lower()}{body[1:]}?", f"Can you {body[:1].lower()}{body[1:]}?",
                       f"I need you to {body[:1].lower()}{body[1:]}."])


def _t_wh(q, rng):
    if not _WH.match(q):
        return None
    return rng.choice([f"I'd like to know: {q}", f"Quick question: {q}", f"Tell me this: {q}"])


def _t_syn(q, rng, p=0.6):
    out = q
    for a, b in SYN.items():
        if rng.random() > p:
            continue
        # lowercase occurrences anywhere; a capitalised one only at the start of the question
        pat = re.compile(rf"(^|(?<=[\s,(]))({re.escape(a)}|{re.escape(_cap(a))})\b")

        def rep(m):
            w = m.group(2)
            if w[0].isupper():
                return m.group(1) + (_cap(b) if m.start(2) == 0 else w)
            return m.group(1) + b
        out = pat.sub(rep, out)
    return out


def rule_paraphrases(question, k, seed):
    """Up to k distinct rewrites of question, deterministic in (question, seed)."""
    masked, spans = _mask(question.strip())
    out = []
    for attempt in range(12 * k):
        rng = random.Random(f"{seed}:{question}:{attempt}")
        q = masked
        q2 = _t_please(q, rng)
        q = q2 or q
        for t in (_t_clause, _t_howmany, _t_verb):
            if rng.random() < 0.7:
                r = t(q, rng)
                if r:
                    q = r
                    break  # one sentence-level template per variant
        q = _t_syn(q, rng)
        if q == masked:  # nothing else applied: a conversational wrapper (weakest rewrite)
            q = _t_wh(q, rng) or q
        cand = _unmask(re.sub(r"\s+", " ", q).strip(), spans)
        if cand != question.strip() and cand not in out:
            out.append(cand)
        if len(out) >= k:
            break
    if not out:  # nothing applied: a neutral wrapper keeps the question intact
        out.append(f"Answer this question: {question.strip()}")
    return out


# ---------------------------------------------------------------------------
# LLM paraphrase
# ---------------------------------------------------------------------------
LLM_PROMPT = ("Rewrite the following database question so that it asks for exactly the same "
              "thing with different wording or word order. Keep every name, number, date and "
              "quoted value exactly as written. Do not add or drop conditions. Do not answer it. "
              "Output only the rewritten question on one line.\n\nQuestion: {q}")
_KEEP_CAP = re.compile(r"\b[A-Za-z]*[A-Z][A-Za-z0-9_]*\b")
_STOP_CAP = {"Please", "What", "Which", "Who", "When", "Where", "How", "List", "Name", "Give", "Show",
             "Among", "In", "For", "Of", "Provide", "Indicate", "State", "Identify", "Find", "Calculate",
             "Tell", "Among", "Is", "Are", "Does", "Do", "Did", "Was", "Were", "The", "A", "An", "I", "Mention",
             "Determine", "Describe", "Compute", "Count", "If", "From", "To", "Between", "By", "With"}


def must_keep(q):
    toks = set(_PROTECT.findall(q))
    toks |= {w for w in _KEEP_CAP.findall(q) if w not in _STOP_CAP}
    return toks


def clean_llm(text):
    t = text.strip().splitlines()[0].strip() if text.strip() else ""
    t = re.sub(r"^(?:rewritten question|question|paraphrase)\s*:\s*", "", t, flags=re.I).strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "\"'":
        t = t[1:-1].strip()
    return t


def llm_paraphrases(llm, question, k, seed, tries=4):
    out, methods = [], []
    keep = must_keep(question)
    for v in range(k):
        got = None
        for a in range(tries):
            try:
                r = llm.chat([{"role": "user", "content": LLM_PROMPT.format(q=question.strip())}],
                             temperature=0.8, max_tokens=160, seed=seed * 100003 + v * 101 + a)
            except Exception as e:  # noqa: BLE001
                print(f"LLM error: {e!r}", file=sys.stderr)
                continue
            c = clean_llm(r.text)
            if c and c != question.strip() and c not in out and all(t in c for t in keep) \
                    and 0.4 < len(c) / max(1, len(question)) < 2.5:
                got = c
                break
        if got:
            out.append(got)
            methods.append("llm")
    if len(out) < k:  # fill the rest with rule rewrites
        for c in rule_paraphrases(question, k, seed):
            if len(out) >= k:
                break
            if c not in out:
                out.append(c)
                methods.append("rule_fallback")
    return out, methods


# ---------------------------------------------------------------------------
# workload
# ---------------------------------------------------------------------------
def zipf_probs(n, s):
    w = [1.0 / (r ** s) for r in range(1, n + 1)]
    z = sum(w)
    return [x / z for x in w]


def jaccard(a, b):
    return len(a & b) / max(1, len(a | b))


def analyse(stream, probs_by_db, n_by_db, taus=(0.5, 0.6, 0.7, 0.8, 0.9)):
    """Upper-bound hit rates of answer caches on this stream (sequential arrival, every
    earlier query already cached). Real mechanisms hit less: semantic_cache stores only
    questions whose submit returned rows, and under concurrency a query whose twin is still
    in flight misses."""
    n = len(stream)
    seen_src, seen_text = set(), set()
    hist = {}  # db -> list of (source_id, words)
    exact_hits, rep = 0, 0
    sem = {t: {"true": 0, "false": 0} for t in taus}
    sem_paraphrase = {t: 0 for t in taus}
    n_para = 0
    for q in stream:
        key = (q["db_id"], q["source_id"])
        rep += key in seen_src
        seen_src.add(key)
        tkey = (q["db_id"], q["question"].strip())
        exact_hits += tkey in seen_text
        seen_text.add(tkey)
        w = _words(q["question"])
        prev = hist.setdefault(q["db_id"], [])
        best, bsrc = 0.0, None
        for src, pw in prev:
            j = jaccard(w, pw)
            if j > best:
                best, bsrc = j, src
        n_para += q["kind"] == "paraphrase"
        for t in taus:
            if prev and best >= t:
                sem[t]["true" if bsrc == q["source_id"] else "false"] += 1
                if q["kind"] == "paraphrase" and bsrc == q["source_id"]:
                    sem_paraphrase[t] += 1
        prev.append((q["source_id"], w))
    exp_unique = sum(1 - (1 - p) ** n_by_db.get(db, 0) for db, ps in probs_by_db.items() for p in ps)
    return {
        "n": n,
        "unique_sources": len(seen_src),
        "repeat_rate": round(rep / n, 4),
        "expected_repeat_rate_analytic": round(1 - exp_unique / n, 4),
        "kinds": dict(Counter(q["kind"] for q in stream)),
        "exact_text_cache_hit_rate": round(exact_hits / n, 4),
        "semantic_cache_hit_rate": {str(t): {"true_hits": round(v["true"] / n, 4),
                                             "false_hits": round(v["false"] / n, 4)} for t, v in sem.items()},
        "paraphrase_recall": {str(t): round(sem_paraphrase[t] / max(1, n_para), 4) for t in taus},
        "note": ("repeat_rate is the ceiling for any answer cache keyed by source question. "
                 "exact_text_cache_hit_rate counts queries whose exact text was asked before on "
                 "the database. semantic_cache_hit_rate[tau] uses the SemanticCache rule (word "
                 "Jaccard >= tau with the closest earlier question): true_hits match the same "
                 "source question (same gold), false_hits match a different one (a wrong answer "
                 "if the cached SQL is submitted). paraphrase_recall: share of paraphrase queries "
                 "matched to their own source. All assume every earlier query was cached."),
    }


def main(argv=None):
    p = argparse.ArgumentParser()
    p.add_argument("--tasks", default=os.path.join(HERE, "..", "bird_meta", "subset.json"))
    p.add_argument("--parity", default=os.path.join(HERE, "..", "bird_meta", "parity.json"),
                   help="BIRD parity file; a companion with the new ids is written next to --out")
    p.add_argument("--split", default="heldout", help="heldout | design | all")
    p.add_argument("--dbs", default=None, help="comma list of db_ids (default: all)")
    p.add_argument("--n", type=int, default=600, help="number of queries in the stream")
    p.add_argument("--s", type=float, default=1.0, help="Zipf exponent")
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--paraphrase", default="rule", choices=["none", "rule", "llm"])
    p.add_argument("--paraphrase-frac", type=float, default=0.5,
                   help="share of repeats asked as a paraphrase (the rest are exact repeats)")
    p.add_argument("--max-variants", type=int, default=3, help="paraphrases per source question")
    p.add_argument("--base-url", default="http://localhost:8000/v1")
    p.add_argument("--model", default="Qwen/Qwen2.5-Coder-7B-Instruct")
    p.add_argument("--llm-workers", type=int, default=16)
    p.add_argument("--out", default=None)
    args = p.parse_args(argv)

    with open(args.tasks, encoding="utf-8") as f:
        tasks = json.load(f)
    if args.split != "all":
        tasks = [t for t in tasks if t.get("split") == args.split]
    by_db = OrderedDict()
    for t in tasks:
        by_db.setdefault(t["db_id"], []).append(t)
    if args.dbs:
        by_db = OrderedDict((d, by_db[d]) for d in args.dbs.split(",") if d in by_db)
    rng = random.Random(args.seed)
    ranked, probs = {}, {}
    for db, ts in by_db.items():
        order = sorted(ts, key=lambda t: t["question_id"])
        rng.shuffle(order)  # popularity rank is random w.r.t. difficulty
        ranked[db], probs[db] = order, zipf_probs(len(order), args.s)
    dbs = list(by_db)
    db_w = [len(by_db[d]) for d in dbs]

    draws = []  # (db, source task)
    for _ in range(args.n):
        db = rng.choices(dbs, weights=db_w)[0]
        draws.append((db, rng.choices(ranked[db], weights=probs[db])[0]))
    n_by_db = Counter(db for db, _ in draws)

    occ = Counter()
    plan = []
    for db, src in draws:
        k = occ[src["question_id"]]
        occ[src["question_id"]] += 1
        if k == 0:
            kind = "first"
        elif args.paraphrase != "none" and rng.random() < args.paraphrase_frac:
            kind = "paraphrase"
        else:
            kind = "exact"
        variant = rng.randrange(args.max_variants) if kind == "paraphrase" else None
        plan.append((src, k, kind, variant))
    need = OrderedDict((src["question_id"], src) for src, _, kind, _ in plan if kind == "paraphrase")

    pools, methods = {}, {}
    if args.paraphrase == "rule":
        for qid, src in need.items():
            pools[qid] = rule_paraphrases(src["question"], args.max_variants, args.seed)
            methods[qid] = ["rule"] * len(pools[qid])
    elif args.paraphrase == "llm":
        from rr.llm import OpenAICompatLLM
        llm = OpenAICompatLLM(args.base_url, args.model, temperature=0.8, max_tokens=160)

        def job(item):
            qid, src = item
            return qid, llm_paraphrases(llm, src["question"], args.max_variants, args.seed + qid)
        with ThreadPoolExecutor(max_workers=args.llm_workers) as ex:
            for qid, (pool, meth) in ex.map(job, need.items()):
                pools[qid], methods[qid] = pool, meth
                print(f"paraphrased q{qid}: {meth}", file=sys.stderr)

    stream = []
    for arrival, (src, k, kind, variant) in enumerate(plan):
        inst = {key: src[key] for key in ("db_id", "evidence", "difficulty", "split") if key in src}
        q, method = src["question"], None
        if kind == "paraphrase":
            pool = pools[src["question_id"]]
            variant = variant % len(pool)
            q, method = pool[variant], methods[src["question_id"]][variant]
        gold_target = src.get("gold_sql_target") or src.get("gold_sql") or src.get("SQL")
        inst.update(question_id=src["question_id"] * 1000 + k, source_id=src["question_id"],
                    question=q, source_question=src["question"], kind=kind, occurrence=k,
                    variant=variant, paraphrase_method=method, arrival=arrival,
                    gold_sql=gold_target, gold_sql_target=gold_target,
                    gold_sql_bird=src.get("gold_sql") or src.get("SQL"))
        stream.append(inst)
    assert len({t["question_id"] for t in stream}) == len(stream)

    tag = f"zipf_n{args.n}_s{args.s:g}_p{args.paraphrase_frac:g}_{args.paraphrase}_seed{args.seed}"
    out = args.out or os.path.join(HERE, "..", "bird_meta", f"{tag}.json")
    base = out[:-5] if out.endswith(".json") else out
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(stream, f, indent=1)
    stats = analyse(stream, probs, n_by_db)
    stats["params"] = vars(args) | {"tag": tag}
    stats["per_db_queries"] = dict(n_by_db)
    if methods:
        stats["paraphrase_methods"] = dict(Counter(m for ms in methods.values() for m in ms))
    with open(base + ".stats.json", "w", encoding="utf-8", newline="\n") as f:
        json.dump(stats, f, indent=1)
    if args.parity and os.path.exists(args.parity):
        with open(args.parity, encoding="utf-8") as f:
            parity = json.load(f)
        comp = dict(parity)
        for t in stream:
            if str(t["source_id"]) in parity:
                comp[str(t["question_id"])] = parity[str(t["source_id"])]
        with open(base + ".parity.json", "w", encoding="utf-8", newline="\n") as f:
            json.dump(comp, f)
    print(json.dumps({k: stats[k] for k in ("n", "unique_sources", "repeat_rate", "kinds",
                                            "exact_text_cache_hit_rate", "semantic_cache_hit_rate",
                                            "paraphrase_recall")}, indent=1))
    print(f"wrote {out}", file=sys.stderr)


if __name__ == "__main__":
    main()
