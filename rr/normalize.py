"""Result normalization so that SQLite and DuckDB results compare equal.

Scoring follows BIRD execution accuracy: a prediction is correct when the
*set* of result rows equals the gold set. Values are normalized first so that
engine differences (Decimal vs float, datetime objects vs ISO strings,
1 vs 1.0) do not count as mismatches.
"""
import datetime
import decimal
import hashlib
import math


def norm_val(v, float_sig=None):
    if v is None:
        return None
    if isinstance(v, bool):
        return int(v)
    if isinstance(v, decimal.Decimal):
        v = float(v)
    if isinstance(v, float):
        if math.isnan(v):
            return "nan"
        if float_sig:
            # DuckDB REAL is 32-bit (SQLite REAL is 64-bit): CAST(x AS REAL) agrees with
            # gold to ~7 significant digits only
            v = float(f"{v:.{float_sig}g}")
        if v.is_integer():
            return int(v)
        return round(v, 9)
    if isinstance(v, datetime.datetime):
        return v.isoformat(sep=" ")
    if isinstance(v, (datetime.date, datetime.time)):
        return v.isoformat()
    if isinstance(v, (bytes, bytearray, memoryview)):
        return bytes(v).hex()
    if isinstance(v, (int, str)):
        return v
    return str(v)


def result_key(rows, float_sig=None):
    """Return (sha1 of the normalized row set, number of distinct rows)."""
    s = {tuple(norm_val(x, float_sig) for x in r) for r in rows}
    blob = "\n".join(sorted(repr(t) for t in s))
    return hashlib.sha1(blob.encode("utf-8")).hexdigest(), len(s)
