#!/usr/bin/env python3
"""Workload characterization of agent reasoning (the midpoint analysis).

Answers, for one run:
  1. Where do steps, LLM output tokens and LLM time go, by step role?
     roles: schema_lookup, value_probe, partial_query, final_draft,
            error_recovery, submit, format_error
  2. How much prompt (prefill) is re-reading the growing context?  (scope 1:
     the prefix-caching / compaction opportunity; also cache hits if reported)
  3. How much reasoning re-derives facts already learned by EARLIER questions
     on the same database?  (scope 2: the memory opportunity)
  4. Within-question repeats (the same action issued twice in one task).
  5. LLM time vs database time.

Role labels are heuristics on the action and its SQL (see label_step); they
are reported as such. Usage:
  python scripts/characterize.py --run runs/baseline [--plots]
"""
import argparse
import json
import os
import statistics as st
import sys
from collections import Counter, defaultdict

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from rr import sqlutil  # noqa: E402

ROLES = ["schema_lookup", "value_probe", "partial_query", "final_draft",
         "error_recovery", "submit", "format_error"]


def load(run):
    p = os.path.join(run, "scored.jsonl")
    if not os.path.exists(p):
        p = os.path.join(run, "trajectories.jsonl")
    return [json.loads(line) for line in open(p, encoding="utf-8")]


def label_step(step, prev_step, final_sql):
    a, arg = step["action"], step.get("arg", "")
    if a == "format_error":
        return "format_error"
    if prev_step is not None and prev_step["tool"]["error"] and a != "submit":
        return "error_recovery"
    if a in ("list_tables", "describe_table"):
        return "schema_lookup"
    if a == "submit":
        return "submit"
    if sqlutil.is_metadata_query(arg):
        return "schema_lookup"
    if sqlutil.is_value_probe(arg):
        return "value_probe"
    if final_sql and sqlutil.norm_sql(arg) == sqlutil.norm_sql(final_sql):
        return "final_draft"
    return "partial_query"


def knowledge_keys(step, tables_lower):
    """Facts a step *obtains*, as comparable keys (for redundancy analysis)."""
    a, arg = step["action"], step.get("arg", "")
    if step["tool"]["error"]:
        return []
    if a == "list_tables":
        return ["tables"]
    if a == "describe_table":
        return [f"schema:{arg.strip().strip(chr(34)).lower()}"]
    if a == "run_sql":
        if sqlutil.is_metadata_query(arg):
            return ["schema:*meta*"]
        probe = sqlutil.distinct_probe(arg)
        if probe:
            return [f"values:{probe[0]}.{probe[1]}".lower()]
    return []


def analyze(recs):
    by_db = defaultdict(list)
    for r in recs:
        by_db[r["db_id"]].append(r)
    for v in by_db.values():
        v.sort(key=lambda r: r.get("order_in_db", 0))

    role_steps, role_ctok, role_llm_s = Counter(), Counter(), Counter()
    tot = Counter()
    per_task = []
    redundancy_by_pos = defaultdict(lambda: [0, 0])  # pos -> [knowledge steps, already-known]
    cross_red_steps = cross_red_ctok = know_steps = 0
    within_repeat = 0
    for db, rs in by_db.items():
        learned = set()
        for pos, r in enumerate(rs):
            steps = r["steps"]
            final = r.get("pred_sql")
            seen_actions = set()
            task_new = set()
            reread = 0
            t = Counter()
            prev = None
            for s in steps:
                role = label_step(s, prev, final)
                s["role"] = role
                llm = s["llm"]
                role_steps[role] += 1
                role_ctok[role] += llm["completion_tokens"]
                role_llm_s[role] += llm["latency_s"]
                t["steps"] += 1
                t["prompt_tokens"] += llm["prompt_tokens"]
                t["completion_tokens"] += llm["completion_tokens"]
                t["cached_tokens"] += llm["cached_tokens"] or 0
                t["llm_s"] += llm["latency_s"]
                t["db_s"] += s["tool"]["db_latency_s"]
                t["db_queries"] += s["tool"]["db_queries"]
                if prev is not None:
                    # prefill that re-reads the previous prompt + previous reply
                    reread += min(llm["prompt_tokens"],
                                  prev["llm"]["prompt_tokens"] + prev["llm"]["completion_tokens"])
                key = (s["action"], sqlutil.norm_sql(s.get("arg", "")))
                if key in seen_actions:
                    within_repeat += 1
                seen_actions.add(key)
                for k in knowledge_keys(s, None):
                    know_steps += 1
                    redundancy_by_pos[pos][0] += 1
                    if k in learned:
                        cross_red_steps += 1
                        cross_red_ctok += llm["completion_tokens"]
                        redundancy_by_pos[pos][1] += 1
                    task_new.add(k)
                prev = s
            learned |= task_new
            t["reread_prompt_tokens"] = reread
            tot.update(t)
            per_task.append({"question_id": r["question_id"], "db_id": db, "pos": pos,
                             "difficulty": r.get("difficulty"), "correct": r.get("correct"),
                             "status": r["status"], **t})

    n = len(per_task)
    total_steps = sum(role_steps.values())
    summary = {
        "n_tasks": n,
        "accuracy": (sum(1 for p in per_task if p["correct"]) / n) if n and "correct" in recs[0] else None,
        "submitted_frac": sum(1 for p in per_task if p["status"] == "submitted") / max(1, n),
        "mean_steps": tot["steps"] / max(1, n),
        "median_steps": st.median([p["steps"] for p in per_task]) if n else 0,
        "mean_prompt_tokens": tot["prompt_tokens"] / max(1, n),
        "mean_completion_tokens": tot["completion_tokens"] / max(1, n),
        "reread_share_of_prompt": tot["reread_prompt_tokens"] / max(1, tot["prompt_tokens"]),
        "cached_share_of_prompt": tot["cached_tokens"] / max(1, tot["prompt_tokens"]),
        "mean_llm_s": tot["llm_s"] / max(1, n),
        "mean_db_s": tot["db_s"] / max(1, n),
        "llm_share_of_llm_plus_db_time": tot["llm_s"] / max(1e-9, tot["llm_s"] + tot["db_s"]),
        "role_step_share": {k: role_steps[k] / max(1, total_steps) for k in ROLES},
        "role_completion_token_share": {k: role_ctok[k] / max(1, tot["completion_tokens"]) for k in ROLES},
        "role_llm_time_share": {k: role_llm_s[k] / max(1e-9, tot["llm_s"]) for k in ROLES},
        "exploration_step_share": (role_steps["schema_lookup"] + role_steps["value_probe"]) / max(1, total_steps),
        "cross_question_redundant_knowledge_steps": cross_red_steps,
        "knowledge_steps": know_steps,
        "cross_question_redundant_share_of_knowledge_steps": cross_red_steps / max(1, know_steps),
        "cross_question_redundant_share_of_all_steps": cross_red_steps / max(1, total_steps),
        "within_question_repeated_actions": within_repeat,
        "redundancy_by_position": {str(k): v for k, v in sorted(redundancy_by_pos.items())},
    }
    by_diff = defaultdict(list)
    for p in per_task:
        by_diff[p.get("difficulty")].append(p)
    summary["by_difficulty"] = {str(d): {"n": len(v), "mean_steps": st.mean(x["steps"] for x in v),
                                         "accuracy": (st.mean(1 if x["correct"] else 0 for x in v)
                                                      if v[0]["correct"] is not None else None)}
                                for d, v in by_diff.items()}
    return summary, per_task


INK, INK2, GRID, SURF, BLUE, ORANGE = "#0b0b0b", "#52514e", "#e6e5e1", "#fcfcfb", "#2a78d6", "#eb6834"


def _style(ax):
    ax.set_facecolor(SURF)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color(GRID)
    ax.tick_params(colors=INK2, length=0)
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def plots(summary, per_task, out_dir):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    os.makedirs(out_dir, exist_ok=True)
    plt.rcParams.update({"font.size": 11, "text.color": INK, "axes.labelcolor": INK2})

    # 1. Where reasoning goes, by step role
    roles = [r for r in ROLES if summary["role_step_share"][r] > 0]
    vals = [summary["role_llm_time_share"][r] * 100 for r in roles]
    order = sorted(range(len(roles)), key=lambda i: vals[i])
    fig, ax = plt.subplots(figsize=(7, 3.6), facecolor=SURF)
    _style(ax)
    ax.barh([roles[i].replace("_", " ") for i in order], [vals[i] for i in order],
            color=BLUE, height=0.55)
    for y, i in enumerate(order):
        ax.text(vals[i] + 0.8, y, f"{vals[i]:.0f}%", va="center", color=INK2, fontsize=10)
    ax.set_xlabel("Share of LLM time (%)")
    ax.set_title("Where agent reasoning time goes, by step role", loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "role_breakdown.png"), dpi=200)
    plt.close(fig)

    # 2. Cross-question redundancy vs position of the question within its database
    pos = sorted(int(k) for k in summary["redundancy_by_position"])
    if pos:
        frac = [summary["redundancy_by_position"][str(p)][1] / max(1, summary["redundancy_by_position"][str(p)][0]) * 100
                for p in pos]
        fig, ax = plt.subplots(figsize=(7, 3.6), facecolor=SURF)
        _style(ax)
        ax.grid(axis="y", color=GRID, linewidth=0.8)
        ax.grid(axis="x", visible=False)
        ax.plot([p + 1 for p in pos], frac, color=BLUE, linewidth=2, marker="o", markersize=5)
        ax.set_ylim(0, 105)
        ax.set_xlabel("Question number within its database")
        ax.set_ylabel("Exploration steps re-deriving\nknown facts (%)")
        ax.set_title("Exploration that earlier questions already did", loc="left", color=INK)
        fig.tight_layout()
        fig.savefig(os.path.join(out_dir, "cross_question_redundancy.png"), dpi=200)
        plt.close(fig)

    # 3. Prompt tokens: re-read context vs new content
    rr_share = summary["reread_share_of_prompt"] * 100
    fig, ax = plt.subplots(figsize=(7, 1.9), facecolor=SURF)
    _style(ax)
    ax.barh([0], [rr_share], color=BLUE, height=0.5)
    ax.barh([0], [100 - rr_share], left=[rr_share + 0.6], color=ORANGE, height=0.5)
    ax.text(rr_share / 2, 0, f"re-read context {rr_share:.0f}%", ha="center", va="center", color="white", fontsize=10)
    ax.text(rr_share + (100 - rr_share) / 2, 0, f"new {100 - rr_share:.0f}%", ha="center", va="center",
            color="white", fontsize=10)
    ax.set_yticks([])
    ax.set_xlim(0, 101)
    ax.set_xlabel("Share of prompt tokens processed by the LLM (%)")
    ax.set_title("Prefill spent re-reading the growing context", loc="left", color=INK)
    fig.tight_layout()
    fig.savefig(os.path.join(out_dir, "prefill_reread.png"), dpi=200)
    plt.close(fig)


def to_markdown(s):
    pct = lambda x: f"{100 * x:.1f}%"  # noqa: E731
    lines = ["| Metric | Value |", "|---|---|"]
    rows = [
        ("Tasks", s["n_tasks"]),
        ("Execution accuracy", pct(s["accuracy"]) if s["accuracy"] is not None else "not scored"),
        ("Mean / median steps per task", f"{s['mean_steps']:.2f} / {s['median_steps']}"),
        ("Mean prompt tokens per task", f"{s['mean_prompt_tokens']:.0f}"),
        ("Mean completion tokens per task", f"{s['mean_completion_tokens']:.0f}"),
        ("Prompt tokens that re-read earlier context", pct(s["reread_share_of_prompt"])),
        ("Prompt tokens served from prefix cache", pct(s["cached_share_of_prompt"])),
        ("LLM share of (LLM + DB) time", pct(s["llm_share_of_llm_plus_db_time"])),
        ("Exploration share of steps (schema + value probes)", pct(s["exploration_step_share"])),
        ("Exploration steps re-deriving facts from earlier questions",
         pct(s["cross_question_redundant_share_of_knowledge_steps"])),
        ("...as share of all steps", pct(s["cross_question_redundant_share_of_all_steps"])),
        ("Repeated identical actions within a question", s["within_question_repeated_actions"]),
    ]
    lines += [f"| {a} | {b} |" for a, b in rows]
    lines += ["", "| Role | Steps | Completion tokens | LLM time |", "|---|---|---|---|"]
    for r in ROLES:
        lines.append(f"| {r} | {pct(s['role_step_share'][r])} | {pct(s['role_completion_token_share'][r])} | "
                     f"{pct(s['role_llm_time_share'][r])} |")
    return "\n".join(lines)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--run", required=True)
    p.add_argument("--plots", action="store_true")
    args = p.parse_args()
    recs = load(args.run)
    summary, per_task = analyze(recs)
    out = os.path.join(args.run, "characterization")
    os.makedirs(out, exist_ok=True)
    json.dump(summary, open(os.path.join(out, "summary.json"), "w", encoding="utf-8", newline="\n"), indent=1)
    with open(os.path.join(out, "per_task.jsonl"), "w", encoding="utf-8", newline="\n") as f:
        for t in per_task:
            f.write(json.dumps(t, default=str) + "\n")
    md = to_markdown(summary)
    open(os.path.join(out, "summary.md"), "w", encoding="utf-8", newline="\n").write(md + "\n")
    if args.plots:
        plots(summary, per_task, out)
    print(md)


if __name__ == "__main__":
    main()
