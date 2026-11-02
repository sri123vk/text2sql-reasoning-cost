"""Build the Reducing LLM Reasoning Cost midpoint deck (16:9 .pptx, Google-Slides friendly).

Re-run after new results arrive: update the numbers in the DATA section (they must
come from facts.md), then `.venv\\Scripts\\python.exe build_deck.py`.
"""
import os
import shutil

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

HERE = os.path.dirname(os.path.abspath(__file__))
CHARTS = os.path.join(HERE, "charts")
OUT = os.path.join(HERE, "Reducing_LLM_Reasoning_Cost_Midpoint.pptx")
REDUNDANCY_PNG = r"C:\Users\srima\cs839\reasonreuse\results\v3\baseline\characterization\cross_question_redundancy.png"
os.makedirs(CHARTS, exist_ok=True)

# ----------------------------------------------------------------- palette
NAVY = "#14213D"
BLUE = "#2F6DB5"     # scope 1
ORANGE = "#D9822B"   # scope 2
GREEN = "#3E8E6E"    # scope 3
GREY = "#8A94A6"     # baseline / noise
INK2 = "#4A5568"     # secondary text
LIGHT = "#EEF1F6"
LIGHTBLUE = "#E3ECF7"
LIGHTORANGE = "#FBEBDD"
LIGHTGREEN = "#E2F0EA"
WHITE = "#FFFFFF"
FONT = "Lato"

FOOTER = "Reducing LLM Reasoning Cost in Text-to-SQL Agents  ·  CS 839 midpoint  ·  v3: 14 conditions + combination, 300 held-out questions"


def rgb(h):
    h = h.lstrip("#")
    return RGBColor(int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


# ----------------------------------------------------------------- DATA (from facts.md)
# v3 held-out (300 questions): change vs baseline with 95% paired-bootstrap CI
RED = "#B23A3A"      # harm highlight
REFC = "#5E6B80"     # reference (schema_upfront)
# rows: name, delta, lo, hi, label, colour, bold-label
# The last row of LLM_TIME / ACC is the schema_upfront REFERENCE, drawn in its own band.
# Prefix caching row = cache ON vs cache OFF (baseline_nopc − baseline = +16.8 [+13.7, +20.0] s,
# sign flipped; −30% of the 55.1 s cache-off time).
LLM_TIME = [
    ("noise run (baseline repeat)", 0.3, -2.1, 2.5, "+0.3 s", GREY, False),
    ("prefix caching (on vs off)", -16.8, -20.0, -13.7, "−16.8 s (−30%)", BLUE, True),
    ("short_thoughts", -10.0, -13.1, -7.2, "−10.0 s (−26%)", BLUE, True),
    ("loop_stop", -6.4, -9.0, -4.1, "−6.4 s (−17%)", BLUE, True),
    ("dedup_actions", -2.2, -4.4, 0.05, "−2.2 s (−6%, n.s.)", BLUE, False),
    ("mask_obs", 1.2, -1.3, 3.8, "+1.2 s (+3%, n.s.)", BLUE, False),
    ("error_hints", -0.7, -3.2, 1.7, "−0.7 s (−2%, n.s.)", BLUE, False),
    ("db_memory", -6.8, -10.6, -2.7, "−6.8 s (−18%)", ORANGE, True),
    ("db_memory_prefix", -6.7, -11.6, -0.8, "−6.7 s (−17%)", ORANGE, True),
    ("db_memory_hints", -5.0, -9.0, -0.7, "−5.0 s (−13%)", ORANGE, True),
    ("combo (post-hoc, one run)", -20.0, -22.8, -17.4, "−20.0 s (−52%)", NAVY, True),
    ("schema_upfront (reference)", -7.1, -10.3, -3.9, "−7.1 s (−19%)", REFC, False),
]
# The last TWO rows above/below are drawn in their own bands: post-hoc combo, then the reference.
TAIL_BANDS = (("post-hoc combination (one run)", "#E6EAF3"),
              ("reference: full schema given", "#F4F1EA"))
# combo = short_thoughts + loop_stop + db_memory_prefix, prefix caching on (facts.md COMBO RESULT)
COMBO = [  # metric, baseline, combo, delta, lo, hi, delta label
    ("LLM s / question", 38.3, 18.4, -20.0, -22.8, -17.4, "−20.0 s [−22.8, −17.4]\n−52%"),
    ("Steps / question", 6.7, 3.7, -3.02, -3.44, -2.64, "−3.02 [−3.44, −2.64]"),
    ("Output tokens / question", 587, 286, -301, -344, -261, "−301 [−344, −261]\n−51%"),
    ("Computed prompt tokens", 1268, 542, -726, -906, -569, "−726 [−906, −569]\n−57%"),
]
ACC = [
    ("noise run (baseline repeat)", 0.0, -3, 4, "+0.0", GREY, False),
    ("baseline_nopc (cache off)", 1.3, -2, 4, "+1.3", BLUE, False),
    ("short_thoughts", -0.3, -5, 5, "−0.3", BLUE, False),
    ("loop_stop", -0.7, -4, 2, "−0.7", BLUE, False),
    ("dedup_actions", 1.3, -2, 5, "+1.3", BLUE, False),
    ("mask_obs", 1.0, -2, 4, "+1.0", BLUE, False),
    ("error_hints", -3.7, -7, -0.0, "−3.7  borderline harm", RED, True),
    ("db_memory", 0.0, -6, 6, "+0.0", ORANGE, False),
    ("db_memory_prefix", 5.0, -1, 11, "+5.0 (n.s.)", ORANGE, False),
    ("db_memory_hints", 1.7, -4, 7, "+1.7", ORANGE, False),
    ("combo (post-hoc, one run)", 5.7, 0.0, 11, "+5.7 (borderline)", NAVY, False),
    ("schema_upfront (reference)", 5.7, 0.0, 11, "+5.7 (borderline)", REFC, False),
]
STEPS = [
    ("loop_stop", -0.84, -1.18, -0.53, "−0.84", BLUE),
    ("db_memory", -1.87, -2.36, -1.40, "−1.87", ORANGE),
    ("db_memory_prefix", -2.23, -2.73, -1.75, "−2.23", ORANGE),
    ("db_memory_hints", -1.72, -2.22, -1.21, "−1.72", ORANGE),
    ("schema_upfront (ref.)", -1.48, -1.90, -1.05, "−1.48", REFC),
]
UNCACHED = [("baseline", 1268, GREY), ("db_memory\n(text)", 1042, ORANGE),
            ("db_memory_prefix\n(KV-level)", 629, ORANGE)]
ROLES = [  # role, share of LLM time %
    ("schema lookup", 30.4), ("error recovery", 21.3), ("partial query", 16.9),
    ("submit", 15.2), ("final draft", 14.5), ("value probe", 1.3), ("format error", 0.3),
]

# ----------------------------------------------------------------- charts
plt.rcParams.update({
    "font.family": ["Calibri", "Arial", "DejaVu Sans"],
    "font.size": 15,
    "axes.edgecolor": "#C9CFD9",
    "axes.labelcolor": NAVY,
    "xtick.color": INK2,
    "ytick.color": NAVY,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "savefig.dpi": 200,
    "savefig.facecolor": "white",
})


def ci_chart(path, rows, xlabel, xlim, noise_band, size, label_pad, highlight=None,
             tail_bands=(("reference: full schema given", "#F4F1EA"),)):
    """Dot + 95% CI per row. The last len(tail_bands) rows are drawn below the main rows,
    each in its own labelled band (bottom row = last band)."""
    fig, ax = plt.subplots(figsize=size)
    n = len(rows)
    k = len(tail_bands)
    m = n - k
    step = 1.15                      # spacing between tail bands
    tail_ys = [step * (k - 1 - i) for i in range(k)]
    top_tail = tail_ys[0] if k else -1.0
    main_ys = [top_tail + 1.35 + (m - 1 - i) for i in range(m)]
    ys = main_ys + tail_ys
    lo_n, hi_n = noise_band
    ax.axvspan(lo_n, hi_n, ymin=0, ymax=1, color="#E9ECF1", zorder=0)
    for (lab, colr), ty in zip(tail_bands, tail_ys):
        ax.axhspan(ty - 0.5, ty + 0.5, color=colr, zorder=0)
    if k:
        ax.axhline(top_tail + 0.68, color="#B8C0CE", lw=1.0, ls="--", zorder=1)
    ax.axvline(0, color=NAVY, lw=1.2, zorder=1)
    if highlight is not None:
        hy = ys[highlight]
        ax.axhspan(hy - 0.45, hy + 0.45, color="#F6E1E1", zorder=0)
    for y, (name, d, lo, hi, lab, col, bold) in zip(ys, rows):
        ax.plot([lo, hi], [y, y], color=col, lw=3.0, solid_capstyle="round", zorder=2)
        for e in (lo, hi):
            ax.plot([e, e], [y - 0.16, y + 0.16], color=col, lw=2.0, zorder=2)
        ax.scatter([d], [y], s=85, color=col, edgecolor="white", linewidth=1.8, zorder=3)
        ax.text(max(hi, hi_n) + label_pad, y, lab, va="center", ha="left", fontsize=12,
                color=RED if col == RED else NAVY, fontweight="bold" if bold else "normal")
    ax.set_yticks(ys)
    ax.set_yticklabels([r[0] for r in rows], fontsize=12)
    for t, r in zip(ax.get_yticklabels(), rows):
        t.set_color(RED if r[5] == RED else NAVY)
    ax.set_xlim(*xlim)
    ax.set_ylim(-0.6, main_ys[0] + 0.85)
    ax.set_xlabel(xlabel, fontsize=13)
    ax.tick_params(axis="y", length=0)
    ax.tick_params(axis="x", labelsize=12)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="x", color="#E3E6EC", lw=0.8, zorder=0)
    ax.set_axisbelow(True)
    ax.text(lo_n + (hi_n - lo_n) / 2, main_ys[0] + 0.45, "noise-run CI", ha="center", va="bottom",
            fontsize=10.5, color=INK2, zorder=4,
            bbox=dict(boxstyle="square,pad=0.15", fc="#E9ECF1", ec="none"))
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def make_charts():
    # 1. LLM time change
    ci_chart(os.path.join(CHARTS, "llm_time_delta.png"), LLM_TIME,
             "Δ LLM time (s per question) vs baseline 38.3 s; caching row vs cache-off 55.1 s",
             (-24.5, 13), (-2.1, 2.5), (8.6, 4.8), 0.4, tail_bands=TAIL_BANDS)
    # 2. accuracy change
    ci_chart(os.path.join(CHARTS, "accuracy_delta.png"), ACC,
             "Δ execution accuracy vs baseline (percentage points; baseline = 43.3%)",
             (-9, 21), (-3, 4), (8.6, 4.8), 0.5, highlight=6, tail_bands=TAIL_BANDS)

    # 2b. combination: baseline vs combo, error bar = 95% CI of the paired difference,
    #     drawn at baseline + [lo, hi]
    fig, axes = plt.subplots(1, 4, figsize=(12.1, 3.35))
    for ax, (metric, b, c, d, lo, hi, lab) in zip(axes, COMBO):
        bars = ax.bar(["baseline", "combo"], [b, c], color=[GREY, NAVY], width=0.6)
        ax.errorbar([1], [b + d], yerr=[[d - lo], [hi - d]], fmt="none", ecolor=ORANGE,
                    elinewidth=2.2, capsize=7, capthick=2.2, zorder=4)
        fmt = (lambda v: f"{v:,.1f}") if b < 100 else (lambda v: f"{v:,.0f}")
        for bb, v in zip(bars, [b, c]):
            ax.text(bb.get_x() + bb.get_width() / 2, v / 2, fmt(v), ha="center",
                    va="center", fontsize=14, color=WHITE, fontweight="bold")
        ax.text(0.5, b * 1.08, lab, ha="center", va="bottom", fontsize=12.5, color=NAVY,
                fontweight="bold")
        ax.set_ylim(0, b * 1.45)
        ax.set_title(metric, fontsize=14, color=NAVY, pad=6)
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="x", length=0, labelsize=13)
    fig.tight_layout(w_pad=2.0)
    fig.savefig(os.path.join(CHARTS, "combo.png"))
    plt.close(fig)

    # 3. steps change (scope 2)
    fig, ax = plt.subplots(figsize=(5.9, 3.7))
    ys = [4, 3, 2, 1, 0]
    ax.axvline(0, color=NAVY, lw=1.2)
    for y, (name, d, lo, hi, lab, col) in zip(ys, STEPS):
        ax.plot([lo, hi], [y, y], color=col, lw=3.2, solid_capstyle="round")
        for e in (lo, hi):
            ax.plot([e, e], [y - 0.13, y + 0.13], color=col, lw=2.2)
        ax.scatter([d], [y], s=120, color=col, edgecolor="white", linewidth=2, zorder=3)
        ax.text(0.12, y, f"{lab}  [{lo:.2f}, {hi:.2f}]".replace("-", "−"), va="center",
                fontsize=13, color=NAVY)
    ax.set_yticks(ys)
    ax.set_yticklabels([s[0] for s in STEPS])
    ax.set_xlim(-3.0, 2.3)
    ax.set_xticks([-3, -2, -1, 0])
    ax.set_ylim(-0.6, 4.6)
    ax.set_xlabel("Change in steps per question (baseline = 6.7)")
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="x", color="#E3E6EC", lw=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(os.path.join(CHARTS, "steps_delta.png"))
    plt.close(fig)

    # 4. uncached prompt tokens
    fig, ax = plt.subplots(figsize=(5.9, 3.7))
    names = [u[0] for u in UNCACHED]
    vals = [u[1] for u in UNCACHED]
    cols = [u[2] for u in UNCACHED]
    bars = ax.bar(names, vals, color=cols, width=0.58, edgecolor="white", linewidth=2)
    bars[1].set_alpha(0.55)
    labels = ["1,268", "1,042  (−18%)", "629  (−50%)"]
    for b, lab in zip(bars, labels):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 30, lab, ha="center",
                va="bottom", fontsize=14, color=NAVY, fontweight="bold")
    ax.set_ylim(0, 1550)
    ax.set_ylabel("Computed (uncached) prompt\ntokens per question")
    ax.tick_params(axis="x", length=0, labelsize=13)
    ax.grid(axis="y", color="#E3E6EC", lw=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(os.path.join(CHARTS, "uncached_tokens.png"))
    plt.close(fig)

    # 5. role breakdown
    fig, ax = plt.subplots(figsize=(6.1, 3.9))
    r = ROLES[::-1]
    cols = [ORANGE if n in ("schema lookup", "value probe") else
            (BLUE if n == "error recovery" else "#9AA5B8") for n, _ in r]
    bars = ax.barh([n for n, _ in r], [v for _, v in r], color=cols, height=0.62)
    for b, (_, v) in zip(bars, r):
        ax.text(v + 0.5, b.get_y() + b.get_height() / 2, f"{v:.1f}%", va="center",
                fontsize=14, color=NAVY)
    ax.set_xlim(0, 37)
    ax.set_xlabel("Share of LLM time (%), v3 baseline, 398 questions")
    ax.tick_params(axis="y", length=0)
    ax.spines["left"].set_visible(False)
    ax.grid(axis="x", color="#E3E6EC", lw=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(os.path.join(CHARTS, "role_breakdown.png"))
    plt.close(fig)

    # 6. pilot before/after
    fig, axes = plt.subplots(1, 2, figsize=(6.0, 3.6))
    stages = ["first\nharness", "parser\nfix 1", "v3"]
    for ax, vals, title, labs in (
        (axes[0], [10, 33, 53], "Accuracy (%)", ["10%", "33%", "53%"]),
        (axes[1], [47, 4.3, 0], "Format-error steps (%)", ["47%", "4.3%", "0%"]),
    ):
        b = ax.bar(stages, vals, color=["#B8C0CE", "#7F93B5", BLUE], width=0.62)
        for bb, lab in zip(b, labs):
            ax.text(bb.get_x() + bb.get_width() / 2, bb.get_height() + 1.2, lab,
                    ha="center", va="bottom", fontsize=14, color=NAVY, fontweight="bold")
        ax.set_ylim(0, 62)
        ax.set_title(title, fontsize=15, color=NAVY)
        ax.set_yticks([])
        ax.spines["left"].set_visible(False)
        ax.tick_params(axis="x", length=0, labelsize=13)
    fig.tight_layout()
    fig.savefig(os.path.join(CHARTS, "pilot.png"))
    plt.close(fig)

    # 7. prefix caching (v3: baseline_nopc vs baseline)
    fig, ax = plt.subplots(figsize=(5.4, 3.9))
    b = ax.bar(["prefix cache off\n(baseline_nopc)", "prefix cache on\n(baseline)"], [55.1, 38.3],
               color=[GREY, BLUE], width=0.55)
    for bb, lab in zip(b, ["55.1 s", "38.3 s"]):
        ax.text(bb.get_x() + bb.get_width() / 2, bb.get_height() + 1, lab, ha="center",
                va="bottom", fontsize=16, color=NAVY, fontweight="bold")
    ax.set_ylim(0, 66)
    ax.set_ylabel("LLM seconds per question (v3)")
    ax.tick_params(axis="x", length=0)
    ax.grid(axis="y", color="#E3E6EC", lw=0.8)
    ax.set_axisbelow(True)
    fig.tight_layout()
    fig.savefig(os.path.join(CHARTS, "prefix_cache.png"))
    plt.close(fig)

    # 8. memory with vs without BIRD evidence hints
    fig, ax = plt.subplots(figsize=(6.6, 4.1))
    groups = ["with evidence hints", "without evidence hints"]
    base = [43.3, 27.0]
    mem = [43.3, 34.3]
    xs = [0, 1]
    w = 0.34
    b1 = ax.bar([x - w / 2 - 0.01 for x in xs], base, w, color=GREY, label="no memory")
    b2 = ax.bar([x + w / 2 + 0.01 for x in xs], mem, w, color=ORANGE, label="db_memory (text)")
    for bars, vals in ((b1, base), (b2, mem)):
        for bb, v in zip(bars, vals):
            ax.text(bb.get_x() + bb.get_width() / 2, v + 0.8, f"{v:.1f}%", ha="center",
                    va="bottom", fontsize=14, color=NAVY, fontweight="bold")
    ax.text(0, 52.5, "+0.0 [−6, +6]  n.s.", ha="center", fontsize=13.5, color=INK2)
    ax.text(1, 42.5, "+7.3 [+2, +13]", ha="center", fontsize=15, color=ORANGE,
            fontweight="bold")
    ax.set_xticks(xs)
    ax.set_xticklabels(groups, fontsize=14)
    ax.set_ylim(0, 58)
    ax.set_ylabel("Execution accuracy (%)")
    ax.tick_params(axis="x", length=0)
    ax.grid(axis="y", color="#E3E6EC", lw=0.8)
    ax.set_axisbelow(True)
    ax.legend(loc="upper right", frameon=False, fontsize=12.5, ncol=2,
              bbox_to_anchor=(1.0, 1.08))
    fig.tight_layout()
    fig.savefig(os.path.join(CHARTS, "noev_accuracy.png"))
    plt.close(fig)

    if os.path.exists(REDUNDANCY_PNG):
        shutil.copy(REDUNDANCY_PNG, os.path.join(CHARTS, "cross_question_redundancy.png"))


# ----------------------------------------------------------------- pptx helpers
prs = Presentation()
prs.slide_width = Inches(13.333)
prs.slide_height = Inches(7.5)
BLANK = prs.slide_layouts[6]


def _runs(p, text, size, color, bold=False, font=FONT, italic=False):
    """Add runs to paragraph p; **bold** segments supported."""
    parts = text.split("**")
    for i, part in enumerate(parts):
        if not part:
            continue
        r = p.add_run()
        r.text = part
        f = r.font
        f.name = font
        f.size = Pt(size)
        f.bold = bold or (i % 2 == 1)
        f.italic = italic
        f.color.rgb = rgb(color)


def text(slide, x, y, w, h, content, size=18, color=NAVY, bold=False, align="l",
         anchor="t", spacing=None, italic=False):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, Inches(0.04))
    tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
    lines = content if isinstance(content, list) else [content]
    for i, line in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
        if spacing:
            p.space_after = Pt(spacing)
        _runs(p, line, size, color, bold, italic=italic)
    return tb


def _bullet(p, color, indent_in):
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(Inches(indent_in)))
    pPr.set("indent", str(-Inches(indent_in)))
    buClr = etree.SubElement(pPr, qn("a:buClr"))
    clr = etree.SubElement(buClr, qn("a:srgbClr"))
    clr.set("val", color.lstrip("#"))
    buFont = etree.SubElement(pPr, qn("a:buFont"))
    buFont.set("typeface", "Arial")
    buChar = etree.SubElement(pPr, qn("a:buChar"))
    buChar.set("char", "•")


def bullets(slide, x, y, w, h, items, size=20, color=NAVY, bcolor=BLUE, gap=10):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.auto_size = None
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(tf, side, Inches(0.04))
    for i, item in enumerate(items):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(gap)
        sub = isinstance(item, tuple)
        t = item[0] if sub else item
        _bullet(p, bcolor if not sub else GREY, 0.3 if not sub else 0.55)
        if sub:
            p._p.get_or_add_pPr().set("marL", str(Inches(0.6)))
        _runs(p, t, size - (2 if sub else 0), INK2 if sub else color)
    return tb


def box(slide, x, y, w, h, fill=LIGHT, line=None, content=None, size=16, color=NAVY,
        bold=False, align="c", anchor="m", shape=MSO_SHAPE.ROUNDED_RECTANGLE, lw=1.5,
        radius=0.12):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    s.shadow.inherit = False
    if fill:
        s.fill.solid()
        s.fill.fore_color.rgb = rgb(fill)
    else:
        s.fill.background()
    if line:
        s.line.color.rgb = rgb(line)
        s.line.width = Pt(lw)
    else:
        s.line.fill.background()
    if content is not None:
        tf = s.text_frame
        tf.word_wrap = True
        tf.auto_size = None
        for side in ("margin_left", "margin_right"):
            setattr(tf, side, Inches(0.08))
        for side in ("margin_top", "margin_bottom"):
            setattr(tf, side, Inches(0.04))
        tf.vertical_anchor = {"t": MSO_ANCHOR.TOP, "m": MSO_ANCHOR.MIDDLE, "b": MSO_ANCHOR.BOTTOM}[anchor]
        lines = content if isinstance(content, list) else [content]
        for i, ln in enumerate(lines):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.alignment = {"l": PP_ALIGN.LEFT, "c": PP_ALIGN.CENTER, "r": PP_ALIGN.RIGHT}[align]
            if isinstance(ln, tuple):  # (text, size, color, bold)
                _runs(p, ln[0], ln[1], ln[2], ln[3])
            else:
                _runs(p, ln, size, color, bold)
    return s


def arrow(slide, x1, y1, x2, y2, color=NAVY, w=2.0, dash=False, head=True):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1),
                                   Inches(x2), Inches(y2))
    c.line.color.rgb = rgb(color)
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    if dash:
        d = etree.SubElement(ln, qn("a:prstDash"))
        d.set("val", "dash")
    if head:
        t = etree.SubElement(ln, qn("a:tailEnd"))
        t.set("type", "triangle")
        t.set("w", "med")
        t.set("len", "med")
    return c


def rect(slide, x, y, w, h, fill):
    s = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, Inches(x), Inches(y), Inches(w), Inches(h))
    s.fill.solid()
    s.fill.fore_color.rgb = rgb(fill)
    s.line.fill.background()
    s.shadow.inherit = False
    return s


def image(slide, path, x, y, w=None, h=None):
    return slide.shapes.add_picture(path, Inches(x), Inches(y),
                                    Inches(w) if w else None, Inches(h) if h else None)


SLIDE_NO = [0]


def new_slide(title, notes, kicker=None):
    s = prs.slides.add_slide(BLANK)
    SLIDE_NO[0] += 1
    rect(s, 0, 0, 13.333, 0.12, NAVY)
    if kicker:
        text(s, 0.6, 0.3, 9, 0.35, kicker.upper(), size=13, color=BLUE, bold=True)
    text(s, 0.6, 0.62, 12.1, 0.95, title, size=32, color=NAVY, bold=True, anchor="m")
    rect(s, 0.6, 1.66, 1.1, 0.06, BLUE)
    rect(s, 1.7, 1.66, 0.5, 0.06, ORANGE)
    # footer
    rect(s, 0.6, 6.98, 12.13, 0.012, "#D5DAE3")
    text(s, 0.6, 7.03, 10, 0.34, FOOTER, size=11, color=GREY)
    text(s, 11.73, 7.03, 1.0, 0.34, str(SLIDE_NO[0]), size=12, color=NAVY, bold=True, align="r")
    s.notes_slide.notes_text_frame.text = notes
    return s


def takeaway(s, msg, y=6.22, color=NAVY):
    box(s, 0.6, y, 12.13, 0.6, fill=LIGHT, content=msg, size=19, color=color, align="l",
        radius=0.2)


# ----------------------------------------------------------------- slides
def build():
    # 1 ---------------------------------------------------------------- title
    s = prs.slides.add_slide(BLANK)
    SLIDE_NO[0] += 1
    rect(s, 0, 0, 13.333, 7.5, NAVY)
    rect(s, 0.8, 2.05, 1.4, 0.09, BLUE)
    rect(s, 2.2, 2.05, 0.7, 0.09, ORANGE)
    rect(s, 2.9, 2.05, 0.35, 0.09, GREEN)
    text(s, 0.8, 1.35, 9, 0.6, "CS 839  ·  MIDPOINT REPORT", size=16, color="#9FB7DA", bold=True)
    text(s, 0.8, 2.25, 11.8, 1.5, "Reducing LLM Reasoning Cost in Text-to-SQL Agents", size=38, color=WHITE, bold=True)
    text(s, 0.8, 3.85, 11.5, 0.9,
         "Within-Query and Cross-Query Reuse — "
         "cutting LLM cost without losing accuracy", size=24, color="#DCE4F2")
    text(s, 0.8, 5.0, 11, 0.5, "Srimathi Ravisankar  ·  Soumyadeep Datta", size=22, color=WHITE,
         bold=True)
    text(s, 0.8, 5.5, 11, 0.45, "University of Wisconsin–Madison  ·  November 2026", size=18,
         color="#B9C6DD")
    box(s, 0.8, 6.3, 7.4, 0.5, fill="#22335A",
        content="v3 results: 14 conditions + combination · 300 held-out questions", size=16,
        color="#F3C89A", bold=True, radius=0.3)
    s.notes_slide.notes_text_frame.text = (
        "Hi everyone, I'm Srimathi, and this is joint work with Soumyadeep. Our project is "
        "Reducing LLM Reasoning Cost in Text-to-SQL Agents. The setting is LLM agents that answer natural-language "
        "questions over a database: they look at the schema, try queries, recover from "
        "errors, and finally submit SQL. Our question is simple: these agents spend a lot of "
        "compute re-deriving things they, or another question, already worked out. Can we "
        "reuse that reasoning instead of paying for it again, without losing accuracy? "
        "In the next fifteen minutes I'll show where the time actually goes, the mechanisms we "
        "built, how we evaluate them, and the results: all fourteen v3 conditions on 300 "
        "held-out questions, plus a follow-up run that combines the best mechanisms. I'll be "
        "explicit about which differences are statistically clear, which are borderline, and "
        "which are noise — including two mechanisms that did not work, and the fact that the "
        "combination was chosen after we saw the results.")

    # 2 ---------------------------------------------------------------- motivation
    s = new_slide("For a database agent, almost all cost is LLM reasoning", kicker="Motivation", notes=(
        "Let's start with why this matters. We ran a standard ReAct-style text-to-SQL agent on "
        "the BIRD benchmark and measured where the time goes. Of the combined LLM plus database "
        "time, 99.9 percent is the LLM. The database queries themselves are essentially free at "
        "this scale. A typical question takes about 6.8 reasoning steps, with a median of 5, and "
        "each question consumes roughly 9,500 prompt tokens and 610 generated tokens. So if we "
        "want cheaper or faster agents, tuning the database engine will not move the needle. "
        "The lever is the reasoning itself: how many steps the agent takes, how much it writes "
        "per step, and how much context it re-processes. Someone might ask whether this holds "
        "for heavier analytical queries; it may not, and that's fair — on BIRD-sized data the "
        "LLM clearly dominates, and that's the regime we study."))
    box(s, 0.6, 2.0, 5.2, 3.95, fill=LIGHTBLUE, content=[
        ("99.9%", 88, BLUE, True),
        ("of agent time (LLM + database)", 20, NAVY, False),
        ("is spent inside the LLM", 20, NAVY, False),
    ], radius=0.08)
    stats = [("6.78", "reasoning steps per question (median 5)"),
             ("9,494", "prompt tokens per question"),
             ("610", "output tokens per question")]
    for i, (big, small) in enumerate(stats):
        y = 2.0 + i * 1.35
        box(s, 6.2, y, 6.53, 1.15, fill=WHITE, line="#D5DAE3", lw=1.0, radius=0.1)
        text(s, 6.4, y + 0.1, 2.1, 0.95, big, size=36, color=NAVY, bold=True, anchor="m")
        text(s, 8.55, y + 0.1, 4.1, 0.95, small, size=19, color=INK2, anchor="m")
    text(s, 0.6, 6.05, 12.1, 0.4,
         "v3 baseline, all 398 questions · Qwen2.5-Coder-7B on vLLM · BIRD databases on DuckDB",
         size=14, color=GREY, italic=True)
    text(s, 0.6, 6.42, 12.1, 0.5,
         "**The bottleneck is the reasoning, not the database.**", size=20, color=NAVY)

    # 3 ---------------------------------------------------------------- problem
    s = new_slide("Agents re-derive the same reasoning at three scopes", kicker="The problem", notes=(
        "Here is the core observation. The agent re-derives the same reasoning at three "
        "different scopes. First, within a single question: every step re-sends the whole "
        "growing transcript, so 85 percent of prompt tokens are re-reads of earlier context, "
        "and we counted 543 cases of the agent repeating an identical action. Second, across "
        "questions on the same database: the agent explores the schema from scratch every "
        "time. 91.5 percent of exploration steps re-discover a fact that an earlier question "
        "on that database had already found. Third, across agents: if many agents run "
        "concurrently on the same database, each one pays for the same exploration and the "
        "same prompt prefix. Scopes one and two are what we evaluate today; scope three is "
        "planned for the second half of the project. The colours here — blue, orange, green — "
        "stay consistent throughout the talk."))
    cols = [
        ("SCOPE 1", "Within a query", BLUE, LIGHTBLUE,
         ["**85.1%** of prompt tokens re-read earlier context",
          "**543** repeated identical actions"]),
        ("SCOPE 2", "Across queries on one DB", ORANGE, LIGHTORANGE,
         ["**91.5%** of exploration steps re-derive facts an earlier question found"]),
        ("SCOPE 3", "Across agents", GREEN, LIGHTGREEN,
         ["Concurrent agents repeat the same exploration and prompt prefix",
          "Planned for second half"]),
    ]
    for i, (tag, name, c, lc, pts) in enumerate(cols):
        x = 0.6 + i * 4.13
        box(s, x, 1.95, 3.87, 4.15, fill=WHITE, line=c, lw=2.0, radius=0.06)
        rect(s, x, 1.95, 3.87, 0.75, c)
        text(s, x + 0.2, 1.98, 3.5, 0.3, tag, size=13, color=WHITE, bold=True)
        text(s, x + 0.2, 2.24, 3.5, 0.42, name, size=20, color=WHITE, bold=True)
        # mini diagram area y 2.85 .. 4.35
        if i == 0:
            for k in range(4):
                bx = x + 0.25 + k * 0.9
                box(s, bx, 2.95, 0.65, 0.5, fill=c, content=f"S{k+1}", size=14, color=WHITE,
                    bold=True)
                rect(s, bx, 3.6, 0.65, 0.12 + 0.18 * k, "#B9CDE8")
                if k < 3:
                    arrow(s, bx + 0.66, 3.2, bx + 0.89, 3.2, color=c, w=1.75)
            text(s, x + 0.2, 4.25, 3.5, 0.32, "context re-sent at every step", size=13,
                 color=INK2, italic=True)
        elif i == 1:
            for k in range(3):
                box(s, x + 0.3, 2.85 + k * 0.52, 1.0, 0.42, fill=c, content=f"Q{k+1}", size=14,
                    color=WHITE, bold=True)
                arrow(s, x + 1.32, 3.06 + k * 0.52, x + 2.45, 3.35, color=c, w=1.5)
            box(s, x + 2.5, 2.9, 1.1, 1.0, fill=lc, line=c, content="same\nschema", size=13,
                color=NAVY, shape=MSO_SHAPE.CAN)
            text(s, x + 0.2, 4.25, 3.5, 0.32, "each question re-explores", size=13,
                 color=INK2, italic=True)
        else:
            for k in range(3):
                box(s, x + 0.3, 2.85 + k * 0.52, 1.25, 0.42, fill=c, content=f"Agent {chr(65+k)}",
                    size=13, color=WHITE, bold=True)
                arrow(s, x + 1.57, 3.06 + k * 0.52, x + 2.45, 3.35, color=c, w=1.5)
            box(s, x + 2.5, 2.9, 1.1, 1.0, fill=lc, line=c, content="same\nDB", size=13,
                color=NAVY, shape=MSO_SHAPE.CAN)
            text(s, x + 0.2, 4.25, 3.5, 0.32, "running at the same time", size=13,
                 color=INK2, italic=True)
        bullets(s, x + 0.15, 4.65, 3.6, 1.4, pts, size=17, bcolor=c, gap=6)
    takeaway(s, "Each scope is a reuse opportunity — **Scopes 1 and 2 are evaluated today**; Scope 3 is next.",
             y=6.25)

    # 4 ---------------------------------------------------------------- RQs
    s = new_slide("Four questions drive the project", kicker="Research questions", notes=(
        "We framed the project around four research questions. RQ1 is characterization: where "
        "does a database agent's reasoning time actually go, and how much of it is repeated? "
        "RQ2 asks whether simple within-query mechanisms — scope one — can cut LLM time "
        "without hurting accuracy. RQ3 asks whether a verified per-database memory, scope two, "
        "can remove the repeated exploration, and whether storing that memory at the KV-cache "
        "level is better than just pasting it in as text. RQ4, scope three, asks whether "
        "concurrent agents can share verified knowledge and a single cached prompt prefix. "
        "The status chips on the right show where we are: with all fourteen v3 conditions "
        "finished, RQ1 through RQ3 now have answers — for this model and benchmark — and RQ4 "
        "is the plan for the second half of the project."))
    rqs = [
        ("RQ1", "Where does a database agent's reasoning time go, and how much is repeated?",
         NAVY, "answered", "#3E8E6E"),
        ("RQ2", "Can within-query mechanisms (Scope 1) cut LLM time without hurting accuracy?",
         BLUE, "answered", "#3E8E6E"),
        ("RQ3", "Can verified per-database memory (Scope 2) remove repeated exploration — and is "
                "KV-level reuse better than text?", ORANGE, "answered", "#3E8E6E"),
        ("RQ4", "Can concurrent agents share verified knowledge and one cached prefix (Scope 3)?",
         GREEN, "next", GREY),
    ]
    for i, (tag, q, c, status, sc) in enumerate(rqs):
        y = 1.95 + i * 1.2
        box(s, 0.6, y, 1.15, 0.95, fill=c, content=tag, size=22, color=WHITE, bold=True,
            radius=0.15)
        text(s, 1.95, y, 8.5, 0.95, q, size=21, color=NAVY, anchor="m")
        box(s, 10.75, y + 0.22, 1.98, 0.5, fill=WHITE, line=sc, lw=1.75, content=status,
            size=16, color=sc, bold=True, radius=0.5)

    # 5 ---------------------------------------------------------------- system diagram
    s = new_slide("Each mechanism plugs into one point of the ReAct loop", kicker="System", notes=(
        "This is the system. A question, plus BIRD's evidence hint, goes into the prompt along "
        "with the system prompt and the history of earlier steps. The LLM — Qwen 2.5 Coder 7B "
        "served by vLLM — writes a Thought and an Action. The action is one of four tools: "
        "list tables, describe a table, run SQL, or submit. Tools run against DuckDB, and the "
        "result comes back as an observation appended to the history, and the loop repeats, "
        "up to fifteen steps. The coloured tags show where each mechanism plugs in. Blue is "
        "scope one: shorter thoughts change the system prompt, prefix caching sits in the "
        "server, loop-stop and dedup sit at the tool dispatcher, and masking and error hints "
        "rewrite observations. Orange is scope two: a verified memory, built only from the "
        "agent's own tool results, is fed back either as text with the question or as a "
        "fixed block in the system prompt so the KV cache can reuse it."))
    Y = 3.05
    box(s, 0.6, Y, 1.75, 1.15, fill=LIGHT, line=GREY, content=[("Question", 18, NAVY, True),
                                                               ("+ evidence hint", 14, INK2, False)])
    box(s, 2.85, Y - 0.25, 2.35, 1.65, fill=WHITE, line=NAVY, content=[
        ("Prompt", 18, NAVY, True), ("system prompt", 14, INK2, False),
        ("question", 14, INK2, False), ("history of steps", 14, INK2, False)])
    box(s, 5.7, Y, 2.2, 1.15, fill=NAVY, content=[("LLM", 18, WHITE, True),
                                                  ("Thought → Action", 14, "#DCE4F2", False)])
    box(s, 8.4, Y - 0.45, 2.15, 2.05, fill=WHITE, line=NAVY, content=None)
    text(s, 8.4, Y - 0.42, 2.15, 0.35, "Tools", size=16, color=NAVY, bold=True, align="c")
    for k, tname in enumerate(["list_tables", "describe_table", "run_sql", "submit"]):
        box(s, 8.55, Y - 0.05 + k * 0.4, 1.85, 0.33, fill=LIGHT, content=tname, size=13,
            color=NAVY, radius=0.3)
    box(s, 11.15, Y - 0.15, 1.55, 1.45, fill=LIGHT, line=NAVY, content=[("DuckDB", 16, NAVY, True),
                                                                        ("11 BIRD DBs", 12, INK2, False)],
        shape=MSO_SHAPE.CAN)
    arrow(s, 2.37, Y + 0.57, 2.83, Y + 0.57)
    arrow(s, 5.22, Y + 0.57, 5.68, Y + 0.57)
    arrow(s, 7.92, Y + 0.57, 8.38, Y + 0.57)
    arrow(s, 10.57, Y + 0.57, 11.13, Y + 0.57)
    # observation path
    OY = 5.15
    box(s, 6.2, OY, 2.6, 0.75, fill=WHITE, line=NAVY, content=[("Observation", 17, NAVY, True)])
    arrow(s, 11.92, Y + 1.32, 11.92, OY + 0.37, head=False)
    arrow(s, 11.92, OY + 0.37, 8.82, OY + 0.37)
    arrow(s, 6.18, OY + 0.37, 4.03, OY + 0.37, head=False)
    arrow(s, 4.03, OY + 0.37, 4.03, Y + 1.42)
    text(s, 4.12, OY - 0.38, 2.0, 0.3, "appended to history", size=12, color=INK2, italic=True)
    text(s, 9.0, OY + 0.42, 2.9, 0.3, "loop · max 15 steps", size=12, color=INK2, italic=True)
    # memory store
    box(s, 0.6, 5.0, 2.65, 1.05, fill=LIGHTORANGE, line=ORANGE, lw=2.0, content=[
        ("Verified DB memory", 15, NAVY, True), ("from the agent's own tool results", 12, INK2, False)])
    arrow(s, 6.18, OY + 0.6, 3.27, OY + 0.6, color=ORANGE, w=1.75, dash=True)
    arrow(s, 1.9, 4.98, 1.9, Y + 1.17, color=ORANGE, w=1.75, dash=True)
    arrow(s, 3.05, 4.98, 3.05, Y + 1.42, color=ORANGE, w=1.75, dash=True)
    # mechanism tags
    def tag(x, y, w, label, c):
        box(s, x, y, w, 0.36, fill=c, content=label, size=13, color=WHITE, bold=True, radius=0.5)

    tag(2.85, 1.85, 2.35, "short_thoughts", BLUE)
    tag(2.85, 2.25, 2.35, "db_memory_prefix", ORANGE)
    tag(0.6, 2.45, 1.75, "db_memory", ORANGE)
    tag(5.7, 2.45, 2.2, "prefix (KV) caching", BLUE)
    tag(8.4, 1.75, 2.15, "loop_stop · dedup", BLUE)
    tag(6.2, 6.0, 2.6, "mask_obs · error_hints", BLUE)
    # legend
    box(s, 11.15, 1.8, 0.3, 0.3, fill=BLUE, radius=0.5)
    text(s, 11.5, 1.76, 1.3, 0.38, "Scope 1", size=14, color=NAVY)
    box(s, 11.15, 2.22, 0.3, 0.3, fill=ORANGE, radius=0.5)
    text(s, 11.5, 2.18, 1.3, 0.38, "Scope 2", size=14, color=NAVY)

    # 6 ---------------------------------------------------------------- mechanisms table
    s = new_slide("Nine conditions under test, each a small loop change", kicker="Mechanisms", notes=(
        "Here is the full list of mechanisms. On the scope one side: turning prefix caching off, "
        "as an ablation; short thoughts, which asks for one-sentence thoughts with no restating; "
        "loop stop, which ends a question after four errors or the same action twice and "
        "submits a best effort; dedup, which returns the cached result for a repeated action "
        "plus a nudge to change approach; masking old observations; and error hints with "
        "did-you-mean suggestions. Scope two has three variants: memory as text, memory as a "
        "fixed append-only block in the system prompt so it is KV-cacheable, and memory plus "
        "error hints. We also run controls: the baseline twice to measure noise, a full-schema "
        "reference, and no-evidence variants — fourteen conditions in total, all finished. "
        "The right-hand column previews the result: the change in LLM time per question. "
        "Shaded rows are significant savings; the three unshaded ones — dedup, masking and "
        "error hints — are not, and I'll come back to why. The prefix-caching row is measured "
        "as cache on versus cache off."))
    rows = [  # condition, description, scope, Δ LLM time, significant?
        ("Condition", "What it changes", "Scope", "Δ LLM time", True),
        ("baseline_nopc", "prefix (KV) caching turned off (ablation)", "1", "caching −30%", True),
        ("short_thoughts", "one-sentence Thoughts (≤ ~25 words), no restating", "1", "−26%", True),
        ("loop_stop", "stop after 4 errors or 2× same action; best effort", "1", "−17%", True),
        ("dedup_actions", "repeated action → earlier result + “change approach”", "1", "−6% (n.s.)", False),
        ("mask_obs", "older observations replaced by a short stub", "1", "+3% (n.s.)", False),
        ("error_hints", "DB errors return did-you-mean + column lists", "1", "−2% (n.s.)", False),
        ("db_memory", "verified facts from earlier questions, as text", "2", "−18%", True),
        ("db_memory_prefix", "same facts, fixed block in system prompt (KV-cached)", "2", "−17%", True),
        ("db_memory_hints", "db_memory + error_hints", "1+2", "−13%", True),
    ]
    tbl = s.shapes.add_table(len(rows), 4, Inches(0.6), Inches(1.9), Inches(12.13),
                             Inches(0.42 * len(rows))).table
    widths = [2.6, 6.63, 0.9, 2.0]
    for j, w in enumerate(widths):
        tbl.columns[j].width = Inches(w)
    for i, row in enumerate(rows):
        tbl.rows[i].height = Inches(0.42)
        scope = row[2]
        sig = row[4]
        for j, val in enumerate(row[:4]):
            cell = tbl.cell(i, j)
            cell.margin_left = Inches(0.1)
            cell.margin_top = Inches(0.03)
            cell.margin_bottom = Inches(0.03)
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            cell.fill.solid()
            if i == 0:
                cell.fill.fore_color.rgb = rgb(NAVY)
            elif sig:
                cell.fill.fore_color.rgb = rgb(LIGHTORANGE if scope == "2" else LIGHTBLUE)
            else:
                cell.fill.fore_color.rgb = rgb(WHITE if i % 2 else "#F6F7FA")
            tf = cell.text_frame
            tf.text = ""
            p = tf.paragraphs[0]
            if i == 0:
                _runs(p, val, 16, WHITE, True)
            else:
                c = NAVY
                b = False
                if j == 0:
                    b = True
                    c = ORANGE if scope == "2" else (BLUE if scope == "1" else NAVY)
                if j == 3:
                    b = sig
                    c = NAVY if sig else GREY
                if j == 2:
                    p.alignment = PP_ALIGN.CENTER
                _runs(p, val, 16, c, b, font=FONT)
    text(s, 0.6, 6.25, 12.1, 0.65,
         "**Controls:** baseline (run twice → noise floor) · schema_upfront (full schema, reference) · "
         "baseline_noev / db_memory_noev (no BIRD evidence)  —  14 conditions in total",
         size=16, color=INK2)

    # 7 ---------------------------------------------------------------- setup
    s = new_slide("Setup: BIRD on DuckDB, a 7B coder model, one L4 GPU", kicker="Experimental setup", notes=(
        "Our setup mirrors Liu et al. at CIDR 2026, who characterized agent workloads on "
        "databases. We use the BIRD dev benchmark: eleven databases, converted from SQLite to "
        "DuckDB, and we verified that all 798 columns — 43.6 million values — are identical "
        "after conversion. We also checked that the gold SQL gives the same answer on both "
        "engines; 1,426 of 1,534 questions do, and the 108 exclusions are documented. We take "
        "398 questions over all 11 databases: 98 for design and tuning, and 300 held out — every "
        "number I report comes from those 300. The difficulty mix matches BIRD dev. The agent "
        "is ReAct with four tools and a fifteen-step cap, running Qwen 2.5 Coder 7B Instruct on "
        "vLLM on a single L4 GPU, with plain greedy decoding. Importantly, memory is built only "
        "from the agent's own tool results — never from gold SQL or BIRD evidence."))
    box(s, 0.6, 1.95, 5.95, 0.5, fill=NAVY, content="Data", size=18, color=WHITE, bold=True,
        align="l", radius=0.15)
    bullets(s, 0.6, 2.6, 5.95, 3.6, [
        "BIRD dev, **11 databases**, SQLite → DuckDB",
        "All 798 columns (43.6M values) verified equal",
        "Gold-SQL parity: **1,426 / 1,534** usable (108 excluded, documented)",
        "**398 questions**: 98 design (tuning) + **300 held-out** (all reported numbers)",
        "Difficulty 62 / 29 / 9% (BIRD dev: 60 / 30 / 10)",
    ], size=18, gap=8)
    box(s, 6.78, 1.95, 5.95, 0.5, fill=NAVY, content="Agent & serving", size=18, color=WHITE,
        bold=True, align="l", radius=0.15)
    bullets(s, 6.78, 2.6, 5.95, 3.6, [
        "ReAct, 4 tools, **max 15 steps**",
        "**Qwen2.5-Coder-7B-Instruct**, vLLM 0.31.0",
        "One **NVIDIA L4** GPU (GCP g2-standard-4)",
        "Greedy decoding: temperature 0, seed 0, no repetition penalty",
        "Memory built **only from the agent's own tool results** — never gold SQL or evidence",
    ], size=18, gap=8)
    text(s, 0.6, 6.4, 12.1, 0.45, "Setup mirrors Liu et al. (CIDR 2026), who characterized agent workloads on databases.",
         size=15, color=GREY, italic=True)

    # 8 ---------------------------------------------------------------- evaluation
    s = new_slide("We only claim differences larger than run-to-run noise", kicker="Evaluation methodology", notes=(
        "Before results, how we judge them. Accuracy is execution accuracy: the agent's result "
        "set must equal the gold result set, with floats compared to six significant digits; we "
        "also keep a strict version. For cost we track LLM seconds per question, steps, prompt "
        "tokens — including the uncached ones the GPU actually computes — and output tokens. "
        "Every comparison is paired on the same 300 questions, with paired bootstrap 95 percent "
        "confidence intervals, and we count flips in each direction. Crucially, we ran the "
        "identical baseline twice. Even with greedy decoding, 27 of 300 questions changed — 14 "
        "became right and 13 became wrong — likely from GPU nondeterminism and batching. So that "
        "is our noise floor: we don't claim anything smaller than what two identical runs "
        "produce. If asked why not more seeds: compute budget; the repeat run is our cheapest "
        "honest estimate of noise."))
    cards = [
        ("Accuracy", BLUE, ["Execution accuracy (EX): result set = gold result set",
                            "Floats to 6 significant digits; strict version kept"]),
        ("Cost", ORANGE, ["LLM seconds / question, steps",
                          "Prompt tokens: total & uncached (computed)",
                          "Output (completion) tokens"]),
        ("Statistics", NAVY, ["Paired on the same 300 held-out questions",
                              "Paired bootstrap 95% CIs",
                              "Flips: wrong→right (+) / right→wrong (−)"]),
    ]
    for i, (h, c, pts) in enumerate(cards):
        x = 0.6 + i * 4.13
        box(s, x, 1.95, 3.87, 2.75, fill=WHITE, line="#D5DAE3", lw=1.0, radius=0.06)
        rect(s, x, 1.95, 0.1, 2.75, c)
        text(s, x + 0.3, 2.05, 3.4, 0.45, h, size=20, color=c, bold=True)
        bullets(s, x + 0.25, 2.55, 3.5, 2.1, pts, size=17, bcolor=c, gap=5)
    box(s, 0.6, 4.95, 12.13, 1.85, fill=LIGHT, radius=0.08)
    text(s, 0.9, 5.05, 3.3, 0.45, "NOISE FLOOR", size=15, color=GREY, bold=True)
    text(s, 0.9, 5.4, 3.3, 1.2, "27 / 300", size=48, color=NAVY, bold=True, anchor="m")
    bullets(s, 4.3, 5.15, 8.3, 1.6, [
        "Two **identical** baseline runs differ on 27 questions (+14 / −13)",
        "Accuracy Δ +0.0 pp [−3, +4]  ·  LLM time Δ +0.3 s [−2.1, +2.5]",
        "Differences smaller than this are **not claimed**",
    ], size=18, bcolor=GREY, gap=4)

    # 9 ---------------------------------------------------------------- characterization
    s = new_slide("Most exploration repeats what earlier questions found",
                  kicker="RQ1 · Characterization", notes=(
        "Now RQ1, where the time goes. On the left, we labelled every step by its role. Schema "
        "lookups take the largest share of LLM time, about 30 percent, and error recovery "
        "another 21 percent. On the right is the key scope two observation. For each question "
        "number within a database, the plot shows the fraction of exploration steps that "
        "re-derive facts an earlier question had already found. After the first handful of "
        "questions it sits near 100 percent. Overall, 42 percent of steps are exploration and "
        "91.5 percent of those are redundant — that's 41 percent of all steps. One more fact "
        "from our earlier v2 analysis: about 95 percent of model time is decoding, and about 73 "
        "percent of output tokens are Thought text. That's why we expected shorter thoughts to "
        "help. Caveat: the 95 percent figure is from the v2 harness; we'll recompute it on v3."))
    image(s, os.path.join(CHARTS, "role_breakdown.png"), 0.45, 1.85, w=6.1)
    red = os.path.join(CHARTS, "cross_question_redundancy.png")
    if os.path.exists(red):
        image(s, red, 6.75, 1.95, w=6.0)
    text(s, 6.75, 5.1, 6.0, 0.35, "Real run output: v3 baseline", size=12, color=GREY,
         italic=True, align="c")
    box(s, 0.6, 5.55, 5.95, 1.3, fill=LIGHTBLUE, content=[
        ("~95% of model time is decoding;", 18, NAVY, True),
        ("~73% of output tokens are Thought text (v2)", 17, NAVY, False)], radius=0.08)
    box(s, 6.78, 5.55, 5.95, 1.3, fill=LIGHTORANGE, content=[
        ("42.3% of steps explore; 91.5% of those", 18, NAVY, True),
        ("re-derive known facts (= 41.0% of all steps)", 17, NAVY, False)], radius=0.08)

    # 10 --------------------------------------------------------------- bugs
    s = new_slide("Two reviews found harness bugs — all fixed before v3",
                  kicker="Harness correctness", notes=(
        "We want to be upfront about this slide. Our first harness had bugs, found by two "
        "independent review agents, and we fixed all of them before the v3 runs. The worst: "
        "SQL wrapped in quotes kept its quotes, which sent 47 of 52 affected memory questions "
        "to the step limit; this is what made memory look 18 percent slower in v2. Memory "
        "also stored false 'does not exist' notes — 44 of 75 were wrong — so now we only store "
        "a negative fact if no table or column has that name. vLLM was silently applying Qwen's "
        "default repetition penalty, wide tables were truncated, and some reply formats and "
        "float comparisons were mis-scored. On the right, the same 30 design questions: "
        "accuracy went from 10 to 33 to 53 percent purely from fixes. This is a harness check, "
        "not a reported result, but it shows how sensitive agent evaluations are to plumbing."))
    bullets(s, 0.6, 1.95, 6.55, 4.2, [
        "**Quoted SQL kept its quotes** — 47 of 52 affected memory questions hit the step limit",
        "**Memory stored false facts** — 44 of 75 “does not exist” notes were wrong",
        "**Hidden repetition penalty** — vLLM applied Qwen's default 1.1 → plain greedy",
        "**Wide tables cut off** — Match lost 32 columns → every column shown",
        "Also fixed: other reply formats, server failures scored as wrong, float precision",
    ], size=18, gap=9)
    image(s, os.path.join(CHARTS, "pilot.png"), 7.3, 1.9, w=5.45)
    text(s, 7.3, 5.25, 5.45, 0.65,
         "Pilot: same 30 design questions — harness check, not a reported result. "
         "Output tokens / question 835 → 594.", size=13, color=GREY, italic=True)
    takeaway(s, "**Lesson:** fixing the harness moved pilot accuracy 10% → 53% — check plumbing first.")

    # 11 --------------------------------------------------------------- prefix caching
    s = new_slide("Prefix caching is the largest single saving: −30%",
                  kicker="Scope 1 · Prefix (KV) caching", notes=(
        "Our first result is about the most basic form of reuse: vLLM's prefix cache, which "
        "keeps the key-value states of a prompt prefix it has already processed. Because every "
        "step re-sends the earlier transcript, this should help a lot — and it does. In v3, "
        "turning the cache off raises LLM time from 38.3 to 55.1 seconds per question; put the "
        "other way, caching cuts LLM time by 30 percent, and the interval on the 16.8-second "
        "difference runs from 13.7 to 20 seconds. Computed prompt tokens fall from about 9,700 "
        "to about 1,270 per question, minus 87 percent, and accuracy does not change. This "
        "confirms the 28 percent we saw on the older v2 harness. It is the largest single "
        "saving in the study, and it motivates our scope two design: if KV reuse works within "
        "a question, can we lay out memory so the cache reuses it across questions too?"))
    image(s, os.path.join(CHARTS, "prefix_cache.png"), 0.6, 1.9, w=5.4)
    facts = [("−30%", ["LLM time 55.1 → 38.3 s / question", "Δ 16.8 s, 95% CI [13.7, 20.0]"], BLUE),
             ("−87%", ["computed prompt tokens", "9,696 → 1,268 per question"], BLUE),
             ("same", ["accuracy: cache off vs on", "+1.3 pts [−2, +4], n.s."], GREY)]
    for i, (big, small, c) in enumerate(facts):
        y = 1.95 + i * 1.12
        text(s, 6.5, y, 2.1, 0.95, big, size=40, color=c, bold=True, anchor="m")
        text(s, 8.65, y, 4.1, 0.95, small, size=18, color=NAVY, anchor="m")
    box(s, 6.5, 5.45, 6.23, 1.2, fill=LIGHTBLUE, align="l", content=[
        ("Confirms the earlier v2 result (−28%)", 18, NAVY, True),
        ("now on the fixed v3 harness, 300 held-out questions", 16, INK2, False)], radius=0.08)

    # 12 --------------------------------------------------------------- main result: time
    s = new_slide("Six levers cut LLM time 13–30%; three do not",
                  kicker="RQ2 + RQ3 · LLM time (v3)", notes=(
        "This is the main cost result for all conditions. Each row compares a condition with "
        "the baseline on the same 300 held-out questions: the dot is the mean change in LLM "
        "seconds per question, the bar its 95 percent paired bootstrap interval, and the grey "
        "band is the noise run. Six levers clearly save time: prefix caching, measured as cache "
        "on versus off, saves 30 percent; short thoughts 26; the two memory variants 17 and 18; "
        "loop stop 17; and memory plus error hints 13. Three do not: dedup's interval just "
        "touches zero, so its 6 percent is not significant, and masking and error hints are "
        "flat. The two bands at the bottom are set apart on purpose. The first is the "
        "post-hoc combination — short thoughts, loop stop and KV-level memory together — at "
        "minus 20 seconds, 52 percent; it gets its own slide shortly. The last is schema "
        "upfront, a reference that is handed the full schema; it saves 19 percent. "
        "db_memory_prefix's upper end is −0.8 seconds: significant, but less precise."))
    image(s, os.path.join(CHARTS, "llm_time_delta.png"), 0.35, 1.76, w=8.6)
    bullets(s, 9.15, 1.95, 3.6, 4.6, [
        "**6 of 9** levers save time",
        "Caching **−30%**, short_thoughts **−26%**",
        "Memory −13 to −18%; loop_stop −17%",
        "dedup, mask_obs, error_hints: n.s.",
        "**Combo −52%** (post-hoc)",
    ], size=18, gap=9)
    text(s, 0.6, 6.58, 12.1, 0.36,
         "Held-out 300 · paired bootstrap 95% CIs · caching row = cache on vs off (55.1 s); "
         "all others vs baseline (38.3 s)", size=13, color=GREY, italic=True)
    # (combo row: post-hoc, one run — see the combination slide)

    # 13 --------------------------------------------------------------- accuracy
    s = new_slide("Accuracy holds — except error_hints, borderline harm",
                  kicker="RQ2 + RQ3 · Accuracy (v3)", notes=(
        "And here is accuracy, in percentage points of execution accuracy against the "
        "43.3 percent baseline. For almost every condition the interval includes zero, so the "
        "time savings come with no detectable accuracy change. The exception is highlighted: "
        "error hints lose 3.7 points, with an interval from minus 7 to minus 0.0 — right at "
        "the edge, so we call it borderline harm, and its flips are lopsided, 8 gained versus "
        "19 lost. db_memory_prefix is again plus five, but its interval includes zero, so it is "
        "not significant. The post-hoc combination and schema upfront, our reference, both "
        "gain 5.7 points with a lower bound that rounds to zero — borderline, so we do not "
        "claim either as an accuracy gain. Remember that 'no detectable change' is not 'no "
        "change': intervals of plus or minus five or six points cannot rule out small effects. "
        "The no-cache row is shown as cache off versus the baseline."))
    image(s, os.path.join(CHARTS, "accuracy_delta.png"), 0.35, 1.76, w=8.6)
    bullets(s, 9.15, 1.95, 3.6, 4.6, [
        "Baseline EX: **43.3%**",
        "Most CIs include 0: **no detectable change**",
        "**error_hints −3.7 [−7, −0.0]**: borderline harm",
        "db_memory_prefix +5.0: **n.s.**",
        "combo +5.7 [+0.0, +11]: borderline, **not claimed**",
    ], size=18, bcolor=ORANGE, gap=9)
    text(s, 0.6, 6.58, 12.1, 0.36,
         "combo = post-hoc · schema_upfront = reference (full schema) · CIs of ±5–6 pp cannot rule out small effects",
         size=13, color=GREY, italic=True)

    # 14 --------------------------------------------------------------- scope 2
    s = new_slide("Memory saves ~2 steps; KV-level memory halves prefill",
                  kicker="RQ3 · Scope 2 deep dive", notes=(
        "A closer look at scope two. On the left, steps per question. Loop stop trims about "
        "0.8 steps by cutting off failing loops. The memory variants do more: text memory "
        "removes 1.87 steps, the KV-level variant 2.23, and memory plus hints 1.72 — all with "
        "tight intervals, and all more than the full-schema reference's 1.48. On the right, "
        "uncached prompt tokens — what the GPU actually computes. Text memory cuts them 18 "
        "percent; putting the same facts in a fixed, append-only block of the system prompt "
        "lets the cache reuse it across questions, so computed tokens halve and the cache-hit "
        "share rises from 0.864 to 0.910. The bottom line is the comparison with the "
        "reference: db_memory_prefix reaches about the same LLM time as being handed the whole "
        "schema, 31.6 versus 31.2 seconds, with fewer steps, while learning only from its own "
        "past tool results."))
    image(s, os.path.join(CHARTS, "steps_delta.png"), 0.45, 1.85, w=6.1)
    image(s, os.path.join(CHARTS, "uncached_tokens.png"), 6.75, 1.85, w=6.0)
    text(s, 0.6, 5.65, 6.0, 0.4, "Δ steps vs baseline, 95% CI", size=13, color=GREY, italic=True,
         align="c")
    text(s, 6.75, 5.65, 6.0, 0.4, "KV-level Δ −639 [−817, −478] · cache-hit 0.864 → 0.910",
         size=13, color=GREY, italic=True, align="c")
    takeaway(s, "db_memory_prefix ≈ full-schema reference in time (31.6 vs 31.2 s) with fewer steps (4.4 vs 5.2)",
             y=6.12)

    # 15 --------------------------------------------------------------- no-evidence memory
    s = new_slide("Without evidence hints, memory raises accuracy +7.3 points",
                  kicker="RQ3 · Memory without BIRD evidence", notes=(
        "This is our clearest accuracy result. BIRD normally gives the agent an 'evidence' "
        "hint with each question. We re-ran the baseline and text memory without those hints, "
        "paired on the same 300 questions. Without hints, the baseline drops to 27 percent. "
        "With memory it reaches 34.3 percent: plus 7.3 points, with an interval from plus 2 to "
        "plus 13, so it excludes zero, and the flips are lopsided in the good direction, 49 "
        "gained versus 27 lost. Memory also still saves about 1.9 steps and 16 percent of LLM "
        "time. Our reading is that facts learned from earlier questions on the same database "
        "substitute for the missing hints. With hints present, memory's accuracy effect was "
        "plus zero for text and plus five for the KV variant — neither significant. So memory "
        "helps accuracy most when the agent has the least outside help."))
    image(s, os.path.join(CHARTS, "noev_accuracy.png"), 0.45, 1.85, w=6.6)
    cards = [("+7.3 pts", ["27.0% → 34.3% EX", "CI [+2, +13] excludes 0"], ORANGE),
             ("+49 / −27", ["questions gained / lost", "(flips)"], NAVY),
             ("−16%", ["LLM time 38.7 → 32.7 s", "−1.86 steps per question"], NAVY)]
    for i, (big, small, c) in enumerate(cards):
        y = 1.95 + i * 1.3
        box(s, 7.35, y, 5.38, 1.12, fill=WHITE, line="#D5DAE3", lw=1.0, radius=0.1)
        text(s, 7.5, y + 0.06, 2.1, 1.0, big, size=30, color=c, bold=True, anchor="m")
        text(s, 9.65, y + 0.06, 3.0, 1.0, small, size=16, color=INK2, anchor="m")
    takeaway(s, "Learned facts **substitute for missing hints**; with hints, memory's +0.0 / +5.0 are n.s.",
             y=6.15)

    # 16 --------------------------------------------------------------- negative results
    s = new_slide("Two negative results: mask_obs and error_hints",
                  kicker="What did not work", notes=(
        "Two mechanisms did not work, and both are instructive. Masking replaces older "
        "observations with short stubs, which sounds like it should save work. But the moment "
        "an earlier observation is rewritten, the prompt no longer matches the cached prefix, "
        "so everything after the edit is recomputed. The cache-hit share falls from 0.864 to "
        "0.748, computed prompt tokens rise 48 percent, and LLM time does not improve — plus "
        "1.2 seconds, not significant. The design lesson: context edits must be prefix-"
        "preserving. Error hints return did-you-mean suggestions and column lists with database "
        "errors. They save no time, and accuracy drops 3.7 points, borderline significant, with "
        "8 questions gained and 19 lost. We don't yet know why; one hypothesis worth testing is "
        "that the extra text distracts a 7B model. Either way, hints need to be measured for "
        "accuracy, not just cost."))
    # left: mask_obs
    box(s, 0.6, 1.95, 5.95, 4.85, fill=WHITE, line=BLUE, lw=1.75, radius=0.05)
    text(s, 0.85, 2.02, 5.5, 0.45, "mask_obs — breaks the prefix cache", size=20, color=BLUE,
         bold=True)
    text(s, 0.85, 2.5, 5.5, 0.3, "baseline: earlier context unchanged → served from cache",
         size=13, color=INK2, italic=True)
    text(s, 0.85, 3.32, 5.5, 0.3, "mask_obs: obs 1 → stub ⇒ everything after is recomputed",
         size=13, color=INK2, italic=True)
    labels = ["system", "question", "obs 1", "obs 2", "obs 3"]
    for k, lab in enumerate(labels):
        bx = 0.85 + k * 1.08
        box(s, bx, 2.82, 1.0, 0.42, fill="#C9DBF0", content=lab, size=13, color=NAVY, radius=0.15)
        if k < 2:
            box(s, bx, 3.64, 1.0, 0.42, fill="#C9DBF0", content=lab, size=13, color=NAVY,
                radius=0.15)
        else:
            box(s, bx, 3.64, 1.0, 0.42, fill="#F2D3D3", line=RED, lw=1.25,
                content="stub" if k == 2 else lab, size=13, color=RED, radius=0.15)
    bullets(s, 0.8, 4.25, 5.6, 1.9, [
        "Cache-hit share **0.864 → 0.748**",
        "Computed prompt tokens **+48%** (1,268 → 1,872)",
        "LLM time +1.2 s [−1.3, +3.8]: **no saving**",
    ], size=18, bcolor=BLUE, gap=4)
    box(s, 0.8, 6.12, 5.55, 0.52, fill=LIGHTBLUE, content="Lesson: context edits must preserve the prefix",
        size=17, color=NAVY, bold=True, radius=0.2)
    # right: error_hints
    box(s, 6.78, 1.95, 5.95, 4.85, fill=WHITE, line=RED, lw=1.75, radius=0.05)
    text(s, 7.03, 2.02, 5.5, 0.45, "error_hints — lowers accuracy", size=20, color=RED, bold=True)
    text(s, 7.03, 2.6, 2.6, 1.0, "−3.7 pts", size=40, color=RED, bold=True, anchor="m")
    text(s, 9.65, 2.6, 2.95, 1.0, ["EX 43.3% → 39.7%", "CI [−7, −0.0]: borderline"],
         size=16, color=INK2, anchor="m")
    bullets(s, 6.98, 3.85, 5.6, 2.2, [
        "Flips **+8 / −19** — lopsided toward harm",
        "LLM time −0.7 s [−3.2, +1.7]: **no saving**",
        "Combined with memory (db_memory_hints): +1.7 pts, n.s.",
    ], size=18, bcolor=RED, gap=4)
    box(s, 6.98, 6.12, 5.55, 0.52, fill="#F6E1E1", content="Lesson: hints must be measured for accuracy",
        size=17, color=NAVY, bold=True, radius=0.2)

    # 17 --------------------------------------------------------------- combination
    s = new_slide("Combined, the savings stack: −52% LLM time",
                  kicker="Post-hoc combination", notes=(
        "After the fourteen conditions finished, we ran one more condition: the three "
        "mechanisms that worked and attack different costs — short thoughts, loop stop and "
        "KV-level memory — together, with prefix caching on as in every run. The savings "
        "stack. LLM time falls from 38.3 to 18.4 seconds per question, minus 52 percent, with "
        "an interval of minus 22.8 to minus 17.4 seconds — twice the best single mechanism. "
        "Steps drop from 6.7 to 3.7, output tokens roughly halve, and computed prompt tokens "
        "fall 57 percent; repeated identical actions drop from 543 to 79. Against the "
        "no-caching run, that is about minus 67 percent end to end, but that chains two "
        "comparisons, so there is no interval for it. Accuracy does not drop: 49.0 versus "
        "43.3 percent, but the lower bound rounds to zero, so we do not claim a gain. Big "
        "caveats: we chose this condition after seeing the results, it is one run, and it ran "
        "on a different VM of the same type."))
    image(s, os.path.join(CHARTS, "combo.png"), 0.6, 1.8, w=12.1)
    box(s, 0.6, 5.2, 5.95, 1.0, fill=LIGHT, align="l", radius=0.08, content=[
        ("Accuracy 43.3% → 49.0%", 18, NAVY, True),
        ("+5.7 [+0.0, +11]: borderline, not claimed", 16, INK2, False)])
    box(s, 6.78, 5.2, 5.95, 1.0, fill=LIGHTBLUE, align="l", radius=0.08, content=[
        ("≈ −67% vs no prefix caching (55.1 s)", 18, NAVY, True),
        ("chains two comparisons: no CI, so “about”", 16, INK2, False)])
    text(s, 0.6, 6.3, 12.1, 0.62, [
        "combo = short_thoughts + loop_stop + db_memory_prefix, prefix caching on · error bars: 95% CI of the paired difference",
        "Post-hoc: chosen after seeing v3 results · one run · different L4 VM of the same type (g2-standard-4)"],
        size=12.5, color=GREY, italic=True)

    # 18 --------------------------------------------------------------- takeaways
    s = new_slide("Takeaways", kicker="Discussion", notes=(
        "Let me pull this together. First, reuse the KV cache: plain prefix caching was the "
        "largest single-mechanism saving, 30 percent. Second, make the model write less: "
        "one-sentence thoughts cut 26 percent with no detectable accuracy cost. Third, verified "
        "per-database memory pays twice — about two fewer steps per question, and plus 7.3 "
        "points of accuracy when evidence hints are missing. Fourth, the savings stack: the "
        "post-hoc combination halved LLM time, with the caveat that it is one run chosen after "
        "the fact. Fifth, any context edit has to preserve the prefix, or it destroys the cache "
        "savings — that is what sank masking. Sixth, not every hint helps: error hints were "
        "borderline harmful, and dedup's saving was not significant. And a methodological "
        "point from earlier: harness bugs moved pilot accuracy more than any mechanism did."))
    items = [
        (BLUE, "Reuse the KV cache", "Prefix caching −30% LLM time — largest single mechanism"),
        (BLUE, "Make the model write less", "short_thoughts −26%; decoding dominates cost"),
        (ORANGE, "Verified memory pays twice", "−1.7 to −2.2 steps; +7.3 pts accuracy without evidence hints"),
        (NAVY, "The savings stack", "Combination −52% LLM time (post-hoc, one run)"),
        (RED, "Edits must preserve the prefix", "mask_obs broke caching (0.864 → 0.748): no saving"),
        (GREY, "Not every hint helps", "error_hints −3.7 pts (borderline); dedup −6% (n.s.)"),
    ]
    for i, (c, h, d) in enumerate(items):
        y = 1.92 + i * 0.8
        rect(s, 0.6, y, 0.12, 0.66, c)
        text(s, 0.95, y - 0.04, 4.4, 0.74, h, size=20, color=NAVY, bold=True, anchor="m")
        text(s, 5.4, y - 0.04, 7.3, 0.74, d, size=18, color=INK2, anchor="m")

    # 19 --------------------------------------------------------------- limitations
    s = new_slide("Limitations and threats to validity", kicker="Caveats", notes=(
        "Some honest limitations. Most importantly, the combination result is post-hoc: we "
        "chose those three mechanisms after seeing the v3 results, it is a single run, and it "
        "ran on a different L4 VM of the same machine type, from the same disk image and code. "
        "So minus 52 percent should be confirmed by a repeat run. External validity is "
        "limited: one 7B model, one subset of one benchmark, one GPU type. A larger model, or "
        "a different GPU, could shift the balance between decoding and prefill. Our accuracy "
        "intervals are wide, about plus or minus five or six points, so the borderline results "
        "— error hints and schema upfront — need replication. We also make many paired "
        "comparisons, so one borderline result could be chance. Finally, memory is built "
        "online, with questions in BIRD order within each database; a different order would "
        "build a different memory, and building memory from the design split only is on our "
        "list."))
    lims = [
        ("Post-hoc combo", "Chosen after v3 results; one run; different L4 VM (same type)"),
        ("External validity", "One model (7B), one benchmark subset, one GPU type (L4)"),
        ("Statistical power", "Accuracy CIs ±5–6 pp; borderline results need replication"),
        ("Many comparisons", "Several paired tests — a borderline result could be chance"),
        ("Memory order", "Built online, questions in BIRD order within each DB"),
    ]
    for i, (h, d) in enumerate(lims):
        y = 1.95 + i * 0.97
        box(s, 0.6, y, 3.6, 0.8, fill=LIGHT, content=h, size=19, color=NAVY, bold=True,
            align="l", radius=0.15)
        text(s, 4.45, y, 8.3, 0.8, d, size=19, color=INK2, anchor="m")

    # 20 --------------------------------------------------------------- next
    s = new_slide("Next: harden memory and cost, then share across agents",
                  kicker="Status & plan", notes=(
        "Where we are and what's next. Done: all fourteen v3 conditions on 300 held-out "
        "questions, about eleven hours on a single L4, plus the combination run, which took "
        "25 minutes for all 398 questions and showed that the savings stack. Next, we'll build "
        "memory from the design split only, to remove the online-order effect, and turn token "
        "counts into a cost model. Then scope three: several agents running concurrently on "
        "the same database, sharing verified memory through a knowledge board and one cached "
        "prompt prefix. That is where we hope the prefill savings of KV-level memory pay off "
        "most, because many agents would share one prefix. If asked whether we will repeat the "
        "combination: it is post-hoc and a single run, so a repeat would strengthen it."))
    phases = [
        ("Done", NAVY, LIGHT, ["**All 14 v3 conditions** on 300 held-out questions (~11 h, one L4)",
                               "**Combination run:** −52% LLM time (post-hoc, 25 min)"]),
        ("Next", BLUE, LIGHTBLUE, ["Memory built from design split only",
                                   "Cost model from token counts"]),
        ("Second half", GREEN, LIGHTGREEN, ["**Scope 3:** concurrent agents share verified "
                                            "memory (a knowledge board) and one cached prompt prefix"]),
    ]
    for i, (h, c, lc, pts) in enumerate(phases):
        x = 0.6 + i * 4.13
        box(s, x, 1.95, 3.87, 0.7, fill=c, content=h, size=21, color=WHITE, bold=True,
            radius=0.15)
        box(s, x, 2.8, 3.87, 3.6, fill=lc, radius=0.06)
        bullets(s, x + 0.15, 2.95, 3.6, 3.35, pts, size=18, bcolor=c, gap=10)
        if i < 2:
            arrow(s, x + 3.89, 2.3, x + 4.11, 2.3, color=GREY, w=2.5)

    # 21 --------------------------------------------------------------- thanks
    s = prs.slides.add_slide(BLANK)
    SLIDE_NO[0] += 1
    rect(s, 0, 0, 13.333, 7.5, NAVY)
    rect(s, 0.8, 1.72, 1.4, 0.09, BLUE)
    rect(s, 2.2, 1.72, 0.7, 0.09, ORANGE)
    rect(s, 2.9, 1.72, 0.35, 0.09, GREEN)
    text(s, 0.8, 0.75, 11, 0.8, "Thank you — questions?", size=44, color=WHITE, bold=True)
    recap = [("−52%", "LLM time with the combination (post-hoc, one run)", WHITE),
             ("−30%", "LLM time from prefix (KV) caching alone", "#8FB4E3"),
             ("−2.2", "steps / question with KV-level memory", "#F0B47A"),
             ("+7.3", "accuracy points from memory without evidence hints", "#F0B47A")]
    for i, (big, small, c) in enumerate(recap):
        y = 2.05 + i * 1.0
        text(s, 0.8, y, 2.3, 0.85, big, size=38, color=c, bold=True, anchor="m")
        text(s, 3.2, y, 9.3, 0.85, small, size=22, color=WHITE, anchor="m")
    text(s, 0.8, 6.3, 11.5, 0.5,
         "Srimathi Ravisankar · Soumyadeep Datta  ·  CS 839, UW–Madison  ·  v3 results",
         size=16, color="#B9C6DD")
    text(s, 12.0, 6.95, 0.8, 0.4, str(SLIDE_NO[0]), size=12, color="#B9C6DD", align="r")
    s.notes_slide.notes_text_frame.text = (
        "To wrap up: in a database agent, essentially all the cost is LLM reasoning, and much "
        "of it is repeated. Prefix caching alone cut LLM time by 30 percent and shorter "
        "thoughts by 26. A verified per-database memory removes about two steps per question "
        "and adds 7.3 points of accuracy when evidence hints are missing. Combined, the "
        "savings stack to minus 52 percent — post-hoc and one run. Masking and error hints did "
        "not work. Thank you — happy to take questions. Likely questions: Why a 7B model? It "
        "fits one L4 and let us run all conditions; larger models are future work. Does the "
        "combination improve accuracy? No claim — plus 5.7 with a lower bound that rounds to "
        "zero. Is minus 52 percent robust? It needs a repeat run, since we chose it after "
        "seeing the results. Where does the minus 67 come from? Chaining two comparisons "
        "against the no-cache run, so it has no interval.")

    # 21-22 ------------------------------------------------------------ backup tables
    hdr = ("Run", "EX", "Steps", "Uncached\nprompt tok", "Completion\ntok", "LLM s /\nquestion",
           "Cache\nhit", "Flips\n+/−")
    run_colour = {"short_thoughts": BLUE, "loop_stop": BLUE, "baseline_nopc": BLUE,
                  "dedup_actions": BLUE, "mask_obs": BLUE, "error_hints": RED,
                  "db_memory": ORANGE, "db_memory_prefix": ORANGE, "db_memory_hints": ORANGE,
                  "db_memory_noev*": ORANGE, "combo†": NAVY}

    def results_table(s, data, rowh, size):
        widths = [1.9, 1.95, 1.7, 1.8, 1.5, 1.85, 0.72, 0.9]
        tot = sum(widths)
        widths = [w * 12.13 / tot for w in widths]
        tbl = s.shapes.add_table(len(data) + 1, len(hdr), Inches(0.6), Inches(1.9),
                                 Inches(12.13), Inches(0.5 + rowh * len(data))).table
        for j, w in enumerate(widths):
            tbl.columns[j].width = Inches(w)
        for i, row in enumerate([hdr] + data):
            tbl.rows[i].height = Inches(0.5 if i == 0 else rowh)
            for j, val in enumerate(row):
                cell = tbl.cell(i, j)
                cell.margin_left = Inches(0.06)
                cell.margin_right = Inches(0.04)
                cell.margin_top = Inches(0.02)
                cell.margin_bottom = Inches(0.02)
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                cell.fill.solid()
                cell.fill.fore_color.rgb = rgb(NAVY if i == 0 else (WHITE if i % 2 else "#F6F7FA"))
                tf = cell.text_frame
                tf.word_wrap = True
                tf.text = ""
                for k, ln in enumerate(val.split("\n")):
                    p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
                    if i == 0:
                        _runs(p, ln, size, WHITE, True)
                    else:
                        c = run_colour.get(row[0], GREY) if j == 0 else NAVY
                        _runs(p, ln, size, c, j == 0)

    s = new_slide("Backup: v3 results (1/2)", kicker="Backup", notes=(
        "This backup slide has the first half of the full v3 table, in case anyone wants exact "
        "numbers. Each row is a run on the same 300 held-out questions. Changes versus the "
        "baseline are in parentheses, with 95 percent paired bootstrap intervals in brackets "
        "where we have them. Columns are execution accuracy, steps per question, uncached "
        "prompt tokens, completion tokens, LLM seconds per question, cache-hit share, and "
        "flips. Things to point to if asked: the noise run's flips, plus 14 minus 13, set our "
        "noise floor; short thoughts cuts completion tokens by 166, which is where its time "
        "saving comes from; and db_memory_prefix has the highest cache-hit share, 0.910, and "
        "the lowest uncached prompt tokens among the v3 conditions, 629. The last row is the "
        "post-hoc combination, marked with a dagger: 18.4 seconds, 3.7 steps, 286 output "
        "tokens and 542 computed prompt tokens, from one run on a different VM of the same "
        "type. None of the accuracy changes on this slide is significant; the combination's "
        "plus 5.7 is borderline."))
    results_table(s, [
        ("baseline", "43.3%", "6.7", "1268", "587", "38.3", "0.864", "–"),
        ("baseline_rep", "43.7% (+0.0 [−3,+4])", "6.8", "1340", "588", "38.6 (+0.3 [−2.1,+2.5])", "0.865", "+14/−13"),
        ("short_thoughts", "43.0% (−0.3 [−5,+5])", "6.9", "1265", "421 (−166 [−214,−122])", "28.3 (−10.0 [−13.1,−7.2]) −26%", "0.859", "+31/−32"),
        ("loop_stop", "42.7% (−0.7 [−4,+2])", "5.8 (−0.84 [−1.18,−0.53])", "1097", "493 (−94)", "32.0 (−6.4 [−9.0,−4.1]) −17%", "0.824", "+11/−13"),
        ("db_memory", "43.3% (+0.0 [−6,+6])", "4.8 (−1.87 [−2.36,−1.40])", "1042 (−226)", "480 (−107)", "31.5 (−6.8 [−10.6,−2.7]) −18%", "0.840", "+35/−35"),
        ("db_memory_prefix", "48.3% (+5.0 [−1,+11])", "4.4 (−2.23 [−2.73,−1.75])", "629 (−639 [−817,−478]) −50%", "495 (−93)", "31.6 (−6.7 [−11.6,−0.8]) −17%", "0.910", "+47/−32"),
        ("combo†", "49.0% (+5.7 [+0.0,+11])", "3.7 (−3.02 [−3.44,−2.64])", "542 (−726 [−906,−569]) −57%", "286 (−301 [−344,−261]) −51%", "18.4 (−20.0 [−22.8,−17.4]) −52%", "0.868", "+47/−30"),
    ], 0.55, 12.5)
    text(s, 0.6, 6.62, 12.1, 0.33, "Change vs baseline in parentheses; [95% paired bootstrap CI]. "
         "† post-hoc, one run, different L4 VM of the same type.", size=12, color=GREY, italic=True)

    s = new_slide("Backup: v3 results (2/2)", kicker="Backup", notes=(
        "The second half of the table. baseline_nopc is the run with prefix caching off: 55.1 "
        "seconds and 9,696 uncached prompt tokens per question, with a cache-hit share of zero. "
        "dedup's time saving has an interval from minus 4.4 to plus 0.05, so it is not "
        "significant. mask_obs shows the cache problem directly: hit share 0.748 and 48 percent "
        "more computed tokens. error_hints is the borderline accuracy loss, 39.7 percent, with "
        "flips of plus 8 and minus 19. schema_upfront is the reference that is handed the full "
        "schema. The last two rows are the no-evidence pair: the starred db_memory_noev row is "
        "compared with baseline_noev, not with the main baseline, and its plus 7.3 points of "
        "accuracy is the one significant accuracy gain in the study. The post-hoc combination "
        "is on the previous backup slide."))
    results_table(s, [
        ("baseline_nopc", "44.7% (+1.3 [−2,+4])", "6.9 (+0.17 [−0.13,+0.49])", "9696 (+8428 [+7179,+9927])", "599", "55.1 (+16.8 [+13.7,+20.0])", "0.000", "+15/−11"),
        ("dedup_actions", "44.7% (+1.3 [−2,+5])", "6.4 (−0.32 [−0.63,−0.02])", "1327", "548 (−39 [−73,−5])", "36.1 (−2.2 [−4.4,+0.05]) −6% n.s.", "0.851", "+16/−12"),
        ("mask_obs", "44.3% (+1.0 [−2,+4])", "6.7 (+0.01)", "1872 (+604 [+392,+824]) +48%", "589", "39.5 (+1.2 [−1.3,+3.8])", "0.748", "+14/−11"),
        ("error_hints", "39.7% (−3.7 [−7,−0.0])", "6.4 (−0.27 [−0.62,+0.08])", "1276", "572", "37.6 (−0.7 [−3.2,+1.7])", "0.857", "+8/−19"),
        ("db_memory_hints", "45.0% (+1.7 [−4,+7])", "5.0 (−1.72 [−2.22,−1.21])", "1231", "500 (−87)", "33.4 (−5.0 [−9.0,−0.7]) −13%", "0.845", "+34/−29"),
        ("schema_upfront", "49.0% (+5.7 [+0.0,+11])", "5.2 (−1.48 [−1.90,−1.05])", "1328", "468 (−120)", "31.2 (−7.1 [−10.3,−3.9]) −19%", "0.831", "+45/−28"),
        ("baseline_noev", "27.0%", "6.8", "1215", "589", "38.7", "0.867", "–"),
        ("db_memory_noev*", "34.3% (+7.3 [+2,+13])", "5.0 (−1.86 [−2.32,−1.39])", "1069 (−146)", "496 (−93)", "32.7 (−6.0 [−10.5,−0.2]) −16%", "0.845", "+49/−27"),
    ], 0.52, 12)
    text(s, 0.6, 6.62, 12.1, 0.33, "* paired vs baseline_noev (no BIRD evidence); all other rows vs baseline. schema_upfront = reference (full schema).",
         size=12, color=GREY, italic=True)


if __name__ == "__main__":
    make_charts()
    build()
    prs.save(OUT)
    print("saved", OUT, "slides:", len(prs.slides))
