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
        <div class="panel kpi"><div class="label">CGPA</div><div class="value">—</div><div class="hint">Needs your past grades · <a href="#/cgpa">add</a></div></div>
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

  cgpa: () => `
    <h1>CGPA Intelligence</h1>
    <p class="sub">Credit-weighted cumulative CGPA: Σ(grade points × credits) ÷ Σ credits, never an average of term GPAs.</p>
    <div class="callout">${esc(D.cgpa.note)} The engine is built and tested (current, min/max achievable, required average for a target). Send me your term-wise grades and credits, or a screenshot of your grade card, and I'll load them with their source.</div>`,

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
    <div class="grid g3">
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
  const [, name = "", arg] = (location.hash || "#/").split("/");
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
