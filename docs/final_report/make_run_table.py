"""Builds Appendix B of the report: one row per GPU run, computed from the per-question files.
Single-agent runs: held-out questions if the run has a split, else all questions.
Multi-agent runs (run_summary.json): EX and throughput from the run summary."""
import gzip, json, os, glob, sys, html
ROOT = os.path.join(os.path.dirname(__file__), "..", "..")
MT = sys.argv[1] if len(sys.argv) > 1 else None   # folder with midterm-data run_summary files

def num(x): return x if isinstance(x, (int, float)) else 0
def mech(d):
    c = {}
    p = os.path.join(d, "config.json")
    if os.path.exists(p):
        c = json.load(open(p, encoding="utf-8"))
    m = c.get("mechanisms")
    if m is None:
        mem = c.get("memory", "")
        extra = c.get("extra_mechanisms", "none")
        par = c.get("parallel_dbs") or 1
        ag = f"{c.get('agents','?')} agents" + (f" × {par} databases" if par > 1 else "")
        mem = "no" if mem == "none" else mem
        m = f"{ag}, {mem} memory" + (f", check {c['verify']}" if c.get("verify") else "") + ("" if extra in (None, "none") else f", {extra}")
    ev = c.get("use_evidence")
    return (m or "none").replace("+", " + "), ("" if ev is None else ("ev" if ev else "no ev"))

def md_rows(path):
    """Parse a summarize_concurrent.py summary.md table into {run: {col: value}}."""
    out = {}
    if not os.path.exists(path): return out
    lines = [l for l in open(path, encoding="utf-8") if l.startswith("|")]
    if not lines: return out
    head = [c.strip() for c in lines[0].strip().strip("|").split("|")]
    for l in lines[2:]:
        cells = [c.strip() for c in l.strip().strip("|").split("|")]
        if len(cells) == len(head): out[cells[0]] = dict(zip(head, cells))
    return out

rows = []
for f in sorted(glob.glob(os.path.join(ROOT, "results", "**", "scored.jsonl.gz"), recursive=True)):
    d = os.path.dirname(f); rel = os.path.relpath(d, os.path.join(ROOT, "results")).replace("\\", "/")
    rnd = rel.split("/")[0]; name = rel.split("/")[-1]
    m, ev = mech(d)
    if name == "fragment_replay":   # CPU replay over heldout_baseline's answers; no config.json of its own
        m, ev = "heldout_baseline replayed on CPU with exploration-plan reuse (0 plan hits)", "ev"
    R = [json.loads(l) for l in gzip.open(f, "rt", encoding="utf-8")]
    summ = os.path.join(d, "run_summary.json")
    if os.path.exists(summ):
        ex = 100 * sum(r["correct"] for r in R) / max(1, len(R))
        md = md_rows(os.path.join(os.path.dirname(d), "summary.md")).get(name, {})
        sch = md_rows(os.path.join(os.path.dirname(d), "sched.md")).get(name, {})
        if md.get("q_per_min"):
            cost = f"{float(md['q_per_min']):.1f} q/min"
        elif sch.get("Q/min"):
            cost = f"{float(sch['Q/min']):.1f} q/min"
        else:
            wall = json.load(open(summ, encoding="utf-8")).get("wall_s")
            cost = f"{60 * len(R) / wall:.1f} q/min" if wall else ""
        rows.append((rnd, name, m, ev, len(R), cost, ex)); continue
    h = [r for r in R if r.get("split") == "heldout"] or R
    s = sum(sum(num((st.get("llm") or {}).get("latency_s")) for st in r["steps"]) for r in h) / len(h)
    rows.append((rnd, name, m, ev, len(h), f"{s:.1f} s/q", 100 * sum(r["correct"] for r in h) / len(h)))
if MT:
    for f in sorted(glob.glob(os.path.join(MT, "*summary.md"))):
        for name, c in md_rows(f).items():
            rows.append(("midterm", name, f"{c['agents']} agents, {'no' if c['memory'] == 'none' else c['memory']} memory, check {c['verify']}, publish {c['publish']}", "ev",
                         int(c["n"]), f"{float(c['q_per_min']):.1f} q/min", 100 * float(c["EX"])))
order = ["midterm", "v3", "v4", "v5", "v6", "v7", "s6", "v8", "final_load_test", "v9", "v10", "v11"]
rows.sort(key=lambda r: (order.index(r[0]) if r[0] in order else 99, r[1]))
def cost_cells(c, name=""):
    v, _, unit = c.partition(" ")
    if name == "v6_workflow_ngram": v += "*"   # agent calls only; see the Appendix B caption
    return f"<td>{v}</td><td></td>" if unit.startswith("s/q") else f"<td></td><td>{v}</td>"
out = ['<table class="runs"><thead><tr><th>Round</th><th>Run</th><th style="text-align:left">Configuration</th><th>Ev.</th><th>n</th><th>LLM s/q</th><th>q/min</th><th>EX</th></tr></thead>']
for r in rows:
    out.append(f"<tr><td>{r[0].replace('final_load_test','load')}</td><td>{html.escape(r[1])}</td><td style=\"text-align:left\">{html.escape(r[2])}</td><td>{r[3]}</td><td>{r[4]}</td>{cost_cells(r[5], r[1])}<td>{r[6]:.1f}%</td></tr>")
out.append("</table>")
open(os.path.join(os.path.dirname(__file__), "run_table.html"), "w", encoding="utf-8").write("\n".join(out))
print(len(rows), "rows")
