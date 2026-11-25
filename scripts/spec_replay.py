#!/usr/bin/env python3
"""Offline replay of model-free speculative decoding on saved greedy trajectories.

Under greedy decoding a drafted token is accepted exactly when it equals the token
the model produced, so replaying the saved outputs gives the exact number of
forward passes a draft source would need (verification cost is not modelled:
the result is decode passes per output token, not seconds).

Draft sources (longest suffix match of length 2..MAX_N over the source, then up to
K drafted tokens, as in prompt-lookup / n-gram drafting):
  prompt      the current request: memory block, question, earlier steps and observations
  db          outputs of earlier questions on the same database (per-database pool)
  global      outputs of all earlier questions on every database (SuffixDecoding-style
              global cache; databases are interleaved round-robin in question order)
  facts       the database's memory facts as rendered text (memory runs only)

Usage: python scripts/spec_replay.py results/v3/baseline [results/v3/combo ...] [--k 5]
Needs the `tokenizers` and `huggingface_hub` packages (Qwen2.5-Coder tokenizer).
"""
import argparse
import gzip
import json
import os
from collections import defaultdict

MAX_N = 6


class Pool:
    def __init__(self):
        self.seq, self.idx = [], {}

    def add(self, toks):
        for t in toks:
            self.seq.append(t)
            n = len(self.seq)
            for k in range(2, MAX_N + 1):
                if n >= k:
                    self.idx[tuple(self.seq[n - k:n])] = n  # latest occurrence -> continuation start

    def draft(self, hist, k):
        for m in range(min(MAX_N, len(hist)), 1, -1):
            p = self.idx.get(tuple(hist[-m:]))
            if p is not None and p < len(self.seq):
                return self.seq[p:p + k]
        return []


def passes_for(out, hist, pools, k):
    """Forward passes to emit `out` when each pass verifies the best draft of any pool."""
    hist, i, passes = list(hist), 0, 0
    local = Pool()  # the tokens generated so far in this step are also a source
    while i < len(out):
        best = 0
        for p in pools + [local]:
            d = p.draft(hist, k)
            a = 0
            while a < len(d) and i + a < len(out) and d[a] == out[i + a]:
                a += 1
            best = max(best, a)
        step = best + 1  # accepted drafts plus the one token the pass itself produces
        local.add(out[i:i + step])
        hist += out[i:i + step]
        i += step
        passes += 1
    return passes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("runs", nargs="+")
    ap.add_argument("--k", type=int, default=5, help="drafted tokens per pass")
    ap.add_argument("--split", default="heldout")
    a = ap.parse_args()
    from huggingface_hub import hf_hub_download
    from tokenizers import Tokenizer
    tk = Tokenizer.from_file(hf_hub_download("Qwen/Qwen2.5-Coder-7B-Instruct", "tokenizer.json"))
    enc = lambda s: tk.encode(s or "", add_special_tokens=False).ids  # noqa: E731

    modes = {"none": (), "prompt": ("prompt",), "prompt+db": ("prompt", "db"),
             "prompt+global": ("prompt", "global"), "prompt+db+facts": ("prompt", "db", "facts")}
    for run in a.runs:
        with gzip.open(os.path.join(run, "scored.jsonl.gz"), "rt", encoding="utf-8") as f:
            recs = [json.loads(x) for x in f]
        bydb = defaultdict(list)
        for r in recs:
            bydb[r["db_id"]].append(r)
        for v in bydb.values():
            v.sort(key=lambda r: r.get("order_in_db", 0))
        # interleave databases round-robin for the global pool (runs process them in parallel)
        order, rounds = [], max(len(v) for v in bydb.values())
        for i in range(rounds):
            for v in bydb.values():
                if i < len(v):
                    order.append(v[i])
        dbpool, glob = defaultdict(Pool), Pool()
        tot = defaultdict(lambda: [0, 0])
        for r in order:
            facts = Pool()
            facts.add(enc(r.get("memory_prefix") or ""))
            ctx = enc((r.get("memory_prefix") or "") + "\n" + (r.get("notes_injected") or "") + "\n" +
                      r["question"] + "\n" + (r.get("evidence") or ""))
            prompt = Pool()
            prompt.add(ctx)
            src = {"prompt": prompt, "db": dbpool[r["db_id"]], "global": glob, "facts": facts}
            outs = []
            for st in r["steps"]:
                out = enc(st["raw"])
                outs.append(out)
                if r.get("split") == a.split or a.split == "all":
                    for m, names in modes.items():
                        p = len(out) if not names else passes_for(out, ctx, [src[n] for n in names], a.k)
                        tot[m][0] += len(out)
                        tot[m][1] += p
                prompt.add(out + enc("\nObservation: " + (st.get("obs") or "")))
                ctx += out + enc("\nObservation: " + (st.get("obs") or ""))
            for out in outs:
                dbpool[r["db_id"]].add(out)
                glob.add(out)
        print(f"== {run}  (k={a.k}, split={a.split})")
        for m, (t, p) in tot.items():
            print(f"  {m:18s} output_tokens={t:7d} passes={p:7d} tokens/pass={t / max(1, p):.2f}")


if __name__ == "__main__":
    main()
