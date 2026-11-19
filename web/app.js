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
  ["Today", [["#/", "Academic Command Center"], ["#/priorities", "Study Priorities"], ["#/planner", "Daily Study Planner"]]],
  ["Exam Prep", [["#/exam/MK-211", "IMC · closed book · 25 Nov"], ["#/exam/EC-235", "ECS · open book · 23 Nov"]]],
  ["Grades", [["#/cgpa", "CGPA Intelligence"], ["#/courses", "Course Analytics"], ["#/calculator", "Grading Calculator"], ["#/progress", "Academic Progress Tracker"]]],
  ["Learn", [["#/library", "Course Material Library"], ["#/slides", "Slide Intelligence"], ["#/prep", "Examination Preparation"], ["#/tutor", "AI Tutor", "soon"], ["#/mocks", "Mock Examination Centre", "soon"]]],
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

function srcLink(s) {
  if (!s) return "";
  const label = `${s.kind === "email" ? "Email" : s.kind === "drive" ? "Drive" : "Entered"}: ${s.subject || s.id}${s.sent_at ? " · " + fmtDate(s.sent_at, { day: "numeric", month: "short" }) : ""}${s.sender ? " · " + s.sender : ""}`;
  return s.url ? `<a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(label)}</a>` : esc(label);
}

function header() {
  $("#today").textContent = `Today · ${fmtDate(D.today, { weekday: "long", day: "numeric", month: "long" })}`;
  $("#countdown").innerHTML = D.courses.filter((c) => c.exam.at).map((c) => {
    const d = daysTo(c.exam.at);
    return `<span class="chip"><span class="dot"></span><b>${esc(c.code)}</b> end-term ${d <= 0 ? "today" : `in ${d} day${d === 1 ? "" : "s"}`} · ${esc(fmtDate(c.exam.at))} ${esc(fmtTime(c.exam.at))}</span>`;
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
    [s.endTermWeight, "var(--accent)", "End-term"],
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
      <p class="sub">Where you stand, what each end-term needs, and what to study today. Every number traces to an email, a course outline or a mark you entered.</p>
      ${D.dataGaps.length ? `<div class="callout">${D.dataGaps.length} assessed component${D.dataGaps.length > 1 ? "s have" : " has"} no mark in your email (IMC participation, class tests and group report). Projections show a range until you <a href="#/calculator">enter them</a>.</div><div class="spacer"></div>` : ""}
      <section class="grid g4">
        ${D.courses.map((c) => `<div class="panel kpi"><div class="label">${esc(c.code)} secured</div><div class="value num">${pct(c.standing.secured)}</div><div class="hint">of ${pct(c.standing.knownWeight, 0)} graded so far</div></div>`).join("")}
        <div class="panel kpi"><div class="label">Priority today</div><div class="value">${esc(p ? p.code : "—")}</div><div class="hint">${p ? `score ${p.score.toFixed(3)} · see why` : ""}</div></div>
        ${D.cgpa.status === "ok" ? `<div class="panel kpi"><div class="label">CGPA (out of 9)</div><div class="value num">${D.cgpa.current.toFixed(2)}</div><div class="hint">after Term V: ${D.cgpa.afterPending.min.toFixed(2)}–${D.cgpa.afterPending.max.toFixed(2)} · <a href="#/cgpa">details</a></div></div>` : `<div class="panel kpi"><div class="label">CGPA</div><div class="value">—</div><div class="hint">Needs your past grades · <a href="#/cgpa">add</a></div></div>`}
      </section>
      <div class="spacer"></div>
      <section class="grid g2">
        ${D.courses.map((c) => `
          <div class="panel"><header><div><h2><a href="#/courses/${esc(c.code)}">${esc(c.code)} · ${esc(c.name)}</a></h2><p>${esc(c.credits)} credits · ${c.exam.mode === "open_book" ? "Open book" : "Closed book"} · ${esc(fmtDate(c.exam.at))}, ${esc(fmtTime(c.exam.at))}</p></div></header>
            <div class="body">${stackBar(c)}
              <div class="spacer"></div>
              <table><thead><tr><th>To finish with</th><th class="r">End-term needed</th></tr></thead><tbody>
              ${c.required.filter((r) => r.target >= 60).map((r) => `<tr><td>${pct(r.target, 0)} of course marks${r.target === tgt ? ' <span class="tag calc">your target</span>' : ""}</td><td class="r">${reqText(r)}</td></tr>`).join("")}
              </tbody></table>
              <p class="src">Ranges cover marks not yet known (${c.code === "EC-235" ? "your project, 30%" : "participation, class tests and group report, 60%"}). Add estimates in the <a href="#/calculator">calculator</a> for a single number. Percent → grade isn't projected: grading is relative and no boundaries were published.</p>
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
    <p class="sub">Each course is studied only before its exam; the day before an exam gives that course at least 60% of the time (final review + timed mock). Recalculated whenever marks, preparation or hours change.</p>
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
        <div class="spacer"></div>
        <table><thead><tr><th>If end-term =</th>${c.scenarios.map((s) => `<th class="r">${pct(s.endTerm, 0)}</th>`).join("")}</tr></thead><tbody>
          <tr><td>Course total</td>${c.scenarios.map((s) => `<td class="r num">${s.expected !== null ? pct(s.expected) : `${pct(s.low, 0)}–${pct(s.high, 0)}`}</td>`).join("")}</tr>
        </tbody></table></div></div><div class="spacer"></div>`).join("")}`,

  progress: () => `
    <h1>Academic Progress Tracker</h1>
    <p class="sub">Rate how prepared you are for each end-term (0–100%). Mock scores will set this automatically once the mock centre is live.</p>
    <div class="grid g2">${D.courses.map((c) => `
      <div class="panel"><header><h2>${esc(c.code)} · ${esc(c.name)}</h2></header><div class="body">
        <label class="small">Preparation <b class="num" id="pv-${esc(c.code)}">${Math.round(c.prep.level * 100)}%</b></label>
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
  const mats = await api("/api/materials");
  const by = {};
  for (const m of mats) (by[m.course_code] ||= []).push(m);
  return `<h1>Course Material Library</h1><p class="sub">Every file AcademIQ has read, with its source email and what happened to it. Nothing is skipped silently: unreadable files and image-only slides are flagged.</p>` +
    Object.entries(by).map(([code, list]) => `<div class="panel"><header><h2>${esc(code)}</h2><p>${list.length} files · ${list.reduce((s, m) => s + (m.pages || 0), 0)} slides/pages</p></header><div class="body scroll-x"><table>
      <thead><tr><th>Session</th><th>File</th><th>Status</th><th class="r">Slides</th><th>Source</th></tr></thead><tbody>
      ${list.map((m) => `<tr><td class="num">${esc(m.session || "")}</td><td>${esc(m.title)}${m.status_note ? `<div class="small muted">${esc(m.status_note)}</div>` : ""}</td><td><span class="tag ${m.status === "extracted" ? "known" : "conflict"}">${esc(m.status)}</span></td><td class="r num">${m.pages ?? "—"}</td><td class="src">${m.source_url ? `<a href="${esc(m.source_url)}" target="_blank" rel="noopener noreferrer">${esc(m.source_subject || "")}</a>` : esc(m.source_subject || "")}<br />${esc(m.source_sender || "")}</td></tr>`).join("")}
      </tbody></table></div></div>`).join('<div class="spacer"></div>') +
    `<div class="spacer"></div><div class="callout">Not yet ingested: IMC slide decks (emailed by Prof. Ghosh + Drive folder), ECS readings and case PDFs, ECS ESG Analytics I/II slides (not found in email).</div>`;
};
const docView = (kind, heading, sub) => async (id) => {
  const list = await api("/api/derived");
  const docs = list.filter((d) => kind.includes(d.kind));
  if (!docs.length) return `<h1>${esc(heading)}</h1><p class="sub">${esc(sub)}</p><div class="panel empty">Nothing generated yet.</div>`;
  const cur = await api(`/api/derived/${id || docs[0].id}`);
  return `<h1>${esc(heading)}</h1><p class="sub">${esc(sub)}</p>
    <div class="row">${docs.map((d) => `<a class="chip" href="#/${location.hash.split("/")[1]}/${d.id}">${esc(d.course_code)} · ${esc(d.title)}</a>`).join("")}</div><div class="spacer"></div>
    <div class="callout info">AI-generated by ${esc(cur.generated_by)} on ${esc(cur.created_at)} from your course materials. Citations like <span class="cite">[S7·19]</span> point to the session deck and slide. Verify before relying on it.</div><div class="spacer"></div>
    <article class="panel doc"><div class="body">${md(cur.body_md)}</div></article>`;
};
views.prep = docView(["exam_kit", "questions"], "Examination Preparation", "Exam format, answer strategy, framework map and practice questions for each course.");
views.slides = docView(["exam_kit", "notes", "case_brief"], "Slide Intelligence", "Session-by-session notes built from your slides, with slide references.");
for (const k of ["tutor", "mocks"]) {
  views[k] = () => `<h1>${esc(NAV[2][1].find(([h]) => h === "#/" + k)[1])}</h1><p class="sub">Next phase: built from your actual slides (IMC Drive folder + slide decks emailed by faculty; ECS session decks from the TA), with page references.</p><div class="panel empty">Not built yet: nothing here is generated until the materials are ingested.</div>`;
}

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
  const kinds = { learn: "Learn", recall: "Active recall", practice: "Practice", mock: "Timed mock", "final-review": "Final review" };
  return `<div class="blocks">${d.exams.map((e) => `<span class="block exam">${esc(e)} exam</span>`).join("")}${d.blocks.map((b) => `<span class="block"><b>${esc(b.course)}</b> · ${esc(kinds[b.kind] || b.kind)} · <span class="num">${b.hours} h</span></span>`).join("") || (d.exams.length ? "" : '<span class="muted small">Rest</span>')}</div>`;
}

function courseDetail(c) {
  return `<div class="panel"><header><div><h2>${esc(c.code)} · ${esc(c.name)}</h2><p>${esc(c.faculty || "")}</p></div><p>${esc(c.credits)} credits</p></header><div class="body">
    <div class="grid g4">
      <div><div class="small muted">End-term</div><b>${esc(fmtDate(c.exam.at, { weekday: "long", day: "numeric", month: "long" }))}, ${esc(fmtTime(c.exam.at))}–${esc(fmtTime(c.exam.end))}</b><div class="small">${c.exam.mode === "open_book" ? "Open book" : "Closed book"} · ${esc(c.exam.venue || "")}</div>${c.exam.notes ? `<div class="small muted">${esc(c.exam.notes)}</div>` : ""}<div class="src">${srcLink(c.exam.source)}</div></div>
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
  if (t.id === "savehpd") { await api("/api/settings", { method: "PUT", body: JSON.stringify({ hoursPerDay: Number($("#hpd").value) }) }); await load(); route(); }
  if (t.dataset.saveprep) {
    const code = t.dataset.saveprep;
    await api(`/api/prep/${encodeURIComponent(code)}`, { method: "PUT", body: JSON.stringify({ level: Number($(`[data-prep="${code}"]`).value) / 100, difficulty: Number($(`[data-diff="${code}"]`).value) }) });
    await load(); route();
  }
});
document.addEventListener("input", (e) => { if (e.target.dataset.prep) $(`#pv-${e.target.dataset.prep}`).textContent = e.target.value + "%"; });
route();

// ── Exam Prep hub (per course) ───────────────────────────────────────────────
const MOCK = {
  "MK-211": {
    minutes: 90,
    sections: [
      { title: "Section A: short answers (answer any 4 · 5 marks each)", items: [
        ["Distinguish marketing objectives from communication objectives. Why are communication objectives not applicable to sales promotions?", "Marketing objectives = volumes, revenue, share, annual, in currency; communication objectives = awareness → knowledge → attitude → preference → intention, with lagged effects. SP, personal selling, DM are judged on direct sales/response, so communication objectives don't apply [05·4–5]."],
        ["Explain the FCB grid with one Indian example per quadrant and what it implies for creative.", "High think (informative: insurance; long copy, facts) · High feel (affective: perfume; imagery, ESP) · Low think (habit: insect repellent; reminder, SP, POP) · Low feel (self-satisfaction: greeting cards, snacks; attention-getting, impulse) [02·19; 04·17]."],
        ["Reach vs OTS: when would you prioritise each? Illustrate with a launch and a mature FMCG brand.", "Reach for launches, category expansion, infrequent purchase, strong franchise; OTS for intense competition, weak loyalty, frequent purchase, complex story [13·16–17]; Krugman 3 exposures [13·19]; fixed-budget trade-off [13·21]."],
        ["Why is packaging called the 'best owned media'? List the packaging concept checklist.", "Direct at shopping, no intermediary, can't be switched off, >50% of decisions at POP, goes home [17·5–10]; checklist: role, info, visibility, size, convenience, materials, design, aesthetics [17·11]."],
        ["The 3 Rs of influencer selection, and why follower counts mislead.", "Reach, relevance, resonance [15b·18–21]; evaluation moving to uplift, conversions, CAC/AOV/ROI [15b·39, 43]; nano engagement 8–15% vs micro 3–6% [15b·34]."],
        ["Advertising vs sales promotion: four contrasts.", "Ad = reasons to prefer, slow, builds loyalty, gradual decay; SP = immediate, rarely builds loyalty in mature markets, deal-prone, weak residual [16·5–6]."],
      ] },
      { title: "Section B: application (answer any 2 · 20 marks each)", items: [
        ["A premium millet-snack brand launches in six metros with ₹5 crore. Draft its communication strategy using the 7-step planning framework.", "Situation (category growth, health trend, competition audit) → marketing objectives (trial, distribution) → communication tasks (key fact, SMART objectives: awareness 50%, trial 15%) → creative (ESP + benefit positioning; vivid demonstration) → media (reach-led launch, digital micro-targeting, OOH near offices, pulsing) → other (sampling, POP, packaging, micro-influencers, launch PR) → evaluation (pre-test concepts, post-test recall/trial, coupon redemption) [06; 13·16; 16·11; 17·6; 22·3]."],
        ["'Sales promotions build sales, not brands.' Critically discuss with tools, risks and the course's tips.", "Contrasts [16·5–6]; growth drivers [16·7]; tool-by-tool image effects (price-off vs bonus pack vs sampling) [16·11–16]; loyalty programmes as exception [16·19–20]; not all customers equal [16·10]; tips: add-on vs pile-on, credibility, support ads [16·23–24]."],
        ["A food brand faces a viral contamination video. Design the crisis response and recovery measurement.", "Spot the spark, respond fast, apologise/clarify, assertive not defensive, top management visible, loyal advocates [15·2–3]; MPR tools: releases, conferences, exclusives [22·8]; corporate advertising for trust [22·12]; examples Tylenol, Cadbury [22·16]; measure positive/negative ratio and perception change [22·9]."],
      ] },
      { title: "Section C: numerical (compulsory · 20 marks)", items: [
        ["A ₹40-lakh campaign uses daily X (₹24 lakh, reaches 30 lakh of a 60-lakh target) and channel Y (₹16 lakh, reaches 25 lakh); 10 lakh are reached by both. Average OTS among those reached is 3.2. (a) Unduplicated reach (number and %). (b) GRPs. (c) CPT of each vehicle and of the plan. (d) Is effective reach adequate for a 10% share goal? Recommend.",
         "(a) 30 + 25 − 10 = 45 lakh = 75%. (b) 75 × 3.2 = 240 GRPs. (c) X = 24,00,000 ÷ 3,000 = ₹800 per thousand; Y = 16,00,000 ÷ 2,500 = ₹640; plan = 40,00,000 ÷ 4,500 ≈ ₹889 per thousand unduplicated. (d) The ladder needs 70–80% effective reach at effective frequency (≥3 exposures, Krugman); 75% reach at an average of 3.2 OTS is borderline, because many of those reached see it fewer than 3 times. Shift budget toward OTS on the cheaper vehicle Y, or pulse [13·6, 19–21]."],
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
  const r = (a, b, step = 1) => Math.round((a + Math.random() * (b - a)) / step) * step;
  const kinds = [
    () => { const U = r(40, 120, 5), A = r(15, 40), B = r(10, 30), D = r(3, Math.min(A, B) - 2);
      return { q: `Target universe ${U} lakh. Vehicle A reaches ${A} lakh, vehicle B ${B} lakh; ${D} lakh are reached by both. Unduplicated reach as a % of the universe?`, ans: ((A + B - D) / U) * 100, unit: "%", sol: `(${A} + ${B} − ${D}) ÷ ${U} × 100 = ${(((A + B - D) / U) * 100).toFixed(1)}% [13·6]` }; },
    () => { const R = r(40, 85), F = r(2, 6, 0.1); return { q: `A plan reaches ${R}% of the target with an average OTS of ${F.toFixed(1)}. GRPs?`, ans: R * F, unit: "GRPs", sol: `${R} × ${F.toFixed(1)} = ${(R * F).toFixed(1)} GRPs` }; },
    () => { const C = r(2, 20, 0.5), Aud = r(5, 60); return { q: `A vehicle costs ₹${C} lakh and reaches ${Aud} lakh target prospects. Cost per thousand (₹)?`, ans: (C * 1e5) / (Aud * 100), unit: "₹", sol: `₹${C} lakh ÷ (${Aud} lakh ÷ 1,000) = ₹${((C * 1e5) / (Aud * 100)).toFixed(1)} per thousand [10·10]` }; },
    () => { const N = r(5, 20), V = r(10, 40, 5), red = r(15, 30), h = r(1, 3), fx = r(1, 5);
      const tot = N * 1e5 * red / 100 * (V + h) + fx * 1e5; return { q: `${N} lakh coupons of ₹${V}, ${red}% redemption, ₹${h} handling per redeemed coupon, ₹${fx} lakh fixed print/distribution cost. Total cost in ₹ lakh?`, ans: tot / 1e5, unit: "₹ lakh", sol: `Redeemed = ${N} × ${red}% = ${(N * red / 100).toFixed(2)} lakh; cost = redeemed × (₹${V} + ₹${h}) + ₹${fx} lakh = ₹${(tot / 1e5).toFixed(2)} lakh [16·11]` }; },
    () => { const m = r(1000, 6000, 100), ret = r(60, 90) / 100, i = r(8, 15) / 100; const v = m * ret / (1 + i - ret);
      return { q: `Annual margin ₹${m}, retention ${(ret * 100).toFixed(0)}%, discount rate ${(i * 100).toFixed(0)}%. CLV (perpetuity form, ₹)?`, ans: v, unit: "₹", sol: `CLV ≈ m·r ÷ (1 + i − r) = ${m} × ${ret} ÷ ${(1 + i - ret).toFixed(2)} = ₹${v.toFixed(0)} [20·25]` }; },
    () => { const S = r(50, 400, 10), p = r(1, 4) / 100; return { q: `${S} thousand monthly searches. Moving from rank #2 (17.5% CTR) to #1 (28% CTR) with a ${(p * 100).toFixed(0)}% conversion rate: extra orders per month?`, ans: S * 1000 * (0.28 - 0.175) * p, unit: "orders", sol: `${S}k × (28% − 17.5%) × ${(p * 100).toFixed(0)}% = ${(S * 1000 * 0.105 * p).toFixed(0)} [14·17]` }; },
    () => { const f = r(2, 9) * 1000, e = r(6, 15), cost = r(8, 14) * 1000, n = r(10, 50); return { q: `${n} nano influencers, avg ${f.toLocaleString("en-IN")} followers, ${e}% engagement, ₹${cost.toLocaleString("en-IN")} per post. Cost per engagement (₹)?`, ans: cost / (f * e / 100), unit: "₹", sol: `Engagements per post = ${f} × ${e}% = ${(f * e / 100).toFixed(0)}; cost/engagement = ${cost} ÷ ${(f * e / 100).toFixed(0)} = ₹${(cost / (f * e / 100)).toFixed(2)} [15b·34]` }; },
  ];
  return kinds[Math.floor(Math.random() * kinds.length)]();
}

let CARD = null, SHOW = false, DRILL = null, DRILLSTAT = { n: 0, right: 0 }, MOCKRUN = null;

views.exam = async (arg) => {
  const [code = "MK-211", tab = "overview"] = (arg || "MK-211").split("/");
  const c = D.courses.find((x) => x.code === code);
  if (!c) return `<div class="callout">Unknown course.</div>`;
  const tabs = [["overview", "Overview"], ["notes", "Notes"], ...(code === "MK-211" ? [["flashcards", "Flashcards"], ["drills", "Numerical drills"]] : []), ["mock", "Timed mock"]];
  const head = `<h1>${esc(code)} · ${esc(c.name)}: Exam Prep</h1>
    <p class="sub">${c.exam.mode === "closed_book" ? "Closed book: everything here is built for recall." : "Open book with AI allowed: built for speed in choosing and applying frameworks."} End-term ${esc(fmtDate(c.exam.at, { weekday: "long", day: "numeric", month: "long" }))}, ${esc(fmtTime(c.exam.at))}${c.exam.notes ? ` · ${esc(c.exam.notes)}` : ""}.</p>
    <nav class="tabs">${tabs.map(([k, l]) => `<a href="#/exam/${esc(code)}/${k}" class="${k === tab ? "on" : ""}">${esc(l)}</a>`).join("")}</nav><div class="spacer"></div>`;
  const docs = (await api("/api/derived")).filter((d) => d.course_code === code);
  if (tab === "notes") {
    const kit = docs.find((d) => d.kind === "exam_kit");
    if (!kit) return head + `<div class="panel empty">No notes yet.</div>`;
    const doc = await api(`/api/derived/${kit.id}`);
    return head + `<div class="callout info">AI-generated by ${esc(doc.generated_by)} from your slides; citations point to the deck and slide. Verify anything important.</div><div class="spacer"></div><article class="panel doc"><div class="body">${md(doc.body_md)}</div></article>`;
  }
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
    return head + `<div class="panel"><header><h2>Numerical drill</h2><p>${DRILLSTAT.right}/${DRILLSTAT.n} correct this session · practice numbers, slide formulas</p></header><div class="body">
      <p class="fq">${esc(DRILL.q)}</p>
      <div class="row"><input type="number" step="any" id="dans" style="width:160px" placeholder="your answer" /> <span class="muted small">${esc(DRILL.unit)}</span><button class="primary" id="dcheck">Check</button><button id="dnext">New problem</button></div>
      <div id="dres" class="spacer"></div></div></div>
      <div class="spacer"></div><div class="callout info">Formulas: unduplicated reach = A + B − both · GRP = reach % × avg OTS · CPT = cost ÷ (audience ÷ 1000) · coupon cost = redeemed × (face + handling) + fixed · CLV ≈ m·r ÷ (1 + i − r) · clicks = searches × CTR. Full worked examples are in Notes §4.</div>`;
  }
  if (tab === "mock") {
    const m = MOCK[code];
    const att = await api(`/api/prep/${code}/attempts`);
    if (!MOCKRUN || MOCKRUN.code !== code) {
      return head + `<div class="panel"><div class="body"><p>A ${m.minutes}-minute paper in exam conditions${code === "MK-211" ? ": closed book, calculator only" : ""}. Write your answers on paper. Afterwards you'll see model answer outlines and score yourself on a disclosed rubric; the score updates your preparation level.</p>
        <p class="small muted">Practice paper written from your slides. It is not a prediction of the real paper.</p><button class="primary" id="mockstart" data-code="${esc(code)}">Start ${m.minutes}-minute mock</button></div></div>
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
      <ol><li><b>Read Notes once</b> (≈3 h): sections 1–2, slowly; mark what you didn't know.</li>
      <li><b>Flashcards daily</b> (2 × 30 min): grade honestly; "Again" brings the card back within minutes.</li>
      <li><b>Numerical drills</b> (20 min a day) until you get 8 of 10 right without the formula sheet.</li>
      <li><b>Cases</b>: for each of Ariel, Crescent Pure, Under Armour, Dove, Old Spice, write the 7-point template (Notes §5) from your course-pack copy.</li>
      <li><b>Timed mock</b> on 23 Nov evening after ECS, or the morning of the 24th; then fix the weakest topics. Final flashcard pass on the 24th night.</li></ol>`
      : `<ol><li>Read Notes §0–1 (format and framework map) first.</li><li>Practise the 4 caselets in the timed mock with your notes open.</li><li>Skim readings with AI help: they're examinable.</li></ol>`}</div></div>
    <div class="spacer"></div><div class="panel"><header><h2>Planned sessions</h2></header><div class="body">${days.map((d) => `<div class="plan-day"><div class="d">${esc(fmtDate(d.date))}</div><div>${dayBlocks({ ...d, blocks: d.blocks.filter((b) => b.course === code) })}</div></div>`).join("") || '<span class="muted">No sessions planned.</span>'}</div></div>`;
};

document.addEventListener("click", async (e) => {
  const t = e.target, code = (location.hash.split("/")[2] || "MK-211");
  if (t.id === "reveal") { SHOW = true; route(); }
  if (t.dataset.grade) { await api(`/api/prep/${code}/review`, { method: "POST", body: JSON.stringify({ idx: CARD, grade: t.dataset.grade }) }); CARD = null; SHOW = false; await load(); route(); }
  if (t.id === "dcheck") {
    const v = Number($("#dans").value); const ok = Math.abs(v - DRILL.ans) <= Math.max(0.01 * Math.abs(DRILL.ans), 0.05);
    DRILLSTAT.n++; if (ok) DRILLSTAT.right++;
    $("#dres").innerHTML = `<div class="callout ${ok ? "info" : ""}">${ok ? "Correct." : `Not quite: answer ≈ <b class="num">${DRILL.ans.toFixed(2)}</b>.`} ${esc(DRILL.sol)}</div>`;
    if (DRILLSTAT.n % 10 === 0) api(`/api/prep/${code}/attempts`, { method: "POST", body: JSON.stringify({ kind: "numerical", startedAt: new Date().toISOString(), scorePct: (DRILLSTAT.right / DRILLSTAT.n) * 100 }) });
  }
  if (t.id === "dnext") { DRILL = drill(); route(); }
  if (t.id === "mockstart") { MOCKRUN = { code: t.dataset.code, start: Date.now(), finished: false }; route(); tick(); }
  if (t.id === "mockend") { MOCKRUN.finished = true; MOCKRUN.minutes = (Date.now() - MOCKRUN.start) / 60000; route(); }
  if (t.id === "mocksave") {
    await api(`/api/prep/${code}/attempts`, { method: "POST", body: JSON.stringify({ kind: "mock", startedAt: new Date(MOCKRUN.start).toISOString(), minutes: Math.round(MOCKRUN.minutes), scorePct: rubScore() }) });
    MOCKRUN = null; await load(); route();
  }
});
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
    <div class="panel kpi"><div class="label">With Term V grades out</div><div class="value num">${g.current.toFixed(2)}</div><div class="hint">${g.completedCredits} graded credits</div></div>
    <div class="panel kpi"><div class="label">After ${esc(a?.code || "")} + ${esc(b?.code || "")}</div><div class="value num">${g.afterPending.min.toFixed(2)}–${g.afterPending.max.toFixed(2)}</div><div class="hint">all F … all A+</div></div>
    <div class="panel kpi"><div class="label">Each grade step</div><div class="value num">±${(g.stepPerGrade[a?.code] ?? 0).toFixed(2)}</div><div class="hint">CGPA per letter step in a 3-credit end-term course</div></div>
  </section><div class="spacer"></div>
  ${m ? `<div class="panel"><header><div><h2>CGPA after Term V, by your two end-term grades</h2><p>rows ${esc(m.rows)} (ECS) · columns ${esc(m.cols)} (IMC)</p></div></header><div class="body scroll-x"><table class="matrix"><thead><tr><th></th>${m.letters.map((l) => `<th class="r">${esc(l)}</th>`).join("")}</tr></thead><tbody>
    ${m.cells.map((row, i) => `<tr><th>${esc(m.letters[i])}</th>${row.map((v) => `<td class="r num" style="${heat(v)}">${v.toFixed(2)}</td>`).join("")}</tr>`).join("")}</tbody></table>
    <p class="src">Your term grades so far: mostly B (5) and B+ (6); best term was Term IV (GPA 5.63). Two B+ grades → ${m.cells[3][3].toFixed(2)}; two A− → ${m.cells[2][2].toFixed(2)}.</p></div></div><div class="spacer"></div>` : ""}
  <section class="grid g2">
    <div class="panel"><header><h2>What each target needs</h2><p>average across ${g.pending.map((p) => esc(p.code)).join(" + ")}</p></header><div class="body"><table><thead><tr><th>CGPA after Term V</th><th class="r">Average grade points</th><th>Meaning</th></tr></thead><tbody>
      ${g.targets.map((t) => `<tr><td class="num">${t.target.toFixed(2)}</td><td class="r num">${t.avgPoints == null ? "—" : t.avgPoints.toFixed(2)}</td><td>${t.feasible ? (t.avgPoints <= 0 ? "already secured" : `average ≈ ${esc(t.atLeast)} or better`) : '<span class="muted">not reachable this term</span>'}</td></tr>`).join("")}
    </tbody></table><p class="src">Reaching 5.0 needs an A− average (e.g. A− + A−, or A + B+). Term VI grades can lift it further.</p></div></div>
    ${g.credits ? `<div class="panel"><header><h2>Year-2 credit requirements</h2><p>from the rules image you shared</p></header><div class="body"><table><tbody>
      <tr><td>Term IV (min ${g.credits.rules.termMin["Term IV"]}, incl. IDT)</td><td class="r num">${g.credits.termIV}</td><td>${g.credits.termIV >= g.credits.rules.termMin["Term IV"] ? '<span class="tag ok">met</span>' : '<span class="tag warn">short</span>'}</td></tr>
      <tr><td>Term V (min ${g.credits.rules.termMin["Term V"]})</td><td class="r num">${g.credits.termV}</td><td>${g.credits.termV >= g.credits.rules.termMin["Term V"] ? '<span class="tag ok">met if you pass ECS and IMC</span>' : '<span class="tag warn">short</span>'}</td></tr>
      <tr><td><b>Term VI: you need at least</b></td><td class="r num"><b>${g.credits.termVINeeded}</b></td><td>to reach the Year-2 minimum of ${g.credits.rules.year2Min} (Term VI max ${g.credits.rules.termMax["Term VI"]}, incl. any term paper)</td></tr>
    </tbody></table><p class="src">${esc(g.credits.assumption)} If it doesn't count, Term VI needs ${g.credits.termVINeeded + g.credits.rules.idtCredits}. Term papers don't count toward minimums. If you go on STEP, you need ≥ ${g.credits.rules.stepMinIVplusVI} credits in Terms IV + VI combined.</p></div></div>` : ""}
  </section><div class="spacer"></div>
  <div class="panel"><header><h2>Term by term</h2><p>every number from your grade sheet / AMS page</p></header><div class="body scroll-x"><table><thead><tr><th>Term</th><th class="r">Credits</th><th class="r">GPA</th><th class="r">CGPA</th><th>Official</th><th>Courses</th></tr></thead><tbody>
    ${g.terms.map((t) => `<tr><td>${esc(t.term)}</td><td class="r num">${t.credits}</td><td class="r num">${t.gpa.toFixed(2)}</td><td class="r num">${t.cgpa.toFixed(2)}</td><td>${t.officialGpa != null ? `${t.officialGpa.toFixed(2)} / ${t.officialCgpa.toFixed(2)} ${t.matches ? '<span class="tag ok">✓</span>' : '<span class="tag warn">differs</span>'}` : '<span class="muted small">partial (cut-off screenshot)</span>'}</td>
      <td class="small">${t.courses.map((c) => `<span title="${esc(c.title)} · ${c.credits} cr · source ${esc(c.source_id)}">${esc(/^T\d/.test(c.course_code) ? c.title.replace(/^Term [IV]+ /, "") : c.course_code)} <b>${esc(c.grade)}</b></span>`).join(" · ")}</td></tr>`).join("")}
    </tbody></table>
    <p class="src">Pass/fail (no grade points): ${g.passFail.map((p) => esc(p[2])).join(", ")}.</p></div></div>
  <div class="spacer"></div>${g.caveats.map((c) => `<div class="callout">${esc(c)}</div>`).join('<div class="spacer"></div>')}`;
}
