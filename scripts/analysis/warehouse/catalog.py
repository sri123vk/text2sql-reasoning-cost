"""Per-database column catalog with BigQuery-style logical byte sizes.

BigQuery on-demand pricing bills *logical* (uncompressed) bytes of the columns a query
reads. Per BigQuery's data-size rules: INT64 / FLOAT64 / DATE / DATETIME / TIME / TIMESTAMP
8 bytes, BOOL 1 byte, NUMERIC 16 bytes, BIGNUMERIC 32 bytes, STRING / BYTES 2 bytes + the
UTF-8 length, and NULL values 0 bytes. We compute exactly that for every column of the BIRD
DuckDB databases (one full pass per column), so 'bytes of column c' is what a full-column
scan would be billed at 1x data size.

Cached per database as JSON in results/analysis/warehouse/cache/catalog_<db>.json.
"""
import json
import os

FIXED = {  # DuckDB type prefix -> BigQuery logical bytes per non-NULL value
    "BOOLEAN": 1, "TINYINT": 8, "SMALLINT": 8, "INTEGER": 8, "BIGINT": 8, "HUGEINT": 16,
    "UTINYINT": 8, "USMALLINT": 8, "UINTEGER": 8, "UBIGINT": 8, "UHUGEINT": 16,
    "FLOAT": 8, "REAL": 8, "DOUBLE": 8, "DATE": 8, "TIME": 8, "TIMESTAMP": 8, "INTERVAL": 16,
    "UUID": 16,
}
VARLEN = ("VARCHAR", "BLOB", "BIT", "JSON")


def _bq_width(dtype):
    t = dtype.upper()
    if t.startswith("DECIMAL") or t.startswith("NUMERIC"):
        try:
            prec = int(t.split("(")[1].split(",")[0])
        except (IndexError, ValueError):
            prec = 18
        return 16 if prec <= 38 else 32
    for k, w in FIXED.items():
        if t.startswith(k):
            return w
    return None  # variable length (or nested: priced via its text length)


def _qi(name):
    return '"' + name.replace('"', '""') + '"'


def build(db_path):
    import duckdb
    con = duckdb.connect(db_path, read_only=True)
    cols = con.execute("SELECT table_name, column_name, data_type FROM information_schema.columns "
                       "WHERE table_schema='main' ORDER BY table_name, ordinal_position").fetchall()
    tables = {}
    for t, c, ty in cols:
        tables.setdefault(t, {"rows": None, "columns": {}})["columns"][c] = {"type": ty}
    for t, info in tables.items():
        exprs = ["COUNT(*)"]
        order = []
        for c, ci in info["columns"].items():
            w = _bq_width(ci["type"])
            if w is None:
                exprs.append(f"COALESCE(SUM(2 + octet_length(CAST({_qi(c)} AS BLOB))), 0)"
                             if ci["type"].upper().startswith("BLOB") else
                             f"COALESCE(SUM(2 + strlen(CAST({_qi(c)} AS VARCHAR))), 0)")
            else:
                exprs.append(f"COUNT({_qi(c)}) * {w}")
            order.append(c)
        row = con.execute(f"SELECT {', '.join(exprs)} FROM {_qi(t)}").fetchone()
        info["rows"] = int(row[0])
        for c, b in zip(order, row[1:]):
            info["columns"][c]["bytes"] = int(b or 0)
        info["bytes"] = sum(ci["bytes"] for ci in info["columns"].values())
    con.close()
    return tables


def load(db, db_dir, cache_dir):
    os.makedirs(cache_dir, exist_ok=True)
    p = os.path.join(cache_dir, f"catalog_{db}.json")
    if os.path.exists(p):
        return json.load(open(p, encoding="utf-8"))
    cat = build(os.path.join(db_dir, f"{db}.duckdb"))
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump(cat, f, indent=1)
    return cat


class Catalog:
    """Case-insensitive lookup over one database's catalog (DuckDB is case-insensitive)."""

    def __init__(self, raw):
        self.raw = raw
        self.tables = {t.lower(): t for t in raw}
        self.cols = {t.lower(): {c.lower(): ci for c, ci in info["columns"].items()} for t, info in raw.items()}

    def sqlglot_schema(self):
        return {t.lower(): {c.lower(): ci["type"] for c, ci in info["columns"].items()}
                for t, info in self.raw.items()}

    def col_bytes(self, t, c):
        ci = self.cols.get(t, {}).get(c)
        return ci["bytes"] if ci else 0

    def table_bytes(self, t):
        return sum(ci["bytes"] for ci in self.cols.get(t, {}).values())

    def total_bytes(self):
        return sum(self.table_bytes(t) for t in self.cols)
