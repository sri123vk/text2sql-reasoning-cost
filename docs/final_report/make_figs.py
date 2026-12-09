"""Figures for the final report. Every number is copied from a results file named in the comment."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({"font.family": "serif", "font.serif": ["STIX Two Text", "Times New Roman", "DejaVu Serif"],
                     "mathtext.fontset": "stix", "font.size": 8.5, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.linewidth": 0.6, "xtick.major.width": 0.6, "ytick.major.width": 0.6})
BLUE, ORANGE, GREY = "#2F5D8A", "#B8601F", "#8A8F99"

# Fig. 2: cost vs accuracy, v7 pooled over 3 orders, 400 fresh questions (results/v7/v7_report_all_orders.md)
pts = [("Plain agent", 35.80, 44.3), ("Plain + n-gram", 25.03, 43.3), ("Short-thought agent", 12.91, 50.7),
       ("Verified\nmemory", 10.01, 51.2), ("UGT", 11.81, 52.9), ("No-thought\nagent", 6.34, 52.2)]
fig, ax = plt.subplots(figsize=(3.3, 2.35))
for name, s, ex in pts:
    best = name.startswith("No-thought")
    ax.scatter(s, ex, s=26 if best else 18, color=ORANGE if best else BLUE, zorder=3)
off = {"Plain agent": (-4, 6), "Plain + n-gram": (-2, -11), "Short-thought agent": (6, -9),
       "Verified\nmemory": (-6, -9), "UGT": (6, 2), "No-thought\nagent": (0, 7)}
for name, s, ex in pts:
    dx = off[name][0]
    ax.annotate(name, (s, ex), xytext=off[name], textcoords="offset points", fontsize=7,
                ha="center" if dx == 0 else ("left" if dx > 0 else "right"))
ax.set_xlabel("LLM seconds per question")
ax.set_ylabel("Execution accuracy (%)")
ax.set_xlim(0, 40); ax.set_ylim(41, 56)
fig.tight_layout(pad=0.3); fig.savefig("fig/cost_accuracy.svg"); plt.close(fig)

# Fig. 3: load test, steady-state q/min (results/final_load_test/RESULTS.md on origin/final-results)
agents = [16, 32, 64]
none = [17.2, 23.7, 35.3]      # L64 = mean of 3 runs
shared = [21.6, 38.0, 63.1]    # L64 = mean of 3 runs
fig, ax = plt.subplots(figsize=(3.3, 2.1))
ax.plot(agents, none, marker="o", ms=3.5, color=GREY, label="No memory")
ax.plot(agents, shared, marker="o", ms=3.5, color=BLUE, label="Shared verified board")
ax.scatter([64], [51.0], marker="s", s=16, color=ORANGE, zorder=3, label="Private memory (64 agents)")
for a, n, s in zip(agents, none, shared):
    ax.annotate(f"+{round(100*(s/n-1))}%", (a, s), xytext=(0, 5), textcoords="offset points", fontsize=7, ha="center")
ax.set_xticks(agents); ax.set_xlabel("Concurrent agents on one L4 GPU")
ax.set_ylabel("Throughput (questions/min)"); ax.set_ylim(0, 72)
ax.legend(frameon=False, fontsize=7, loc="upper left")
fig.tight_layout(pad=0.3); fig.savefig("fig/load_test.svg"); plt.close(fig)
print("ok")
