"""The agent's tools. Every call returns a ToolResult with timing so the
characterization can split time between the LLM and the database."""
from dataclasses import dataclass

from .db import Backend, qident

TOOL_NAMES = ("list_tables", "describe_table", "run_sql", "submit")


@dataclass
class ToolResult:
    text: str
    error: bool = False
    n_rows: int | None = None
    truncated: bool = False
    db_latency_s: float = 0.0
    db_queries: int = 0
    served_by: str = "db"  # "db", or the mechanism that answered without the database


def _cell(v, max_chars):
    s = "NULL" if v is None else str(v)
    s = s.replace("\n", " ")
    return s if len(s) <= max_chars else s[: max_chars - 3] + "..."


def format_rows(columns, rows, truncated, max_chars):
    if not columns:
        return "(statement returned no result set)"
    lines = [" | ".join(columns)]
    for r in rows:
        lines.append(" | ".join(_cell(v, max_chars) for v in r))
    if not rows:
        lines.append("(0 rows)")
    elif truncated:
        lines.append(f"... (showing first {len(rows)} rows; more rows exist)")
    else:
        lines.append(f"({len(rows)} rows)")
    return "\n".join(lines)


class ToolEnv:
    def __init__(self, backend: Backend, max_rows=20, max_cell_chars=80,
                 sample_rows=3, timeout_s=30.0):
        self.db = backend
        self.max_rows = max_rows
        self.max_cell_chars = max_cell_chars
        self.sample_rows = sample_rows
        self.timeout_s = timeout_s
        self.max_describe_chars = 3900  # under the agent's 4000-char observation cap
        # SQL that already timed out on this backend is answered with the same error at once:
        # DuckDB's interrupt does not stop every plan (v4_no_thoughts q710 re-ran one timing-out
        # query 15 times, 3,197 s of DB time, which starved the VM's CPUs for other workers)
        self._timed_out = set()

    # --- tools -----------------------------------------------------------
    def list_tables(self, _arg="") -> ToolResult:
        tabs = self.db.tables()
        return ToolResult("Tables: " + ", ".join(tabs), n_rows=len(tabs), db_queries=1)

    def describe_table(self, arg: str) -> ToolResult:
        name = self.db.resolve_table(arg)
        if name is None:
            return ToolResult(f"Error: no table named {arg.strip()!r}. "
                              f"Tables: {', '.join(self.db.tables())}", error=True, db_queries=1)
        cols = self.db.columns(name)
        sample = self.db.execute(f"SELECT * FROM {qident(name)} LIMIT {self.sample_rows}",
                                 max_rows=self.sample_rows, timeout_s=self.timeout_s)
        # Wide tables (cards: 74 columns, Match: 115) overflowed the 4000-char observation cap and
        # lost their last columns (cards.uuid, a join key). Shrink the example values, then drop
        # them, so every column name is always shown.
        for n_ex, width in ((len(sample.rows or []), 40), (1, 20), (0, 0)):
            lines = [f"Table {name} columns:"]
            for i, (c, t) in enumerate(cols):
                ex = ""
                if n_ex and not sample.error and sample.rows:
                    vals = [_cell(r[i], width) for r in sample.rows[:n_ex] if i < len(r)]
                    ex = "  e.g. " + ", ".join(vals)
                lines.append(f"- {c} ({t}){ex}")
            text = "\n".join(lines)
            if len(text) <= self.max_describe_chars:
                break
        return ToolResult(text, n_rows=len(cols), db_latency_s=sample.latency_s, db_queries=2)

    def run_sql(self, sql: str) -> ToolResult:
        if sql.strip().lower() in ("", "none", "null"):
            # DuckDB's own message here is 'No open result set', which the agent cannot act on
            return ToolResult("Error: empty query. Put the full SQL query after 'Action Input:'.",
                              error=True)
        key = " ".join(sql.split()).lower()
        if key in self._timed_out:
            return ToolResult(f"Error: Query timed out after {self.timeout_s:.0f}s (this exact query "
                              "already timed out; it was not run again)", error=True, served_by="harness")
        res = self.db.execute(sql, max_rows=self.max_rows, timeout_s=self.timeout_s)
        if res.error:
            if "timed out" in res.error.lower() or res.latency_s > self.timeout_s:
                self._timed_out.add(key)
            return ToolResult(f"Error: {res.error}", error=True,
                              db_latency_s=res.latency_s, db_queries=1)
        if res.latency_s > self.timeout_s:
            self._timed_out.add(key)  # finished only after the deadline: the interrupt was ignored
        return ToolResult(format_rows(res.columns, res.rows, res.truncated, self.max_cell_chars),
                          n_rows=len(res.rows), truncated=res.truncated,
                          db_latency_s=res.latency_s, db_queries=1)

    def submit(self, sql: str) -> ToolResult:
        # The final query is executed so that an invalid submission is
        # returned to the agent instead of ending the task (same for all runs).
        r = self.run_sql(sql)
        if r.error:
            r.text = r.text + "\nYour submission failed to execute; fix it and submit again."
        else:
            r.text = "Submitted. Result preview:\n" + r.text
        return r

    def call(self, action: str, arg: str) -> ToolResult:
        fn = getattr(self, action, None)
        if action not in TOOL_NAMES or fn is None:
            return ToolResult(f"Error: unknown action {action!r}. Use one of: {', '.join(TOOL_NAMES)}",
                              error=True)
        return fn(arg)
