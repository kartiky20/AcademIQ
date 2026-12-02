// AcademIQ dashboard — vanilla JS, hash routing. All dynamic text is escaped before insertion.
const $ = (s, el = document) => el.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const pct = (v, d = 1) => (v === null || v === undefined ? "—" : `${Number(v).toFixed(d)}%`);
const api = async (path, opts = {}) => {
  const r = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  if (!r.ok) throw new Error((await r.json().catch(() => ({}))).detail || r.statusText);
  return r.json();
};

const NAV = [
  ["Today", [["#/", "Academic Command Center"], ["#/agenda", "Class prep & deadlines"], ["#/prereads", "Pre-reads for the day"], ["#/priorities", "Study Priorities"], ["#/planner", "Daily Study Planner"]]],
  ["Term VI", [["#/timetable", "Timetable & grading"], ["#/courses", "My Term VI courses"]]],
  ["Grades", [["#/maximize", "CGPA Maximizer"], ["#/cgpa", "CGPA Intelligence"], ["#/calculator", "Grading Calculator"], ["#/progress", "Academic Progress Tracker"]]],
  ["Learn", [["#/library", "Course Material Library"], ["#/slides", "Slide Intelligence"], ["#/prep", "Examination Preparation"], ["#/tutor", "AI Tutor", "soon"]]],
  ["Data", [["#/sources", "Sources & audit"]]],
];

function renderNav() {
  const h = location.hash || "#/";
  $("#nav").innerHTML = NAV.map(([g, items]) =>
    `<div class="group">${esc(g)}</div>` +
    items.map(([href, label, soon]) => `<a href="${href}" class="${h === href || (href !== "#/" && h.startsWith(href)) ? "active" : ""}">${esc(label)}${soon ? '<span class="soon">next</span>' : ""}</a>`).join("")
  ).join("");
}

// Theme
const root = document.documentElement;
const savedTheme = (() => { try { return localStorage.getItem("aq-theme"); } catch { return null; } })();
root.classList.toggle("dark", savedTheme ? savedTheme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches);
$("#theme").onclick = () => { root.classList.toggle("dark"); try { localStorage.setItem("aq-theme", root.classList.contains("dark") ? "dark" : "light"); } catch {} };
$("#menu").onclick = () => $("#side").classList.toggle("open");

let D = null;
async function load() { D = await api("/api/dashboard"); return D; }

const fmtDate = (iso, opts = { weekday: "short", day: "numeric", month: "short" }) => new Date(iso.length === 10 ? iso + "T00:00:00" : iso).toLocaleDateString("en-IN", opts);
const fmtTime = (iso) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
const daysTo = (iso) => { const a = new Date(iso); const t = new Date(); return Math.round((new Date(a.getFullYear(), a.getMonth(), a.getDate()) - new Date(t.getFullYear(), t.getMonth(), t.getDate())) / 864e5); };

const enc = (code) => encodeURIComponent(code);
const examWhen = (c) => {
  if (!c.exam.at) return "No sit-down exam";
  const kind = c.exam.kind || "Exam";
  if (c.exam.tba) return `${kind} · week of ${fmtDate(c.exam.at, { day: "numeric", month: "short" })}–${fmtDate(c.exam.end, { day: "numeric", month: "short" })}, date TBA`;
  return `${kind} · ${fmtDate(c.exam.at)}, ${fmtTime(c.exam.at)}`;
};
const halfTag = { pre: "Pre-mid", post: "Post-mid", full: "Full term" };

function srcLink(s) {
  if (!s) return "";
  const label = `${s.kind === "email" ? "Email" : s.kind === "drive" ? "Drive" : "Entered"}: ${s.subject || s.id}${s.sent_at ? " · " + fmtDate(s.sent_at, { day: "numeric", month: "short" }) : ""}${s.sender ? " · " + s.sender : ""}`;
  return s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>` : esc(label);
}

function header() {
  $("#today").textContent = `Today · ${fmtDate(D.today, { weekday: "long", day: "numeric", month: "long" })}`;
  $("#countdown").innerHTML = `<span class="chip"><b>${esc(D.term || "")}</b></span>` + D.courses.filter((c) => c.exam.at && daysTo(c.exam.end || c.exam.at) >= 0).map((c) => {
    const d = daysTo(c.exam.at);
    const when = c.exam.tba ? `week of ${fmtDate(c.exam.at, { day: "numeric", month: "short" })}` : `${fmtDate(c.exam.at)} ${fmtTime(c.exam.at)}`;
    return `<span class="chip"><span class="dot"></span><b>${esc(c.code)}</b> ${esc((c.exam.kind || "exam").toLowerCase())} ${d <= 0 ? "this week" : `in ${d} day${d === 1 ? "" : "s"}`} · ${esc(when)}</span>`;
  }).join("");
}

// Stacked bar: secured (known) | unknown-held | pending | end-term
function stackBar(c) {
  const s = c.standing;
  const segs = [
    [s.secured, "var(--known)", "Secured"],
    [s.knownWeight - s.secured, "color-mix(in oklab, var(--bad) 35%, transparent)", "Lost"],
    [s.unknownWeight, "color-mix(in oklab, var(--warn) 55%, transparent)", "Assessed, mark unknown"],
    [s.pendingWeight - s.endTermWeight, "color-mix(in oklab, var(--muted) 35%, transparent)", "Still to come"],
    [s.endTermWeight, "var(--accent)", "Sit-down exam"],
  ];
  let x = 0;
  const bar = segs.map(([w, col]) => { const el = `<span style="left:${x}%;width:${Math.max(0, w)}%;background:${col}"></span>`; x += Math.max(0, w); return el; }).join("");
  return `<div class="bar" role="img" aria-label="Course composition">${bar}</div><div class="legend">${segs.filter(([w]) => w > 0.001).map(([w, col, l]) => `<span><i style="background:${col}"></i>${esc(l)} ${pct(w, 1)}</span>`).join("")}</div>`;
}

function reqText(r) {
  if (r.feasible === "impossible") return `<span class="tag conflict">not reachable</span>`;
  if (r.expected !== null) return `<b class="num">${pct(r.expected)}</b> <span class="muted small">(range ${pct(Math.max(0, r.best))}–${r.worst > 100 ? ">100%" : pct(r.worst)})</span>`;
  const lo = Math.max(0, r.best), hi = r.worst;
  return `<span class="num">${pct(lo)} – ${hi > 100 ? "&gt;100%" : pct(hi)}</span>`;
}

// ── Views ─────────────────────────────────────────────────────────────────
const views = {
  "": () => {
    const p = D.priorities[0];
    const tgt = D.settings.targetPct;
    return `
      <h1>Academic Command Center</h1>
      <p class="sub">${esc(D.term)}: where you stand in each course, what each exam needs, and what to study today. Every number traces to an email, a course outline or a mark you entered. <a href="#/timetable">Timetable &amp; grading →</a></p>
      ${D.dataGaps.length ? `<div class="callout">${D.dataGaps.length} assessed component${D.dataGaps.length > 1 ? "s have" : " has"} no mark yet. Projections show a range until you <a href="#/calculator">enter them</a>.</div><div class="spacer"></div>` : ""}
      <section class="grid g4">
        ${D.courses.map((c) => `<div class="panel kpi"><div class="label">${esc(c.code)} secured</div><div class="value num">${pct(c.standing.secured)}</div><div class="hint">of ${pct(c.standing.knownWeight, 0)} graded so far</div></div>`).join("")}
        <div class="panel kpi"><div class="label">Priority today</div><div class="value">${esc(p ? p.code : "—")}</div><div class="hint">${p ? `score ${p.score.toFixed(3)} · see why` : ""}</div></div>
        ${D.cgpa.status === "ok" ? `<div class="panel kpi"><div class="label">CGPA (out of 9)</div><div class="value num">${D.cgpa.current.toFixed(2)}</div><div class="hint">once Term V grades arrive: ${D.cgpa.afterPending.min.toFixed(2)}–${D.cgpa.afterPending.max.toFixed(2)} · <a href="#/cgpa">details</a></div></div>` : `<div class="panel kpi"><div class="label">CGPA</div><div class="value">—</div><div class="hint">Needs your past grades · <a href="#/cgpa">add</a></div></div>`}
      </section>
      <div class="spacer"></div>
      <section class="grid g2">
        ${D.courses.map((c) => `
          <div class="panel"><header><div><h2><a href="#/courses/${enc(c.code)}">${esc(c.code)} · ${esc(c.name)}</a></h2><p>${esc(c.credits)} credits · ${esc(halfTag[c.half])} · ${esc(examWhen(c))}${c.enrolment !== "confirmed" ? ' · <span class="tag held_unknown">requested</span>' : ""}</p></div></header>
            <div class="body">${stackBar(c)}
              <div class="spacer"></div>
              ${c.hasExam ? `<table><thead><tr><th>To finish with</th><th class="r">${esc(c.exam.kind || "Exam")} needed</th></tr></thead><tbody>
              ${c.required.filter((r) => r.target >= 60).map((r) => `<tr><td>${pct(r.target, 0)} of course marks${r.target === tgt ? ' <span class="tag calc">your target</span>' : ""}</td><td class="r">${reqText(r)}</td></tr>`).join("")}
              </tbody></table>
              <p class="src">Ranges cover marks not yet known (${pct(100 - c.standing.knownWeight - c.standing.endTermWeight, 0)} of the course outside the exam). Add estimates in the <a href="#/calculator">calculator</a> for a single number. Percent → grade isn't projected: grading is relative and no boundaries were published.</p>`
              : `<p class="small">No sit-down exam. Graded on ${c.components.map((k) => `${esc(k.name.toLowerCase())} ${pct(k.weight, 0)}`).join(", ")}.</p>`}
            </div></div>`).join("")}
      </section>
      <div class="spacer"></div>
      <section class="grid g2">
        <div class="panel"><header><h2>Today's plan</h2><p><a href="#/planner">Full plan →</a></p></header><div class="body">${dayBlocks(D.plan[0])}</div></div>
        <div class="panel"><header><h2>Why this order</h2><p><a href="#/priorities">Details →</a></p></header><div class="body">${D.priorities.map((p) => `<p><b>${esc(p.code)}</b> · <span class="num">${p.score.toFixed(3)}</span><br /><span class="small muted">${esc(p.reason)}</span></p>`).join("")}</div></div>
      </section>`;
  },

  priorities: () => `
    <h1>Study Priorities</h1>
    <p class="sub">Ranked by expected credit-weighted gain per hour, not by lowest marks. A course with little left to assess can't move your grade much, however low its marks.</p>
    <div class="panel"><div class="body scroll-x"><table>
      <thead><tr><th>#</th><th>Course</th><th class="r">Score</th><th>Factors</th><th>Why</th></tr></thead>
      <tbody>${D.priorities.map((p, i) => `<tr><td>${i + 1}</td><td><b>${esc(p.code)}</b></td><td class="r num">${p.score.toFixed(4)}</td><td>${Object.entries(p.factors).map(([k, v]) => `<span class="factor">${esc(k)} <span class="num">${v}</span></span>`).join("")}</td><td class="small">${esc(p.reason)}</td></tr>`).join("")}</tbody>
    </table></div></div>
    <div class="spacer"></div>
    <div class="callout info"><b>Formula.</b> score = leverage (credits share) × stake (end-term weight) × gap (1 − preparation) × mode (1.15 closed book) × difficulty × urgency (1 ÷ days left). Update preparation levels in the <a href="#/progress">progress tracker</a>; the plan re-balances immediately.</div>`,

  planner: () => `
    <h1>Daily Study Planner</h1>
    <p class="sub">Fixed deliverables (projects, presentations, notes) are scheduled first, spread before their deadlines and capped at half a day. Each course is studied only before its exam; the day before an exam gives that course at least 60% of the remaining time (final review + timed mock).</p>
    <div class="panel"><header><h2>Plan</h2><div class="row small">Hours per day <input type="number" id="hpd" min="0" max="16" step="0.5" value="${D.settings.hoursPerDay}" /><button id="savehpd">Update</button></div></header>
      <div class="body">${D.plan.map((d) => `<div class="plan-day"><div><div class="d">${esc(fmtDate(d.date))}</div><div class="small muted">${d.hours} h</div></div><div>${dayBlocks(d)}</div></div>`).join("")}</div></div>`,

  courses: (code) => {
    const list = code ? D.courses.filter((c) => c.code === code) : D.courses;
    return `<h1>Course Analytics</h1><p class="sub">Assessment structure, marks, sources and conflicts for each course.</p>` + list.map(courseDetail).join('<div class="spacer"></div>');
  },

  calculator: () => `
    <h1>Grading Calculator</h1>
    <p class="sub">Enter marks as they arrive, or your own estimates (clearly labelled as yours) for anything not yet graded. Every projection updates immediately.</p>
    ${D.courses.map((c) => `
      <div class="panel"><header><h2>${esc(c.code)} · ${esc(c.name)}</h2><p>${esc(c.credits)} credits</p></header><div class="body scroll-x"><table>
        <thead><tr><th>Component</th><th>Item</th><th>Status</th><th class="r">Mark</th><th class="r">Out of</th><th class="r">Your estimate %</th><th></th></tr></thead><tbody>
        ${c.components.filter((k) => !k.isEndTerm).map((k) => k.items.map((it, j) => `<tr>
          <td>${j === 0 ? `<b>${esc(k.name)}</b><div class="small muted">${pct(k.weight, 0)}${k.bestOf ? ` · best ${k.bestOf} of ${k.items.length}` : ""}</div>` : ""}</td>
          <td>${esc(it.name)}</td><td><span class="tag ${esc(it.status)}">${esc(it.status.replace("_", " "))}</span></td>
          <td class="r"><input type="number" step="0.5" min="0" data-f="obtained" data-id="${it.id}" value="${it.obtained ?? ""}" /></td>
          <td class="r"><input type="number" step="1" min="1" data-f="outOf" data-id="${it.id}" value="${it.outOf}" /></td>
          <td class="r"><input type="number" step="5" min="0" max="100" data-f="estimatePct" data-id="${it.id}" value="${it.estimatePct ?? ""}" ${it.status === "known" ? "disabled" : ""} /></td>
          <td><button data-save="${it.id}">Save</button></td></tr>`).join("")).join("")}
        </tbody></table>
        ${c.hasExam ? `<div class="spacer"></div>
        <table><thead><tr><th>If ${esc((c.exam.kind || "exam").toLowerCase())} =</th>${c.scenarios.map((s) => `<th class="r">${pct(s.endTerm, 0)}</th>`).join("")}</tr></thead><tbody>
          <tr><td>Course total</td>${c.scenarios.map((s) => `<td class="r num">${s.expected !== null ? pct(s.expected) : `${pct(s.low, 0)}–${pct(s.high, 0)}`}</td>`).join("")}</tr>
        </tbody></table>` : ""}</div></div><div class="spacer"></div>`).join("")}`,

  progress: () => `
    <h1>Academic Progress Tracker</h1>
    <p class="sub">Rate how prepared you are for each exam (0–100%). Courses without a sit-down exam aren't listed.</p>
    <div class="grid g2">${D.courses.filter((c) => c.hasExam).map((c) => `
      <div class="panel"><header><h2>${esc(c.code)} · ${esc(c.name)}</h2></header><div class="body">
        <label class="small">Preparation <b class="num" id="pv-${esc(c.code.replace(/\W/g, "_"))}">${Math.round(c.prep.level * 100)}%</b></label>
        <input type="range" min="0" max="100" step="5" value="${Math.round(c.prep.level * 100)}" data-prep="${esc(c.code)}" style="width:100%" />
        <label class="small">Difficulty for you</label>
        <select data-diff="${esc(c.code)}">${[["0.8", "Easier than average"], ["1", "Average"], ["1.2", "Harder"], ["1.3", "Much harder"]].map(([v, l]) => `<option value="${v}" ${Number(v) === c.prep.difficulty ? "selected" : ""}>${l}</option>`).join("")}</select>
        <button class="primary" data-saveprep="${esc(c.code)}" style="margin-left:8px">Save</button>
      </div></div>`).join("")}</div>`,

  cgpa: () => cgpaView(),
  sources: async () => {
    const s = await api("/api/sources");
    return `<h1>Sources & audit</h1><p class="sub">Everything AcademIQ knows came from one of these. Facts are never replaced by AI assumptions; conflicts are listed on each course.</p>
      <div class="panel"><div class="body scroll-x"><table><thead><tr><th>Source</th><th>From</th><th>Date</th><th>Note</th></tr></thead><tbody>
      ${s.map((x) => `<tr><td>${x.url ? `<a href="${esc(x.url)}" target="_blank" rel="noopener noreferrer">${esc(x.subject || x.id)}</a>` : esc(x.subject || x.id)}<div class="small muted">${esc(x.kind)}</div></td><td class="small">${esc(x.sender || "")}</td><td class="small num">${x.sent_at ? esc(fmtDate(x.sent_at, { day: "numeric", month: "short", year: "numeric" })) : ""}</td><td class="small muted">${esc(x.note || "")}</td></tr>`).join("")}
      </tbody></table></div></div>`;
  },
};
views.library = async () => {
  const cur = new Set(D.courses.map((c) => c.code));
  const mats = (await api("/api/materials")).filter((m) => cur.has(m.course_code));
  if (!mats.length) return `<h1>Course Material Library</h1><p class="sub">Every file AcademIQ has read for ${esc(D.term)}, with its source and what happened to it.</p><div class="panel empty">No ${esc(D.term)} slides or readings ingested yet. Share them as they arrive (email or Drive) and I'll add them here with page references.</div>`;
  const by = {};
  for (const m of mats) (by[m.course_code] ||= []).push(m);
  return `<h1>Course Material Library</h1><p class="sub">Every file AcademIQ has read, with its source email and what happened to it. Nothing is skipped silently: unreadable files and image-only slides are flagged.</p>` +
    Object.entries(by).map(([code, list]) => `<div class="panel"><header><h2>${esc(code)}</h2><p>${list.length} files · ${list.reduce((s, m) => s + (m.pages || 0), 0)} slides/pages</p></header><div class="body scroll-x"><table>
      <thead><tr><th>Session</th><th>File</th><th>Status</th><th class="r">Slides</th><th>Source</th></tr></thead><tbody>
      ${list.map((m) => `<tr><td class="num">${esc(m.session || "")}</td><td>${esc(m.title)}${m.status_note ? `<div class="small muted">${esc(m.status_note)}</div>` : ""}</td><td><span class="tag ${m.status === "extracted" ? "known" : "conflict"}">${esc(m.status)}</span></td><td class="r num">${m.pages ?? "—"}</td><td class="src">${m.source_url ? `<a href="${esc(m.source_url)}" target="_blank" rel="noopener noreferrer">${esc(m.source_subject || "")}</a>` : esc(m.source_subject || "")}<br />${esc(m.source_sender || "")}</td></tr>`).join("")}
      </tbody></table></div></div>`).join('<div class="spacer"></div>') +
    "";
};
const docView = (kind, heading, sub) => async (id) => {
  const list = await api("/api/derived");
  const codes = new Set(D.courses.map((c) => c.code));
  const docs = list.filter((d) => kind.includes(d.kind) && codes.has(d.course_code));
  if (!docs.length) return `<h1>${esc(heading)}</h1><p class="sub">${esc(sub)}</p><div class="panel empty">Nothing generated yet.</div>`;
  const cur = await api(`/api/derived/${id || docs[0].id}`);
  return `<h1>${esc(heading)}</h1><p class="sub">${esc(sub)}</p>
    <div class="row">${docs.map((d) => `<a class="chip" href="#/${location.hash.split("/")[1]}/${d.id}">${esc(d.course_code)} · ${esc(d.title)}</a>`).join("")}</div><div class="spacer"></div>
    <div class="callout info">AI-generated by ${esc(cur.generated_by)} on ${esc(cur.created_at)} from your course materials. Citations like <span class="cite">[S7·19]</span> point to the session deck and slide. Verify before relying on it.</div><div class="spacer"></div>
    <article class="panel doc"><div class="body">${md(cur.body_md)}</div></article>`;
};
views.prep = docView(["exam_kit", "questions"], "Examination Preparation", "Exam format, answer strategy, framework map and practice questions for each course.");
views.slides = docView(["exam_kit", "notes", "case_brief"], "Slide Intelligence", "Session-by-session notes built from your slides, with slide references.");
views.timetable = async () => {
  const T = await api("/api/timetable");
  const color = {}; T.courses.forEach((c, i) => (color[c.code] = `var(--c-${(i % 6) + 1})`));
  let mode = "all"; try { mode = localStorage.getItem("aq-tt") || "all"; } catch {}
  const visits = (s) => {
    if (!s || !s.dates) return "";
    const ds = s.dates.split(",");
    return `<span class="half" title="${esc(ds.map((d) => fmtDate(d, { weekday: "short", day: "numeric", month: "short" })).join(" · "))}">Visit weeks only · ${esc(ds.map((d) => fmtDate(d, { day: "numeric", month: "short" })).join(", "))}</span>`;
  };
  const cell = (day, slot) => {
    const c = T.courses.find((x) => x.slots.some((s) => s.day === day && s.start === slot));
    if (!c) return `<td><span class="tt-free">·</span></td>`;
    return `<td><a href="#/courses/${enc(c.code)}" class="tt-blk${c.enrolment !== "confirmed" ? " req" : ""}" data-half="${esc(c.half)}" style="--c:${color[c.code]};display:block;color:inherit;text-decoration:none">
      <b>${esc(c.name.length > 34 ? c.name.split(/[:(]/)[0].trim() : c.name)}</b><span class="muted">${esc(c.code)} · ${esc(c.slots.find((s) => s.day === day).room || c.room || "")}</span>
      ${c.half !== "full" ? `<span class="half">${esc(halfTag[c.half])} only</span>` : ""}${visits(c.slots.find((s) => s.day === day))}</a></td>`;
  };
  const slots = T.slots.filter((sl) => T.courses.some((c) => c.slots.some((s) => s.start === sl)));
  const exams = T.courses.filter((c) => c.hasExam);
  const fmtRange = (e) => e.end ? `${fmtDate(e.start, { day: "numeric", month: "short" })} – ${fmtDate(e.end, { day: "numeric", month: "short" })}` : fmtDate(e.start, { weekday: "short", day: "numeric", month: "short" });
  return `<h1>Timetable &amp; grading</h1>
    <p class="sub">${esc(T.term)} · 30 Nov 2026 – 26 Feb 2027 · ${T.courses.length} courses · <b>${T.credits.confirmed + T.credits.requested}</b> credits (${T.credits.confirmed} confirmed${T.credits.requested ? ` + ${T.credits.requested} requested` : ""}).
      Sit-down exams: ${exams.map((c) => `${esc(c.code)} ${esc((c.exam.kind || "").toLowerCase())}`).join(", ") || "none"}.</p>
    <div class="row" style="gap:10px;flex-wrap:wrap"><a class="chip" href="${esc(T.pdf)}" target="_blank" rel="noopener">Pre-mid &amp; post-mid timetable (PDF, 2 pages)</a></div>
    ${T.note ? `<div class="spacer"></div><div class="callout info"><b>Schedule update.</b> ${esc(T.note)}</div>` : ""}
    <div class="spacer"></div>
    <div class="panel"><header><div><h2>Weekly classes</h2><p>Click a class to open the course. "Visit weeks only" = a visiting-faculty course that meets only on the dates shown.</p></div>
      <div class="tt-toggle" role="group" aria-label="Show weeks">${[["all", "Whole term"], ["pre", "Pre-mid · to 3 Jan"], ["post", "Post-mid · from 11 Jan"]].map(([k, l]) => `<button data-tt="${k}" class="${k === mode ? "on" : ""}" aria-pressed="${k === mode}">${l}</button>`).join("")}</div></header>
      <div class="body scroll-x"><table class="tt"><thead><tr><th class="slot">Slot</th>${T.days.map((d) => `<th>${d}</th>`).join("")}</tr></thead>
      <tbody>${slots.map((sl) => `<tr><td class="slot">${sl}</td>${T.days.map((d) => cell(d, sl)).join("")}</tr>`).join("")}</tbody></table>
      <p class="src">${srcLink(T.source)}</p></div></div>
    <div class="spacer"></div>
    <h2 style="font-size:16px;margin-bottom:10px">Grading by course</h2>
    <div class="grid g3">${T.courses.map((c) => {
      const shades = [100, 70, 48, 30];
      return `<div class="panel gcard" style="--c:${color[c.code]}"><div class="body">
        <div class="small muted">${esc(c.code)} · ${c.credits} cr · ${esc(halfTag[c.half])}${c.enrolment !== "confirmed" ? ' · <span class="tag held_unknown">requested</span>' : ""}</div>
        <h2 style="margin:2px 0"><a href="#/courses/${enc(c.code)}">${esc(c.name)}</a></h2>
        <div class="small muted">${esc(c.faculty || "")}</div>
        <div class="gbar" role="img" aria-label="Grading split">${c.components.map((k, i) => `<i title="${esc(k.name)} ${k.weight}%" style="width:${k.weight}%;background:${k.isExam ? "var(--bad)" : `color-mix(in oklab, ${color[c.code]} ${shades[i % 4]}%, var(--panel))`}"></i>`).join("")}</div>
        <ul class="glist">${c.components.map((k) => `<li class="${k.isExam ? "x" : ""}"><span>${esc(k.name)}${k.status === "estimated" ? ' <span class="tag held_unknown">last year</span>' : ""}</span><span class="num">${k.weight}%</span></li>`).join("")}</ul>
        <p class="small" style="margin:10px 0 0">${esc(examWhen(c))}</p>
        <p class="src">${srcLink(c.outlineSource)}</p></div></div>`;
    }).join("")}</div>
    <div class="spacer"></div>
    <div class="panel"><header><h2>Term calendar</h2></header><div class="body cal">
      ${T.calendar.map((e) => `<div class="${e.kind === "exam" ? "cal-exam" : ""}"><b class="num">${esc(fmtRange(e))}</b><span>${esc(e.label)}</span></div>`).join("")}
    </div></div>`;
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-tt]"); if (!b) return;
  const m = b.dataset.tt; try { localStorage.setItem("aq-tt", m); } catch {}
  document.querySelectorAll("[data-tt]").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); });
  document.querySelectorAll(".tt-blk").forEach((x) => x.classList.toggle("dim", (m === "pre" && x.dataset.half === "post") || (m === "post" && x.dataset.half === "pre")));
});
// ── Class prep & deadlines (daily Gmail/Courseweb sync) ──────────────────
const KIND = { reading: "Reading", case: "Case", assignment: "Assignment", quiz: "Quiz", submission: "Submission", presentation: "Presentation", exam: "Exam", admin: "Admin", other: "To do" };
const sessTag = (b) => b.session ? `S${b.session}${b.sessionConfirmed ? "" : '<span class="muted" title="Session number estimated from the timetable; mark a class as held to correct it">?</span>'}` : "extra slot";
const relDay = (iso) => { const d = daysTo(iso); return d === 0 ? "Today" : d === 1 ? "Tomorrow" : fmtDate(iso); };
function itemRow(it) {
  const when = it.needBy ? `${relDay(it.needBy)}${it.needBy.length > 10 ? ", " + fmtTime(it.needBy) : ""}${it.sessionDateEstimated ? " (est.)" : ""}` : (it.due_text || "No date");
  return `<tr class="${it.overdue ? "late" : ""}"><td class="nowrap">${esc(when)}${it.overdue ? ' <span class="tag warn">overdue</span>' : ""}</td><td><b>${esc(it.course_code || "All")}</b></td>
    <td><span class="tag calc">${esc(KIND[it.kind] || it.kind)}</span> ${esc(it.title)}${it.session_no ? ` <span class="muted small">for S${it.session_no}</span>` : ""}
    ${it.detail ? `<div class="small muted">${esc(it.detail)}</div>` : ""}${it.component ? `<div class="small">Counts toward: ${esc(it.component)}</div>` : ""}
    <div class="src">${it.source_url ? `<a href="${esc(it.source_url)}" target="_blank" rel="noopener noreferrer">${esc(it.source_subject || "source")}</a>` : esc(it.source_subject || "")}</div></td>
    <td class="r nowrap"><button class="btn sm" data-prepdone="${it.id}">Done</button> <button class="btn sm ghost" data-prepdismiss="${it.id}" title="Not relevant">✕</button></td></tr>`;
}
function classCard(b, open) {
  const reads = b.plan ? b.plan.readings : [];
  return `<details class="panel cls" ${open ? "open" : ""}><summary><div class="cls-h"><div><span class="chip"><b>${esc(relDay(b.date))} ${esc(b.start)}</b></span> <b>${esc(b.code)}</b> ${sessTag(b)} · ${esc(b.plan ? b.plan.title : b.name)}</div>
      <div class="small muted">${esc(b.room || "")}${b.cp.weight ? ` · CP ${b.cp.weight}%` : ""}${b.items.length ? ` · ${b.items.length} item${b.items.length > 1 ? "s" : ""} from email` : ""}${b.plan && b.plan.deliverable ? ` · <b>Due: ${esc(b.plan.deliverable)}</b>` : ""}</div></div></summary>
    <div class="body">
      ${b.plan ? `${b.plan.topics ? `<p class="small">${esc(b.plan.topics)}</p>` : ""}<p class="small muted">Format: ${esc(b.plan.activity || "—")}</p>` : `<p class="muted small">No session plan for this slot.</p>`}
      ${reads.length ? `<h3>Before class</h3><ul class="checks">${reads.map((r) => `<li class="${r.optional ? "muted" : ""}"><span class="tag calc">${esc(KIND[r.kind] || r.kind)}</span> ${esc(r.title)}${r.optional ? " <span class=\"small\">(optional)</span>" : ""}${r.itemId ? ` <span class="small">· <a href="${esc(r.sourceUrl || "#")}" target="_blank" rel="noopener noreferrer">sent by email</a></span>` : ""}</li>`).join("")}</ul>` : ""}
      ${b.items.length ? `<h3>From email / Courseweb</h3><ul class="checks">${b.items.map((i) => `<li><span class="tag calc">${esc(KIND[i.kind] || i.kind)}</span> ${esc(i.title)}${i.detail ? `<div class="small muted">${esc(i.detail)}</div>` : ""}</li>`).join("")}</ul>` : ""}
      ${reads.length ? `<p class="small"><a href="#/prereads/${esc(b.date)}">Pre-read summaries for ${esc(relDay(b.date).toLowerCase())} →</a></p>` : ""}
      ${b.brief ? `<h3>Prep brief</h3><div class="doc small-doc">${md(b.brief.body_md)}</div><p class="src">AI-written by ${esc(b.brief.generated_by)}, ${esc(b.brief.created_at.slice(0, 10))}. Verify the facts against the reading.</p>` : ""}
      <h3>Scoring here</h3>
      <p class="small">${b.grading.map((g) => `${esc(g.name)} <b>${g.weight}%</b>${g.status !== "confirmed" ? ` <span class="tag estimated">${esc(g.status)}</span>` : ""}`).join(" · ")}</p>
      ${b.cp.tactics.length ? `<ul class="small">${b.cp.tactics.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}
      ${b.session && !b.sessionConfirmed ? `<p class="small muted">Session number is estimated from the timetable. <button class="btn sm ghost" data-held="${esc(b.code)}|${b.session}|${b.date}|${b.start}">This class is S${b.session} ✓</button> <button class="btn sm ghost" data-cancel="${esc(b.code)}|${b.session}|${b.date}|${b.start}">Cancelled</button></p>` : ""}
    </div></details>`;
}
views.agenda = async () => {
  const A = await api("/api/agenda");
  const ls = A.lastSync;
  const syncLine = ls ? `Last sync ${fmtDate(ls.finished_at.replace(" ", "T") + "Z")} ${fmtTime(ls.finished_at.replace(" ", "T") + "Z")}: ${A.runs.filter((r, i, a) => a.findIndex((x) => x.channel === r.channel) === i).map((r) => `${r.channel} <span class="tag ${r.status === "ok" ? "ok" : "warn"}">${esc(r.status)}</span>`).join(" ")}` : "Not synced yet";
  const today = A.classes.filter((b) => daysTo(b.at) === 0), later = A.classes.filter((b) => daysTo(b.at) > 0);
  const open = A.deadlines;
  return `<h1>Class prep &amp; deadlines</h1>
    <p class="sub">Synced every morning from your IIMC mail${A.runs.some((r) => r.channel === "courseweb" && r.status === "ok") ? " and Courseweb" : ""}: what each class needs, what's due, and how each course is graded. ${syncLine}</p>
    ${A.runs.some((r) => r.channel === "courseweb" && r.status !== "ok" && r.finished_at === (ls && ls.finished_at)) ? `<div class="callout">Courseweb was skipped in the last sync (${esc(A.runs.find((r) => r.channel === "courseweb").summary.split(". ")[0].replace(/^skipped:\s*/, ""))}). Log in to courseweb.iimcal.ac.in in Chrome and the next sync will read it.</div><div class="spacer"></div>` : ""}
    <div class="grid g2">
      <div>
        <h2 class="sec">Today</h2>${today.length ? today.map((b) => classCard(b, true)).join("") : `<div class="panel empty">No more classes today.</div>`}
        <h2 class="sec">Next 7 days</h2>${later.map((b, i) => classCard(b, i < 2)).join("") || `<div class="panel empty">Nothing scheduled.</div>`}
      </div>
      <div>
        <div class="panel"><header><h2>Open items</h2><p>${open.length} open · from email, Courseweb and outlines</p></header><div class="body scroll-x">${open.length ? `<table class="items"><tbody>${open.map(itemRow).join("")}</tbody></table>` : `<p class="muted">Nothing pending.</p>`}</div></div>
        <div class="spacer"></div>
        <div class="panel"><header><h2>Class participation weight</h2><p>Where speaking up moves your grade most</p></header><div class="body"><table><tbody>
          ${A.cp.map((x) => `<tr><td><a href="#/sessions/${enc(x.code)}">${esc(x.code)}</a><div class="small muted">${esc(x.name)}</div></td><td class="r num"><b>${x.weight ? x.weight + "%" : "—"}</b><div class="small muted">${esc(x.components || "no separate CP")}</div></td><td class="small">${x.next ? `next ${esc(relDay(x.next.date))} ${esc(x.next.start)}${x.next.session ? " · S" + x.next.session : ""}` : ""}</td></tr>`).join("")}
        </tbody></table><p class="src">Weights from the course outlines. MK-218 is last year's outline (CP is bundled with quizzes and assignments at 30%).</p></div></div>
      </div>
    </div>`;
};
// ── Pre-reads for the day: structured summary of every case/reading ──────
const BASIS = {
  full_text: ["From the full text", "ok"],
  partial_text: ["From part of the text", "estimated"],
  general_knowledge: ["Primer: assigned text not seen", "estimated"],
};
const isoDay = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const shiftDay = (iso, n) => { const d = new Date(iso + "T00:00:00"); d.setDate(d.getDate() + n); return isoDay(d); };
views.prereads = async (day) => {
  day = day || isoDay(new Date());
  const P = await api(`/api/prereads?day=${day}`);
  const nRead = P.classes.reduce((s, c) => s + c.total, 0), nSum = P.classes.reduce((s, c) => s + c.summarised, 0);
  const mins = P.classes.reduce((s, c) => s + c.readMinutes, 0);
  const nav = `<div class="row pr-nav"><a class="chip" href="#/prereads/${shiftDay(day, -1)}">← Previous day</a>
    <a class="chip ${day === isoDay(new Date()) ? "on" : ""}" href="#/prereads/${isoDay(new Date())}">Today</a>
    <a class="chip" href="#/prereads/${shiftDay(day, 1)}">Next day →</a>
    <input type="date" id="prday" value="${esc(day)}" aria-label="Pick a day" /> <button id="prprint" class="btn sm ghost">Print / save as PDF</button></div>`;
  const head = `<h1>Pre-reads · ${esc(fmtDate(day, { weekday: "long", day: "numeric", month: "long" }))}</h1>
    <p class="sub">Every case and reading for the day's classes, summarised the same way: the one-line takeaway, why it's assigned, the argument step by step, numbers to remember, critique, and what to say in class.</p>${nav}`;
  if (!P.classes.length) return head + `<div class="panel empty">No classes on this day.</div>`;
  const toc = `<div class="grid g4 tight pr-kpis">
      <div class="panel kpi"><div class="label">Classes</div><div class="value num">${P.classes.length}</div></div>
      <div class="panel kpi"><div class="label">Pre-reads</div><div class="value num">${nRead}</div><div class="hint">${nSum} summarised</div></div>
      <div class="panel kpi"><div class="label">Reading time</div><div class="value num">${mins ? "~" + mins + " min" : "—"}</div><div class="hint">originals, required only</div></div>
      <div class="panel kpi"><div class="label">Summary time</div><div class="value num">~${Math.max(5, nSum * 4)} min</div><div class="hint">to go through this page</div></div>
    </div>
    <nav class="panel pr-toc"><div class="body"><b>On this page</b><ol>${P.classes.map((c, i) => `<li><a href="javascript:void(0)" data-jump="pr-c${i}">${esc(c.start)} · ${esc(c.code)}${c.session ? " S" + c.session : ""}: ${esc(c.plan ? c.plan.title : c.name)}</a> <span class="muted small">${c.summarised}/${c.total} summarised</span></li>`).join("")}</ol></div></nav>`;
  const card = (r) => {
    const s = r.summary, b = s ? BASIS[s.basis] : null;
    return `<details class="panel pr-card" ${s ? "open" : ""}><summary><div><span class="tag calc">${esc(KIND[r.kind] || r.kind)}</span> <b>${esc(r.title)}</b>
        ${r.optional ? ' <span class="small muted">(optional)</span>' : ""}</div>
        <div class="small">${s ? `<span class="tag ${b[1]}">${esc(b[0])}</span>${s.read_minutes ? ` · original ≈ ${s.read_minutes} min` : ""}` : '<span class="tag pending">Not summarised yet</span> <span class="muted">the text hasn\'t been shared (email, Drive or Courseweb). The next sync adds it once it arrives.</span>'}</div></summary>
      ${s ? `<div class="body doc pr-body">${md(s.body_md)}<p class="src">${esc(s.generated_by)} · ${esc(s.created_at.slice(0, 10))}${s.source_ref ? " · source: " + esc(s.source_ref) : ""}. AI-written; check key facts against the original.</p></div>` : ""}</details>`;
  };
  return head + toc + P.classes.map((c, i) => `<section id="pr-c${i}" class="pr-class">
      <h2 class="sec">${esc(c.start)} · ${esc(c.code)} ${c.session ? "S" + c.session + (c.sessionConfirmed ? "" : "?") : ""} · ${esc(c.room || "")}</h2>
      <div class="pr-class-h"><b>${esc(c.plan ? c.plan.title : c.name)}</b>${c.plan && c.plan.topics ? `<div class="small muted">${esc(c.plan.topics)}</div>` : ""}
        <div class="small">${c.cp.weight ? `Class participation ${c.cp.weight}% · ` : ""}${c.plan && c.plan.deliverable ? `<b>Due: ${esc(c.plan.deliverable)}</b> · ` : ""}<a href="#/agenda">Class brief →</a></div></div>
      ${c.readings.length ? c.readings.map(card).join("") : `<div class="panel empty">No pre-reading listed for this session.${c.plan && c.plan.activity ? " Format: " + esc(c.plan.activity) + "." : ""}</div>`}
    </section>`).join("");
};
views.sessions = async (code) => {
  code = code || D.courses[0].code;
  const S = await api(`/api/sessions/${enc(code)}`);
  return `<h1>${esc(code)} · all sessions</h1><p class="sub">Every session of the term with its readings and dates. Dates marked ? are estimated from the timetable.</p>
    <div class="row">${D.courses.filter((c) => c.enrolment === "confirmed").map((c) => `<a class="chip ${c.code === code ? "on" : ""}" href="#/sessions/${enc(c.code)}">${esc(c.code)}</a>`).join("")}</div><div class="spacer"></div>
    ${S.sessions.map((b) => classCard(b, false)).join("")}`;
};
views.tutor = () => `<h1>AI Tutor</h1><p class="sub">Next phase: built from your ${esc(D.term)} slides and readings, with page references.</p><div class="panel empty">Not built yet: nothing here is generated until the materials are ingested.</div>`;

// Minimal, safe markdown: input is escaped first, then a small set of constructs is formatted.
function md(src) {
  const inline = (t) => esc(t)
    .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
    .replace(/(^|[^*])\*([^*\n]+)\*/g, "$1<i>$2</i>")
    .replace(/`([^`]+)`/g, "<code>$1</code>")
    .replace(/\[(S[0-9a-z-]+·[^\]]+)\]/g, '<span class="cite">[$1]</span>');
  const lines = src.split("\n");
  let html = "", i = 0;
  while (i < lines.length) {
    const l = lines[i];
    if (/^\s*$/.test(l)) { i++; continue; }
    let m;
    if ((m = l.match(/^(#{1,4}) (.*)/))) { const n = m[1].length; html += `<h${n + 1} class="md-h${n}">${inline(m[2])}</h${n + 1}>`; i++; continue; }
    if (/^---+$/.test(l)) { html += "<hr />"; i++; continue; }
    if (l.startsWith(">")) { let b = []; while (i < lines.length && lines[i].startsWith(">")) b.push(lines[i++].replace(/^>\s?/, "")); html += `<blockquote>${inline(b.join(" "))}</blockquote>`; continue; }
    if (l.trim().startsWith("|")) {
      const rows = []; while (i < lines.length && lines[i].trim().startsWith("|")) rows.push(lines[i++]);
      const cells = (r) => r.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const body = rows.filter((r) => !/^\s*\|?\s*:?-{2,}/.test(r));
      html += `<div class="scroll-x"><table class="md-table"><thead><tr>${cells(body[0]).map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${body.slice(1).map((r) => `<tr>${cells(r).map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
      continue;
    }
    if (/^\s*([-*]|\d+\.) /.test(l)) {
      let out = "", depth = -1; const stack = [];
      while (i < lines.length && /^\s*([-*]|\d+\.) /.test(lines[i])) {
        const mm = lines[i].match(/^(\s*)([-*]|\d+\.) (.*)/); const d = Math.floor(mm[1].length / 2); const tag = /\d/.test(mm[2]) ? "ol" : "ul";
        while (depth < d) { out += `<${tag}>`; stack.push(tag); depth++; }
        while (depth > d) { out += `</${stack.pop()}>`; depth--; }
        out += `<li>${inline(mm[3])}</li>`; i++;
      }
      while (stack.length) out += `</${stack.pop()}>`;
      html += out; continue;
    }
    let p = []; while (i < lines.length && lines[i].trim() && !/^(#|>|\||\s*[-*] |\s*\d+\. |---)/.test(lines[i])) p.push(lines[i++]);
    html += `<p>${inline(p.join(" "))}</p>`;
  }
  return html;
}

function dayBlocks(d) {
  if (!d) return '<div class="muted">No plan.</div>';
  const kinds = { learn: "Learn", recall: "Active recall", practice: "Practice", mock: "Timed mock", "final-review": "Final review", deliverable: "Deliverable" };
  return `<div class="blocks">${d.exams.map((e) => `<span class="block exam">${esc(e)} exam</span>`).join("")}${(d.deadlines || []).map((e) => `<span class="block due">Due: ${esc(e.split(" — ")[0])}</span>`).join("")}${d.blocks.map((b) => `<span class="block ${b.kind === "deliverable" ? "deliv" : ""}"><b>${esc(b.course)}</b> · ${esc(b.kind === "deliverable" ? b.label.split(":")[0].split(" — ")[0] : kinds[b.kind] || b.kind)} · <span class="num">${b.hours} h</span></span>`).join("") || (d.exams.length ? "" : '<span class="muted small">Rest</span>')}</div>`;
}

function courseDetail(c) {
  return `<div class="panel"><header><div><h2>${esc(c.code)} · ${esc(c.name)}</h2><p>${esc(c.faculty || "")}</p></div><p>${esc(c.credits)} credits</p></header><div class="body">
    <div class="grid g3">
      <div><div class="small muted">${esc(c.exam.kind || "Exam")}</div><b>${c.exam.at ? (c.exam.tba ? esc(`Week of ${fmtDate(c.exam.at, { day: "numeric", month: "long" })} – ${fmtDate(c.exam.end, { day: "numeric", month: "long" })}`) : `${esc(fmtDate(c.exam.at, { weekday: "long", day: "numeric", month: "long" }))}, ${esc(fmtTime(c.exam.at))}–${esc(fmtTime(c.exam.end))}`) : "No sit-down exam"}</b>${c.exam.at ? `<div class="small">${c.exam.mode === "open_book" ? "Open book" : c.exam.mode === "closed_book" ? "Closed book" : "Mode not announced"}${c.exam.venue ? " · " + esc(c.exam.venue) : ""}</div>` : ""}${c.exam.notes ? `<div class="small muted">${esc(c.exam.notes)}</div>` : ""}<div class="src">${srcLink(c.exam.source)}</div></div>
      <div><div class="small muted">Classes</div><b>${c.slots && c.slots.length ? esc(c.slots.map((x) => `${x.day} ${x.start}`).join(" · ")) + (c.slots.some((x) => x.dates) ? `<div class="small muted">Visit weeks only: ${esc([...new Set(c.slots.flatMap((x) => (x.dates || "").split(",").filter(Boolean)))].sort().map((d) => fmtDate(d, { day: "numeric", month: "short" })).join(", "))}</div>` : "") : "—"}</b><div class="small">${esc(halfTag[c.half] || "")}${c.room ? " · " + esc(c.room) : ""}${c.enrolment !== "confirmed" ? ' · <span class="tag held_unknown">requested</span>' : ""}</div></div>
      <div><div class="small muted">Credits</div><b>${esc(c.credits)}</b><div class="src">${srcLink(c.creditsSource)}</div></div>
      <div><div class="small muted">Evaluation scheme</div><div class="src">${srcLink(c.outlineSource)}</div></div>
    </div>
    <div class="spacer"></div>${stackBar(c)}<div class="spacer"></div>
    <div class="scroll-x"><table><thead><tr><th>Component</th><th class="r">Weight</th><th>Status</th><th>Marks</th><th>Source</th></tr></thead><tbody>
    ${c.components.map((k) => `<tr><td><b>${esc(k.name)}</b>${k.note ? `<div class="small muted">${esc(k.note)}</div>` : ""}</td><td class="r num">${pct(k.weight, 0)}</td><td><span class="tag ${esc(k.status)}">${esc(k.status)}</span></td>
      <td class="small">${k.items.map((i) => `${esc(i.name)}: ${i.obtained !== null ? `<b class="num">${i.obtained}/${i.outOf}</b>` : `<span class="tag ${esc(i.status)}">${esc(i.status.replace("_", " "))}</span>`}${i.estimatePct !== null && i.status !== "known" ? ` <span class="muted">(your estimate ${pct(i.estimatePct, 0)})</span>` : ""}`).join("<br />")}</td>
      <td class="src">${srcLink(k.source)}${k.items.filter((i) => i.source && i.source.id !== (k.source || {}).id).map((i) => "<br />" + srcLink(i.source)).join("")}</td></tr>`).join("")}
    </tbody></table></div>
    ${c.conflicts.length ? `<div class="spacer"></div>${c.conflicts.map((x) => `<div class="callout"><b>Conflict:</b> ${esc(x.topic)}. ${esc(x.resolution)}</div>`).join("")}` : ""}
    <div class="spacer"></div><div class="callout info">${esc(c.grade.note)}</div>
  </div></div>`;
}

// ── Router & events ───────────────────────────────────────────────────────
async function route() {
  renderNav();
  $("#side").classList.remove("open");
  const parts = (location.hash || "#/").split("/"); const name = parts[1] || ""; const arg = parts.slice(2).join("/");
  try {
    if (!D) await load();
    header();
    const v = views[name] || views[""];
    $("#view").innerHTML = await v(arg && decodeURIComponent(arg));
    const on = document.querySelector("[data-tt].on"); if (on && on.dataset.tt !== "all") on.click();
    $("#view").focus({ preventScroll: true });
  } catch (e) {
    $("#view").innerHTML = `<div class="callout">Couldn't load: ${esc(e.message)}</div>`;
  }
}
window.addEventListener("hashchange", route);
document.addEventListener("click", async (e) => {
  const t = e.target;
  if (t.dataset.save) {
    const id = t.dataset.save, body = {};
    for (const inp of document.querySelectorAll(`input[data-id="${id}"]`)) if (inp.value !== "") body[inp.dataset.f] = Number(inp.value);
    try { await api(`/api/items/${id}`, { method: "PUT", body: JSON.stringify(body) }); await load(); route(); } catch (err) { alert(err.message); }
  }
  if (t.dataset.prepdone || t.dataset.prepdismiss) {
    await api(`/api/prep-items/${t.dataset.prepdone || t.dataset.prepdismiss}`, { method: "PUT", body: JSON.stringify({ status: t.dataset.prepdone ? "done" : "dismissed" }) });
    route();
  }
  if (t.dataset.held || t.dataset.cancel) {
    const [course, session, date, start] = (t.dataset.held || t.dataset.cancel).split("|");
    await api("/api/session-dates", { method: "PUT", body: JSON.stringify({ course, session: Number(session), date, start, status: t.dataset.held ? "held" : "cancelled" }) });
    route();
  }
  if (t.dataset.jump) { document.getElementById(t.dataset.jump)?.scrollIntoView({ behavior: "smooth", block: "start" }); }
  if (t.id === "prprint") { document.querySelectorAll("details.pr-card").forEach((d) => (d.open = true)); window.print(); }
  if (t.id === "savehpd") { await api("/api/settings", { method: "PUT", body: JSON.stringify({ hoursPerDay: Number($("#hpd").value) }) }); await load(); route(); }
  if (t.dataset.saveprep) {
    const code = t.dataset.saveprep;
    await api(`/api/prep/${encodeURIComponent(code)}`, { method: "PUT", body: JSON.stringify({ level: Number($(`[data-prep="${CSS.escape(code)}"]`).value) / 100, difficulty: Number($(`[data-diff="${CSS.escape(code)}"]`).value) }) });
    await load(); route();
  }
});
document.addEventListener("change", (e) => { if (e.target.id === "prday" && e.target.value) location.hash = `#/prereads/${e.target.value}`; });
document.addEventListener("input", (e) => { if (e.target.dataset.prep) $(`#pv-${e.target.dataset.prep.replace(/\W/g, "_")}`).textContent = e.target.value + "%"; });
route();

// ── Exam Prep hub (per course) ───────────────────────────────────────────────
const MOCK = {
  "MK-211": {
    minutes: 90,
    papers: [
      { name: "Practice paper 1", sections: [
        { title: "Section A: application (answer any 3 of 4 · 10 marks each · 30)", items: [
          ["A premium EV scooter brand launches in Pune and Bengaluru. Set communication objectives and recommend the media approach.", "Launch, so reach > OTS [13·16]; DAGMAR objectives (awareness 50%, test-ride enquiries) [02·16; 05·6]; FCB high-involvement think/feel [02·19]; ATL/digital reach + test-ride experiential for trial [18·10]; pulsing; measure enquiries, cost per enquiry, recall [10·10]."],
          ["A mass biscuit brand is considering a top film star as endorser. Advise.", "Celebrity pros (stand-out, recall, aspiration) vs cons (vampire effect, overexposure, scandal, 'doesn't use it') [15c·2–7]; works better for low-involvement products [15c·8]; source factors [08·23]; alternative/complement: creators [15b·26–31]; recommend with safeguards."],
          ["A sunscreen brand has a small budget and a strongly seasonal category. Recommend a schedule and justify.", "Flighting: bursts in season, silence off-season, cost-efficient; wear-out risk [13·14]; pulsing not meaningful for highly seasonal products or small budgets [13·15]; continuity–reach–OTS–markets trade-off [13·21]."],
          ["A heritage hair-oil brand is losing relevance with Gen Z. Recommend an IMC approach.", "Identity must be contemporary yet durable [03·24]; ESP [04·15]; social: permission not interruption, entertain/connect [14·69–70]; nano/micro creators with the 3 Rs [15b·18]; avoid Gen Z 'promise' failures [15b·46]; packaging refresh [17·11]; measure engagement → conversions."],
        ] },
        { title: "Section B: media & OTS numerical (compulsory · 25 marks)", items: [
          ["Target universe: 40 lakh urban women aged 25–40, SEC A/B. Magazine M reaches 8 lakh of them (3 insertions, ₹2.5 lakh each). Daily D reaches 14 lakh (2 insertions, ₹4 lakh each). 3 lakh read both. Assume the same readers see every insertion. (a) Unduplicated reach (number and %). (b) Gross impressions, average OTS, GRPs. (c) Exposure distribution and effective reach (3+). (d) CPT on gross impressions and cost per thousand reached. (e) The brand is a new launch: evaluate the plan and recommend one change.",
           "(a) 8 + 14 − 3 = 19 lakh = 47.5% [13·6]. (b) Gross = 8×3 + 14×2 = 52 lakh; average OTS = 52 ÷ 19 = 2.74; GRPs = 47.5 × 2.74 = 130 (= 52 ÷ 40 × 100). (c) M only: 5 lakh × 3 · D only: 11 lakh × 2 · both: 3 lakh × 5 (check 15 + 22 + 15 = 52). Effective reach 3+ = 5 + 3 = 8 lakh = 20% [13·19]. (d) Cost ₹15.5 lakh; CPT gross = 15,50,000 ÷ 5,200 = ₹298; per thousand reached = 15,50,000 ÷ 1,900 = ₹816. (e) Launch needs reach [13·16]; 47.5% reach and 20% effective reach are far below the 70–80% benchmark [13·20]. One more D insertion (+₹4 lakh) lifts D-only readers to 3 exposures, so effective reach = 19 lakh = 47.5% and average OTS = 66 ÷ 19 = 3.47. Then widen reach with a non-duplicating medium (TV/digital) within the four-variable trade-off [13·21]."],
        ] },
        { title: "Section C: short case (compulsory · 25 marks)", items: [
          ["'Kesari Dant', a 40-year-old ayurvedic toothpaste strong in small-town Maharashtra, wants to enter metros dominated by Colgate and Dabur Red, with ₹12 crore for year 1. Urban consumers see it as a 'village brand'. Prepare its IMC plan: situation, problem, objectives, positioning, creative, mix and media, and measurement.",
           "Situation: mature, habitual, low-think [02·5, 19]. Problem: image, not product. Objectives: awareness 50%, trial 15% (SMART) [06·10]. Positioning: benefit + cultural symbol [04·29]; ESP [04·15]. Creative: vivid demonstration, dentist as credible source [08·12, 23]. Mix: TV/digital for reach (launch) [13·16]; sampling [16·11]; pack redesign + end caps (>50% decided at shelf) [17·6, 29]; bonus pack, not price-off [16·12–14]; micro-influencers [15b·34]; heritage PR [22·3]. Pulsing [13·15]. Measure: pre-test, recall, trial, sample conversion, share [10]."],
        ] },
      ] },
      { name: "Practice paper 2", sections: [
        { title: "Section A: application (answer any 3 of 4 · 10 marks each · 30)", items: [
          ["A bank wants to cross-sell health insurance to its existing savings customers. Recommend the communication approach.", "Existing customers are 5–10× more likely to buy [20·13]; RFM / CLV / Pareto targeting [20·23–27]; direct marketing and personalised email [14·34–37]; relationship marketplace [04·31]; measure response rate and cost per enquiry [10·10]."],
          ["A rival's deep price-offs are eroding your mature detergent's share. What should you do?", "Don't just match: SP doesn't build loyalty in mature markets and attracts deal-prone buyers [16·5–6]; bonus packs, loyalty, cash-back, add-on not pile-on [16·12–24]; trade schemes for shelf [16·22]; reinforcement advertising with a vivid demonstration (Tide) [18·22]; OTS-weighted media [13·17]."],
          ["Plan and evaluate an experiential programme for a paint brand.", "Live, interactive, sensory [18·6]; outcomes: trial, word of mouth, earned media [18·10]; risks: cost per contact, scale [18·19]; evaluate image and perception change, not revenue [18·20]; tie to ATL and social."],
          ["A global shampoo is bringing its international campaign to India. Advise on adaptation.", "Standardisation pros (cost, one image) and cons (PLC stage, blandness) [08·28–30]; trans-creation, not translation; colours, symbols, sachets, regulation [08·31]; local sources and media."],
        ] },
        { title: "Section B: media & OTS numerical (compulsory · 25 marks)", items: [
          ["A TV plan targets a universe of 1.2 crore. Exposure distribution: 0 times 30% · 1: 20% · 2: 15% · 3: 15% · 4: 10% · 5: 6% · 6: 4%. The plan costs ₹45.36 lakh. (a) Reach (% and number). (b) GRPs and average OTS. (c) Effective reach at 3+ (% and number). (d) Cost per thousand gross impressions. (e) The brand wants ~10% share. Using the effective-reach ladder, assess the plan and recommend.",
           "(a) 70% = 84 lakh (8,400 TVT). (b) GRPs = 1×20 + 2×15 + 3×15 + 4×10 + 5×6 + 6×4 = 189; average OTS = 189 ÷ 70 = 2.70. (c) 15 + 10 + 6 + 4 = 35% = 42 lakh. (d) Gross impressions = 189% × 1.2 crore = 226.8 lakh; CPT = 45,36,000 ÷ 22,680 = ₹200. (e) ~10% share needs 70–80% effective reach = 84–96 lakh at 3+ [13·20]; the plan delivers 42 lakh. Even a perfectly even plan needs at least 3 × 70 = 210 GRPs. Raise OTS among the 35% who see it 1–2 times (more spots in their programmes), or lower the share goal; consider pulsing [13·15, 19, 21]."],
        ] },
        { title: "Section C: short case (compulsory · 25 marks)", items: [
          ["'StrideX', a D2C sneaker brand, grew fast on Instagram mega-influencers, but its customer acquisition cost has risen 60% and repeat purchase is only 12%. Diagnose the problem and design a 12-month IMC plan with metrics.",
           "Diagnosis: reach without relevance or resonance [15b·18–21]; dependence on paid media. Plan: nano/micro creators on long-term deals (8–15% engagement) [15b·34, 39–41]; owned retention (email, WhatsApp, loyalty) using first- and zero-party data [20·7–9]; RFM + Pareto [20·23–27]; SEO to cut CAC [14·17–21; 20·9]; marathon pop-ups (experiential) [18·10]; ASCI disclosure [15b·42]. Metrics: CAC, AOV, ROI, repeat rate, CLV [15b·43; 20·25]."],
        ] },
      ] },
    ],
  },
  "EC-235": {
    minutes: 90,
    sections: [
      { title: "Answer all 4 caselets (open book, AI allowed · ~20 min each)", items: [
        ["Activist targeting: two detergent firms, one with a voluntary take-back scheme; an NGO campaign on plastics. Who gets targeted and why?", "Baron 3 markets; κ>0 → morally managed firm is the softer target; κ=0 → weaker reputation targeted; activist quality picks tougher targets; race to the top [S7·15–28]."],
        ["A paint company launches zero-VOC paint at +15%. Will differentiation work?", "Reinhardt: WTP (private health benefit), credible information (third-party label), barriers to imitation; Conrad equilibria; policy levers [S14a; S15]."],
        ["A pollution board chooses between a standard and a fee for a textile cluster with threshold damage.", "MEC steep / MCA flat → standard; permits, liability, Coase limits; firm signalling; India compliance evidence [S13·7–26]."],
        ["A fund plans to buy the top 10% ESG-rated firms. Advise.", "Rating divergence; processes vs outcomes; KLD strengths don't predict outcomes; poor ratings trigger improvement → engagement [S12; S18]."],
      ] },
    ],
  },
};

const RUBRIC = [["Concepts", 20], ["Accuracy", 15], ["Completeness", 15], ["Application", 20], ["Structure", 10], ["Examples", 10], ["Relevance", 10]];

function drill() {
  const r = (lo, hi, step = 1) => Math.round((lo + Math.random() * (hi - lo)) / step) * step;
  const f = (x, d = 2) => Number(x.toFixed(d));
  const kinds = [
    () => { // two print vehicles with insertions (the classic)
      const U = r(30, 80, 5), A = r(6, 16), B = r(4, 12), O = r(1, Math.min(A, B) - 2), na = r(2, 5), nb = r(1, 3), ca = r(2, 5, 0.5), cb = r(2, 6, 0.5);
      const net = A + B - O, gross = A * na + B * nb, ots = gross / net, grp = gross / U * 100;
      const groups = [[A - O, na], [B - O, nb], [O, na + nb]], eff = groups.filter(([, k]) => k >= 3).reduce((s, [n]) => s + n, 0);
      const cost = na * ca + nb * cb, cpt = cost * 1e5 / (gross * 100);
      return { title: "Two print vehicles", q: `Target universe ${U} lakh. Daily A reaches ${A} lakh of the target (${na} insertions at ₹${ca} lakh each); magazine B reaches ${B} lakh (${nb} insertion${nb > 1 ? "s" : ""} at ₹${cb} lakh each); ${O} lakh read both. Assume the same readers see every insertion.`,
        parts: [
          { label: "Unduplicated reach (%)", ans: net / U * 100, unit: "%", sol: `(${A} + ${B} − ${O}) ÷ ${U} × 100 = ${f(net / U * 100, 1)}%  [13·6]` },
          { label: "Average OTS", ans: ots, unit: "", sol: `gross ${A}×${na} + ${B}×${nb} = ${gross} lakh ÷ net reach ${net} lakh = ${f(ots)}  [13·11]` },
          { label: "GRPs", ans: grp, unit: "", sol: `${gross} ÷ ${U} × 100 = ${f(grp, 1)} (= reach % × avg OTS)` },
          { label: "Effective reach 3+ (%)", ans: eff / U * 100, unit: "%", sol: `A only ${A - O} lakh × ${na}, B only ${B - O} lakh × ${nb}, both ${O} lakh × ${na + nb} → groups with ≥ 3 exposures = ${eff} lakh = ${f(eff / U * 100, 1)}%  [13·19–20]` },
          { label: "CPT on gross impressions (₹)", ans: cpt, unit: "₹", sol: `cost ₹${f(cost, 2)} lakh ÷ (${gross} lakh ÷ 1,000) = ₹${f(cpt, 1)}  [10·10]` },
        ] };
    },
    () => { // TV exposure distribution
      let left = 100 - r(15, 35); const p = []; for (let k = 1; k <= 5; k++) { const v = k === 5 ? left : Math.min(left, r(3, 22)); p.push(v); left -= v; }
      const R = p.reduce((a, b) => a + b, 0), G = p.reduce((a, v, i) => a + v * (i + 1), 0), E = p[2] + p[3] + p[4], U = r(50, 200, 10);
      return { title: "TV exposure distribution", q: `Universe ${U} lakh. Share of the target exposed exactly 1, 2, 3, 4, 5 times: ${p.join("%, ")}% (rest: 0 times).`,
        parts: [
          { label: "Reach (%)", ans: R, unit: "%", sol: `sum of 1+ = ${R}%  (${f(R * U / 100, 1)} lakh)` },
          { label: "GRPs", ans: G, unit: "", sol: `Σ k × %: ${p.map((v, i) => `${i + 1}×${v}`).join(" + ")} = ${G}` },
          { label: "Average OTS", ans: G / R, unit: "", sol: `${G} ÷ ${R} = ${f(G / R)}` },
          { label: "Effective reach 3+ (%)", ans: E, unit: "%", sol: `${p[2]} + ${p[3]} + ${p[4]} = ${E}%, vs 70–80% needed for ~10% share [13·20]` },
        ] };
    },
    () => { // three vehicles
      const A = r(25, 45), B = r(15, 35), C = r(10, 25), AB = r(4, 10), AC = r(3, 8), BC = r(2, 7), ABC = r(1, Math.min(AB, AC, BC) - 1);
      const net = A + B + C - AB - AC - BC + ABC;
      return { title: "Three vehicles", q: `Reach: A ${A}%, B ${B}%, C ${C}%. Overlaps: A∩B ${AB}%, A∩C ${AC}%, B∩C ${BC}%, all three ${ABC}%.`,
        parts: [{ label: "Net reach (%)", ans: net, unit: "%", sol: `${A} + ${B} + ${C} − ${AB} − ${AC} − ${BC} + ${ABC} = ${net}%` }] };
    },
    () => { // circulation → readership → CPT
      const circ = r(2, 12, 0.5), rpc = r(2, 4.5, 0.1), tg = r(20, 60, 5), cost = r(1, 6, 0.25);
      const tr = circ * rpc * tg / 100, cpt = cost * 1e5 / (tr * 100);
      return { title: "Circulation to target CPT", q: `A daily sells ${circ} lakh copies (ABC) with ${rpc.toFixed(1)} readers per copy (IRS); ${tg}% of readers are in your target. One ad costs ₹${cost} lakh.`,
        parts: [
          { label: "Target readers (lakh)", ans: tr, unit: "lakh", sol: `${circ} × ${rpc.toFixed(1)} × ${tg}% = ${f(tr)} lakh  [13·4, 23]` },
          { label: "Target CPT (₹)", ans: cpt, unit: "₹", sol: `₹${cost} lakh ÷ (${f(tr)} lakh ÷ 1,000) = ₹${f(cpt, 1)}` },
        ] };
    },
    () => { // ladder backwards
      const H = r(40, 150, 10), eff = r(70, 80, 5), cpt = r(150, 400, 25);
      const people = H * eff / 100, grp = 3 * eff, cost = 3 * people * 1e5 / 1000 * cpt / 1e5;
      return { title: "Effective-reach ladder", q: `~10% share target in a ${H}-lakh-household universe. Plan for ${eff}% effective reach at Krugman's 3 exposures; media costs ₹${cpt} per thousand gross impressions.`,
        parts: [
          { label: "Households to reach 3+ (lakh)", ans: people, unit: "lakh", sol: `${H} × ${eff}% = ${f(people, 1)} lakh  [13·20]` },
          { label: "Minimum GRPs", ans: grp, unit: "", sol: `3 × ${eff} = ${grp} (a floor: real plans need more)  [13·19]` },
          { label: "Minimum cost (₹ lakh)", ans: cost, unit: "₹ lakh", sol: `3 × ${f(people, 1)} lakh impressions ÷ 1,000 × ₹${cpt} = ₹${f(cost, 2)} lakh` },
        ] };
    },
  ];
  return kinds[Math.floor(Math.random() * kinds.length)]();
}

let CARD = null, SHOW = false, DRILL = null, DRILLSTAT = { n: 0, right: 0 }, MOCKRUN = null;

views.exam = async (arg) => {
  const [code = "MK-211", tab = "overview"] = (arg || "MK-211").split("/");
  const c = D.courses.find((x) => x.code === code);
  if (!c) return `<div class="callout">Unknown course.</div>`;
  const tabs = [["overview", "Overview"], ...(code === "MK-211" ? [["learn", "Learn"], ["revise", "Revise"], ["flashcards", "Flashcards"], ["drills", "Numerical drills"]] : []), ["notes", code === "MK-211" ? "Guides" : "Notes"], ["mock", "Timed mock"]];
  const head = `<h1>${esc(code)} · ${esc(c.name)}: Exam Prep</h1>
    <p class="sub">${c.exam.mode === "closed_book" ? "Closed book: everything here is built for recall." : "Open book with AI allowed: built for speed in choosing and applying frameworks."} End-term ${esc(fmtDate(c.exam.at, { weekday: "long", day: "numeric", month: "long" }))}, ${esc(fmtTime(c.exam.at))}${c.exam.notes ? ` · ${esc(c.exam.notes)}` : ""}.</p>
    <nav class="tabs">${tabs.map(([k, l]) => `<a href="#/exam/${esc(code)}/${k}" class="${k === tab ? "on" : ""}">${esc(l)}</a>`).join("")}</nav><div class="spacer"></div>`;
  const docs = (await api("/api/derived")).filter((d) => d.course_code === code);
  if (tab === "notes") {
    const list = docs.filter((d) => !["flashcards", "learn_guide", "lastnight"].includes(d.kind));
    if (!list.length) return head + `<div class="panel empty">No notes yet.</div>`;
    const order = ["numericals", "case_brief", "exam_kit"];
    list.sort((x, y) => (order.indexOf(x.kind) + 9) % 9 - (order.indexOf(y.kind) + 9) % 9);
    const pick = list.find((d) => String(d.id) === arg.split("/")[2]) || list[0];
    const doc = await api(`/api/derived/${pick.id}`);
    return head + `<div class="row">${list.map((d) => `<a class="chip ${d.id === pick.id ? "on" : ""}" href="#/exam/${esc(code)}/notes/${d.id}">${esc(d.title)}</a>`).join("")}</div><div class="spacer"></div>
      <div class="callout info">AI-generated by ${esc(doc.generated_by)} from your slides; citations point to the deck and slide. Verify anything important.</div><div class="spacer"></div><article class="panel doc"><div class="body">${md(doc.body_md)}</div></article>`;
  }
  if (tab === "learn") return head + (await learnView(code, arg.split("/")[2]));
  if (tab === "revise") return head + (await reviseView(code, docs));
  if (tab === "flashcards") {
    const s = await api(`/api/prep/${code}/flashcards`);
    if (!CARD || !s.due.includes(CARD)) { CARD = s.due[Math.floor(Math.random() * s.due.length)] ?? null; SHOW = false; }
    const card = s.cards.find((x) => x.idx === CARD);
    return head + `<div class="grid g4">
        <div class="panel kpi"><div class="label">Mastered</div><div class="value num">${Math.round(s.mastery * 100)}%</div><div class="hint">cards in box 4–5</div></div>
        <div class="panel kpi"><div class="label">Seen</div><div class="value num">${Math.round(s.seen * 100)}%</div><div class="hint">of ${s.cards.length} cards</div></div>
        <div class="panel kpi"><div class="label">Due now</div><div class="value num">${s.due.length}</div><div class="hint">spaced repetition</div></div>
        <div class="panel kpi"><div class="label">Prep level</div><div class="value num">${Math.round(s.derivedPrep * 100)}%</div><div class="hint">feeds your study plan</div></div>
      </div><div class="spacer"></div>
      ${card ? `<div class="panel flash"><div class="body">
        <div class="small muted">${esc(card.t)} · box ${card.box} · source [${esc(card.c)}]</div>
        <div class="fq">${esc(card.q)}</div>
        ${SHOW ? `<div class="fa">${esc(card.a)}</div><div class="row"><button data-grade="again">Again (forgot)</button><button data-grade="good" class="primary">Good</button><button data-grade="easy">Easy</button></div>`
               : `<button class="primary" id="reveal">Show answer (try to recall first)</button>`}
      </div></div>` : `<div class="panel empty">Nothing due right now. Come back later or take the mock. Mastered ${Math.round(s.mastery * 100)}%.</div>`}
      <div class="spacer"></div>
      <div class="panel"><header><h2>Weakest topics first</h2><p>by share mastered, then lapses</p></header><div class="body scroll-x"><table><thead><tr><th>Topic</th><th class="r">Cards</th><th class="r">Mastered</th><th class="r">Forgotten</th></tr></thead><tbody>
      ${s.topics.map((t) => `<tr><td>${esc(t.topic)}</td><td class="r num">${t.cards}</td><td class="r num">${t.mastered}</td><td class="r num">${t.lapses}</td></tr>`).join("")}</tbody></table></div></div>`;
  }
  if (tab === "drills") {
    DRILL ||= drill();
    return head + `<div class="panel"><header><div><h2>Media & OTS drill · ${esc(DRILL.title)}</h2><p>${DRILLSTAT.right}/${DRILLSTAT.n} parts correct this session · practice numbers, slide formulas · ±1% tolerance</p></div></header><div class="body">
      <p class="fq">${esc(DRILL.q)}</p>
      <table><tbody>${DRILL.parts.map((pt, i) => `<tr><td>${esc(pt.label)}</td><td><input type="number" step="any" id="dans${i}" style="width:140px" /> <span class="muted small">${esc(pt.unit)}</span></td><td id="dres${i}" class="small"></td></tr>`).join("")}</tbody></table>
      <div class="row"><button class="primary" id="dcheck">Check all</button><button id="dnext">New problem</button></div>
      <p class="small muted">Work it on paper first, exactly as in the exam, then type your answers.</p></div></div>
      <div class="spacer"></div><div class="callout info">Net reach = A + B − both · gross impressions = Σ audience × insertions · <b>average OTS = gross ÷ net reach</b> · GRP = reach % × avg OTS · effective reach = % exposed 3+ times · CPT = cost ÷ (impressions ÷ 1,000). Worked method: Notes → "IMC media & OTS numericals".</div>`;
  }
  if (tab === "mock") {
    const papers = MOCK[code].papers || [MOCK[code]];
    const m = { minutes: MOCK[code].minutes, ...(papers[MOCKRUN?.code === code ? MOCKRUN.paper : 0]) };
    const att = await api(`/api/prep/${code}/attempts`);
    if (!MOCKRUN || MOCKRUN.code !== code) {
      return head + `<div class="panel"><div class="body"><p>A ${m.minutes}-minute paper in exam conditions${code === "MK-211" ? ": closed book, calculator only" : ""}. Write your answers on paper. Afterwards you'll see model answer outlines and score yourself on a disclosed rubric; the score updates your preparation level.</p>
        <p class="small muted">Practice paper written from your slides. It is not a prediction of the real paper.</p>${papers.map((pp, i) => `<button class="${i ? "" : "primary"}" id="mockstart" data-code="${esc(code)}" data-paper="${i}">Start ${esc(pp.name || "mock")} (${m.minutes} min${code === "MK-211" ? ", 80 marks" : ""})</button>`).join(" ")}</div></div>
        ${att.length ? `<div class="spacer"></div><div class="panel"><header><h2>Past attempts</h2></header><div class="body"><table><thead><tr><th>Date</th><th>Kind</th><th class="r">Minutes</th><th class="r">Score</th></tr></thead><tbody>${att.map((a) => `<tr><td class="num">${esc(a.started_at.slice(0, 16).replace("T", " "))}</td><td>${esc(a.kind)}</td><td class="r num">${a.minutes ?? "—"}</td><td class="r num">${a.score_pct == null ? "—" : a.score_pct.toFixed(0) + "%"}</td></tr>`).join("")}</tbody></table></div></div>` : ""}`;
    }
    const done = MOCKRUN.finished;
    return head + `<div class="panel"><header><h2>${done ? "Model answer outlines and self-scoring" : `Time left <span class="num" id="mclock"></span>`}</h2><p>${done ? "" : `<button id="mockend">I'm done</button>`}</p></header><div class="body">
      ${m.sections.map((sec) => `<h3 class="md-h2">${esc(sec.title)}</h3><ol>${sec.items.map(([q, a]) => `<li><p>${esc(q)}</p>${done ? `<blockquote class="small">${esc(a)}</blockquote>` : ""}</li>`).join("")}</ol>`).join("")}
      ${done ? `<h3 class="md-h2">Score yourself (disclosed rubric)</h3><table>${RUBRIC.map(([k, w]) => `<tr><td>${esc(k)} <span class="muted small">(${w}%)</span></td><td><input type="range" min="0" max="100" step="5" value="50" data-rub="${w}" /></td></tr>`).join("")}</table>
        <div class="row"><span>Weighted score: <b class="num" id="rubscore">50%</b></span><button class="primary" id="mocksave">Save attempt</button></div>` : ""}
    </div></div>`;
  }
  // overview
  const fl = code === "MK-211" ? await api(`/api/prep/${code}/flashcards`) : null;
  const days = D.plan.filter((d) => d.blocks.some((b) => b.course === code) || d.exams.includes(code));
  return head + `<div class="grid g4">
      <div class="panel kpi"><div class="label">End-term weight</div><div class="value num">${pct(c.standing.endTermWeight, 0)}</div><div class="hint">of the course</div></div>
      <div class="panel kpi"><div class="label">Preparation</div><div class="value num">${Math.round(c.prep.level * 100)}%</div><div class="hint">${fl ? `flashcards ${Math.round(fl.mastery * 100)}% mastered` : "set in Progress Tracker or via mock"}</div></div>
      <div class="panel kpi"><div class="label">CGPA per grade step</div><div class="value num">±${(D.cgpa.stepPerGrade?.[code] ?? 0).toFixed(2)}</div><div class="hint">e.g. B → B+ in this course</div></div>
      <div class="panel kpi"><div class="label">Study hours planned</div><div class="value num">${days.reduce((s, d) => s + d.blocks.filter((b) => b.course === code).reduce((a, b) => a + b.hours, 0), 0).toFixed(1)} h</div><div class="hint">until the exam</div></div>
    </div><div class="spacer"></div>
    <div class="panel"><header><h2>How to use the days left</h2></header><div class="body">${code === "MK-211" ? `
      <p><b>Paper (per you):</b> 90 min · 80 marks · application questions + <b>one media/OTS numerical</b> + <b>one short case</b>; no hardcore theory.</p>
      <ol><li><b>Today–22 Nov (alongside ECS), 45 min a day:</b> Notes → "Media & OTS numericals": learn the formula sheet and redo W1–W2 on paper; then 3 drills a day until every part is ✓.</li>
      <li><b>Learn tab, 2–3 topics a day:</b> read each topic, try its quick check, and rate your confidence honestly; the Revise tab then tells you what to go back to.</li>
      <li><b>Flashcards, 20 min a day:</b> frameworks are your vocabulary for application answers; "Again" cards return within minutes.</li>
      <li><b>24 Nov morning:</b> Notes → "Application & short case": learn the Name → Diagnose → Decide → Execute → Measure formula, then write Cases A and E in 25 minutes each.</li>
      <li><b>24 Nov afternoon:</b> Timed mock, Practice paper 1 (90 min, numerical first). Score it, then fix weak topics.</li>
      <li><b>24 Nov evening:</b> Practice paper 2's numerical + case only (50 min); final flashcard pass; re-read the formula sheet and the "traps" list. Sleep.</li></ol>`
      : `<ol><li>Read Notes §0–1 (format and framework map) first.</li><li>Practise the 4 caselets in the timed mock with your notes open.</li><li>Skim readings with AI help: they're examinable.</li></ol>`}</div></div>
    <div class="spacer"></div><div class="panel"><header><h2>Planned sessions</h2></header><div class="body">${days.map((d) => `<div class="plan-day"><div class="d">${esc(fmtDate(d.date))}</div><div>${dayBlocks({ ...d, blocks: d.blocks.filter((b) => b.course === code) })}</div></div>`).join("") || '<span class="muted">No sessions planned.</span>'}</div></div>`;
};

document.addEventListener("click", async (e) => {
  const t = e.target, code = (location.hash.split("/")[2] || "MK-211");
  if (t.id === "reveal") { SHOW = true; route(); }
  if (t.dataset.grade) { await api(`/api/prep/${code}/review`, { method: "POST", body: JSON.stringify({ idx: CARD, grade: t.dataset.grade }) }); CARD = null; SHOW = false; await load(); route(); }
  if (t.id === "dcheck") {
    let right = 0;
    DRILL.parts.forEach((pt, i) => {
      const raw = $(`#dans${i}`).value, v = Number(raw);
      const ok = raw !== "" && Math.abs(v - pt.ans) <= Math.max(0.01 * Math.abs(pt.ans), 0.02);
      right += ok;
      $(`#dres${i}`).innerHTML = `${ok ? '<span class="tag ok">✓</span>' : `<span class="tag warn">≈ ${pt.ans.toFixed(2)}</span>`} ${esc(pt.sol)}`;
    });
    DRILLSTAT.n += DRILL.parts.length; DRILLSTAT.right += right;
    api(`/api/prep/${code}/attempts`, { method: "POST", body: JSON.stringify({ kind: "numerical", startedAt: new Date().toISOString(), scorePct: (right / DRILL.parts.length) * 100, detail: DRILL.title }) });
  }
  if (t.id === "dnext") { DRILL = drill(); route(); }
  if (t.id === "mockstart") { MOCKRUN = { code: t.dataset.code, paper: Number(t.dataset.paper || 0), start: Date.now(), finished: false }; route(); tick(); }
  if (t.id === "mockend") { MOCKRUN.finished = true; MOCKRUN.minutes = (Date.now() - MOCKRUN.start) / 60000; route(); }
  if (t.id === "mocksave") {
    await api(`/api/prep/${code}/attempts`, { method: "POST", body: JSON.stringify({ kind: "mock", startedAt: new Date(MOCKRUN.start).toISOString(), minutes: Math.round(MOCKRUN.minutes), scorePct: rubScore(), detail: (MOCK[code].papers || [{}])[MOCKRUN.paper]?.name }) });
    MOCKRUN = null; await load(); route();
  }
});
document.addEventListener("change", (e) => { if (e.target.id === "prday" && e.target.value) location.hash = `#/prereads/${e.target.value}`; });
document.addEventListener("input", (e) => { if (e.target.dataset.rub) $("#rubscore").textContent = rubScore().toFixed(0) + "%"; });
function rubScore() { let s = 0; for (const el of document.querySelectorAll("[data-rub]")) s += (Number(el.value) * Number(el.dataset.rub)) / 100; return s; }
function tick() {
  if (!MOCKRUN || MOCKRUN.finished) return;
  const left = MOCK[MOCKRUN.code].minutes * 60 - (Date.now() - MOCKRUN.start) / 1000;
  const el = $("#mclock"); if (el) el.textContent = left <= 0 ? "time's up" : `${Math.floor(left / 60)}:${String(Math.floor(left % 60)).padStart(2, "0")}`;
  setTimeout(tick, 1000);
}

// ── CGPA Intelligence ────────────────────────────────────────────────────────
function cgpaView() {
  const g = D.cgpa;
  if (g.status !== "ok") return `<h1>CGPA Intelligence</h1><div class="callout">${esc(g.note)}</div>`;
  const [a, b] = g.pending, m = g.matrix;
  const heat = (v) => { const t = Math.max(0, Math.min(1, (v - g.afterPending.min) / (g.afterPending.max - g.afterPending.min || 1))); return `background:color-mix(in srgb, var(--accent) ${Math.round(t * 55)}%, transparent)`; };
  const last = g.terms.filter((t) => t.officialCgpa != null).at(-1);
  return `<h1>CGPA Intelligence</h1>
  <p class="sub">On IIM Calcutta's 9-point scale (A+ 9 · A 8 · A− 7 · B+ 6 · B 5 · B− 4 · C+ 3 · F 0; pass/fail courses don't count). Credit-weighted: Σ(points × credits) ÷ Σ credits.</p>
  <section class="grid g4">
    <div class="panel kpi"><div class="label">Official CGPA</div><div class="value num">${last ? last.officialCgpa.toFixed(2) : "—"}</div><div class="hint">after ${esc(last?.term || "")} · <span class="tag ok">matches our calculation</span></div></div>
    <div class="panel kpi"><div class="label">All graded courses</div><div class="value num">${g.current.toFixed(2)}</div><div class="hint">${g.completedCredits} credits, incl. 4 AY 2025-26 courses in AMS "Term V"</div></div>
    <div class="panel kpi"><div class="label">Expected after this term</div><div class="value num">${g.expected ? g.expected.cgpa.toFixed(2) : "—"}</div><div class="hint">likely ${g.expected ? g.expected.cgpaRange.map((v) => v.toFixed(2)).join("–") : ""} · 5 courses pending</div></div>
    <div class="panel kpi"><div class="label">Each grade step</div><div class="value num">±${(g.stepPerGrade[a?.code] ?? 0).toFixed(2)}</div><div class="hint">CGPA per letter step in any 3-credit course this term</div></div>
  </section><div class="spacer"></div>
  ${g.expected ? `<div class="panel"><header><div><h2>Expected grades this term</h2><p>estimates from Courseweb marks, class ranks and your grade history; not official</p></div></header><div class="body scroll-x"><table><thead><tr><th>Course</th><th class="r">Credits</th><th>Expected</th><th>Range</th><th>Why</th></tr></thead><tbody>
    ${g.expected.courses.map((x) => `<tr><td>${esc(x.code)} · ${esc(x.name)}</td><td class="r num">${x.credits}</td><td><b>${esc(x.grade)}</b></td><td>${esc(x.range.join(" – "))}</td><td class="small">${esc(x.why)}</td></tr>`).join("")}
    <tr><td><b>This term</b></td><td class="r num">${g.expected.courses.reduce((s, x) => s + x.credits, 0)}</td><td><b>GPA ${g.expected.termGpa.toFixed(2)}</b></td><td>${g.expected.termGpaRange.map((v) => v.toFixed(2)).join(" – ")}</td><td class="small">CGPA after this term ≈ <b>${g.expected.cgpa.toFixed(2)}</b> (range ${g.expected.cgpaRange.map((v) => v.toFixed(2)).join(" – ")})</td></tr>
    </tbody></table>
    <details class="small"><summary>How your marks have mapped to grades (Courseweb)</summary><table>${g.calibration.map((r) => `<tr><td>${esc(r[0])}</td><td>${esc(r[1])}</td><td><b>${esc(r[2])}</b></td></tr>`).join("")}</table><p class="src">Relative grading has been lenient for you: even bottom-20% ranks earned B; only the bottom ~3% fell to B−/C+. Mid-pack or better has earned B+.</p></details></div></div><div class="spacer"></div>` : ""}
  ${m ? `<div class="panel"><header><div><h2>CGPA after this term, by your two end-term grades</h2><p>rows ${esc(m.rows)} (ECS) · columns ${esc(m.cols)} (IMC) · other courses held at expected: ${Object.entries(m.heldAt).map(([k, v]) => `${esc(k)} ${esc(v)}`).join(", ")}</p></div></header><div class="body scroll-x"><table class="matrix"><thead><tr><th></th>${m.letters.map((l) => `<th class="r">${esc(l)}</th>`).join("")}</tr></thead><tbody>
    ${m.cells.map((row, i) => `<tr><th>${esc(m.letters[i])}</th>${row.map((v) => `<td class="r num" style="${heat(v)}">${v.toFixed(2)}</td>`).join("")}</tr>`).join("")}</tbody></table>
    <p class="src">Two B+ grades → ${m.cells[3][3].toFixed(2)}; ECS B + IMC B+ (expected) → ${m.cells[4][3].toFixed(2)}; two A− → ${m.cells[2][2].toFixed(2)}.</p></div></div><div class="spacer"></div>` : ""}
  <section class="grid g2">
    <div class="panel"><header><h2>What each target needs</h2><p>average across all ${g.pending.length} pending courses</p></header><div class="body"><table><thead><tr><th>CGPA after this term</th><th class="r">Average grade points</th><th>Meaning</th></tr></thead><tbody>
      ${g.targets.map((t) => `<tr><td class="num">${t.target.toFixed(2)}</td><td class="r num">${t.avgPoints == null ? "—" : t.avgPoints.toFixed(2)}</td><td>${t.feasible ? (t.avgPoints <= 0 ? "already secured" : `average ≈ ${esc(t.atLeast)} or better`) : '<span class="muted">not reachable this term</span>'}</td></tr>`).join("")}
    </tbody></table><p class="src">Average letter needed across the 5 pending courses (15 credits).</p></div></div>
    ${g.credits ? `<div class="panel"><header><h2>Year-2 credit requirements</h2><p>from the rules image you shared</p></header><div class="body"><table><tbody>
      <tr><td>Term IV (incl. IDT)</td><td class="r num">${g.credits.termIV}</td><td><span class="tag ok">graded</span></td></tr>
      <tr><td>AMS "Term V" block (AY 2025-26 courses)</td><td class="r num">${g.credits.termV}</td><td><span class="tag ok">graded</span></td></tr>
      <tr><td>This term (5 courses)</td><td class="r num">${g.credits.current}</td><td><span class="tag pending">pending</span></td></tr>
      <tr><td><b>Year 2 total</b> (min ${g.credits.rules.year2Min}, max ${g.credits.rules.year2Max})</td><td class="r num"><b>${g.credits.year2}</b></td><td>${g.credits.short ? `<span class="tag warn">${g.credits.short} short of the minimum</span>` : '<span class="tag ok">minimum met</span>'}</td></tr>
    </tbody></table><p class="src">${esc(g.credits.assumption)} How the AY 2025-26 courses count toward Year 2 depends on your registration history; confirm with the Programme Office. Term papers don't count toward minimums. If you go on STEP, you need ≥ ${g.credits.rules.stepMinIVplusVI} credits in Terms IV + VI combined.</p></div></div>` : ""}
  </section><div class="spacer"></div>
  <div class="panel"><header><h2>Term by term</h2><p>every number from your grade sheet / AMS page</p></header><div class="body scroll-x"><table><thead><tr><th>Term</th><th class="r">Credits</th><th class="r">GPA</th><th class="r">CGPA</th><th>Official</th><th>Courses</th></tr></thead><tbody>
    ${g.terms.map((t) => `<tr><td>${esc(t.term)}</td><td class="r num">${t.credits}</td><td class="r num">${t.gpa.toFixed(2)}</td><td class="r num">${t.cgpa.toFixed(2)}</td><td>${t.officialGpa != null ? `${t.officialGpa.toFixed(2)} / ${t.officialCgpa.toFixed(2)} ${t.matches ? '<span class="tag ok">✓</span>' : '<span class="tag warn">differs</span>'}` : '<span class="muted small">AY 2025-26 courses · matched on Courseweb</span>'}</td>
      <td class="small">${t.courses.map((c) => `<span title="${esc(c.title)} · ${c.credits} cr · source ${esc(c.source_id)}">${esc(/^T\d/.test(c.course_code) ? c.title.replace(/^Term [IV]+ /, "") : c.course_code)} <b>${esc(c.grade)}</b></span>`).join(" · ")}</td></tr>`).join("")}
    </tbody></table>
    <p class="src">Pass/fail (no grade points): ${g.passFail.map((p) => esc(p[2])).join(", ")}.</p></div></div>
  <div class="spacer"></div>${g.caveats.map((c) => `<div class="callout">${esc(c)}</div>`).join('<div class="spacer"></div>')}`;
}

// ── CGPA Maximizer ───────────────────────────────────────────────────────────
views.maximize = async () => {
  const m = await api("/api/maximize");
  if (m.status !== "ok") return `<h1>CGPA Maximizer</h1><div class="callout">Load your grades first (CGPA Intelligence).</div>`;
  const left = (h) => h == null ? "" : h < 0 ? "passed" : h < 48 ? `${Math.round(h)} h left` : `${Math.round(h / 24)} days left`;
  const tag = { verify: '<span class="tag warn">verify now</span>', open: '<span class="tag pending">open</span>', passed: '<span class="tag">deadline passed</span>', info: '<span class="tag">info</span>' };
  const vi = m.termVi, gpas = Object.keys(vi[0].byGpa);
  const bar = (p) => `<div class="pbar"><span style="width:${100 - p.median}%"></span></div>`;
  return `<h1>CGPA Maximizer</h1>
  <p class="sub">Where your next hour moves your CGPA most, based on what is still open, how you have actually scored by assessment type, and the credit maths. Sources: ${esc(m.source)}.</p>
  <section class="grid g4">
    <div class="panel kpi"><div class="label">CGPA now</div><div class="value num">${m.current.toFixed(2)}</div><div class="hint">all graded courses</div></div>
    <div class="panel kpi"><div class="label">Expected after this term</div><div class="value num">${m.expected.cgpa.toFixed(2)}</div><div class="hint">range ${m.expected.cgpaRange.map((v) => v.toFixed(2)).join("–")}</div></div>
    <div class="panel kpi"><div class="label">One grade step, any course now</div><div class="value num">+${m.step.toFixed(3)}</div><div class="hint">e.g. B → B+ in a 3-credit course</div></div>
    <div class="panel kpi"><div class="label">+1 grade point across Term VI</div><div class="value num">+${(vi.find((x) => x.credits === 15).byGpa["6"] - vi.find((x) => x.credits === 15).byGpa["5"]).toFixed(2)}</div><div class="hint">15 credits at B+ instead of B</div></div>
  </section><div class="spacer"></div>

  <div class="panel"><header><div><h2>1 · Do these, in this order</h2><p>open weight × how soon it's due; each grade step anywhere is worth ${m.step.toFixed(3)} CGPA</p></div></header><div class="body">
    ${m.items.map((it, i) => `<div class="act ${it.status}"><div class="act-h"><span class="num muted">${i + 1}</span><b>${esc(it.course)} · ${esc(it.item)}</b> ${tag[it.status] || ""} ${it.weight ? `<span class="chip">${it.weight}% of course</span>` : ""}<span class="muted small">${esc(it.dueText)}${it.hoursLeft != null ? " · " + esc(left(it.hoursLeft)) : ""}</span></div>
      <ul>${it.actions.map((a) => `<li>${esc(a)}</li>`).join("")}</ul>${it.weightNote ? `<p class="src">${esc(it.weightNote)}</p>` : ""}<p class="src">Source: ${esc(it.source)}</p></div>`).join("")}
  </div></div><div class="spacer"></div>

  <section class="grid g2">
    <div class="panel"><header><div><h2>2 · How you actually score</h2><p>median position in class by assessment type (Courseweb ranks); longer bar = closer to the top</p></div></header><div class="body">
      <table><tbody>${m.profile.map((p) => `<tr><td>${esc(p.label)}<div class="small muted">${p.n} graded · best top ${p.best}% · worst bottom ${100 - p.worst}%</div></td><td style="width:45%">${bar(p)}</td><td class="r num">top ${p.median}%</td></tr>`).join("")}</tbody></table>
      <details class="small"><summary>Every component used</summary><p>${m.profile.map((p) => `<b>${esc(p.label)}:</b> ${p.items.map(esc).join(" · ")}`).join("<br>")}</p></details>
    </div></div>
    <div class="panel"><header><h2>3 · What that means</h2></header><div class="body"><ol>
      <li><b>Exams are your weakest format</b> (median bottom quarter). In Term VI they carry 60% of Talent Management and 40% of Indian Business History (both 4–8 Jan) and 35% of Real Estate (22–26 Feb). Start timed practice for those early; the other three courses have no sit-down exam.</li>
      <li><b>Class tests are your strongest.</b> Short, focused recall works for you, so drill flashcards and numericals in short bursts rather than long reading sessions.</li>
      <li><b>Individual assignments swing from top 10% to bottom 15%.</b> When you invest, you score near the top. Never submit a minimum-effort version: start early and write to the rubric headings.</li>
      <li><b>Participation is consistently low</b> (one 0/20). It's 5–20% of most courses and the cheapest marks there are: one prepared point per class, early in the term.</li>
    </ol></div></div>
  </section><div class="spacer"></div>

  <div class="panel"><header><div><h2>4 · Term VI is the biggest lever left</h2><p>final CGPA by Term VI credits × Term VI GPA, starting from the expected position after this term</p></div></header><div class="body scroll-x">
    <table><thead><tr><th>Term VI credits</th>${gpas.map((g) => `<th class="r">GPA ${g} (${({ 4: "B−", 5: "B", 6: "B+", 7: "A−" })[g]})</th>`).join("")}</tr></thead><tbody>
    ${vi.map((r) => `<tr><td class="num">${r.credits}${r.credits === m.creditsShort || (m.creditsShort && r.credits === Math.max(9, m.creditsShort)) ? ' <span class="tag warn">minimum</span>' : ""}</td>${gpas.map((g) => `<td class="r num">${r.byGpa[g].toFixed(2)}</td>`).join("")}</tr>`).join("")}</tbody></table>
    <p class="src">Moving Term VI from a B to a B+ average adds about 0.15 to your final CGPA, roughly four times what any single end-term grade step does now. Term VI rules: min 9, max 18 credits; check the Year-2 total on the CGPA page${m.creditsShort ? ` (currently ${m.creditsShort} short of 42)` : ""}. Your Term VI courses and their evaluation are now tracked on the <a href="#/timetable">Timetable &amp; grading</a> page.</p>
  </div></div>`;
};

// ── Learn & Revise (topic guide with confidence tracking) ────────────────────
const CONF = [["Not yet", "c0"], ["Shaky", "c1"], ["Okay", "c2"], ["Solid", "c3"]];
const confDot = (c) => `<span class="cdot ${CONF[c][1]}" title="${CONF[c][0]}"></span>`;

async function learnView(code, tid) {
  const T = await api(`/api/prep/${code}/topics`);
  if (!T.topics.length) return `<div class="panel empty">No learning guide yet.</div>`;
  const i = Math.max(0, T.topics.findIndex((t) => t.id === tid));
  const t = T.topics[i], prev = T.topics[i - 1], next = T.topics[i + 1];
  const toc = T.topics.map((x, k) => `<a href="#/exam/${esc(code)}/learn/${x.id}" class="${x.id === t.id ? "on" : ""}">${confDot(x.confidence)}<span>${k + 1}. ${esc(x.title)}</span><span class="muted small">${x.mins}m</span></a>`).join("");
  return `<div class="learn">
    <nav class="toc panel"><div class="body"><div class="small muted">${Math.round((T.coverage || 0) * 100)}% confident · ${T.topics.reduce((s, x) => s + x.mins, 0)} min total</div>${toc}</div>
      <select class="toc-m" onchange="location.hash='#/exam/${esc(code)}/learn/'+this.value">${T.topics.map((x, k) => `<option value="${x.id}" ${x.id === t.id ? "selected" : ""}>${k + 1}. ${esc(x.title)}</option>`).join("")}</select></nav>
    <article class="topic">
      <div class="small muted">Topic ${i + 1} of ${T.topics.length} · slides ${esc(t.decks)} · about ${t.mins} min</div>
      <h2 class="t-title">${esc(t.title)}</h2>
      <div class="bigidea"><div class="lbl">The big idea</div>${esc(t.bigIdea)}</div>
      <p class="why"><b>Why it matters in your exam:</b> ${esc(t.why)}</p>
      <h3>Key terms in plain English</h3>
      <table class="terms"><tbody>${t.terms.map(([a, b]) => `<tr><th>${esc(a)}</th><td>${esc(b)}</td></tr>`).join("")}</tbody></table>
      <h3>Frameworks to remember</h3>
      ${t.frameworks.map((f) => `<div class="fw"><div class="fw-name">${esc(f.name)}</div><div class="hook">Memory hook: ${esc(f.hook)}</div>
        <table><tbody>${f.items.map(([a, b]) => `<tr><td><b>${esc(a)}</b></td><td>${esc(b)}</td></tr>`).join("")}</tbody></table></div>`).join("")}
      <div class="grid g2 tight">
        <div class="box ex"><div class="lbl">Example</div>${esc(t.example)}</div>
        <div class="box use"><div class="lbl">Use it in your answer</div>${esc(t.examUse)}</div>
      </div>
      <h3>Common mistakes</h3><ul class="mist">${t.mistakes.map((m) => `<li>${esc(m)}</li>`).join("")}</ul>
      <h3>Quick check: answer in your head, then reveal</h3>
      ${t.check.map(([q, a], k) => `<details class="qc"><summary><b>Q${k + 1}.</b> ${esc(q)}</summary><div>${esc(a)}</div></details>`).join("")}
      <div class="rate"><span>How well do you know this now?</span>${CONF.map(([l, c], k) => `<button class="${c} ${t.confidence === k ? "sel" : ""}" data-conf="${k}" data-topic="${t.id}" data-code="${esc(code)}" data-next="${next ? next.id : ""}">${l}</button>`).join("")}</div>
      <div class="row navrow">${prev ? `<a href="#/exam/${esc(code)}/learn/${prev.id}">← ${esc(prev.title)}</a>` : "<span></span>"}${next ? `<a href="#/exam/${esc(code)}/learn/${next.id}">${esc(next.title)} →</a>` : `<a href="#/exam/${esc(code)}/revise">Go to Revise →</a>`}</div>
      <p class="src">Source: slides ${esc(t.refs)}. AI-written from your slides; examples marked are illustrative.</p>
    </article></div>`;
}

async function reviseView(code, docs) {
  const T = await api(`/api/prep/${code}/topics`);
  const byId = Object.fromEntries(T.topics.map((t) => [t.id, t]));
  const night = docs.find((d) => d.kind === "lastnight");
  const nightDoc = night ? await api(`/api/derived/${night.id}`) : null;
  const total = T.topics.length;
  return `<section class="grid g4">
      ${CONF.map(([l, c], k) => `<div class="panel kpi"><div class="label">${confDot(k)} ${l}</div><div class="value num">${T.counts[k]}</div><div class="hint">of ${total} topics</div></div>`).join("")}
    </section><div class="spacer"></div>
    <div class="panel"><header><div><h2>Revise next</h2><p>weakest first, then the ones you haven't touched for longest</p></div></header><div class="body">
      ${T.next.length ? `<div class="grid g3 tight">${T.next.map((id) => { const t = byId[id]; return `<a class="nextcard" href="#/exam/${esc(code)}/learn/${id}">${confDot(t.confidence)} <b>${esc(t.title)}</b><div class="small muted">${t.mins} min · ${CONF[t.confidence][0]}${t.reviews ? ` · reviewed ${t.reviews}×` : ""}</div><div class="small">${esc(t.bigIdea.slice(0, 120))}…</div></a>`; }).join("")}</div>` : `<p>Every topic is marked <b>Solid</b>. Switch to timed mocks and flashcards.</p>`}
    </div></div><div class="spacer"></div>
    <div class="panel"><header><div><h2>All topics</h2><p>tap a topic to study it; rate it at the bottom of the page</p></div></header><div class="body scroll-x"><table><thead><tr><th>#</th><th>Topic</th><th>Confidence</th><th class="r">Min</th><th class="r">Reviews</th></tr></thead><tbody>
      ${T.topics.map((t, k) => `<tr><td class="num">${k + 1}</td><td><a href="#/exam/${esc(code)}/learn/${t.id}">${esc(t.title)}</a></td><td>${confDot(t.confidence)} ${CONF[t.confidence][0]}</td><td class="r num">${t.mins}</td><td class="r num">${t.reviews}</td></tr>`).join("")}
    </tbody></table></div></div><div class="spacer"></div>
    ${nightDoc ? `<article class="panel doc night"><header><div><h2>Night-before one-pager</h2><p>read this on 24 Nov night and in the morning; print it if you like</p></div><button onclick="window.print()">Print</button></header><div class="body">${md(nightDoc.body_md)}</div></article>` : ""}`;
}

document.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-conf]");
  if (!b) return;
  await api(`/api/prep/${b.dataset.code}/topics/${b.dataset.topic}`, { method: "PUT", body: JSON.stringify({ confidence: Number(b.dataset.conf) }) });
  await load();
  location.hash = b.dataset.next ? `#/exam/${b.dataset.code}/learn/${b.dataset.next}` : `#/exam/${b.dataset.code}/revise`;
  route();
});
