"""Lightweight SQL helpers used for step labeling and memory capture.

Regex-based on purpose: they must work on the broken, partial SQL agents
write, and they keep the harness free of parser dependencies. They are
heuristics; the labels they produce are reported as such.
"""
import re

_WS = re.compile(r"\s+")
_IDENT = r'(?:"[^"]+"|`[^`]+`|\[[^\]]+\]|[A-Za-z_][\w$]*)'


def norm_sql(sql: str) -> str:
    s = sql.strip().rstrip(";").strip()
    s = _WS.sub(" ", s)
    return s.lower()


def unquote(name: str) -> str:
    name = name.strip()
    if len(name) >= 2 and name[0] in '"`[' and name[-1] in '"`]':
        return name[1:-1]
    return name


def tables_in(sql: str) -> list[str]:
    """Table names after FROM / JOIN (best effort, ignores subquery aliases)."""
    out = []
    for m in re.finditer(rf"\b(?:from|join)\s+({_IDENT})", sql, re.I):
        t = unquote(m.group(1))
        if t.lower() != "select" and t not in out:
            out.append(t)
    return out


def alias_map(sql: str) -> dict[str, str]:
    """alias -> table for 'FROM t AS a' / 'JOIN t a'."""
    amap = {}
    kw = {"on", "where", "join", "inner", "left", "right", "full", "cross",
          "group", "order", "limit", "having", "union", "natural", "using", "outer"}
    for m in re.finditer(rf"\b(?:from|join)\s+({_IDENT})(?:\s+(?:as\s+)?({_IDENT}))?", sql, re.I):
        t = unquote(m.group(1))
        a = m.group(2)
        amap[t.lower()] = t
        if a and unquote(a).lower() not in kw:
            amap[unquote(a).lower()] = t
    return amap


def join_conditions(sql: str) -> list[str]:
    """Canonical 'tableA.col = tableB.col' strings from ON clauses."""
    amap = alias_map(sql)
    out = []
    pat = rf"({_IDENT})\s*\.\s*({_IDENT})\s*=\s*({_IDENT})\s*\.\s*({_IDENT})"
    for on in re.finditer(r"\bon\b(.*?)(?=\b(?:join|where|group|order|limit|left|inner|right|cross)\b|$)",
                          sql, re.I | re.S):
        for m in re.finditer(pat, on.group(1)):
            a, ca, b, cb = (unquote(x) for x in m.groups())
            ta = amap.get(a.lower(), a)
            tb = amap.get(b.lower(), b)
            sides = sorted([f"{ta}.{ca}", f"{tb}.{cb}"], key=str.lower)
            cond = f"{sides[0]} = {sides[1]}"
            if cond not in out:
                out.append(cond)
    return out


_DISTINCT_PROBE = re.compile(
    rf"^\s*select\s+distinct\s+({_IDENT})\s+from\s+({_IDENT})\s*(?:limit\s+\d+)?\s*;?\s*$", re.I)


def distinct_probe(sql: str):
    """If sql is 'SELECT DISTINCT col FROM t [LIMIT n]', return (table, col)."""
    m = _DISTINCT_PROBE.match(sql.strip())
    if not m:
        return None
    return unquote(m.group(2)), unquote(m.group(1))


_AGG = re.compile(r"\b(count|sum|avg|min|max)\s*\(", re.I)
_LIMIT = re.compile(r"\blimit\s+(\d+)", re.I)


def is_metadata_query(sql: str) -> bool:
    s = sql.lower()
    return any(k in s for k in ("information_schema", "sqlite_master", "pragma ",
                                "duckdb_tables", "duckdb_columns", "describe ", "show tables"))


def is_value_probe(sql: str) -> bool:
    """Small look at raw values: DISTINCT probes or a small LIMIT on one table
    with no aggregates and no joins."""
    if distinct_probe(sql):
        return True
    lim = _LIMIT.search(sql)
    if lim and int(lim.group(1)) <= 20 and not _AGG.search(sql) and \
            not re.search(r"\bjoin\b", sql, re.I) and len(tables_in(sql)) == 1:
        return True
    return False
