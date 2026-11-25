"""Database backends. DuckDB is the target engine; SQLite is kept for gold
parity checks and for local smoke tests where DuckDB is not installed."""
import sqlite3
import threading
import time
from dataclasses import dataclass, field


@dataclass
class ExecResult:
    columns: list = field(default_factory=list)
    rows: list = field(default_factory=list)
    error: str | None = None
    truncated: bool = False
    latency_s: float = 0.0


def qident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


class Backend:
    engine = "base"
    dialect = "SQL"

    def tables(self) -> list[str]:
        raise NotImplementedError

    def columns(self, table: str) -> list[tuple[str, str]]:
        raise NotImplementedError

    def execute(self, sql: str, max_rows: int | None = None, timeout_s: float = 30.0) -> ExecResult:
        raise NotImplementedError

    def resolve_table(self, name: str) -> str | None:
        name = name.strip().strip('"`[]').strip()
        tabs = self.tables()
        for t in tabs:
            if t == name:
                return t
        for t in tabs:
            if t.lower() == name.lower():
                return t
        return None

    def _fetch(self, cur, max_rows):
        cols = [d[0] for d in cur.description] if cur.description else []
        if max_rows is None:
            rows = cur.fetchall()
            return cols, rows, False
        rows = cur.fetchmany(max_rows + 1)
        return cols, rows[:max_rows], len(rows) > max_rows


class DuckDBBackend(Backend):
    engine = "duckdb"
    dialect = "DuckDB"

    def __init__(self, path: str, threads: int | None = None, writable: bool = False):
        import duckdb  # imported lazily so the rest of the package works without it

        # writable=True is only for the evolving-database experiments: the harness applies
        # changes through apply_change(); agent SQL still goes through execute(), which then
        # admits read-only statements only (the file must be a per-run copy, never the original)
        self.writable = writable
        self.con = duckdb.connect(path, read_only=not writable)
        if threads:
            self.con.execute(f"SET threads={int(threads)}")
        # no file access from agent SQL (read_csv('bird/subset.json') would expose gold),
        # then lock the settings so a query cannot SET them back
        self.con.execute("SET enable_external_access=false")
        self.con.execute("SET lock_configuration=true")
        self._tables = None
        self._cols = {}

    _READ_ONLY_TYPES = ("SELECT", "EXPLAIN")

    def _read_only_violation(self, sql):
        """On a writable connection, refuse any statement that is not a query."""
        try:
            stmts = self.con.extract_statements(sql)
        except Exception:  # noqa: BLE001 - a parse error is reported by execute() itself
            return None
        for s in stmts:
            kind = str(s.type).rsplit(".", 1)[-1]
            if kind not in self._READ_ONLY_TYPES:
                return f"Only read-only queries are allowed (got a {kind} statement)."
        return None

    def apply_change(self, sql: str):
        """Harness-only: apply a data or schema change, then drop the catalog caches."""
        if not self.writable:
            raise RuntimeError("apply_change needs a writable backend")
        self.con.execute(sql)
        self._tables = None
        self._cols = {}

    def tables(self):
        if self._tables is None:
            self._tables = [r[0] for r in self.con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema='main' ORDER BY table_name").fetchall()]
        return self._tables

    def columns(self, table):
        if table not in self._cols:
            self._cols[table] = [(r[0], r[1]) for r in self.con.execute(
                "SELECT column_name, data_type FROM information_schema.columns "
                "WHERE table_schema='main' AND table_name=? ORDER BY ordinal_position",
                [table]).fetchall()]
        return self._cols[table]

    def execute(self, sql, max_rows=None, timeout_s=30.0):
        if self.writable:
            bad = self._read_only_violation(sql)
            if bad:
                return ExecResult(error=bad)
        cur = self.con.cursor()
        timer = threading.Timer(timeout_s, cur.interrupt)
        t0 = time.perf_counter()
        timer.start()
        try:
            cur.execute(sql)
            cols, rows, trunc = self._fetch(cur, max_rows)
            return ExecResult(cols, rows, None, trunc, time.perf_counter() - t0)
        except Exception as e:  # noqa: BLE001 - every engine error goes back to the agent
            msg = str(e)
            if "INTERRUPT" in msg.upper():
                msg = f"Query timed out after {timeout_s:.0f}s"
            return ExecResult(error=msg, latency_s=time.perf_counter() - t0)
        finally:
            timer.cancel()
            cur.close()


class SQLiteBackend(Backend):
    engine = "sqlite"
    dialect = "SQLite"

    def __init__(self, path: str):
        self.con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, check_same_thread=False)
        self.con.text_factory = lambda b: b.decode("utf-8", errors="replace")
        self._tables = None
        self._cols = {}

    def tables(self):
        if self._tables is None:
            self._tables = [r[0] for r in self.con.execute(
                "SELECT name FROM sqlite_master WHERE type='table' "
                "AND name NOT LIKE 'sqlite_%' ORDER BY name").fetchall()]
        return self._tables

    def columns(self, table):
        if table not in self._cols:
            self._cols[table] = [(r[1], r[2] or "") for r in self.con.execute(
                f"PRAGMA table_info({qident(table)})").fetchall()]
        return self._cols[table]

    def execute(self, sql, max_rows=None, timeout_s=30.0):
        t0 = time.perf_counter()
        deadline = t0 + timeout_s
        self.con.set_progress_handler(lambda: 1 if time.perf_counter() > deadline else 0, 10000)
        try:
            cur = self.con.execute(sql)
            cols, rows, trunc = self._fetch(cur, max_rows)
            return ExecResult(cols, rows, None, trunc, time.perf_counter() - t0)
        except Exception as e:  # noqa: BLE001
            msg = str(e)
            if "interrupted" in msg.lower():
                msg = f"Query timed out after {timeout_s:.0f}s"
            return ExecResult(error=msg, latency_s=time.perf_counter() - t0)
        finally:
            self.con.set_progress_handler(None, 0)


def open_backend(engine: str, path: str, threads: int | None = None, writable: bool = False) -> Backend:
    if engine == "duckdb":
        return DuckDBBackend(path, threads=threads, writable=writable)
    if writable:
        raise ValueError("writable backends are DuckDB only")
    if engine == "sqlite":
        return SQLiteBackend(path)
    raise ValueError(f"unknown engine {engine}")


def db_path(engine: str, db_dir: str, db_id: str) -> str:
    """DuckDB files are <db_dir>/<db_id>.duckdb (from prepare_bird.py);
    SQLite files keep BIRD's layout <db_dir>/<db_id>/<db_id>.sqlite."""
    import os

    if engine == "duckdb":
        return os.path.join(db_dir, f"{db_id}.duckdb")
    return os.path.join(db_dir, db_id, f"{db_id}.sqlite")
