#!/usr/bin/env python3
"""Group the questions excluded by the parity check by cause (regex on the
DuckDB error text), so the counts in results.md and the slides are reproducible.
  python scripts/exclusion_causes.py bird_meta/excluded.json
"""
import collections
import json
import re
import sys

CAUSES = [  # first match wins, checked on target_error rows only
    ("strftime on text dates", r"strftime"),
    ("Bare columns outside GROUP BY", r"must appear in the GROUP BY"),
    ("iif / julianday / datetime", r"\biif\b|julianday|datetime"),
    ("Casts of non-numeric text", r"Conversion Error|Could not convert"),
    ("Type mismatches (text vs number, boolean math)", r"Cannot compare|Cannot mix|No function matches"),
]


def cause(x):
    if x["status"] == "mismatch":
        return "Different result (LIMIT ties, case-sensitive LIKE, integer division)"
    if x["status"] == "sqlite_error":
        return "Gold SQL times out on SQLite"
    for name, pat in CAUSES:
        if re.search(pat, x["error"], re.I):
            return name
    return "Other (parser errors, multi-row scalar subquery)"


def main():
    with open(sys.argv[1], encoding="utf-8") as f:
        excluded = json.load(f)
    by = collections.Counter(cause(x) for x in excluded.values())
    for name, n in by.most_common():
        print(f"{n:4d}  {name}")
    print(f"{sum(by.values()):4d}  total")


if __name__ == "__main__":
    main()
