"""Reflection-style memory baselines from related work, on the same harness.

  reflection_memory  Reflexion-style (Shinn et al., 2023, arXiv:2303.11366: agents "verbally
                     reflect on task feedback signals, then maintain their own reflective text in
                     an episodic memory buffer"). Here the feedback is only the agent's own
                     outcome (did its submit run and return rows, how it ended), never gold
                     correctness. After every question the LLM writes one sentence: a lesson
                     for later questions on this database. Lessons form a per-database,
                     append-only block at the end of the system message (prefix-cache friendly,
                     like db_memory_prefix). Note the deviation: Reflexion reflects between
                     retries of the same task; here the lesson carries to the next questions.
  reasoning_bank     ReasoningBank-style (Ouyang et al., arXiv:2509.25140, ICLR 2026): after
                     each question a memory item {title, description, content} is distilled
                     from the trajectory, from successes AND failures, labelled by a self-judged
                     signal without ground truth. The paper uses an LLM judge; here the proxy is
                     the agent's own signal (submit ran without error and returned rows), which
                     costs no extra call. Items are appended to the pool with no consolidation
                     (as in the paper). For a new question the top-k items by question-word
                     overlap (the paper: embedding similarity, default k=1) go into the first
                     user message. The paper extracts up to 3 items per trajectory; one here.

Construction cost (the LLM calls made at task end) is recorded per question in
record['reflection_build'] / record['reasoning_bank_build'], as workflow_memory does.
"""
import json
import os
import re
import threading

from .baselines import _ended_with_rows
from .mechanisms import Mechanism, _words


def _outcome(record):
    """The agent's own outcome signal (no gold)."""
    steps = record["steps"]
    last = steps[-1] if steps else None
    if _ended_with_rows(record):
        return "success", f"the final query was submitted and returned {last['tool']['n_rows']} row(s)"
    if last and last["action"] == "submit" and not last["tool"]["error"]:
        return "failure", "the final query was submitted but returned no rows"
    n_err = sum(1 for s in steps if s["tool"]["error"])
    return "failure", (f"the question ended without a successful submit (status {record['status']}, "
                       f"{n_err} tool error(s) in {len(steps)} steps)")


def _trajectory_text(record, max_chars=2500, arg_chars=300, obs_chars=160):
    lines = []
    for s in record["steps"]:
        obs = " ".join((s.get("obs") or "").split())[:obs_chars]
        arg = " ".join((s.get("arg") or "").split())[:arg_chars]
        lines.append(f"{s['i'] + 1}. {s['action']}: {arg} -> {obs}")
    text = "\n".join(lines)
    if len(text) > max_chars:  # keep the start and the end (where the outcome is)
        text = text[: max_chars // 3] + "\n...\n" + text[-(2 * max_chars) // 3:]
    return text


def _call(llm, system, user, max_tokens):
    r = llm.chat([{"role": "system", "content": system}, {"role": "user", "content": user}],
                 max_tokens=max_tokens)
    cost = {"latency_s": round(r.latency_s, 4), "prompt_tokens": r.prompt_tokens,
            "completion_tokens": r.completion_tokens}
    return (r.text or "").strip(), cost


class ReflectionMemory(Mechanism):
    name = "reflection_memory"
    SYSTEM = "You review your own earlier work on a text-to-SQL task and write lessons for later questions."
    # The question goes first, as 'Question: ...' followed by a blank line (MockLLM keys on it).
    PROMPT = ("Question: {q}\n\nYour steps (action: input -> start of the result):\n{traj}\n\n"
              "Outcome: {outcome}. You do not know whether the answer is correct.\n\n"
              "In ONE sentence, write a lesson for answering later questions on this database: what went "
              "wrong or what worked. Use exact table and column names; do not repeat this question's "
              "specific values.")

    def __init__(self, store_dir, budget_chars=1500, max_lesson_chars=300, mode="online", load_dir=None):
        self.store_dir, self.load_dir, self.mode = store_dir, load_dir, mode
        self.budget_chars, self.max_lesson_chars = budget_chars, max_lesson_chars
        self._lessons = {}
        self._lock = threading.Lock()
        os.makedirs(store_dir, exist_ok=True)

    def _get(self, db_id):
        with self._lock:
            if db_id not in self._lessons:
                p = os.path.join(self.load_dir or self.store_dir, f"{db_id}.json")
                self._lessons[db_id] = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
            return self._lessons[db_id]

    def task_context(self, task, state):
        lessons = list(self._get(task["db_id"]))
        used, lines, ids = 0, [], []
        for le in lessons:  # append-only; an entry that does not fit is skipped (stable)
            t = "- " + le["text"]
            if used + len(t) <= self.budget_chars:
                lines.append(t)
                used += len(t)
                ids.append(f"lesson:{le['qid']}")
        state["reflection_block"] = ("\n\nLessons you wrote after earlier questions on this database "
                                     "(self-assessed, may be wrong):\n" + "\n".join(lines)) if lines else ""
        return "", ids

    def transform_messages(self, messages, task, state):
        block = state.get("reflection_block")
        if not block:
            return messages
        return [{"role": "system", "content": messages[0]["content"] + block}] + messages[1:]

    def task_end(self, task, record, state):
        if state.get("reflection_block"):
            record["reflection_block"] = state["reflection_block"]
        if self.mode != "online" or state.get("llm") is None or not record["steps"]:
            return
        label, outcome = _outcome(record)
        try:
            text, cost = _call(state["llm"], self.SYSTEM,
                               self.PROMPT.format(q=task["question"], traj=_trajectory_text(record),
                                                  outcome=outcome), max_tokens=80)
        except Exception as e:  # noqa: BLE001
            record["reflection_build"] = {"error": repr(e)[:200]}
            return
        text = " ".join(text.split())[: self.max_lesson_chars]
        record["reflection_build"] = dict(cost, text=text, signal=label)
        if text:
            lessons = self._get(task["db_id"])
            with self._lock:
                lessons.append({"qid": task["question_id"], "signal": label, "text": text})
                with open(os.path.join(self.store_dir, f"{task['db_id']}.json"), "w", encoding="utf-8",
                          newline="\n") as f:
                    json.dump(lessons, f, indent=1)


_FIELD = re.compile(r"^\s*[#*\-\s]*(title|description|content)\s*[*]*\s*:\s*(.*)$", re.I)


def parse_item(text):
    """{title, description, content} from 'Title: ...' / 'Description: ...' / 'Content: ...' lines;
    falls back to the first line as title and the whole text as content."""
    item, cur = {}, None
    for ln in text.splitlines():
        m = _FIELD.match(ln)
        if m:
            cur = m.group(1).lower()
            item[cur] = m.group(2).strip()
        elif cur and ln.strip():
            item[cur] += " " + ln.strip()
    flat = " ".join(text.split())
    if not item.get("content"):
        item = {"title": flat[:60], "description": "", "content": flat}
    item.setdefault("title", item["content"][:60])
    item.setdefault("description", "")
    return {k: " ".join(v.split())[:400] for k, v in item.items() if k in ("title", "description", "content")}


class ReasoningBank(Mechanism):
    name = "reasoning_bank"
    SYSTEM = "You distill reusable reasoning strategies from an agent's attempts at text-to-SQL questions."
    PROMPT_SUCCESS = ("Question: {q}\n\nThe agent's steps (action: input -> start of the result):\n{traj}\n\n"
                      "Self-judged outcome: SUCCESS ({outcome}).\n\nAnalyze why this attempt worked and write ONE "
                      "transferable strategy for similar questions on this database.")
    PROMPT_FAILURE = ("Question: {q}\n\nThe agent's steps (action: input -> start of the result):\n{traj}\n\n"
                      "Self-judged outcome: FAILURE ({outcome}).\n\nReflect on the cause of the failure and write "
                      "ONE lesson or preventive strategy for similar questions on this database.")
    FORMAT = ("\n\nAnswer in exactly three lines:\nTitle: <a few words>\nDescription: <one sentence>\n"
              "Content: <one to three sentences with exact table and column names, no values specific to this "
              "question>")

    def __init__(self, store_dir, top_k=1, scope="db", max_chars=1200, mode="online", load_dir=None):
        assert scope in ("db", "global")
        self.store_dir, self.load_dir, self.mode = store_dir, load_dir, mode
        self.top_k, self.scope, self.max_chars = top_k, scope, max_chars
        self._bank = {}
        self._lock = threading.Lock()
        os.makedirs(store_dir, exist_ok=True)

    def _key(self, db_id):
        return db_id if self.scope == "db" else "_global"

    def _get(self, key):
        with self._lock:
            if key not in self._bank:
                p = os.path.join(self.load_dir or self.store_dir, f"{key}.json")
                self._bank[key] = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else []
            return self._bank[key]

    def retrieve(self, task):
        qw = _words(task["question"])
        items = list(self._get(self._key(task["db_id"])))
        scored = []
        for pos, it in enumerate(items):
            ov = len(qw & set(it["words"]))
            if ov:
                scored.append((-ov, pos, it))  # ties: earlier item first (deterministic)
        scored.sort(key=lambda x: (x[0], x[1]))
        return [it for _, _, it in scored[: self.top_k]]

    def task_context(self, task, state):
        got = self.retrieve(task)
        if not got:
            return "", []
        lines, used = [], 0
        for it in got:
            t = f"- [{it['label']}] {it['title']}: {it['content']}"
            if used + len(t) > self.max_chars:
                break
            lines.append(t)
            used += len(t)
        notes = ("Strategies from your earlier attempts on similar questions (labelled by whether the final query "
                 "ran and returned rows; not checked for correctness):\n" + "\n".join(lines))
        return notes, [f"rb:{it['qid']}" for it in got[: len(lines)]]

    def task_end(self, task, record, state):
        if self.mode != "online" or state.get("llm") is None or not record["steps"]:
            return
        label, outcome = _outcome(record)
        tmpl = self.PROMPT_SUCCESS if label == "success" else self.PROMPT_FAILURE
        try:
            text, cost = _call(state["llm"], self.SYSTEM,
                               tmpl.format(q=task["question"], traj=_trajectory_text(record), outcome=outcome)
                               + self.FORMAT, max_tokens=160)
        except Exception as e:  # noqa: BLE001
            record["reasoning_bank_build"] = {"error": repr(e)[:200]}
            return
        item = parse_item(text) if text else None
        record["reasoning_bank_build"] = dict(cost, label=label, item=item)
        if item:
            key = self._key(task["db_id"])
            bank = self._get(key)
            with self._lock:
                bank.append(dict(item, label=label, qid=task["question_id"], db_id=task["db_id"],
                                 words=sorted(_words(task["question"]))))
                with open(os.path.join(self.store_dir, f"{key}.json"), "w", encoding="utf-8", newline="\n") as f:
                    json.dump(bank, f, indent=1)


def build(name, out_dir, args):
    """Factory used by build_mechanisms; reads optional args with defaults."""
    g = lambda k, d: getattr(args, k, None) if getattr(args, k, None) is not None else d  # noqa: E731
    mode, load = g("memory_mode", "online"), g("memory_load_dir", None)
    if name == "reflection_memory":
        return ReflectionMemory(os.path.join(out_dir, "reflections"), budget_chars=g("reflect_budget_chars", 1500),
                                mode=mode, load_dir=load and os.path.join(load, "..", "reflections"))
    if name == "reasoning_bank":
        return ReasoningBank(os.path.join(out_dir, "reasoning_bank"), top_k=g("rb_top_k", 1),
                             scope=g("rb_scope", "db"), mode=mode,
                             load_dir=load and os.path.join(load, "..", "reasoning_bank"))
    raise ValueError(name)
