"""Scripted stand-in for the LLM, used ONLY to smoke-test the pipeline
(logging, mechanisms, scoring, analysis) without a GPU. It reads the gold SQL,
so its accuracy and step counts mean nothing scientifically.

It behaves like a plausible exploring agent: list tables, describe the tables
it needs, probe values used in WHERE literals, sometimes make a wrong-column
mistake, draft, then submit. It skips steps whose answers already appear in
the prompt (memory notes or schema), so mechanisms visibly change its path.
Token counts are estimated as chars/4; cached tokens emulate prefix caching.

reasoning=True emulates a Qwen3-style thinking model behind vLLM (off by default, so the
existing mock is unchanged): a request that may think (no prefill, enable_thinking not False)
gets a synthetic reasoning text before its scripted turn, longer before run_sql/submit than
before exploration, shorter when the prompt holds memory notes. The server's limits apply as
vLLM applies them: thinking_token_budget cuts the reasoning (forced end of thinking, the turn
follows), max_tokens counts reasoning + content (a turn that runs out while thinking has no
content, finish_reason "length"), and stop strings are matched on the whole output,
reasoning included. reasoning_leak_stop=True writes "Observation:" inside the reasoning, so a
server-side stop fires there (the risk in docs/qwen3_notes.md). reasoning_field: "parser"
returns it in a separate field (server with --reasoning-parser), "inline" as a
'<think>...</think>' block in the content (server without one).
"""
import random
import re

from . import sqlutil
from .llm import LLMResponse, apply_reasoning_fields, thinking_requested


def _ntok(s):
    return max(1, len(s) // 4)


class MockLLM:
    def __init__(self, tasks_by_question, seed=0, mistake_rate=0.35, reasoning=False,
                 reasoning_leak_stop=False, reasoning_field="parser", stop_mode="server",
                 thinking_default=True):
        self.gold = tasks_by_question
        self.seed = seed
        self.mistake_rate = mistake_rate
        self._prev_prompt = {}
        self.reasoning = reasoning
        self.reasoning_leak_stop = reasoning_leak_stop
        self.reasoning_field = reasoning_field
        self.stop_mode = stop_mode
        self.thinking_default = thinking_default

    def _reasoning_text(self, task, text, context, rng):
        """Synthetic thinking: ~45 words before exploration, ~190 before run_sql/submit, a
        third fewer when memory notes are in the prompt."""
        explore = "Action: run_sql" not in text and "Action: submit" not in text
        n_words = 45 if explore else 190
        if "Notes about this database" in context:
            n_words = n_words * 2 // 3
        n_words += rng.randint(0, 10)
        words = (f"Okay, the question is about {task['db_id']}. Let me think about which tables and "
                 "columns hold the answer and what the next action should be.").split()
        out = [words[i % len(words)] for i in range(n_words)]
        if self.reasoning_leak_stop:  # the model rehearses the ReAct format while thinking
            out.insert(len(out) // 2, "\nObservation: (I would then see the rows)\n")
        return " ".join(out)

    def chat(self, messages, stop=None, seed=None, prefill=None, temperature=None,
             max_tokens=None, top_logprobs=None, stop_override=None, extra=None,
             chat_template_kwargs=None, thinking_token_budget=None):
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

        reasoning_req = chat_template_kwargs is not None or thinking_token_budget is not None
        may_think = thinking_requested(chat_template_kwargs, prefill, self.thinking_default)
        reasoning = self._reasoning_text(task, text, context, rng) if (self.reasoning and may_think) else None
        client_stop = None
        if reasoning is not None and self.stop_mode == "client" and (stop_override or stop):
            client_stop = list(stop_override or stop)  # the client sent no stop strings
        finish = "stop"
        if reasoning is not None:
            if thinking_token_budget is not None and _ntok(reasoning) > thinking_token_budget:
                reasoning = reasoning[: 4 * int(thinking_token_budget)]  # forced end of thinking
            if client_stop is None:  # the server matches stop strings on the reasoning too
                for st in (stop_override if stop_override is not None else stop) or []:
                    j = reasoning.find(st)
                    if j >= 0:
                        reasoning, text, finish = reasoning[:j], "", "stopped_in_reasoning"
                        break
            if max_tokens is not None and _ntok(reasoning) >= max_tokens:
                reasoning, text, finish = reasoning[: 4 * max_tokens], "", "length"
        if stop_override and finish == "stop":  # honour extra stop strings (kept in the text if asked to)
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
        if reasoning is None:
            if max_tokens is not None and max_tokens < ct:
                text, ct = (text.split()[0] if text.split() else ""), max_tokens
            latency = 0.012 * ct + 0.00005 * (pt - cached)  # synthetic, for plumbing only
            resp = LLMResponse(text, pt, ct, cached, latency, "stop", top_logprobs=tl)
            if reasoning_req:
                apply_reasoning_fields(resp, None, {}, True, may_think, None)
            return resp
        # thinking model: completion = reasoning + content; max_tokens covers both
        rt = _ntok(reasoning) if reasoning else 0
        if text and max_tokens is not None and rt + _ntok(text) > max_tokens:
            text, finish = text[: 4 * max(0, max_tokens - rt)], "length"
        ct = rt + (_ntok(text) if text else 0)
        latency = 0.012 * ct + 0.00005 * (pt - cached)
        closed = finish == "stop" or bool(text)  # did the model write </think>?
        finish = "stop" if finish == "stopped_in_reasoning" else finish
        if self.reasoning_field == "inline":  # server without --reasoning-parser
            content = "<think>\n" + reasoning + ("\n</think>\n\n" + text if closed else "")
            resp = LLMResponse(content, pt, ct, cached, latency, finish, top_logprobs=tl)
            return apply_reasoning_fields(resp, None, {}, reasoning_req, may_think, client_stop)
        usage = {"completion_tokens_details": {"reasoning_tokens": rt}}
        resp = LLMResponse(text, pt, ct, cached, latency, finish, top_logprobs=tl)
        return apply_reasoning_fields(resp, reasoning, usage, reasoning_req, may_think, client_stop)
