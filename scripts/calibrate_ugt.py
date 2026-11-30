#!/usr/bin/env python3
"""Pick UGT thresholds on the DESIGN split from a ugt_probe run (pre-registered rule).

A ugt_probe run records, before every turn that follows a successful step, the probe's most
likely next action a and its probability p, and then generates the turn as usual (with a
Thought). For each action type the threshold is the smallest tau on a grid such that, among
design probes with predicted action a and p >= tau, the agent's actual action is a in at
least --agree of cases (submit: the action is submit AND its query equals the last query that
ran with rows, i.e. exactly what a commit would submit). If no tau reaches the target, that
action is never gated (tau = 1.01). Heldout questions are never read.

  python scripts/calibrate_ugt.py runs_v5/v5_ugt_probe --agree 0.95 --out runs_v5/v5_ugt_probe/taus.json
"""
import argparse
import json
import os

GRID = [0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 0.97, 0.99, 0.995]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run")
    ap.add_argument("--agree", type=float, default=0.95)
    ap.add_argument("--min-n", type=int, default=20)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    path = os.path.join(a.run, "trajectories.jsonl")
    obs = []  # (predicted action, p, agreed)
    for line in open(path, encoding="utf-8"):
        r = json.loads(line)
        if r.get("split") != "design":
            continue
        last_ok = None
        for s in r["steps"]:
            info = s.get("ugt_info")
            if info and info.get("action"):
                act, p = info["action"], info["p"]
                if act == "submit":
                    agreed = s["action"] == "submit" and last_ok is not None and \
                        " ".join((s.get("arg") or "").split()) == " ".join(last_ok.split())
                else:
                    agreed = s["action"] == act
                obs.append((act, p, agreed))
            if s["action"] == "run_sql" and not s["tool"]["error"] and s["tool"]["n_rows"]:
                last_ok = s.get("arg") or ""
    taus, report = {}, {}
    for act in ("list_tables", "describe_table", "run_sql", "submit"):
        rows = [(p, g) for x, p, g in obs if x == act]
        chosen = 1.01
        for tau in GRID:
            sel = [g for p, g in rows if p >= tau]
            if len(sel) >= a.min_n and sum(sel) / len(sel) >= a.agree:
                chosen = tau
                break
        sel = [g for p, g in rows if p >= chosen]
        taus[act] = chosen
        report[act] = {"probes": len(rows), "tau": chosen, "gated": len(sel),
                       "agreement": round(sum(sel) / len(sel), 3) if sel else None}
    out = {"tau_run": taus["run_sql"], "tau_explore": min(taus["list_tables"], taus["describe_table"]),
           "tau_submit": taus["submit"], "rule": f"agreement>={a.agree}, min_n={a.min_n}, design split",
           "per_action": report}
    with open(a.out, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1)
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
