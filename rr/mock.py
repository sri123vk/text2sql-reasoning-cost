"""Scripted stand-in for the LLM, used ONLY to smoke-test the pipeline
(logging, mechanisms, scoring, analysis) without a GPU. It reads the gold SQL,
so its accuracy and step counts mean nothing scientifically.

It behaves like a plausible exploring agent: list tables, describe the tables
it needs, probe values used in WHERE literals, sometimes make a wrong-column
mistake, draft, then submit. It skips steps whose answers already appear in
the prompt (memory notes or schema), so mechanisms visibly change its path.
Token counts are estimated as chars/4; cached tokens emulate prefix caching.
"""
import random
import re

from . import sqlutil
from .llm import LLMResponse


def _ntok(s):
    return max(1, len(s) // 4)


class MockLLM:
    def __init__(self, tasks_by_question, seed=0, mistake_rate=0.35):
        self.gold = tasks_by_question
        self.seed = seed
        self.mistake_rate = mistake_rate
        self._prev_prompt = {}

    def chat(self, messages, stop=None, seed=None, prefill=None, temperature=None,
             max_tokens=None, top_logprobs=None, stop_override=None, extra=None):
        first_user = messages[1]["content"]
        # the question block ends at the first blank line (some BIRD questions contain "\n")
        q = first_user.split("\n\n")[0].replace("Question:", "", 1).strip()
        task = self.gold[q]
        gold = task.get("gold_sql_target") or task.get("gold_sql") or task["SQL"]
        rng = random.Random(f"{self.seed}:{task['question_id']}")
        context = "\n".join(m["content"] for m in messages)
        done = [m["content"] for m in messages if m["role"] == "assistant"]
        done_txt = "\n".join(done)
        last_obs = messages[-1]["content"] if messages[-1]["role"] == "user" else ""
        tables = sqlutil.tables_in(gold)

        text = None
        if "Action: list_tables" not in done_txt and "Tables:" not in first_user \
                and "Database schema:" not in first_user:
            text = "Thought: I should see which tables exist.\nAction: list_tables\nAction Input: none"
        if text is None:
            for t in tables:
                known = (f"Action Input: {t}" in done_txt) or re.search(rf"(^|\n)- {re.escape(t)}\(", first_user) \
                    or re.search(rf"(^|\n){re.escape(t)}\(", first_user)
                if not known:
                    text = (f"Thought: I need the columns of {t}.\nAction: describe_table\n"
                            f"Action Input: {t}")
                    break
        if text is None:
            m = re.search(r"(?:(\w+)\.)?(\w+)\s*=\s*'([^']*)'", gold)
            if m and "SELECT DISTINCT" not in done_txt:
                col = m.group(2)
                tab = tables[0]
                amap = sqlutil.alias_map(gold)
                if m.group(1):
                    tab = amap.get(m.group(1).lower(), tab)
                if f"{tab}.{col} values" not in first_user:
                    text = (f"Thought: Let me check how {col} values are written.\nAction: run_sql\n"
                            f"Action Input: SELECT DISTINCT {col} FROM {tab} LIMIT 10")
        if text is None and rng.random() < self.mistake_rate and "Error:" not in context \
                and "mistake" not in done_txt:
            bad = re.sub(r"\bSELECT\s+", "SELECT wrong_col, ", gold, count=1, flags=re.I)
            text = ("Thought: Draft query (mistake path).\nAction: run_sql\n"
                    f"Action Input: {bad}")
        if text is None and gold not in done_txt:
            text = f"Thought: Draft the query and check the result.\nAction: run_sql\nAction Input: {gold}"
        if text is None:
            text = f"Thought: The result looks right.\nAction: submit\nAction Input: {gold}"

        if stop_override:  # honour extra stop strings (kept in the text if asked to)
            for st in stop_override:
                j = text.find(st)
                if j >= 0 and not (prefill and j < len(prefill.strip())):
                    keep = (extra or {}).get("include_stop_str_in_output")
                    text = text[: j + (len(st) if keep else 0)]
                    break
        if prefill:  # return only the continuation after the prefill, as the server does
            i = text.find(prefill.strip())
            text = text[i + len(prefill.strip()):] if i >= 0 else text
        prompt = "".join(m["content"] for m in messages)
        key = task["question_id"]
        prev = self._prev_prompt.get(key, "")
        common = 0
        for a, b in zip(prev, prompt):
            if a != b:
                break
            common += 1
        self._prev_prompt[key] = prompt
        pt, ct = _ntok(prompt), _ntok(text)
        cached = _ntok(prev[:common]) if common else 0
        tl = None
        if top_logprobs:  # mock: the next word of its own scripted turn, with certainty
            first = text.split()[0] if text.split() else ""
            tl = [[(" " + first, 0.0)]]
        if max_tokens is not None and max_tokens < ct:
            text, ct = (text.split()[0] if text.split() else ""), max_tokens
        latency = 0.012 * ct + 0.00005 * (pt - cached)  # synthetic, for plumbing only
        return LLMResponse(text, pt, ct, cached, latency, "stop", top_logprobs=tl)
