"""Shared helpers for the offline checks (scripts/analysis/offline_checks/*).

Everything here streams: run records are read one line at a time from scored.jsonl.gz and only
the fields a check needs are kept, so the checks run on a laptop with ~1 GB of free RAM.
DuckDB connections get an explicit memory limit and thread count.

Outputs go to results/analysis/offline_checks/.
"""
import gzip
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", ".."))
RESULTS = os.path.join(ROOT, "results")
OUT = os.path.join(RESULTS, "analysis", "offline_checks")
DEFAULT_DB_DIR = os.path.join(os.path.dirname(ROOT), "bird_duckdb", "duckdb")
sys.path.insert(0, ROOT)

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")


def out_path(*parts):
    os.makedirs(OUT, exist_ok=True)
    return os.path.join(OUT, *parts)


def write_json(path, obj):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(obj, f, indent=1, default=str)


def write_csv(path, rows, cols=None):
    import csv
    if not rows:
        open(path, "w").close()
        return
    cols = cols or list(rows[0].keys())
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow({k: (f"{v:.6g}" if isinstance(v, float) else v) for k, v in r.items()})


def stream(run_dir, keep=None):
    """Yield records of <run_dir>/scored.jsonl.gz one at a time (optionally only `keep` fields)."""
    with gzip.open(os.path.join(run_dir, "scored.jsonl.gz"), "rt", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            r["question_id"] = int(r["question_id"])
            yield {k: r.get(k) for k in keep} if keep else r


def is_correct(r):
    if isinstance(r.get("online_score"), dict):
        return bool(r["online_score"].get("correct"))
    return bool(r.get("correct"))


def open_duckdb(path, threads=2, writable=False, memory_limit="300MB"):
    """rr.db.DuckDBBackend with a memory limit (set before the configuration is locked)."""
    import duckdb
    from rr.db import DuckDBBackend

    be = DuckDBBackend.__new__(DuckDBBackend)
    be.writable = writable
    import gc
    import time
    for attempt in range(6):
        try:
            be.con = duckdb.connect(path, read_only=not writable, config={"memory_limit": memory_limit})
            break
        except (duckdb.IOException, MemoryError):  # Windows: transient "insufficient system resources"
            if attempt == 5:
                raise
            gc.collect()
            time.sleep(5 * (attempt + 1))
    be.con.execute(f"SET threads={int(threads)}")
    be.con.execute("SET enable_external_access=false")
    be._tables = None
    be._cols = {}
    return be


def md_table(rows, cols, headers=None):
    headers = headers or cols
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(cols)]
    for r in rows:
        out.append("| " + " | ".join(_fmt(r.get(c, "")) for c in cols) + " |")
    return "\n".join(out)


def _fmt(v):
    if isinstance(v, float):
        return f"{v:.4g}"
    return str(v)
