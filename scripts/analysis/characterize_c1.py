#!/usr/bin/env python3
"""C1 characterization: where steps and output tokens go, and how much is repeated.

Roles (every step gets exactly one; checked in this order):
  submit                  action submit
  repair                  the previous step failed (DB error or unparsable reply), or this
                          reply was unparsable (format error)
  schema_exploration      list_tables, describe_table, or a catalog query
  value_probing           SELECT DISTINCT probe, or small LIMIT on one table, no join/aggregate
                          (rr.sqlutil.is_value_probe)
  join_path_discovery     a run_sql that is not the final query, has a JOIN, and is a look
                          (LIMIT <= 20 or SELECT *)
  sql_drafting            any other run_sql
Output tokens: the Thought of the first step (written before any observation) is
'question_interpretation'; every other output token gets its step's role. Thought tokens are
counted with the Qwen2.5-Coder tokenizer; the rest of the step's completion tokens are the
action part. LLM seconds are split between the two parts in proportion to tokens.

Repetition:
  within a question   identical (same action + normalized argument as an earlier step) and
                      near-identical run_sql (SQL similarity >= 0.9 to an earlier run_sql of the
                      question, difflib); submitting a query that was just run is not a repeat
  across questions    exploration facts (scripts/characterize.py knowledge_keys, plus join
                      conditions found by join-path discovery) that an earlier question on the
                      same database already derived
  across agents       simulation: 8 agents split each database's questions round-robin
                      (question p -> agent p mod 8, round p div 8, rounds in lockstep). A fact
                      derivation is 'shareable' if a different agent derived it in an earlier
                      round and the same agent had not, 'own' if the same agent did, 'concurrent' if
                      another agent derived it only in the same round. other_agent_earlier_share
                      counts every derivation some other agent made in an earlier round.
Heuristic labels; reported as such.

Outputs (results/analysis/characterization/): roles.csv, repetition.csv, cross_agent.csv,
roles.png, summary.json
"""
import argparse
import difflib
import os
import re
from collections import Counter, defaultdict

import common as C
from characterize import knowledge_keys  # scripts/characterize.py
from rr import sqlutil

RUNS = ["v3/baseline", "v4/v4_baseline", "v5/v5_baseline", "v5/v5_combo_ngram", "v4/v4_best",
        "v5/v5_mem_ngram", "v5/v5_ugt_ngram", "v5/v5_nothink_mem_ngram"]
ROLES = ["question_interpretation", "schema_exploration", "value_probing", "join_path_discovery",
         "sql_drafting", "repair", "submit"]
AGENTS = 8
_LIMIT = re.compile(r"\blimit\s+(\d+)", re.I)
_JOIN = re.compile(r"\bjoin\b", re.I)
_TBL = re.compile(r"\b(?:from|join)\s+([`\"\[]?[\w ]+?[`\"\]]?)(?:\s+(?:as\s+)?(\w+))?(?=\s|$|,|\))", re.I)
_COND = re.compile(r"([`\"]?\w+[`\"]?)\.([`\"]?[\w ]+?[`\"]?)\s*=\s*([`\"]?\w+[`\"]?)\.([`\"]?[\w ]+?[`\"]?)(?=\s|$|\))")
_KW = {"on", "where", "join", "inner", "left", "right", "group", "order", "limit", "using", "natural", "cross", "full"}


def step_role(s, prev, final_sql):
    a, arg = s["action"], s.get("arg", "") or ""
    if a == "submit":
        return "submit"
    if a == "format_error" or (prev is not None and (prev["tool"]["error"] or prev["action"] == "format_error")):
        return "repair"
    if a in ("list_tables", "describe_table") or (a == "run_sql" and sqlutil.is_metadata_query(arg)):
        return "schema_exploration"
    if a == "run_sql" and sqlutil.is_value_probe(arg):
        return "value_probing"
    if a == "run_sql" and _JOIN.search(arg) and not (final_sql and sqlutil.norm_sql(arg) == sqlutil.norm_sql(final_sql)):
        m = _LIMIT.search(arg)
        if (m and int(m.group(1)) <= 20) or re.match(r"\s*select\s+\*", arg, re.I):
            return "join_path_discovery"
    if a == "run_sql":
        return "sql_drafting"
    return "repair"  # anything else (unknown tool) is treated as a failed step


def join_keys(sql):
    """Equality join conditions with aliases resolved: {'join:a.x=b.y'} (sorted sides)."""
    alias = {}
    for t, al in _TBL.findall(sql):
        t = sqlutil.unquote(t.strip()).lower()
        alias[t] = t
        if al and al.lower() not in _KW:
            alias[al.lower()] = t
    out = set()
    for ta, ca, tb, cb in _COND.findall(sql):
        ta, tb = sqlutil.unquote(ta).lower(), sqlutil.unquote(tb).lower()
        ta, tb = alias.get(ta, ta), alias.get(tb, tb)
        if ta == tb:
            continue
        sides = sorted([f"{ta}.{sqlutil.unquote(ca).lower().strip()}", f"{tb}.{sqlutil.unquote(cb).lower().strip()}"])
        out.add("join:" + "=".join(sides))
    return out


def facts(s, role):
    ks = list(knowledge_keys(s, None))
    if role == "join_path_discovery" and not s["tool"]["error"]:
        ks += sorted(join_keys(s.get("arg", "") or ""))
    return ks


def analyze(key):
    recs = C.load(key)
    st_tok = C.step_thought_tokens(key)
    by_db = defaultdict(list)
    for r in recs:
        by_db[r["db_id"]].append(r)
    role_steps, role_tok, role_s = Counter(), Counter(), Counter()
    tot_tok = tot_s = 0.0
    thought_tok_total = 0
    rep = Counter()
    cross = Counter()
    for db, rs in by_db.items():
        rs.sort(key=lambda r: int(r.get("order_in_db", 0)))
        seen_any = {}                # fact -> first position
        seen_by_agent = defaultdict(dict)  # fact -> {agent: first round}
        for pos, r in enumerate(rs):
            agent, rnd = pos % AGENTS, pos // AGENTS
            final = r.get("pred_sql")
            prev = None
            seen_exact, seen_sql = set(), []
            q_repeat = False
            new_here = {}
            for i, s in enumerate(r["steps"]):
                role = step_role(s, prev, final)
                llm = s["llm"]
                ct, lat = llm["completion_tokens"], llm["latency_s"]
                th = min(st_tok.get((r["question_id"], i), 0), ct)
                thought_tok_total += th
                act = ct - th
                role_steps[role] += 1
                if i == 0 and th:
                    role_tok["question_interpretation"] += th
                    role_s["question_interpretation"] += lat * th / max(1, ct)
                    role_tok[role] += act
                    role_s[role] += lat * act / max(1, ct)
                else:
                    role_tok[role] += ct
                    role_s[role] += lat
                tot_tok += ct
                tot_s += lat
                # within-question repetition
                rep["steps"] += 1
                arg = sqlutil.norm_sql(s.get("arg", "") or "")
                k = (s["action"], arg)
                if s["action"] != "format_error" and k in seen_exact:
                    rep["identical"] += 1
                    rep["identical_tok"] += ct
                    rep["identical_s"] += lat
                    q_repeat = True
                elif s["action"] == "run_sql" and arg and any(
                        difflib.SequenceMatcher(None, arg, x).ratio() >= 0.9 for x in seen_sql):
                    rep["near"] += 1
                    rep["near_tok"] += ct
                    rep["near_s"] += lat
                    q_repeat = True
                seen_exact.add(k)
                if s["action"] == "run_sql" and arg:
                    seen_sql.append(arg)
                # across questions / agents
                for f in facts(s, role):
                    cross["derivations"] += 1
                    cross["derivation_tok"] += ct
                    if f in new_here:
                        cross["within_q_dup"] += 1
                        continue
                    if f in seen_any:
                        cross["seq_redundant"] += 1
                        cross["seq_redundant_tok"] += ct
                        cross["seq_redundant_s"] += lat
                    owners = seen_by_agent.get(f, {})
                    if any(a != agent and r0 < rnd for a, r0 in owners.items()):
                        cross["agent_other_any"] += 1
                    if agent in owners and owners[agent] < rnd:
                        cross["agent_own"] += 1
                    elif any(a != agent and r0 < rnd for a, r0 in owners.items()):
                        cross["agent_shareable"] += 1
                        cross["agent_shareable_tok"] += ct
                    elif any(a != agent and r0 == rnd for a, r0 in owners.items()):
                        cross["agent_concurrent"] += 1
                    else:
                        cross["agent_new"] += 1
                    new_here[f] = True
                prev = s
            rep["questions"] += 1
            rep["questions_with_repeat"] += q_repeat
            for f in new_here:
                seen_any.setdefault(f, pos)
                seen_by_agent[f].setdefault(agent, rnd)
    n_steps = sum(role_steps.values())
    roles = {"run": key, "n_questions": len(recs), "steps_per_q": n_steps / len(recs),
             "out_tok_per_q": tot_tok / len(recs), "thought_share_of_output": thought_tok_total / max(1, tot_tok)}
    for r in ROLES:
        roles[f"steps_{r}"] = role_steps[r] / n_steps
        roles[f"tok_{r}"] = role_tok[r] / max(1, tot_tok)
        roles[f"time_{r}"] = role_s[r] / max(1e-9, tot_s)
    expl_roles = ("schema_exploration", "value_probing", "join_path_discovery")
    roles["exploration_step_share"] = sum(role_steps[r] for r in expl_roles) / n_steps
    roles["exploration_tok_share"] = sum(role_tok[r] for r in expl_roles) / max(1, tot_tok)
    repetition = {"run": key, "steps": rep["steps"], "identical_share": rep["identical"] / rep["steps"],
                  "near_identical_share": rep["near"] / rep["steps"],
                  "repeat_tok_share": (rep["identical_tok"] + rep["near_tok"]) / max(1, tot_tok),
                  "repeat_time_share": (rep["identical_s"] + rep["near_s"]) / max(1e-9, tot_s),
                  "questions_with_repeat": rep["questions_with_repeat"] / rep["questions"],
                  "fact_derivations_per_q": cross["derivations"] / len(recs),
                  "cross_q_redundant_share": cross["seq_redundant"] / max(1, cross["derivations"]),
                  "cross_q_redundant_tok_share": cross["seq_redundant_tok"] / max(1, tot_tok),
                  "cross_q_redundant_time_share": cross["seq_redundant_s"] / max(1e-9, tot_s)}
    n_d = max(1, cross["derivations"] - cross["within_q_dup"])
    cross_agent = {"run": key, "fact_derivations": n_d,
                   "agent_shareable_share": cross["agent_shareable"] / n_d,
                   "other_agent_earlier_share": cross["agent_other_any"] / n_d,
                   "agent_own_share": cross["agent_own"] / n_d,
                   "agent_concurrent_share": cross["agent_concurrent"] / n_d,
                   "agent_new_share": cross["agent_new"] / n_d,
                   "single_agent_redundant_share": cross["seq_redundant"] / n_d,
                   "shareable_tok_share_of_output": cross["agent_shareable_tok"] / max(1, tot_tok)}
    return roles, repetition, cross_agent


def plot(rows, path):
    plt = C.plt_setup()
    fig, ax = plt.subplots(figsize=(10, 0.55 * len(rows) + 1.8))
    C.style(ax, grid="x")
    labels = [r["run"] for r in rows]
    left = [0.0] * len(rows)
    for i, role in enumerate(ROLES):
        vals = [100 * r[f"tok_{role}"] for r in rows]
        ax.barh(labels, vals, left=left, color=C.SERIES[i], height=0.6, label=role.replace("_", " "),
                edgecolor=C.SURF, linewidth=1.5)
        left = [a + b for a, b in zip(left, vals)]
    ax.invert_yaxis()
    ax.set_xlim(0, 100)
    ax.set_xlabel("Share of output tokens (%)")
    ax.set_title("Where output tokens go, by role (heuristic labels)", loc="left", color=C.INK)
    ax.legend(frameon=False, fontsize=8, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.12 - 0.3 / len(rows)))
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)


def main(argv=None):
    argparse.ArgumentParser().parse_args(argv)
    od = C.out_dir("characterization")
    R, P, A = [], [], []
    for k in RUNS:
        if k not in C.all_runs():
            continue
        r, p, a = analyze(k)
        R.append(r)
        P.append(p)
        A.append(a)
    C.write_csv(os.path.join(od, "roles.csv"), R)
    C.write_csv(os.path.join(od, "repetition.csv"), P)
    C.write_csv(os.path.join(od, "cross_agent.csv"), A)
    plot(R, os.path.join(od, "roles.png"))
    C.write_json(os.path.join(od, "summary.json"), {"roles": R, "repetition": P, "cross_agent": A})
    print(f"characterization: {len(R)} runs -> {od}")


if __name__ == "__main__":
    main()
