"""Final CS 839 deck on the UW-Madison template (python-pptx, native charts)."""
import copy
from pptx import Presentation
from pptx.util import Inches, Pt, Emu
from pptx.dml.color import RGBColor
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION
from pptx.oxml.ns import qn
from lxml import etree

RED = RGBColor(0xC5, 0x05, 0x0C)
DARKRED = RGBColor(0x9B, 0x00, 0x00)
INK = RGBColor(0x20, 0x20, 0x20)
MUTED = RGBColor(0x64, 0x65, 0x69)
GRAY = RGBColor(0xAD, 0xAD, 0xAD)
LIGHT = RGBColor(0xF2, 0xF2, 0xF2)
LINE = RGBColor(0xDA, 0xDF, 0xE1)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
FOOT = "Reusing reasoning in text-to-SQL agents  ·  CS 839"

prs = Presentation("uw.pptx")
L = {l.name: l for l in prs.slide_layouts}

# drop the template's sample slides
sldIdLst = prs.slides._sldIdLst
for sldId in list(sldIdLst):
    prs.part.drop_rel(sldId.rId)
    sldIdLst.remove(sldId)


# ---------------------------------------------------------------- helpers
def ph(slide, idx):
    for p in slide.placeholders:
        if p.placeholder_format.idx == idx:
            return p
    return None


def new(layout, title=None, notes=None, footer=True):
    s = prs.slides.add_slide(L[layout])
    if title is not None:
        s.shapes.title.text = title
    f = ph(s, 14)
    if f is not None:
        if footer:
            f.text = FOOT
        else:
            f._element.getparent().remove(f._element)
    if notes:
        s.notes_slide.notes_text_frame.text = notes
    return s


def text(slide, x, y, w, h, runs, size=16, color=INK, bold=False, align=PP_ALIGN.LEFT,
         anchor=MSO_ANCHOR.TOP, name=None, spacing=None, italic=False):
    """runs: str, or list of paragraphs; a paragraph is a str or a list of (text, {opts})."""
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    tf.vertical_anchor = anchor
    paras = runs if isinstance(runs, list) else [runs]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if spacing:
            p.space_after = Pt(spacing)
        segs = para if isinstance(para, list) else [(para, {})]
        for seg, o in segs:
            r = p.add_run()
            r.text = seg
            f = r.font
            f.name = "Arial"
            f.size = Pt(o.get("size", size))
            f.bold = o.get("bold", bold)
            f.italic = o.get("italic", italic)
            f.color.rgb = o.get("color", color)
    return tb


def box(slide, x, y, w, h, fill=LIGHT, line=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE, name=None, radius=0.08):
    s = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if name:
        s.name = name
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(1.25)
    s.shadow.inherit = False
    if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
        s.adjustments[0] = radius
    s.text_frame.text = ""
    return s


def boxtext(slide, x, y, w, h, paras, fill=LIGHT, size=14, color=INK, bold=False, align=PP_ALIGN.CENTER,
            line=None, name=None, anchor=MSO_ANCHOR.MIDDLE):
    s = box(slide, x, y, w, h, fill=fill, line=line, name=name)
    tf = s.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.06)
    tf.margin_top = tf.margin_bottom = Inches(0.05)
    tf.vertical_anchor = anchor
    paras = paras if isinstance(paras, list) else [paras]
    for i, para in enumerate(paras):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        segs = para if isinstance(para, list) else [(para, {})]
        for seg, o in segs:
            r = p.add_run()
            r.text = seg
            r.font.name = "Arial"
            r.font.size = Pt(o.get("size", size))
            r.font.bold = o.get("bold", bold)
            r.font.color.rgb = o.get("color", color)
    return s


def arrow(slide, x1, y1, x2, y2, color=MUTED, width=1.75, name=None):
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(x1), Inches(y1), Inches(x2), Inches(y2))
    c.line.color.rgb = color
    c.line.width = Pt(width)
    ln = c.line._get_or_add_ln()
    tail = etree.SubElement(ln, qn("a:tailEnd"))
    tail.set("type", "triangle")
    tail.set("w", "med")
    tail.set("len", "med")
    if name:
        c.name = name
    return c


def icon(slide, name, x, y, size=0.6, alt=None):
    pic = slide.shapes.add_picture(f"icons/{name}.png", Inches(x), Inches(y), Inches(size), Inches(size))
    pic._element.xpath("./p:nvPicPr/p:cNvPr")[0].set("descr", alt or name.replace("_", " ") + " icon")
    return pic


def caption(slide, s, y=6.05, x=0.54, w=12.2):
    text(slide, x, y, w, 0.35, s, size=11, color=MUTED, name="Caption")


def style_chart(ch, size=12):
    ch.font.name = "Arial"
    ch.font.size = Pt(size)
    ch.font.color.rgb = INK


def gridlines(axis, color="DADFE1"):
    axis.has_major_gridlines = True
    gl = axis.major_gridlines.format.line
    gl.color.rgb = RGBColor.from_string(color)
    gl.width = Pt(0.75)


def no_line(axis):
    axis.format.line.fill.background()


def table(slide, x, y, w, rows, colw, rowh=0.42, header_fill=INK, size=14, name=None, highlight=None, first_bold=False):
    nr, nc = len(rows), len(rows[0])
    gt = slide.shapes.add_table(nr, nc, Inches(x), Inches(y), Inches(w), Inches(rowh * nr))
    if name:
        gt.name = name
    t = gt.table
    tblPr = t._tbl.tblPr
    # no banding style: plain fills we set
    tblPr.set("bandRow", "0")
    tblPr.set("firstRow", "1")
    for j, cw in enumerate(colw):
        t.columns[j].width = Inches(cw)
    for i, row in enumerate(rows):
        t.rows[i].height = Inches(rowh)
        for j, val in enumerate(row):
            c = t.cell(i, j)
            c.margin_left = c.margin_right = Inches(0.08)
            c.margin_top = c.margin_bottom = Inches(0.03)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = c.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER
            r = p.add_run()
            r.text = str(val)
            r.font.name = "Arial"
            r.font.size = Pt(size)
            c.fill.solid()
            if i == 0:
                c.fill.fore_color.rgb = header_fill
                r.font.color.rgb = WHITE
                r.font.bold = True
            else:
                hl = highlight is not None and i in highlight
                c.fill.fore_color.rgb = RGBColor(0xFB, 0xE6, 0xE7) if hl else (WHITE if i % 2 else LIGHT)
                r.font.color.rgb = INK
                r.font.bold = hl or (first_bold and j == 0)
    return gt


# ================================================================ 1. title
s = prs.slides.add_slide(L["Title Slide_light"])
s.shapes.title.text = "Reusing Reasoning to Reduce LLM Time in Text-to-SQL Agents"
ph(s, 12).text = "Within a question, across questions, and across concurrent agents"
ph(s, 13).text = "Soumyadeep Datta  ·  Srimathi Ravisankar  ·  CS 839, University of Wisconsin–Madison  ·  December 3, 2026"
s.notes_slide.notes_text_frame.text = (
    "We study where an LLM text-to-SQL agent spends its time and how much of that work it can reuse: "
    "inside one question, across questions on the same database, and across many agents running at once.")

# ================================================================ 2. problem + setup
s = new("Title Only", "Agents rediscover the same facts on every question",
        notes="The agent explores the database before it answers: it lists tables, describes them, runs test queries, "
              "and submits. Every question starts from zero, so it rediscovers the same tables, columns and joins. "
              "Setup on the right: one 7B model on one L4 GPU, BIRD on DuckDB.")
# loop diagram
steps = [("Question", "natural language"), ("list_tables", "what exists?"), ("describe_table", "columns, types"),
         ("run_sql", "test a query"), ("submit", "final SQL")]
x0, y0, bw, bh, gap = 0.6, 2.05, 1.5, 1.05, 0.1
for i, (a, b) in enumerate(steps):
    xi = x0 + i * (bw + gap)
    fill = INK if i in (0, 4) else LIGHT
    col = WHITE if i in (0, 4) else INK
    boxtext(s, xi, y0, bw, bh, [[(a, {"bold": True, "size": 12, "color": col})], [(b, {"size": 11, "color": GRAY if i in (0, 4) else MUTED})]],
            fill=fill, name=f"Step {a}")
    if i < len(steps) - 1:
        arrow(s, xi + bw + 0.02, y0 + bh / 2, xi + bw + gap - 0.02, y0 + bh / 2)
# loop back arrow (run_sql -> list_tables), drawn as elbow via 3 segments
lx1, lx2 = x0 + 1 * (bw + gap) + bw / 2, x0 + 3 * (bw + gap) + bw / 2
ly = y0 + bh + 0.35
for (a1, b1, a2, b2) in [(lx2, y0 + bh, lx2, ly), (lx2, ly, lx1, ly)]:
    c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(a1), Inches(b1), Inches(a2), Inches(b2))
    c.line.color.rgb = RED; c.line.width = Pt(1.75)
arrow(s, lx1, ly, lx1, y0 + bh + 0.02, color=RED)
text(s, lx1 + 0.15, ly + 0.08, 3.6, 0.35, "repeat until confident (up to 15 steps)", size=12, color=RED)
# what repeats
text(s, 0.6, 3.95, 7.4, 0.4, "What repeats", size=18, bold=True)
text(s, 0.6, 4.4, 7.4, 1.6, [
    [("Within a question: ", {"bold": True}), ("the whole history is re-read at every step", {})],
    [("Across questions: ", {"bold": True}), ("the same schema and joins are looked up again", {})],
    [("Across agents: ", {"bold": True}), ("agents on the same database explore in parallel", {})],
], size=16, spacing=8)
# setup card
box(s, 8.6, 1.95, 3.6, 4.0, fill=LIGHT, name="Setup card")
text(s, 8.85, 2.15, 3.15, 0.4, "Setup", size=18, bold=True)
text(s, 8.85, 2.65, 3.15, 3.2, [
    [("Agent: ", {"bold": True}), ("ReAct, 4 tools, max 15 steps", {})],
    [("Model: ", {"bold": True}), ("Qwen2.5-Coder-7B on vLLM, one NVIDIA L4", {})],
    [("Data: ", {"bold": True}), ("BIRD dev, 11 databases on DuckDB", {})],
    [("Questions: ", {"bold": True}), ("300 held-out for results; 628 and 400 never-used for confirmation", {})],
    [("Decoding: ", {"bold": True}), ("greedy, temperature 0", {})],
], size=14, spacing=6)

# ================================================================ 3. where the time goes
s = new("Title Only", "The time is in the model's reasoning, not the database",
        notes="This is the measurement that set our direction. 99.9 percent of agent time is inside the LLM. "
              "Even if every repeated or derivable query were served from a cache, we would save at most 13 milliseconds "
              "of a 38-second question. The repetition that matters is in the model's work: 85 percent of prompt tokens "
              "re-read earlier context, and 91.5 percent of fact lookups re-derive something an earlier question already found.")
stats = [("99.9%", "of agent time is spent inside the LLM, not the database"),
         ("≤ 0.013 s", "saved per question even if every repeated query were reused (of 38.3 s)"),
         ("85.1%", "of prompt tokens re-read earlier context within a question"),
         ("91.5%", "of fact lookups re-derive a fact an earlier question already found")]
cw, ch_, gx = 2.75, 2.6, 0.3
for i, (big, small) in enumerate(stats):
    xi = 0.6 + i * (cw + gx)
    box(s, xi, 2.0, cw, ch_, fill=LIGHT, name=f"Stat {i+1}")
    text(s, xi + 0.2, 2.25, cw - 0.4, 0.9, big, size=40, bold=True, color=RED if i in (0, 3) else INK)
    text(s, xi + 0.2, 3.2, cw - 0.4, 1.3, small, size=14, color=INK)
boxtext(s, 0.6, 4.95, 11.6, 0.75, [[("So we reuse the model's reasoning (steps and tokens), not query results.", {"bold": True, "size": 18, "color": WHITE})]],
        fill=INK, name="Takeaway")
caption(s, "Baseline agent, 300 held-out BIRD questions; SQL query 3.2 ms vs LLM step 5.2 s (medians).")

# ================================================================ 4. three scopes
s = new("Title Only", "We reuse reasoning at three scopes",
        notes="Three scopes. Within a question: shorter thoughts, stop loops, and n-gram speculative decoding. "
              "Across questions on one database: a verified memory of schema facts and joins, placed in the cached prompt prefix, "
              "and kept up to date when the data changes. Across agents: one shared, checked fact board. "
              "All memory comes from the agent's own tool results, never from gold SQL.")
cols = [("Scope 1", "Within a question", "brain",
         ["Short thoughts and loop stopping", "N-gram speculative decoding", "Thinking only when needed (tested)"]),
        ("Scope 2", "Across questions on one database", "notebook",
         ["Verified memory: tables, columns, key joins, values", "Kept in the cached prompt prefix", "Refreshed when the database changes"]),
        ("Scope 3", "Across concurrent agents", "group_of_people",
         ["One shared fact board for all agents", "Every fact checked against the database", "Published between questions"])]
cw = 3.7
for i, (tag, head, ic, bullets) in enumerate(cols):
    xi = 0.6 + i * (cw + 0.25)
    box(s, xi, 1.95, cw, 3.85, fill=LIGHT, name=f"{tag} card")
    icon(s, ic, xi + 0.25, 2.15, 0.65)
    text(s, xi + 1.05, 2.15, cw - 1.2, 0.3, tag.upper(), size=12, bold=True, color=RED)
    text(s, xi + 1.05, 2.45, cw - 1.2, 0.7, head, size=17, bold=True)
    tb = text(s, xi + 0.25, 3.35, cw - 0.5, 2.3, [[("•  " + b, {})] for b in bullets], size=15, spacing=8)
caption(s, "All memory is built only from the agent's own tool results; never from gold SQL or the answers.", y=5.95)

# ================================================================ 4b. how verified memory and n-gram decoding work (from Srimathi's deck)
GREEN_BG, GREEN_TX = RGBColor(0xE3, 0xF1, 0xE6), RGBColor(0x2E, 0x6B, 0x3A)
ORANGE_BG, ORANGE_TX = RGBColor(0xFB, 0xE6, 0xD4), RGBColor(0x9A, 0x4A, 0x10)
CODE_BG = RGBColor(0xE6, 0xEB, 0xF2)
s = new("Title Only", "How verified memory and n-gram decoding work",
        notes="Two mechanisms carry the main result. Verified memory: when the agent finds a fact, for example that posts.OwnerUserId joins users.Id, "
              "we check it on the data before storing it. It must be a real key join, and any values must exist. Facts that pass are stored with what they depend on, "
              "so later questions reuse them; facts that fail are rejected. The check caught a join that returns rows but is wrong: badges.UserId to users.AccountId. "
              "N-gram speculative decoding: normally the model writes one token per step. Agents repeat text that is already in the prompt, so the server guesses "
              "the next few tokens by copying a match from the prompt, and the model checks all of them in one step. The output is exactly the same, only about 30 percent faster.")
def code(slide, x, y, w, h, t, size=13, name=None):
    b = box(slide, x, y, w, h, fill=CODE_BG, name=name, radius=0.12)
    tf = b.text_frame; tf.margin_left = Inches(0.12); tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    p = tf.paragraphs[0]; r = p.add_run(); r.text = t; r.font.name = "Courier New"; r.font.size = Pt(size); r.font.color.rgb = INK
    return b
# left: verified memory
text(s, 0.6, 1.85, 5.6, 0.35, "VERIFIED MEMORY", size=13, bold=True, color=RED)
box(s, 0.6, 2.25, 5.6, 1.15, fill=LIGHT, name="Memory step 1")
text(s, 0.8, 2.37, 5.2, 0.35, "1 · The agent finds a fact", size=15, bold=True)
code(s, 0.8, 2.78, 5.2, 0.45, "posts.OwnerUserId = users.Id", name="Fact example")
arrow(s, 3.4, 3.43, 3.4, 3.68)
box(s, 0.6, 3.72, 5.6, 1.6, fill=LIGHT, name="Memory step 2")
text(s, 0.8, 3.84, 5.2, 0.4, [[("2 · Check it on the data: ", {"bold": True}), ("is it a real key join? Do the values exist?", {})]], size=15)
boxtext(s, 0.8, 4.4, 2.75, 0.78, [[("Pass: ", {"bold": True, "color": GREEN_TX, "size": 13}), ("store it with what it depends on; later questions reuse it", {"color": GREEN_TX, "size": 13})]],
        fill=GREEN_BG, name="Pass", align=PP_ALIGN.LEFT)
boxtext(s, 3.7, 4.4, 2.3, 0.78, [[("Fail: ", {"bold": True, "color": ORANGE_TX, "size": 13}), ("reject it", {"color": ORANGE_TX, "size": 13})]],
        fill=ORANGE_BG, name="Fail", align=PP_ALIGN.LEFT)
boxtext(s, 0.6, 5.5, 5.6, 0.62, [[("Caught: ", {"bold": True, "size": 13}), ("badges.UserId = users.AccountId returns rows but is the wrong join.", {"size": 13})]],
        fill=WHITE, line=LINE, name="Caught example", align=PP_ALIGN.LEFT)
# right: n-gram decoding
text(s, 6.6, 1.85, 5.6, 0.35, "N-GRAM SPECULATIVE DECODING", size=13, bold=True, color=RED)
box(s, 6.6, 2.25, 5.6, 1.15, fill=LIGHT, name="Normal decoding")
text(s, 6.8, 2.37, 5.2, 0.35, "Normal decoding: one token per step", size=15, bold=True)
xx = 6.8
for tok, w_ in (("SELECT", 0.95), ("COUNT", 0.85), ("(*)", 0.55), ("FROM", 0.75), ("Student", 1.05)):
    code(s, xx, 2.8, w_, 0.4, tok, size=12, name=f"Token {tok}")
    xx += w_ + 0.1
text(s, xx + 0.05, 2.82, 1.2, 0.4, "= 5 steps", size=13, color=MUTED)
arrow(s, 9.4, 3.43, 9.4, 3.68)
box(s, 6.6, 3.72, 5.6, 1.1, fill=LIGHT, name="Guess")
text(s, 6.8, 3.84, 5.2, 0.35, "Guess by copying text already in the prompt", size=15, bold=True)
code(s, 6.8, 4.25, 3.6, 0.42, "SELECT COUNT(*) FROM Student", size=12, name="Guessed run")
arrow(s, 9.4, 4.85, 9.4, 5.1)
boxtext(s, 6.6, 5.14, 5.6, 0.98, [[("The model checks all guesses in one step. ", {"bold": True, "size": 13}),
                                    ("It keeps the tokens that match and regenerates from the first mismatch: same output, about 30% faster on its own.", {"size": 13})]],
        fill=WHITE, line=LINE, name="Check in one step", align=PP_ALIGN.LEFT)

# ================================================================ 5. scope 1-2 result chart
s = new("Title Only", "No thinking + verified memory: 6× faster, +9 points",
        notes="LLM seconds per question on the 300 held-out questions. The plain baseline takes 37.5 seconds. "
              "N-gram decoding alone brings it to 26.6. Our combined mechanisms bring it to 13.3, and verified memory to 10.1. "
              "Removing the written thoughts entirely, with verified memory, takes 6.3 seconds. "
              "Over three question orders, accuracy goes from 43.6 to 52.6 percent: plus 9 points, with a confidence interval of 4 to 14 points.")
cd = CategoryChartData()
cats = ["Plain baseline", "Baseline + n-gram decoding", "Fair cached-schema reference",
        "Short thoughts + loop stop + memory", "Verified memory", "No thinking + verified memory"]
vals = [37.5, 26.6, 14.4, 13.3, 10.1, 6.3]
cd.categories = list(reversed(cats))
cd.add_series("LLM seconds per question", list(reversed(vals)))
gf = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, Inches(0.5), Inches(1.85), Inches(7.6), Inches(4.15), cd)
gf.name = "Chart: LLM seconds per question"
ch = gf.chart
style_chart(ch, 13)
ch.has_legend = False
ch.has_title = True
ch.chart_title.text_frame.text = "LLM seconds per question (lower is better)"
tp = ch.chart_title.text_frame.paragraphs[0]; tp.runs[0].font.size = Pt(14); tp.runs[0].font.bold = True; tp.runs[0].font.name = "Arial"
plot = ch.plots[0]
plot.gap_width = 45
plot.has_data_labels = True
dl = plot.data_labels
dl.number_format = '0.0" s"'; dl.number_format_is_linked = False
dl.position = XL_LABEL_POSITION.OUTSIDE_END
dl.font.size = Pt(13); dl.font.bold = True; dl.font.name = "Arial"
ser = plot.series[0]
for i in range(len(vals)):
    pt = ser.points[i]
    pt.format.fill.solid()
    pt.format.fill.fore_color.rgb = RED if i == 0 else (GRAY if i == len(vals) - 1 else RGBColor(0x8A, 0x8B, 0x8E))
va = ch.value_axis
va.maximum_scale = 45; va.minimum_scale = 0; va.major_unit = 10
gridlines(va); no_line(va)
va.tick_labels.font.size = Pt(11); va.tick_labels.font.color.rgb = MUTED
ca = ch.category_axis
ca.tick_labels.font.size = Pt(12)
ca.format.line.color.rgb = LINE
# callouts
box(s, 8.45, 1.95, 3.75, 1.85, fill=LIGHT, name="Callout accuracy")
text(s, 8.7, 2.1, 3.3, 0.7, "+9.0 points", size=34, bold=True, color=RED)
text(s, 8.7, 2.85, 3.3, 0.9, "accuracy, 43.6% → 52.6% (95% CI +4.2 to +13.9)", size=14)
box(s, 8.45, 4.0, 3.75, 1.85, fill=LIGHT, name="Callout time")
text(s, 8.7, 4.15, 3.3, 0.7, "−31 s", size=34, bold=True, color=INK)
text(s, 8.7, 4.9, 3.3, 0.9, "per question, 37.5 → 6.3 s; output tokens 577 → 123", size=14)
caption(s, "300 held-out BIRD questions. Plain baseline and no thinking + verified memory: mean of 3 question orders; other bars: one run. Paired bootstrap CI.")

# ================================================================ 6. what held up
s = new("Title Only", "What held up when we repeated it, and what did not",
        notes="We repeated the two best setups in three question orders and ran two published-style baselines on the same questions. "
              "Uncertainty-gated thinking looked like plus 13 points in its first run. Over three orders it is exactly as accurate as no thinking, "
              "and five seconds slower, so we do not claim it. Verified memory beats workflow memory by 10 points, and is as accurate as "
              "semantic caching at half the time.")
rows = [["Setup", "Accuracy", "LLM s / question", "Runs"],
        ["Plain baseline", "43.6%", "37.5", "3 orders"],
        ["Workflow memory (published-style baseline)", "42.3%", "19.4", "1"],
        ["Semantic cache (published-style baseline)", "49.3%", "13.1", "1"],
        ["Uncertainty-gated thinking + verified memory", "52.6%", "11.6", "3 orders"],
        ["No thinking + verified memory", "52.6%", "6.3", "3 orders"]]
table(s, 0.6, 1.95, 7.6, rows, [3.95, 1.15, 1.4, 1.1], rowh=0.55, size=14, name="Table: repeated results", highlight={5})
box(s, 8.55, 1.95, 3.65, 3.3, fill=LIGHT, name="Note UGT")
text(s, 8.8, 2.1, 3.2, 0.4, "A claim we dropped", size=16, bold=True, color=RED)
text(s, 8.8, 2.55, 3.2, 2.6, [
    "Uncertainty-gated thinking scored +13 points in its first run.",
    "Over 3 orders it matches no thinking (0.0 points, CI −4.0 to +4.1) and is 5 s slower.",
], size=14, spacing=8)
text(s, 0.6, 5.35, 11.6, 0.6, [[("Against the published-style baselines: ", {"bold": True}),
     ("+10.2 points over workflow memory (CI +4.8 to +16.0); +3.2 over semantic cache (not significant) at half the time.", {})]], size=14)
caption(s, "300 held-out questions; baselines run with n-gram decoding on the same GPU. CIs: paired bootstrap over questions.")

# ================================================================ 7. maintained memory
s = new("Title Only", "When data changes, memory must be maintained",
        notes="Memory is only useful if it stays true. We applied 96 changes to the databases: renames, value recodes and deletes. "
              "Memory that is never updated serves stale facts to 75 percent of questions and is no faster than no memory. "
              "Refreshing affected facts, like maintaining a materialized view, takes about 10 milliseconds per change, "
              "saves 8.5 seconds per question against no memory, and is 6 points more accurate than never-updated memory.")
cd = CategoryChartData()
cd.categories = ["No memory", "Never-updated memory", "Refreshed memory"]
cd.add_series("LLM seconds per question", [39.8, 42.5, 31.3])
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(1.85), Inches(5.6), Inches(4.1), cd)
gf.name = "Chart: time under database changes"
ch = gf.chart; style_chart(ch, 12); ch.has_legend = False
ch.has_title = True; ch.chart_title.text_frame.text = "LLM seconds per question"
r0 = ch.chart_title.text_frame.paragraphs[0].runs[0]; r0.font.size = Pt(14); r0.font.bold = True; r0.font.name = "Arial"
pl = ch.plots[0]; pl.gap_width = 70; pl.has_data_labels = True
pl.data_labels.number_format = '0.0" s"'; pl.data_labels.number_format_is_linked = False
pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END; pl.data_labels.font.size = Pt(13); pl.data_labels.font.bold = True
for i, c in enumerate([GRAY, RGBColor(0x8A, 0x8B, 0x8E), RED]):
    p_ = pl.series[0].points[i]; p_.format.fill.solid(); p_.format.fill.fore_color.rgb = c
va = ch.value_axis; va.minimum_scale = 0; va.maximum_scale = 50; va.major_unit = 10; gridlines(va); no_line(va)
va.tick_labels.font.size = Pt(11); va.tick_labels.font.color.rgb = MUTED
ch.category_axis.format.line.color.rgb = LINE
text(s, 0.75, 6.0 - 0.0, 5.3, 0.3, "Accuracy:  27.0%   ·   25.3%   ·   31.3%", size=13, color=INK, name="Accuracy row")
stats = [("75%", "of questions saw a stale fact when memory was never updated"),
         ("−8.5 s", "per question, refreshed vs no memory (CI −12.3 to −4.7)"),
         ("+6.0 pts", "accuracy, refreshed vs never-updated (CI +2.0 to +10.3)"),
         ("~10 ms", "to maintain memory per database change")]
for i, (big, small) in enumerate(stats):
    yi = 1.95 + i * 1.02
    box(s, 6.5, yi, 5.7, 0.88, fill=LIGHT, name=f"Stat {i+1}")
    text(s, 6.7, yi, 1.75, 0.88, big, size=24, bold=True, color=RED if i in (0, 2) else INK, anchor=MSO_ANCHOR.MIDDLE)
    text(s, 8.5, yi, 3.55, 0.88, small, size=13, anchor=MSO_ANCHOR.MIDDLE)
caption(s, "96 changes (30 renames, 21 recodes, 45 deletes) during the held-out questions; no evidence hints; facts depend on tables, columns and rows.", y=6.35)

# ================================================================ 8. section
s = prs.slides.add_slide(L["Section Header_red"])
s.shapes.title.text = "Sharing across concurrent agents"
ph(s, 13).text = "Scope 3 and the load test"
s.notes_slide.notes_text_frame.text = "Now the third scope: many agents running at the same time on one GPU."

# ================================================================ 9. shared board design
s = new("Title Only", "Agents share one board of checked facts",
        notes="Each agent proposes facts from its own tool results. Before a fact reaches the board, it is checked against the database: "
              "a name said to be missing must really be absent, a join must be a key join, a value must exist. "
              "Checked facts are published between questions into one cached prompt prefix that every agent reads. "
              "The check matters: two thirds of what agents propose is wrong.")
# agents
for i, lab in enumerate(["Agent 1", "Agent 2", "⋮", "Agent 8"]):
    yi = [1.95, 2.65, 3.2, 3.75][i]
    if lab == "⋮":
        text(s, 0.6, yi, 1.6, 0.5, lab, size=20, align=PP_ALIGN.CENTER, color=MUTED)
    else:
        boxtext(s, 0.6, yi, 1.6, 0.55, [[(lab, {"bold": True, "size": 14, "color": WHITE})]], fill=INK, name=lab)
arrow(s, 2.3, 3.0, 2.95, 3.0)
boxtext(s, 3.05, 2.0, 2.4, 2.0, [[("Candidate facts", {"bold": True, "size": 15})],
                                   [("tables, columns, joins, values, names that do not exist", {"size": 12, "color": MUTED})]],
        fill=LIGHT, name="Candidate facts")
arrow(s, 5.55, 3.0, 6.15, 3.0)
boxtext(s, 6.25, 2.0, 2.6, 2.0, [[("Check against the database", {"bold": True, "size": 15, "color": WHITE})],
                                   [("missing name really absent? key join? value exists?", {"size": 12, "color": WHITE})]],
        fill=RED, name="Verifier")
arrow(s, 8.95, 3.0, 9.55, 3.0)
boxtext(s, 9.65, 2.0, 2.55, 2.0, [[("Shared board", {"bold": True, "size": 15})],
                                   [("one cached prompt prefix; published between questions", {"size": 12, "color": MUTED})]],
        fill=LIGHT, line=INK, name="Shared board")
# return path
c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(10.9), Inches(4.05), Inches(10.9), Inches(4.6)); c.line.color.rgb = MUTED; c.line.width = Pt(1.75)
c = s.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, Inches(10.9), Inches(4.6), Inches(1.4), Inches(4.6)); c.line.color.rgb = MUTED; c.line.width = Pt(1.75)
arrow(s, 1.4, 4.6, 1.4, 4.33)
text(s, 3.2, 4.66, 6.0, 0.35, "every agent reads the board at its next question", size=12, color=MUTED, align=PP_ALIGN.CENTER)
# stat band
stats = [("66%", "of facts agents proposed were false"), ("92%", "of “does not exist” facts were false"),
         ("62%", "of proposed joins were wrong")]
for i, (big, small) in enumerate(stats):
    xi = 0.6 + i * 3.95
    text(s, xi, 5.25, 1.4, 0.7, big, size=30, bold=True, color=RED, anchor=MSO_ANCHOR.MIDDLE)
    text(s, xi + 1.45, 5.25, 2.3, 0.7, small, size=14, anchor=MSO_ANCHOR.MIDDLE)
caption(s, "Load test at 64 agents: 168 facts admitted and 319 rejected. The board stores facts only, never SQL or answers.", y=6.05)

# ================================================================ 9b. planted false facts (from Srimathi's s6 runs)
s = new("Title Only", "The check stops planted false facts",
        notes="To test the check directly, a faulty agent plants 15 false facts per database before eight agents start: names said to be missing that do exist, "
              "joins between unrelated columns, and invented values. With the check off, every planted fact reached the board. The basic check, which only asks "
              "whether a join returns rows, let some false joins through. The strict check, which requires a key join, blocked them, for about one second per question. "
              "Accuracy barely moved, because random false facts rarely touch the questions being asked. A targeted test, with false facts about the tables "
              "the questions use, is next.")
text(s, 0.6, 1.95, 5.3, 0.35, "THE TEST", size=13, bold=True, color=RED)
text(s, 0.6, 2.35, 5.3, 2.2, [
    "8 agents share one board on 3 databases (109 held-out questions).",
    "Before they start, a faulty agent plants 15 false facts per database: missing names that exist, joins between unrelated columns, invented values.",
    "Each fact goes through the check: off, basic (the join returns rows) or strict (it must be a key join).",
], size=15, spacing=10)
rows = [["Check", "Accuracy", "LLM s / q", "Facts admitted"],
        ["Off", "52.3%", "23.6", "99 of 99"],
        ["Basic: join returns rows", "52.3%", "30.8", "58 of 126"],
        ["Strict: key join only", "53.2%", "24.5", "47 of 125"]]
table(s, 6.3, 1.95, 5.9, rows, [2.45, 1.1, 1.05, 1.3], rowh=0.55, size=14, name="Table: planted false facts", highlight={3})
text(s, 6.3, 4.25, 5.9, 0.9, "With the check off, every planted false fact reached the board. Strict also blocked false joins that the basic check let through.",
     size=13, color=INK)
boxtext(s, 0.6, 5.35, 11.6, 0.85, [[("The strict check keeps false facts off the board for about 1 s per question. ", {"bold": True, "color": WHITE, "size": 15}),
                                    ("Accuracy barely moved because random false facts rarely touch the questions asked; a targeted test is next.", {"color": WHITE, "size": 15})]],
        fill=INK, name="Takeaway false facts", align=PP_ALIGN.LEFT)
caption(s, "Srimathi's s6 runs: 3 databases (codebase_community, card_games, formula_1), 8 agents, BIRD evidence on, n-gram off.", y=6.3)

# ================================================================ 10. load test chart
s = new("Title Only", "Under load, sharing raises throughput by up to 79%",
        notes="The load test runs 628 BIRD questions that were never used during development, on all 11 databases, "
              "with 8 agents per database and 2, 4 or 8 databases at once: 16, 32 or 64 agents on one GPU. "
              "Without sharing, throughput flattens as the GPU fills up. With the shared board it keeps climbing: "
              "plus 26, 60 and 79 percent. At 64 agents we ran each setup three times, and the bars show the averages. Accuracy is about 9 to 10 points higher at every load.")
cd = CategoryChartData()
cd.categories = ["16 agents", "32 agents", "64 agents"]
cd.add_series("No sharing", [17.2, 23.7, 35.3])
cd.add_series("Shared board", [21.6, 38.0, 63.1])
gf = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_CLUSTERED, Inches(0.5), Inches(1.85), Inches(7.0), Inches(4.1), cd)
gf.name = "Chart: throughput under load"
ch = gf.chart; style_chart(ch, 12)
ch.has_title = True; ch.chart_title.text_frame.text = "Questions answered per minute (steady state)"
r0 = ch.chart_title.text_frame.paragraphs[0].runs[0]; r0.font.size = Pt(14); r0.font.bold = True; r0.font.name = "Arial"
ch.has_legend = True; ch.legend.position = XL_LEGEND_POSITION.TOP; ch.legend.include_in_layout = False; ch.legend.font.size = Pt(12)
pl = ch.plots[0]; pl.gap_width = 60; pl.overlap = -5; pl.has_data_labels = True
pl.data_labels.number_format = '0.0'; pl.data_labels.number_format_is_linked = False
pl.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END; pl.data_labels.font.size = Pt(13); pl.data_labels.font.bold = True
for ser, c in zip(pl.series, [GRAY, RED]):
    ser.format.fill.solid(); ser.format.fill.fore_color.rgb = c
va = ch.value_axis; va.minimum_scale = 0; va.maximum_scale = 75; va.major_unit = 25; gridlines(va); no_line(va)
va.tick_labels.font.size = Pt(11); va.tick_labels.font.color.rgb = MUTED
ch.category_axis.format.line.color.rgb = LINE
rows = [["Agents", "Throughput", "Accuracy", "Median latency"],
        ["16", "+26%", "+9.2 pts", "31.0 → 21.5 s"],
        ["32", "+60%", "+10.0 pts", "38.6 → 25.8 s"],
        ["64", "+79%", "+9.1 pts", "60.4 → 35.1 s"]]
table(s, 7.75, 1.95, 4.45, rows, [0.8, 1.2, 1.05, 1.4], rowh=0.55, size=12, name="Table: shared vs none", first_bold=True)
text(s, 7.75, 4.35, 4.45, 1.6, [
    "Accuracy gains are significant at every load (95% CIs about ±3.6 points).",
    "At 64 agents, each setup ran 3 times (averages shown); the gain per pair of runs was +74% to +82%.",
], size=13, spacing=6)
caption(s, "628 never-used BIRD questions, 11 databases, 8 agents per database, one L4. Steady state: middle 80% of completions. 64 agents: mean of 3 runs.")

# ================================================================ 11. controls
s = new("Title Only", "Why it works: sharing, not just memory",
        notes="Controls at 64 agents. Private memory, where each agent keeps its own facts, already helps. "
              "With the same strict check, sharing is still 3.3 points more accurate and 24 percent faster, because private memory makes every agent "
              "rediscover and store the same facts. Publishing facts immediately, mid-question, is 2.8 points more accurate because agents learn sooner, "
              "but it breaks the prompt cache: hits fall from 90 to 78 percent and throughput drops 9 percent. Turning the check off is slightly faster "
              "when nobody publishes planted false facts; the check is insurance against bad facts.")
rows = [["At 64 agents", "Accuracy", "Questions / min", "Steps", "Prompt-cache hits"],
        ["No memory (3 runs)", "40.2%", "35.3", "6.4", "83%"],
        ["Private memory, basic check", "45.5%", "48.2", "4.9", "85%"],
        ["Private memory, strict check", "46.0%", "51.0", "4.8", "85%"],
        ["Shared board, strict check (3 runs)", "49.3%", "63.1", "4.3", "90%"],
        ["Shared, facts published immediately", "52.1%", "57.2", "4.2", "78%"],
        ["Shared, check turned off", "47.6%", "67.0", "4.3", "89%"]]
table(s, 0.6, 1.95, 11.6, rows, [4.6, 1.5, 1.9, 1.3, 2.3], rowh=0.5, size=14, name="Table: controls", highlight={4})
notes3 = [("Sharing, not just memory", "Same strict check: shared vs private +3.3 points (CI +0.6 to +6.1), +24% throughput."),
          ("Publish between questions", "Immediate: +2.8 points, but cache hits fall to 78% and throughput by 9%."),
          ("The check is insurance", "Off: 6% faster and 1.7 points lower (n.s.) when no false facts are planted.")]
for i, (h, b) in enumerate(notes3):
    xi = 0.6 + i * 3.95
    text(s, xi, 5.6, 3.75, 0.35, h, size=14, bold=True, color=RED)
    text(s, xi, 5.95, 3.75, 0.6, b, size=12)
caption(s, "628 never-used questions · 11 databases · 8 agents per database", y=6.58, x=7.3, w=4.9)

# ================================================================ 12. how we know
s = new("Title Only", "How we know the results hold",
        notes="Four kinds of checks. Repeats: the headline setups in three question orders, and the 64-agent load test three times. "
              "The bottom line is the newest result: on 400 questions nobody had seen, under a plan fixed in advance, "
              "the thinking-free agent with verified memory is again about 80 percent faster and 7 points more accurate than the baseline. "
              "Unseen questions: the load test uses 628 questions never touched during development, and the pre-registered v7 set "
              "has 400 more, with conditions and decision rules fixed before running. Paired statistics with database-level resampling. "
              "And controls: matched baselines, a fair cached-schema reference, private memory, and published-style baselines.")
items = [("check_box", "Repeated", "Headline setups in 3 question orders; the 64-agent load test 3 times (+74% to +82%). A +13-point result that did not repeat was dropped."),
         ("magnifying_glass", "Unseen questions", "Load test on 628 questions never used in development. Pre-registered v7: 400 fresh questions, rules fixed in advance."),
         ("rising_arrow_chart", "Paired statistics", "Paired bootstrap over questions and over databases; Holm correction across comparisons."),
         ("target", "Controls", "Matched n-gram baselines, a fair cached-schema reference, private memory, published-style baselines.")]
for i, (ic, h, b) in enumerate(items):
    col, row = i % 2, i // 2
    xi, yi = 0.6 + col * 5.95, 1.9 + row * 1.7
    box(s, xi, yi, 5.65, 1.55, fill=LIGHT, name=f"Check {h}")
    icon(s, ic, xi + 0.25, yi + 0.42, 0.7)
    text(s, xi + 1.15, yi + 0.18, 4.3, 0.35, h, size=16, bold=True)
    text(s, xi + 1.15, yi + 0.55, 4.3, 0.95, b, size=13)
boxtext(s, 0.6, 5.45, 11.6, 0.85, [[("Pre-registered check on 400 unseen questions (v7, first of 3 orders): ", {"bold": True, "color": WHITE, "size": 14}),
                                    ("no thinking + verified memory is 82% faster (35.8 → 6.5 s) and 7.2 points more accurate (44.5% → 51.7%, CI +2.8 to +11.8). Hypothesis H1 confirmed.", {"color": WHITE, "size": 14})]],
        fill=INK, name="v7 result", align=PP_ALIGN.LEFT)

# ================================================================ 13. what did not work
s = new("Title Only", "What we tried that did not work",
        notes="What did not work is as informative. Caching query results cannot help: the database is 0.1 percent of the time. "
              "Publishing facts immediately helps accuracy a little but breaks the prompt cache, so it costs throughput. Unchecked sharing spreads false facts. "
              "Uncertainty-gated thinking did not repeat. A verified-draft scheme was accepted 75 percent of the time but saved nothing, "
              "because its check bypassed the prompt cache. Echoing earlier turns and typed thoughts hurt accuracy.")
cards = [("Reusing query results", "Saves ≤ 0.013 s per question: the database is 0.1% of the time."),
         ("Immediate publishing", "Agents learn sooner (+2.8 points), but the prompt changes mid-question: throughput drops 9%."),
         ("Sharing without a check", "Two thirds of the facts agents propose are false."),
         ("Uncertainty-gated thinking", "+13 points once; 0.0 over three question orders, and slower."),
         ("Verified drafts", "Accepted 75% of the time but no saving: the check bypassed the prompt cache."),
         ("Echo and typed thoughts", "Hurt accuracy; plan caching gave no gain; masking old turns broke the cache.")]
for i, (h, b) in enumerate(cards):
    col, row = i % 3, i // 3
    xi, yi = 0.6 + col * 3.95, 1.95 + row * 2.2
    box(s, xi, yi, 3.7, 2.0, fill=LIGHT, name=f"Card {h}")
    text(s, xi + 0.25, yi + 0.25, 3.2, 0.4, h, size=17, bold=True, color=RED)
    text(s, xi + 0.25, yi + 0.8, 3.2, 1.1, b, size=15)

# ================================================================ 14. takeaways + next
s = new("Title Only", "Takeaways and what comes next",
        notes="Three takeaways. The cost of a text-to-SQL agent is its reasoning, so reuse reasoning, not query results. "
              "Verified memory with no written thoughts is six times faster and nine points more accurate, and the first fresh-question check agrees. "
              "Across concurrent agents, a checked shared board is a serving optimization: it raises throughput by up to 79 percent. "
              "Next: keeping shared facts consistent while the data changes mid-question, which is running now; "
              "scheduling agents on the same database together; and a second model and benchmark.")
text(s, 0.6, 1.95, 6.3, 0.4, "Takeaways", size=18, bold=True)
tk = [("1", "Reuse reasoning, not query results", "The database is 0.1% of agent time."),
      ("2", "Verified memory, no written thoughts", "6× faster, +9 points; held on 400 unseen questions."),
      ("3", "Sharing is a serving optimization", "+79% throughput at 64 agents, +9 points; facts must be checked.")]
for i, (n, h, b) in enumerate(tk):
    yi = 2.5 + i * 1.2
    c = box(s, 0.6, yi + 0.05, 0.6, 0.6, fill=RED, shape=MSO_SHAPE.OVAL, name=f"Number {n}")
    tf = c.text_frame; tf.text = n; r = tf.paragraphs[0].runs[0]; r.font.size = Pt(18); r.font.bold = True; r.font.color.rgb = WHITE; r.font.name = "Arial"
    tf.paragraphs[0].alignment = PP_ALIGN.CENTER; tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    text(s, 1.4, yi, 5.5, 0.4, h, size=16, bold=True)
    text(s, 1.4, yi + 0.4, 5.5, 0.6, b, size=14, color=INK)
box(s, 7.35, 1.95, 4.85, 3.95, fill=LIGHT, name="Next card")
text(s, 7.6, 2.1, 4.4, 0.4, "Next", size=18, bold=True)
text(s, 7.6, 2.6, 4.4, 3.2, [
    [("Consistent sharing under change: ", {"bold": True}), ("facts stay valid when data changes mid-question (running now)", {})],
    [("Database-aware scheduling: ", {"bold": True}), ("run agents on the same database together to share cache and facts", {})],
    [("Generality: ", {"bold": True}), ("a second model and a second benchmark (Spider 2.0-Lite)", {})],
], size=14, spacing=10)

# ================================================================ 15. end
s = prs.slides.add_slide(L["End-red"])
for p_ in list(s.placeholders):
    p_._element.getparent().remove(p_._element)
s.notes_slide.notes_text_frame.text = "Thank you. We are happy to take questions."

prs.save("final_deck.pptx")
print("saved", len(prs.slides._sldIdLst), "slides")
