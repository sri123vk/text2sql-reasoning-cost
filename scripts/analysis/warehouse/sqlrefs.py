"""Referenced base tables and columns of a SQL query, qualified against a DuckDB catalog.

Order of attempts (the method used is reported per query):
  qualify   sqlglot parse (duckdb dialect) + optimizer.qualify with the catalog schema
            (stars expanded, columns bound to their source); then every scope's columns whose
            source is a base table. COUNT(*) reads no column (as in BigQuery).
  heuristic sqlglot parse succeeded but qualify failed: base tables from Table nodes; each
            Column node is bound through the alias map, or to every referenced table that
            has a column of that name; a projection star reads all columns of the tables.
  regex     sqlglot could not parse: a table is referenced if its name occurs as a word, a
            column if its name occurs as a word (or quoted) and it belongs to such a table.
"""
import re

import sqlglot
from sqlglot import exp
from sqlglot.optimizer.qualify import qualify
from sqlglot.optimizer.scope import traverse_scope


def _norm(name):
    return (name or "").lower()


def _qualify_refs(tree, cat, schema):
    q = qualify(tree, schema=schema, dialect="duckdb", validate_qualify_columns=False,
                quote_identifiers=False, identify=False)
    tables, cols = set(), set()
    for scope in traverse_scope(q):
        for src in scope.sources.values():
            if isinstance(src, exp.Table) and _norm(src.name) in cat.cols:
                tables.add(_norm(src.name))
        for col in scope.columns:
            src = scope.sources.get(col.table)
            if isinstance(src, exp.Table):
                t = _norm(src.name)
                if col.name.lower() in cat.cols.get(t, {}):
                    cols.add((t, col.name.lower()))
            elif not col.table:
                # unbound (e.g. column missing from the catalog): bind by name if unique
                homes = [_norm(s.name) for s in scope.sources.values() if isinstance(s, exp.Table)
                         and col.name.lower() in cat.cols.get(_norm(s.name), {})]
                if len(homes) == 1:
                    cols.add((homes[0], col.name.lower()))
    return tables, cols


def _heuristic_refs(tree, cat):
    ctes = {_norm(c.alias) for c in tree.find_all(exp.CTE)}
    alias, tables = {}, set()
    for t in tree.find_all(exp.Table):
        n = _norm(t.name)
        if n in cat.cols and n not in ctes:
            tables.add(n)
            alias[n] = n
            if t.alias:
                alias[_norm(t.alias)] = n
    cols = set()
    for c in tree.find_all(exp.Column):
        cn = c.name.lower()
        if c.table and _norm(c.table) in alias:
            t = alias[_norm(c.table)]
            if cn in cat.cols[t]:
                cols.add((t, cn))
                continue
        for t in tables:
            if cn in cat.cols[t]:
                cols.add((t, cn))
    for s in tree.find_all(exp.Star):
        if isinstance(s.parent, exp.Count):
            continue
        tgt = s.parent.table if isinstance(s.parent, exp.Column) and s.parent.table else None
        for t in ([alias[_norm(tgt)]] if tgt and _norm(tgt) in alias else tables):
            cols.update((t, c) for c in cat.cols[t])
    return tables, cols


def _regex_refs(sql, cat):
    low = sql.lower()
    tables = {t for t in cat.cols if re.search(r'(?<![\w])"?' + re.escape(t) + r'"?(?![\w])', low)}
    cols = set()
    star = re.search(r"select\s+(distinct\s+)?\*", low) is not None
    for t in tables:
        for c in cat.cols[t]:
            if star or re.search(r'(?<![\w])' + re.escape(c) + r'(?![\w])', low):
                cols.add((t, c))
    return tables, cols


def refs(sql, cat, schema):
    """-> (tables:set, cols:set[(table, col)], method)."""
    trees = None
    for text in (sql, sql.replace("`", '"')):  # MySQL/SQLite-style backtick identifiers
        try:
            trees = [t for t in sqlglot.parse(text, read="duckdb") if t is not None]
            if trees:
                break
        except Exception:  # noqa: BLE001
            trees = None
    if not trees:
        t, c = _regex_refs(sql, cat)
        return t, c, "regex"
    tables, cols, method = set(), set(), "qualify"
    for tree in trees:
        try:
            t, c = _qualify_refs(tree.copy(), cat, schema)
        except Exception:  # noqa: BLE001
            t, c = _heuristic_refs(tree, cat)
            method = "heuristic"
        tables |= t
        cols |= c
    return tables, cols, method
