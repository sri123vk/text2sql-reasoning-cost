"""ReAct text-to-SQL agent with per-step instrumentation.

The loop is deliberately plain (the agent is the object of study, not a
contribution). Mechanisms plug in through hooks in mechanisms.py; with no
mechanisms enabled this is the baseline.
"""
import re
import time

from .tools import TOOL_NAMES, ToolEnv, ToolResult

SYSTEM_PROMPT = """You are a careful data analyst. Answer the user's question by writing one SQL query for a {dialect} database. You start without seeing the schema, so use the tools to explore it.

Tools:
- list_tables: list all tables. Action Input: none
- describe_table: show a table's columns, types and {sample_rows} example rows. Action Input: the table name
- run_sql: run one read-only SQL query and see up to {max_rows} result rows. Action Input: the SQL query
- submit: submit the final SQL query that answers the question. This ends the task. Action Input: the SQL query

Respond in exactly this format, with one action per turn:
Thought: <your reasoning>
Action: <one of list_tables, describe_table, run_sql, submit>
Action Input: <input>

Wait for the Observation before the next action. Quote table or column names that contain spaces or special characters with double quotes. Return only the columns the question asks for."""

STOP = ["\nObservation:", "Observation:"]

# Qwen often writes the argument on the Action line ('Action: run_sql "SELECT ..."')
# instead of on an 'Action Input:' line; accept both (pilot: 140 of 160 format errors).
_TOOL_ALT = "|".join(TOOL_NAMES)
_ACTION = re.compile(rf"^\s*Action\s*:\s*((?:{_TOOL_ALT})\b|[A-Za-z_]+[ \t]*$)(.*)", re.I | re.M | re.S)
_INPUT = re.compile(r"^\s*Action\s*Input\s*:\s*(.*)", re.I | re.M | re.S)
_FENCE = re.compile(r"^```[a-zA-Z]*\s*|\s*```\s*$")
_CODE_BLOCK = re.compile(r"```[a-zA-Z]*\s*(.*?)```", re.S)
_SQL_LABEL = re.compile(r"^(?:submit\s*:\s*)?(?:(?:final\s+)?(?:sql\s+)?(?:query|sql)\s*:\s*)?", re.I)
_QUERY = re.compile(r"\(?\s*(SELECT|WITH|FROM|VALUES|DESCRIBE|SHOW|PRAGMA|EXPLAIN)\b", re.I)
_NEXT_ACTION = re.compile(r"^\s*Action\s*:", re.I | re.M)
# A reply with no Action line that ends in e.g. 'Final SQL Query: SELECT ...' (v3 review:
# baseline heldout 59 steps, 7 questions, 6 at the step limit) is read as a submit.
_FINAL_LABEL = re.compile(r"^\s*(?:submit|final\s+(?:sql\s+)?(?:query|answer|sql))\s*:\s*(.*)",
                          re.I | re.M | re.S)


def _strip_thought(t: str) -> str:
    t = t.strip()
    return t[8:].strip() if t.lower().startswith("thought:") else t


def parse_action(text: str):
    """Return (thought, action, arg) or None if the output is malformed."""
    m = _ACTION.search(text)
    if not m:
        return _parse_final_label(text)
    action = m.group(1).strip().lower()
    thought = _strip_thought(text[: m.start()])
    im = _INPUT.search(text, m.end(1))
    arg = (im.group(1) if im else m.group(2)).split("Observation:")[0]
    nxt = _NEXT_ACTION.search(arg)  # a second Action line ends this argument
    if nxt:
        arg = arg[: nxt.start()]
    arg = arg.strip()
    if action in ("run_sql", "submit"):
        # Pilot v2: SQL labelled 'Final SQL Query:', or only in a code block above a bare Action line.
        arg = _SQL_LABEL.sub("", arg)
        arg = _FENCE.sub("", arg).strip().replace('\\"', '"')
        if not _QUERY.match(_unwrap_sql(arg)):
            # empty, 'None', or 'The SQL query provided above': take the reply's last SQL block
            blocks = [b for b in _CODE_BLOCK.findall(text) if _QUERY.match(b.strip())]
            if blocks:
                arg = blocks[-1]
        arg = _unwrap_sql(arg)
    else:
        arg = _FENCE.sub("", arg).strip()
        if action == "describe_table":
            arg = arg.splitlines()[0].strip() if arg else ""
        for q in ('"""', '"', "'", "`"):
            if len(arg) >= 2 * len(q) and arg.startswith(q) and arg.endswith(q):
                arg = arg[len(q):-len(q)].strip()
                break
    return thought, action, arg


def _parse_final_label(text: str):
    fm = _FINAL_LABEL.search(text)
    if not fm:
        return None
    rest = fm.group(1)
    blocks = _CODE_BLOCK.findall(rest)
    sql = _unwrap_sql(_FENCE.sub("", blocks[0] if blocks else rest.split("\n\n")[0]).strip())
    if not _QUERY.match(sql):
        return None  # e.g. 'Final Answer: GLA' stays a format error
    return _strip_thought(text[: fm.start()]), "submit", sql


def _unwrap_sql(arg: str) -> str:
    """Strip trailing ';' and one pair of quotes wrapping the whole query. Heldout runs
    showed 'Action Input: "SELECT ..."' kept its quotes, which DuckDB reads as one quoted
    identifier (db_memory: 52 questions, 47 of them at the step limit). Only unwraps when
    the inside is a query, so a query that merely starts with a quoted name is untouched."""
    arg = arg.strip().rstrip(";").strip()
    for q in ('"""', "'''", '"', "'"):
        if len(arg) > 2 * len(q) and arg.startswith(q) and arg.endswith(q):
            inner = arg[len(q):-len(q)].strip().rstrip(";").strip()
            if _QUERY.match(inner):
                return inner
            break
    return arg


def build_first_user_message(task, use_evidence: bool, notes: str) -> str:
    parts = [f"Question: {task['question']}"]
    if use_evidence and task.get("evidence"):
        parts.append(f"Hint: {task['evidence']}")
    if notes:
        parts.append(notes)
    return "\n\n".join(parts)


class Agent:
    def __init__(self, llm, tools: ToolEnv, mechanisms, max_steps=15,
                 use_evidence=False, max_obs_chars=4000):
        self.llm = llm
        self.tools = tools
        self.mechs = mechanisms
        self.max_steps = max_steps
        self.use_evidence = use_evidence
        self.max_obs_chars = max_obs_chars

    def _run_tool(self, action, arg, task, state) -> ToolResult:
        # Mechanisms wrap the tool call from outermost (first) to innermost.
        def base(a, x):
            return self.tools.call(a, x)

        call = base
        for mech in reversed(self.mechs):
            call = (lambda m, nxt: (lambda a, x: m.wrap_tool(a, x, nxt, task, state)))(mech, call)
        return call(action, arg)

    def _chat(self, msgs, task, state, prefill):
        """One LLM step. Mechanisms may wrap the call (e.g. to branch); a prefill
        (assistant-turn prefix the model continues from) comes back joined to the text."""
        def base(m, **kw):
            return self.llm.chat(m, stop=STOP, **kw)

        call = base
        for mech in reversed(self.mechs):
            call = (lambda mm, nxt: (lambda m, **kw: mm.wrap_llm(m, nxt, task, state, **kw)))(mech, call)
        # mechanisms see the prefill in kw; whatever they return is the continuation after it
        resp = call(msgs, prefill=prefill)
        if prefill:
            resp.text = prefill + resp.text
        return resp

    def run(self, task) -> dict:
        t_start = time.perf_counter()
        state = {"steps": [], "masked": set(), "backend": self.tools.db, "llm": self.llm}
        notes_parts, injected = [], []
        for mech in self.mechs:
            n, facts = mech.task_context(task, state)
            if n:
                notes_parts.append(n)
            injected.extend(facts)  # prefix-placed memory returns no notes text but does inject facts
        notes = "\n\n".join(notes_parts)
        system = SYSTEM_PROMPT.format(dialect=self.tools.db.dialect, max_rows=self.tools.max_rows,
                                      sample_rows=self.tools.sample_rows)
        messages = [{"role": "system", "content": system},
                    {"role": "user", "content": build_first_user_message(task, self.use_evidence, notes)}]
        pred_sql, status, last_ok_sql = None, "max_steps", None
        steps = state["steps"]

        for i in range(self.max_steps):
            msgs = messages
            for mech in self.mechs:
                msgs = mech.transform_messages(msgs, task, state)
            # An LLM failure raises: the question is not recorded, so a resume retries it
            # (it used to be recorded as a wrong answer and never retried).
            prefill = None
            for mech in self.mechs:
                prefill = mech.prefill(task, state) or prefill
            resp = self._chat(msgs, task, state, prefill)
            text = resp.text.strip()
            parsed = parse_action(text)
            step = {
                "i": i,
                "llm": {"prompt_tokens": resp.prompt_tokens, "completion_tokens": resp.completion_tokens,
                        "cached_tokens": resp.cached_tokens, "latency_s": round(resp.latency_s, 4),
                        "finish_reason": resp.finish_reason,
                        "context_chars": sum(len(m["content"]) for m in msgs)},
                "raw": text,
            }
            if getattr(resp, "reasoning_tokens", None) is not None:  # thinking models (Qwen3)
                step["llm"]["reasoning_tokens"] = resp.reasoning_tokens
                step["llm"]["thinking"] = resp.thinking
            if prefill:
                step["prefill"] = prefill
            if state.get("branch_info"):
                step["branches"] = state.pop("branch_info")
            for k in ("submit_draft_info", "gate_info", "ugt_info"):
                if state.get(k):
                    step[k] = state.pop(k)
            if parsed is None or parsed[1] not in TOOL_NAMES:
                obs = ToolResult("Format error: reply with 'Thought:', then 'Action:' (one of "
                                 f"{', '.join(TOOL_NAMES)}), then 'Action Input:'.", error=True,
                                 served_by="harness")
                step.update(thought=text, action="format_error", arg="")
            else:
                thought, action, arg = parsed
                step.update(thought=thought, action=action, arg=arg)
                obs = self._run_tool(action, arg, task, state)
            obs_text = obs.text
            if len(obs_text) > self.max_obs_chars:
                obs_text = obs_text[: self.max_obs_chars] + "\n... (observation truncated)"
            step["tool"] = {"error": obs.error, "n_rows": obs.n_rows, "truncated": obs.truncated,
                            "db_latency_s": round(obs.db_latency_s, 5), "db_queries": obs.db_queries,
                            "served_by": obs.served_by, "obs_chars": len(obs_text)}
            step["obs"] = obs_text
            steps.append(step)
            for mech in self.mechs:
                mech.observe_step(task, step, state)

            if step["action"] == "run_sql" and not obs.error:
                last_ok_sql = step["arg"]
            if state.get("stop") and not (step["action"] == "submit" and not obs.error):
                status = "stopped"  # a mechanism ended the question early (loop_stop)
                break
            if step["action"] == "submit" and not obs.error:
                pred_sql, status = step["arg"], "submitted"
                break
            messages = messages + [{"role": "assistant", "content": text},
                                   {"role": "user", "content": "Observation: " + obs_text}]

        if pred_sql is None and last_ok_sql is not None:
            pred_sql, status = last_ok_sql, f"{status}_fallback"

        record = {
            "question_id": task["question_id"], "db_id": task["db_id"],
            "question": task["question"], "evidence": task.get("evidence", ""),
            "difficulty": task.get("difficulty"), "split": task.get("split"),
            "gold_sql": task.get("gold_sql") or task.get("SQL"),
            "pred_sql": pred_sql, "status": status,
            "notes_injected": notes, "facts_injected": injected,
            "steps": steps, "wall_s": round(time.perf_counter() - t_start, 4),
        }
        for mech in self.mechs:
            mech.task_end(task, record, state)
        return record
