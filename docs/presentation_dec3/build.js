// Progress deck, CS 839, 2026-12-03. Build: node build.js
const pptxgen = require("pptxgenjs");
const { applyTheme } = require("C:/Users/srima/.claude/skills/synced/c8299406-bcd1-48cb-8eb4-efef7a74e17f_3b4d4cf5-07a0-44eb-b4df-4670d9ce73de/pptx/scripts/apply_theme.js");

const THEME = {
  name: "Reasoning Cost",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1B2A33", lt1: "FFFFFF", dk2: "0E3B47", lt2: "EAF2F4",
    accent1: "0F7C8C", accent2: "E0A100", accent3: "C2410C", accent4: "5B6770",
    accent5: "7FB3BC", accent6: "A7B4BB", hlink: "0F7C8C", folHlink: "5B6770",
  },
};
const HEX = THEME.colors;

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.33 x 7.5 in
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
pres.title = "Reducing LLM Reasoning Cost in Text-to-SQL Agents: progress since the midterm";
pres.author = "Srimathi Ravisankar, Soumyadeep Datta";
const C = pres.SchemeColor;
const FOOT = "Reducing LLM Reasoning Cost in Text-to-SQL Agents  ·  CS 839  ·  3 Dec 2026";

// ---------- layouts ----------
pres.defineSlideMaster({
  title: "TITLE_DARK",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.0, w: 11.7, h: 1.9, fontSize: 40, bold: true, color: C.background1, valign: "bottom", align: "left" }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 4.15, w: 11.7, h: 1.6, fontSize: 20, color: C.background2, valign: "top" }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "SECTION_DARK",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.8, y: 2.6, w: 11.7, h: 1.3, fontSize: 40, bold: true, color: C.background1, valign: "bottom", align: "left" }, text: "" } },
    { placeholder: { options: { name: "body", type: "body", x: 0.8, y: 4.05, w: 11.7, h: 1.2, fontSize: 20, color: C.accent5, valign: "top" }, text: "" } },
  ],
  slideNumber: { x: 12.3, y: 6.95, w: 0.6, h: 0.35, fontSize: 11, color: C.accent6, align: "right" },
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: 0.6, y: 0.35, w: 12.1, h: 0.85, fontSize: 26, bold: true, color: C.text2, valign: "middle", align: "left" }, text: "" } },
    { text: { text: FOOT, options: { x: 0.6, y: 6.95, w: 10, h: 0.35, fontSize: 11, color: C.accent4 } } },
  ],
  slideNumber: { x: 12.3, y: 6.95, w: 0.6, h: 0.35, fontSize: 11, color: C.accent4, align: "right" },
});

// ---------- helpers ----------
function card(slide, x, y, w, h, opts = {}) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, {
    x, y, w, h, rectRadius: 0.08, fill: { color: opts.fill || C.background2 }, line: { type: "none" },
    objectName: opts.name || "card",
  });
}
function stat(slide, x, y, w, big, label, color) {
  card(slide, x, y, w, 1.85, { name: "stat card" });
  slide.addText(big, { x: x + 0.2, y: y + 0.15, w: w - 0.4, h: 0.95, fontSize: 40, bold: true, color: color || C.accent1, fontFace: THEME.headFontFace, isTextBox: true, margin: 0 });
  slide.addText(label, { x: x + 0.2, y: y + 1.1, w: w - 0.4, h: 0.65, fontSize: 14, color: C.text1, isTextBox: true, margin: 0, valign: "top" });
}
function bullets(slide, items, x, y, w, h, size = 16) {
  slide.addText(items.map((t, i) => {
    const runs = typeof t === "string" ? { text: t, options: {} } : t;
    return { text: runs.text, options: Object.assign({ bullet: true, breakLine: i < items.length - 1, paraSpaceAfter: 8 }, runs.options) };
  }), { x, y, w, h, fontSize: size, color: C.text1, valign: "top", isTextBox: true });
}
function chip(slide, x, y, w, text, fill) {
  slide.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h: 0.42, rectRadius: 0.2, fill: { color: fill }, line: { type: "none" }, objectName: "chip" });
  slide.addText(text, { x, y, w, h: 0.42, fontSize: 13, bold: true, color: C.background1, align: "center", valign: "middle", isTextBox: true, margin: 0 });
}
const chartText = { catAxisLabelColor: HEX.dk1, valAxisLabelColor: HEX.accent4, catAxisLabelFontFace: "+mn-lt", valAxisLabelFontFace: "+mn-lt", catAxisLabelFontSize: 13, valAxisLabelFontSize: 11, dataLabelFontFace: "+mn-lt", dataLabelFontSize: 12, dataLabelColor: HEX.dk1, valGridLine: { color: "D5DEE1", size: 0.5 }, catGridLine: { style: "none" }, showLegend: false };

// ---------- 1. title ----------
pres.addSection({ title: "Opening" });
let s = pres.addSlide({ masterName: "TITLE_DARK", sectionTitle: "Opening" });
s.addText("Reducing LLM Reasoning Cost in Text-to-SQL Agents", { placeholder: "title" });
s.addText("Progress since the midterm  ·  CS 839  ·  3 December 2026\nSrimathi Ravisankar, Soumyadeep Datta", { placeholder: "body" });
s.addNotes("Today: one slide to recap where we were at the midterm, then what we did after it, in time order: last week's experiment round, yesterday's independent review and the second round, and today's analysis and the run that is on the GPU now. We end with what we can explore next. All numbers are on the 300 held-out BIRD questions with Qwen2.5-Coder-7B on one L4 GPU, and the code, results and analysis are in the repository on the maintained-memory branch.");

// ---------- 2. recap to midterm ----------
pres.addSection({ title: "Recap" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recap" });
s.addText("Recap: the cost is in the LLM, and reuse halves it", { placeholder: "title" });
bullets(s, [
  "ReAct text-to-SQL agent, Qwen2.5-Coder-7B on vLLM, one L4 GPU; BIRD dev on DuckDB (98 design / 300 held-out questions)",
  "Reuse at three scopes: within a question (prefix caching, short thoughts, loop stop), across questions (per-database fact memory), across agents (shared fact board)",
  "Direction change after the proposal: reuse the agent's reasoning, not its SQL results",
], 0.6, 1.45, 6.3, 4.6, 16);
stat(s, 7.3, 1.45, 2.65, "0.13%", "of agent time is the database: SQL reuse cannot matter");
stat(s, 10.15, 1.45, 2.65, "−50%", "LLM time per question, 38.3 → 18.4 s (combo)", C.accent1);
stat(s, 7.3, 3.5, 2.65, "−13%", "shared board vs private memory, 8 agents", C.accent1);
stat(s, 10.15, 3.5, 2.65, "86%", "of agents' 'does not exist' facts were false", C.accent3);
s.addText("Open at the midterm: no throughput gain with 8 agents; accuracy gains borderline; single runs", { x: 7.3, y: 5.6, w: 5.5, h: 0.8, fontSize: 14, italic: true, color: C.accent4, isTextBox: true, margin: 0 });
s.addNotes("At the midterm we had shown that the database is only 0.13% of the agent's time, so reusing SQL results cannot help; the cost is LLM reasoning. Prefix caching, one-sentence thoughts, loop stopping and a per-database memory of facts placed in the cached system prompt together halved LLM time per question, from 38.3 to 18.4 seconds. With eight concurrent agents, a verified shared fact board used 13% less LLM time than private memories, and we found that 86% of 'does not exist' facts agents proposed were false, so verification matters. Open problems were: no wall-time gain with eight agents, accuracy gains that were borderline, and everything ran once.");

// ---------- 3. timeline ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Recap" });
s.addText("Since the midterm: three experiment rounds and a review", { placeholder: "title" });
const steps = [
  ["Last week", "Nov 24–30", "v4: 28 conditions on the GPU: thinking-time mechanisms, speculative decoding, memory under database changes"],
  ["Yesterday", "Nov 30 – Dec 1", "Independent review of v4 found bugs and weak claims; v5: fixes, uncertainty-gated thinking, repeats"],
  ["Today", "Dec 1", "Analysis layer (cost, Pareto, statistics, safety); v6 on the GPU now: ablations, baselines, robustness"],
];
steps.forEach(([when, date, what], i) => {
  const x = 0.6 + i * 4.15;
  s.addShape(pres.shapes.OVAL, { x: x, y: 1.7, w: 0.7, h: 0.7, fill: { color: i === 2 ? C.accent2 : C.accent1 }, line: { type: "none" }, objectName: "timeline dot" });
  s.addText(String(i + 1), { x: x, y: 1.7, w: 0.7, h: 0.7, fontSize: 20, bold: true, color: C.background1, align: "center", valign: "middle", isTextBox: true, margin: 0 });
  if (i < 2) s.addShape(pres.shapes.LINE, { x: x + 0.8, y: 2.05, w: 3.25, h: 0, line: { color: HEX.accent6, width: 2 }, objectName: "timeline link" });
  card(s, x, 2.7, 3.85, 3.4, { name: "timeline card" });
  s.addText(when, { x: x + 0.25, y: 2.85, w: 3.4, h: 0.5, fontSize: 22, bold: true, color: C.text2, fontFace: THEME.headFontFace, isTextBox: true, margin: 0 });
  s.addText(date, { x: x + 0.25, y: 3.35, w: 3.4, h: 0.4, fontSize: 14, color: C.accent4, isTextBox: true, margin: 0 });
  s.addText(what, { x: x + 0.25, y: 3.85, w: 3.4, h: 2.1, fontSize: 16, color: C.text1, valign: "top", isTextBox: true, margin: 0 });
});
s.addNotes("This is the structure of the rest of the talk. Last week we designed and ran v4, 28 conditions on one L4. Yesterday an independent review of the v4 data found a memory bug, a measurement anomaly and claims that do not survive multiple-comparison correction; we fixed those and ran v5, which adds uncertainty-gated thinking and repeat runs. Today we built a reproducible analysis layer and started v6, which is on the GPU right now with the ablations, baselines and robustness tests reviewers asked for.");

// ---------- 4. section: last week ----------
pres.addSection({ title: "Last week" });
s = pres.addSlide({ masterName: "SECTION_DARK", sectionTitle: "Last week" });
s.addText("Last week: v4", { placeholder: "title" });
s.addText("Where the time goes now, and 28 conditions that attack it", { placeholder: "body" });
s.addNotes("First, last week's work: a closer look at where the remaining time goes, then the v4 experiment round.");

// ---------- 5. where time goes ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Last week" });
s.addText("The cost is generated tokens, and most of them are thinking", { placeholder: "title" });
stat(s, 0.6, 1.5, 3.85, "97%", "of LLM time is decoding output tokens");
stat(s, 4.75, 1.5, 3.85, "63 ms", "per output token vs 0.35 ms per uncached prompt token");
stat(s, 8.9, 1.5, 3.85, "64%", "of output tokens are Thought text (baseline)");
stat(s, 0.6, 3.65, 3.85, "81%", "of submits repeat the last query verbatim", C.accent2);
stat(s, 4.75, 3.65, 3.85, "91%", "of exploration re-derives a fact an earlier question found", C.accent2);
stat(s, 8.9, 3.65, 3.85, "0.1%", "of time is tool calls: speculating on them saves nothing", C.accent3);
s.addText("So the targets are fewer thinking tokens, fewer steps, and cheaper decoding of predictable text", { x: 0.6, y: 5.8, w: 12.1, h: 0.6, fontSize: 16, italic: true, color: C.text2, isTextBox: true, margin: 0 });
s.addNotes("A latency model fitted on every call explains 98% of the variance: about 63 milliseconds per generated token, against a third of a millisecond per new prompt token. So only output tokens and the number of steps matter. 64% of output tokens are the Thought text. 81% of final submits retype the previous query, and 91% of exploration re-discovers facts an earlier question already found. Tool time is a tenth of a percent, which is why the recent 'speculative actions' work, which hides tool latency, does nothing here. That gave three targets: fewer thinking tokens, fewer steps, and cheaper decoding of predictable text.");

// ---------- 6. v4 chart ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Last week" });
s.addText("v4: thinking less and decoding faster stack up to −75%", { placeholder: "title" });
const v4labels = ["Baseline", "N-gram speculative decoding", "Adaptive thoughts", "Combo (midterm)", "No thoughts", "Combo + submit gate", "Combo + n-gram", "Best combination + n-gram"];
const v4vals = [37.8, 25.8, 22.0, 18.9, 15.2, 14.6, 12.9, 9.3];
s.addChart(pres.charts.BAR, [{ name: "LLM seconds per question", labels: v4labels.slice().reverse(), values: v4vals.slice().reverse() }], Object.assign({
  x: 0.6, y: 1.35, w: 7.9, h: 5.4, barDir: "bar", chartColors: [HEX.accent1], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0",
  showTitle: true, title: "LLM seconds per question (held-out 300)", titleFontSize: 14, titleColor: HEX.dk1, titleFontFace: "+mn-lt", valAxisMinVal: 0, valAxisMaxVal: 42,
}, chartText));
bullets(s, [
  "Accuracy stays at 43–51% across these; the baseline is 43.3%",
  "Adaptive thoughts: skip the Thought after easy steps, −42%",
  "Submit gate: a 1-token probe; if the model is >90% sure it will submit, submit the last query at once",
  "N-gram decoding is built into vLLM and lossless at temperature 0",
  "No thoughts was inflated by one runaway query (found in review)",
], 8.8, 1.45, 4.0, 5.3, 15);
s.addNotes("These are LLM seconds per question on the 300 held-out questions. N-gram speculative decoding, which drafts tokens from the prompt and checks several at once, cuts 32% at no accuracy cost. Adaptive thoughts, which skips the Thought after easy steps like describing a table, cut 42%. The submit gate asks for one token after a query returns rows and, if the model is more than 90% sure it will submit, submits that query directly; it saves about 4 seconds per question. Stacked on the midterm combo with n-gram decoding, the best combination reaches 9.3 seconds, about 75% below the baseline. The no-thoughts number was inflated by a runaway query; corrected it is about 12.5 seconds.");

// ---------- 7. memory under change ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Last week" });
s.addText("Memory under database changes: maintain it like a materialized view", { placeholder: "title" });
s.addChart(pres.charts.BAR, [{ name: "LLM s/question", labels: ["No memory", "Never updated", "Flush on change", "Invalidate affected", "Refresh affected"], values: [39.8, 42.5, 37.0, 35.9, 31.3] }], Object.assign({
  x: 0.6, y: 1.35, w: 6.9, h: 5.2, barDir: "col", chartColors: [HEX.accent6, HEX.accent3, HEX.accent5, HEX.accent5, HEX.accent1], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0",
  showTitle: true, title: "LLM seconds per question, 96 database changes", titleFontSize: 14, titleColor: HEX.dk1, titleFontFace: "+mn-lt", valAxisMinVal: 0, valAxisMaxVal: 46, catAxisLabelFontSize: 12,
}, chartText, { catAxisLabelFontSize: 12 }));
bullets(s, [
  "Each fact records what it depends on (table, column, rows); changes touch dependency keys",
  "Workload: 96 changes (recode values, rename columns, delete rows); every gold query rewritten and checked by execution",
  { text: "Refresh: −8.5 s [−12.2, −5.0] per question; ~10 ms per change", options: { bold: true } },
  "Never-updated memory saves nothing; 75% of questions see stale facts and score 25.2% vs 31.9% (p = 0.017)",
], 7.8, 1.45, 5.0, 5.2, 15);
s.addNotes("Agent memory assumes the database never changes. We treat each fact as a view over the data: it records the tables, columns or rows it came from, and every change lists what it touches. We built a workload of 96 meaning-preserving changes, value recodings, column renames and row deletes, and rewrote every affected gold query, checked by execution. Recomputing only the affected facts saves 8.5 seconds per question over no memory, with maintenance costing about 10 milliseconds per change. Memory that is never updated saves nothing, and on the 75% of questions that were shown stale facts it is 7 points less accurate than refresh. This is our most database-flavoured contribution.");

// ---------- 8. negative results ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Last week" });
s.addText("What did not work, and why", { placeholder: "title" });
const negs = [
  ["Lossless submit draft", "Draft accepted 75% of the time, but the check request bypasses the prefix cache and slows every other request ~16%"],
  ["Parallel branches on error", "4 candidates in parallel: the greedy query already ran 67% of the time; +33% tokens"],
  ["Plan cache", "Similar BIRD questions rarely share SQL; borrowed SQL misled more than it helped"],
  ["Echo of earlier answers", "Gave n-gram decoding more to copy, but the model anchored on old answers: −5 to −8 points"],
  ["Typed thoughts", "Slot-structured thoughts were shorter but cost 8 points of accuracy"],
  ["Speculating tool calls", "Tools are 0.1% of time; the recent literature's target is not ours"],
];
negs.forEach(([h, t], i) => {
  const x = 0.6 + (i % 3) * 4.15, y = 1.45 + Math.floor(i / 3) * 2.65;
  card(s, x, y, 3.85, 2.4, { name: "negative result card" });
  s.addText(h, { x: x + 0.25, y: y + 0.18, w: 3.4, h: 0.5, fontSize: 18, bold: true, color: C.accent3, fontFace: THEME.headFontFace, isTextBox: true, margin: 0 });
  s.addText(t, { x: x + 0.25, y: y + 0.75, w: 3.4, h: 1.5, fontSize: 14, color: C.text1, valign: "top", isTextBox: true, margin: 0 });
});
s.addNotes("Negative results are part of the contribution. The lossless submit draft, where the model checks a guessed SQL in one pass, was accepted three times in four, but vLLM does not use its prefix cache for those scoring requests, so it slowed everything else. Parallel branching after errors wasted tokens because the greedy query usually ran anyway. Reusing SQL from similar questions misled the agent. Putting earlier answers in the prompt helped speculative decoding copy text but the model anchored on old answers and lost accuracy. Typed thoughts also lost accuracy. And speculating on tool calls, which recent papers do, cannot help when tools are a tenth of a percent of the time.");

// ---------- 9. section: yesterday ----------
pres.addSection({ title: "Yesterday" });
s = pres.addSlide({ masterName: "SECTION_DARK", sectionTitle: "Yesterday" });
s.addText("Yesterday: review and v5", { placeholder: "title" });
s.addText("An independent review of v4, the fixes, and a better way to decide when to think", { placeholder: "body" });
s.addNotes("Yesterday we had the v4 data reviewed critically, fixed what it found, and ran v5.");

// ---------- 10. review ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Yesterday" });
s.addText("The review found a memory bug and claims that did not hold", { placeholder: "title" });
const rev = [
  ["Poisoned memory", "A join that returns rows but is wrong (badges.UserId = users.AccountId) sat in memory for 35 of 38 questions; all 7 uses were wrong", "Fix: keep a join only if it is a key join on the data"],
  ["Runaway query", "One query re-ran 15 times despite the timeout and starved the VM's CPUs", "Fix: never re-run a query that already timed out"],
  ["Ignored instruction", "'Think only before SQL' was never obeyed: 0% compliance", "Report as a prompt side effect, not a mechanism"],
  ["Too many tests", "~29 accuracy tests; noise of ~27/300 answers between identical runs", "Holm correction, equivalence tests, repeats"],
];
rev.forEach(([h, t, f], i) => {
  const y = 1.4 + i * 1.33;
  chip(s, 0.6, y + 0.25, 2.6, h, i === 0 ? C.accent3 : C.text2);
  s.addText(t, { x: 3.45, y: y, w: 5.7, h: 1.15, fontSize: 15, color: C.text1, valign: "middle", isTextBox: true, margin: 0 });
  s.addText(f, { x: 9.35, y: y, w: 3.4, h: 1.15, fontSize: 15, bold: true, color: C.accent1, valign: "middle", isTextBox: true, margin: 0 });
});
s.addNotes("The review was worth it. Memory had stored a join that returns rows but is wrong; it stayed in the prompt for 35 of 38 questions on that database, and every answer that used it was wrong. It also explained most of an accuracy gain we were about to claim. We now keep a join only if one side is a unique key and the other side's values are contained in it. A runaway query had inflated one timing. One prompt instruction was simply never followed by the model. And with about 29 accuracy comparisons and run-to-run noise of about 27 answers, most accuracy claims needed correction and repeats.");

// ---------- 11. UGT ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Yesterday" });
s.addText("v5: think only when the next action is uncertain", { placeholder: "title" });
const flow = [["Probe", "1 token after 'Action:', top-10 probabilities (cached prefix, ~0.2 s)"], ["Confident?", "p ≥ τ for that action, τ set on the 98 design questions only"], ["Act", "Confident: write the action with no Thought. Unsure or after an error: think as usual"]];
flow.forEach(([h, t], i) => {
  const x = 0.6 + i * 4.15;
  card(s, x, 1.5, 3.85, 2.3, { name: "flow step" });
  s.addText(h, { x: x + 0.25, y: 1.65, w: 3.4, h: 0.55, fontSize: 20, bold: true, color: C.accent1, fontFace: THEME.headFontFace, isTextBox: true, margin: 0 });
  s.addText(t, { x: x + 0.25, y: 2.25, w: 3.4, h: 1.45, fontSize: 15, color: C.text1, valign: "top", isTextBox: true, margin: 0 });
  if (i < 2) s.addShape(pres.shapes.RIGHT_ARROW, { x: x + 3.88, y: 2.45, w: 0.24, h: 0.4, fill: { color: C.accent6 }, line: { type: "none" }, objectName: "flow arrow" });
});
stat(s, 0.6, 4.2, 3.85, "55.3%", "accuracy, +13.0 points [+7, +19]; the only gain that survives Holm correction (p = 0.0016)");
stat(s, 4.75, 4.2, 3.85, "11.5 s", "LLM time per question, −70% vs baseline");
stat(s, 8.9, 4.2, 3.85, "96%", "of probed actions matched the agent's real action at τ = 0.85 (design split)", C.accent2);
s.addNotes("The idea: before each step, ask the model for just one token after 'Action:' and read the probabilities of the four tools. This reuses the cached prompt, so it costs about two tenths of a second. If the model is confident about its next action, we let it write the action without a Thought; if it is unsure, or the last step failed, it thinks as usual. The thresholds were fixed on the 98 design questions by a rule set in advance: at 0.85 the probe agreed with the action the agent actually took 96 to 97% of the time. On the held-out set this reached 55.3% accuracy, 13 points above the baseline, and it is the only accuracy gain in the whole project that survives Holm correction over 98 comparisons.");

// ---------- 12. v5 results ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Yesterday" });
s.addText("v5: a thinking-free agent with verified memory takes 6.3 s per question", { placeholder: "title" });
const v5l = ["Baseline (42.3%)", "Cached full schema, fair reference (47.7%)", "Combo + n-gram (50.0%)", "Uncertainty-gated thinking (55.3%)", "Verified memory + gate (51.0%)", "No thoughts + verified memory (50.0%)"];
const v5v = [37.9, 14.4, 13.2, 11.5, 10.1, 6.3];
s.addChart(pres.charts.BAR, [{ name: "LLM s/question", labels: v5l.slice().reverse(), values: v5v.slice().reverse() }], Object.assign({
  x: 0.6, y: 1.35, w: 8.3, h: 5.3, barDir: "bar", chartColors: [HEX.accent1], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "0.0",
  showTitle: true, title: "LLM s per question (accuracy in brackets); n-gram decoding except baseline", titleFontSize: 13, titleColor: HEX.dk1, titleFontFace: "+mn-lt", valAxisMinVal: 0, valAxisMaxVal: 42,
}, chartText));
bullets(s, [
  { text: "−83% LLM time at baseline-or-better accuracy", options: { bold: true } },
  "Beats a fair cached-schema reference on time and accuracy",
  "Baseline across 3 question orders: 42.3–45.3%; combo identical across 2 orders",
  "Echo and typed thoughts hurt accuracy (negative results)",
], 9.2, 1.45, 3.6, 5.2, 15);
s.addNotes("v5 results, all with n-gram decoding except the baseline. With the verified memory, the agent that never writes Thoughts needs 6.3 seconds per question, 83% less than the baseline's 38, and is at least as accurate. Uncertainty-gated thinking costs 11.5 seconds but is the most accurate at 55.3%. Both beat a fair reference that puts the full schema in the cached prompt. Repeats in different question orders put the baseline between 42 and 45%, so single-run differences of a few points are noise; the time savings are far outside it.");

// ---------- 13. section: today ----------
pres.addSection({ title: "Today" });
s = pres.addSlide({ masterName: "SECTION_DARK", sectionTitle: "Today" });
s.addText("Today: rigor, cost, and v6", { placeholder: "title" });
s.addText("A reproducible analysis layer, and the experiments the reviewers asked for", { placeholder: "body" });
s.addNotes("Today's work: making the claims rigorous and putting them in dollars, and the v6 run that is on the GPU now.");

// ---------- 14. cost and rigor ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Today" });
s.addText("In dollars: $1.50 → $0.22 per 1,000 questions on one L4", { placeholder: "title" });
s.addChart(pres.charts.BAR, [{ name: "$ per 1,000 questions", labels: ["Baseline", "Uncertainty-gated thinking", "No thoughts + verified memory"], values: [1.50, 0.39, 0.22] }], Object.assign({
  x: 0.6, y: 1.35, w: 6.2, h: 5.2, barDir: "col", chartColors: [HEX.accent6, HEX.accent1, HEX.accent1], showValue: true, dataLabelPosition: "outEnd", dataLabelFormatCode: "$0.00",
  showTitle: true, title: "GPU $ per 1,000 questions (L4 at $0.71/h, makespan-based)", titleFontSize: 13, titleColor: HEX.dk1, titleFontFace: "+mn-lt", valAxisMinVal: 0, valAxisMaxVal: 1.7, valAxisLabelFormatCode: "$0.00",
}, chartText));
bullets(s, [
  "Memory pays for itself by question 1–3 on each database",
  "Priced as API tokens the saving is ~50–56%: n-gram saves time, not tokens",
  "98 comparisons, Holm-corrected; 'no accuracy loss' stated as 'no detectable change' with its CI",
  "Pareto frontier: no-thoughts (6.3 s), verified memory (10.1 s), uncertainty-gated thinking (11.5 s, best accuracy)",
  "One command regenerates every table and plot: scripts/analysis/make_all.py",
], 7.1, 1.45, 5.7, 5.2, 15);
s.addNotes("Today we built an analysis layer that regenerates every table and plot from the raw results with one command. In GPU dollars, the baseline costs $1.50 per thousand questions on one L4; uncertainty-gated thinking costs 39 cents and the thinking-free agent 22 cents. Priced as API tokens the saving is smaller, about half, because speculative decoding saves time but not tokens. Memory pays for itself within the first one to three questions on a database. We also corrected all 98 accuracy comparisons for multiple testing and now phrase 'no accuracy loss' as 'no detectable change', with the interval.");

// ---------- 15. in progress ----------
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Today" });
s.addText("Running now: v6 on the GPU, and new mechanisms in progress", { placeholder: "title" });
card(s, 0.6, 1.45, 6.0, 5.1, { name: "v6 card" });
s.addText("v6 on the GPU (26 runs, ~10 h, ~$7)", { x: 0.85, y: 1.6, w: 5.5, h: 0.5, fontSize: 19, bold: true, color: C.text2, fontFace: THEME.headFontFace, isTextBox: true, margin: 0 });
bullets(s, [
  "Repeats of the two best configurations (3 orders each)",
  "Combo ablation: each part alone and in pairs",
  "Memory-size sweep; column- vs table-level invalidation",
  "Baselines: semantic answer cache, Agent Workflow Memory",
  "Batch-1 latency (no batching effects)",
  "False facts injected into the shared board: verification off / on / strict",
], 0.85, 2.2, 5.5, 4.2, 15);
card(s, 6.9, 1.45, 5.85, 5.1, { name: "in progress card" });
s.addText("Being built now (no GPU)", { x: 7.15, y: 1.6, w: 5.4, h: 0.5, fontSize: 19, bold: true, color: C.text2, fontFace: THEME.headFontFace, isTextBox: true, margin: 0 });
bullets(s, [
  "Two-sided cost: LLM + warehouse bytes scanned (BigQuery)",
  "Learned stopping policy (stop when expected gain < cost)",
  "Trust gate for interpretive facts ('urgent' means priority = 1)",
  "Reflection and ReasoningBank baselines",
  "Single-flight dedup of exploration across agents; Zipf workload",
  "Exact replay of LLM calls, CI, failure and reuse taxonomies",
], 7.15, 2.2, 5.4, 4.2, 15);
s.addNotes("v6 started this afternoon and runs for about ten hours. It repeats the two best configurations in three question orders, ablates the combo into its parts, sweeps memory size, compares column- and table-level invalidation, adds two baselines from related work, measures latency without batching, and injects false facts into the shared board to see how far they spread with no verification, our row check, and the strict key-join check. In the mock test the strict check rejected all 12 false facts, while the row check let the false joins through. In parallel we are building a warehouse-cost model, a learned stopping policy, a trust gate for interpretive facts, more baselines, deduplication of exploration across agents, and exact replay and CI.");

// ---------- 16. next ----------
pres.addSection({ title: "Next" });
s = pres.addSlide({ masterName: "CONTENT", sectionTitle: "Next" });
s.addText("What we can explore next", { placeholder: "title" });
const nexts = [
  ["Reasoning reuse as materialized views", "Dependencies, verification, invalidation and consistency for agent memory, with a staleness guarantee"],
  ["Sharing across concurrent agents", "Consistency model for a shared store: bounded staleness vs cache hits; poisoned facts"],
  ["Cost-based reuse decisions", "Choose reuse / verify / re-explore per step from estimated reasoning cost, like a query optimizer"],
  ["Generality", "A 32B model and an API model; Spider 2.0-Lite; a second GPU type (needs budget)"],
];
nexts.forEach(([h, t], i) => {
  const x = 0.6 + (i % 2) * 6.15, y = 1.45 + Math.floor(i / 2) * 2.6;
  card(s, x, y, 5.95, 2.35, { name: "next card" });
  s.addShape(pres.shapes.OVAL, { x: x + 0.25, y: y + 0.25, w: 0.55, h: 0.55, fill: { color: C.accent2 }, line: { type: "none" }, objectName: "number dot" });
  s.addText(String(i + 1), { x: x + 0.25, y: y + 0.25, w: 0.55, h: 0.55, fontSize: 16, bold: true, color: C.background1, align: "center", valign: "middle", isTextBox: true, margin: 0 });
  s.addText(h, { x: x + 0.95, y: y + 0.22, w: 4.8, h: 0.6, fontSize: 18, bold: true, color: C.text2, fontFace: THEME.headFontFace, valign: "middle", isTextBox: true, margin: 0 });
  s.addText(t, { x: x + 0.95, y: y + 0.95, w: 4.8, h: 1.25, fontSize: 15, color: C.text1, valign: "top", isTextBox: true, margin: 0 });
});
s.addNotes("Where this can go. The unifying thesis is that reused agent reasoning should be handled like a materialized view in a database: it has dependencies, it is checked before it is trusted, it is invalidated when the data changes, and it is shared safely between agents. The open pieces are a consistency model for the shared store, trading staleness against cache hits and stopping poisoned facts from spreading, and a cost-based decision, like a query optimizer's, of whether to reuse, verify or re-explore at each step. For generality we need a larger model, an API model and a second benchmark, which is a budget decision. A literature gap analysis is in progress and will sharpen these.");

// ---------- 17. takeaways ----------
s = pres.addSlide({ masterName: "SECTION_DARK", sectionTitle: "Next" });
s.addText("Takeaways", { placeholder: "title" });
s.addText([
  { text: "The cost of a text-to-SQL agent is its thinking: generated tokens, not SQL", options: { bullet: true, breakLine: true, paraSpaceAfter: 8, color: "FFFFFF" } },
  { text: "Verified memory, thinking only when unsure, and n-gram decoding: −70 to −83% LLM time, accuracy as good or better", options: { bullet: true, breakLine: true, paraSpaceAfter: 8, color: "FFFFFF" } },
  { text: "Reused reasoning must be maintained like a view: stale memory saves nothing and costs accuracy", options: { bullet: true, color: "FFFFFF" } },
], { placeholder: "body" });
s.addNotes("Three things to remember. First, the cost of this agent is its thinking, the tokens it generates, not the SQL it runs. Second, a verified memory, thinking only when the model is unsure, and n-gram decoding together cut LLM time by 70 to 83% with accuracy as good or better. Third, reused reasoning has to be maintained like a materialized view: memory that is not kept up to date as the database changes saves nothing and costs accuracy. Thank you; happy to take questions.");

(async () => {
  const out = "C:/Users/srima/AppData/Local/Temp/claude/8759b398eff145d2/72c7b9fb-88f9-4304-a8b2-a56f8ff0f4bb/scratchpad/deck3/Reasoning_Cost_Progress_Dec3.pptx";
  await pres.writeFile({ fileName: out });
  await applyTheme(out, THEME);
  console.log("wrote " + out);
})();
