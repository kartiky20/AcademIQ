# AcademIQ upgrade log

Upgrade of the existing app, done in place: the same FastAPI + SQLite backend (`api/`), the same vanilla-JS frontend (`web/`) and the same data. No new app was created.

**Before you start**
- A database backup is at `data/academiq.db.bak-pre-upgrade` (2 Dec 2026).
- Run the app with `cd api && uv run academiq-api`. The `in.academiq.web` LaunchAgent also keeps it running at http://127.0.0.1:8100.

---

## 2 December 2026 — upgrade session 1

### Audit findings (before changes)
- **Course names came from three places**: the `course` table, `term_result.title` and hard-coded strings. Most pages showed bare codes.
- **Missing courses:** four Term V courses (BC-222, MK-229, PP-259, BC-221) had no course row.
- **Placeholder codes:** five past-result codes are placeholders (HDA-PRE, MC-PRE, MOC, PM-2027, SM-B).
- **Exam-only pages:** the Command Center, Study Priorities and Planner only covered courses with a sit-down exam. They showed decimal scores, and the planner allocated hours per course code, not tasks.
- **Broken Exam Prep:** it looked up courses in the current term only, so the Term V kits (MK-211, EC-235) showed "Unknown course".
- **Stale Maximizer items:** the CGPA Maximizer's action list was a static set of Term V items from 19 Nov.
- **Print bug:** a print rule for the IMC night-before sheet hid every panel, so printing any other page came out blank.
- **Disconnected features:** completing a reading wasn't recorded anywhere, and priorities, planner and dashboard didn't share data.

### Priority 1: central course data, names everywhere, design
| Change | Files |
|---|---|
| **Central course catalogue** (`course_name` table): one row per code with the full name, a short label (only ever the official title's leading part), term, source and status (`verified` / `needs_verification` / `conflict`). Seeded from the course table, past results, Courseweb names and pass/fail records. Your edits (`manual:student`) are never overwritten by a re-seed. | `api/src/academiq/catalog.py` (new), `db.py` |
| **Flags instead of guesses.** Seven names need verification: five placeholder codes, the Term IV pass/fail row, and BC-221 (not on Courseweb). BC-227 is flagged as a conflict: the official list says "…Music, Improvisation and the Architecture of Resonance", the outline says "…Lessons from Indian Classical Music". | `catalog.py` |
| **API:** `GET /api/catalog`, `PUT /api/catalog/{code}` (correct a name once, and it changes everywhere, including the `course` table) | `main.py` |
| **Names on every page:** full name prominent with the code beside it, through `cnm`/`csh`/`cname`. This covers the exam countdown, Command Center, Class prep, Pre-reads, Study plan, Priorities, Maximizer, CGPA history (term table, matrix axes, expected grades), Timetable, Marks calculator, Exam readiness, My courses, Library, Slide notes, Exam prep, the session calendar and the AI Tutor. Unverified names show a "verify name" link; codes missing from the catalogue show "unmapped". | `web/app.js` |
| **Names in notifications:** pre-class, 9 pm and morning-digest notifications use names | `remind.py` |
| **Simpler navigation and plainer labels:** Command Center · Class prep & deadlines · Pre-reads for the day · Study plan · Study priorities · Timetable & grading · My courses · CGPA Maximizer · CGPA history · Marks calculator · Exam readiness · Library & search · Slide notes · Exam preparation · AI Tutor · Data checks & course names · Sources & audit | `web/app.js` |
| **Consistent components:** buttons, priority pills (Very High/High/Medium/Low), segmented controls, task rows, meters, source badges, code chips. Same dark theme and blue accent. Phone layout added. The print rule is scoped so pages print correctly. | `web/styles.css` |
| **Page changes start at the top;** re-renders after a click keep your scroll position | `web/app.js` |

### Priority 2: daily workflow
| Change | Files |
|---|---|
| **One shared task list** (`planner.pool`): pre-readings for the next 7 days' classes (outline plus email), email/Courseweb deadlines, 15-minute discussion prep for courses where participation is ≥ 15%, fixed deliverables, and one revision task per session already held for exam courses. Every task has a priority label, a reason, the grade weight it feeds, and a "material received?" flag. | `api/src/academiq/planner.py` (new) |
| **Completion is persisted** in `study_log` (with title and course) and can be undone. Email items stay in step. Missed pre-readings (class already held) and overdue deadlines are flagged. | `planner.py`, `main.py` (`POST /api/tasks/complete`) |
| **Adaptive study plan:** earliest deadline, then priority, within each day's study hours. Today only counts the hours left after your remaining classes. Per-day hours can be edited (`PUT /api/plan/day-hours`). Revision fills free time (at most 2 a day, always before the exam). Tasks show 15-minute breaks after 90 minutes, and planned vs completed is shown with a 7-day history. | `planner.py`, `web/app.js` (`views.planner`) |
| **Command Center rebuilt:** one recommended next action (what, how long, why, and something you can start now), today's classes with full names, professor, room, participation and pre-read counts, 7-day deadlines, top tasks, exams with days left, and progress (today's minutes, readings done, revision coverage per exam course) | `api/src/academiq/home.py` (new), `web/app.js` |
| **Class prep & deadlines:** tabs for Must do today / Upcoming / Waiting for material / Completed. Each class card shows full name, session, topic, time, room, professor and participation weight, plus: 1 what the class is about · 2 concepts · 3 readings split into cases / required / optional with "mark read" · 4 questions and discussion points (the brief) · 5 the link to the previous session · how the course is graded | `agenda.py` (adds `prev`), `web/app.js` |
| **Pre-reads, 12-part structure:** one-line takeaway · executive summary · why assigned · central argument · key concepts · statistics & evidence (table) · main examples · critical analysis · limitations · managerial implications · likely class questions · exam takeaways. Page references are included. Sections 2–7 are marked **From the text**; 8–12 are marked **AI interpretation**. | `data/inbox/summaries-2026-12-02-v2.json` (Puga 2010; Acemoglu 2003, from the full texts) |
| **Reading modes:** Quick summary / Detailed explanation / Class preparation / Exam revision, remembered between visits. Unreceived readings show **Not received**. The earlier general-knowledge primers are kept only behind a collapsed "Background primer (AI, not from the assigned text)". Mark-as-read is shared with the planner. | `web/app.js` (`views.prereads`, `renderSummary`) |
| **The daily sync now writes summaries and briefs in these structures** and never summarises unseen texts | `scripts/sync_prompt.md` |
| **Study priorities:** labels instead of decimals. Factors: urgency × stake of every open task, exam proximity, remaining weight, credits, preparation gap, difficulty, closed-book. Each course gets plain-language reasons, topics to revise next and an inline preparation/difficulty editor that re-ranks immediately. | `planner.course_priorities`, `web/app.js` |

### Priority 3: grades
| Change | Files |
|---|---|
| **CGPA Maximizer, new Term VI section:** final CGPA at term GPA 4/5/6/7. For each course: every assessment with weight, marks and provenance (**Verified** / **Estimate** / **Your entry** / **Your estimate**), open weight, CGPA value of one grade step, exam score needed for a 60/70/80% total, and specific actions. Assumptions and gaps are listed (Product Management weights are last year's; repeat-course credit unconfirmed). | `service.maximize_current`, `GET /api/maximize/current`, `web/app.js` |
| **Old Term V list kept and relabelled** "Term V follow-ups"; items whose deadline passed are collapsed | `web/app.js` |
| **Marks calculator, Exam readiness, CGPA history:** course names; no change to the calculation engine | `web/app.js` |
| **Exam preparation hub:** every exam this term with days left, mode, sessions revised, the next topics to revise (one-click "Revised ✓", which feeds the planner), links to sessions and the tutor. The Term V exam kits are reachable again (bug fixed). | `web/app.js` |

### Priority 4: learning tools
| Change | Files |
|---|---|
| **Library & search:** materials grouped by term and course. Search across session plans, reading summaries, class briefs, notes and exam kits, materials and email items, with clean snippets and links. | `home.search`, `GET /api/search`, `web/app.js` |
| **AI Tutor:** concept flashcards and discussion/exam questions built only from your own summaries for the chosen course, plus the list of sessions held so far | `web/app.js` (`views.tutor`) |
| **Data checks page:** problems, checks and FYIs for unverified or unmapped names, estimated or non-100% weights, stored source conflicts, possible duplicate tasks (flagged as a problem when deadlines differ), missing readings for the next 3 days, a stale Gmail sync, and Courseweb grades missing from your CGPA records. It also has the course-name editor. | `home.checks`, `GET /api/checks`, `web/app.js` |

### Tests performed
- **Automated:** 25 tests pass (`cd api && uv run pytest`), 9 of them new for this upgrade. They cover:
  - catalogue flags and user corrections surviving a re-seed
  - planner completion, persistence and undo
  - missed readings and per-day capacity
  - duplicate detection with conflicting deadlines
  - search
  - pre-reads matching
  - session numbering, sync idempotency and reminders
- **Lint:** ruff is clean on all new and changed modules.
- **Manual, in Chrome against live data:** every page loaded with no console errors (Command Center, Class prep, Pre-reads, Study plan, Priorities, Maximizer, CGPA history, Marks calculator, Exam readiness, My courses, Timetable, Library search, Slide notes, Exam prep, the MK-211 kit, AI Tutor, Data checks, Sources).
  - **Task completion:** "Done" removed the reading from the plan and the next action updated; it appeared under Completed with "read ✓" on the class card; Undo restored it (`study_log` back to 0 rows).
  - **Reading modes:** Exam revision showed only the takeaway, key concepts and the evidence/examples/takeaways sections.
  - **Search:** "institutions" returned the Acemoglu summary, the brief and two session plans.
  - **Phone layout:** checked in 390-px frames (Command Center, Pre-reads, Study plan, Class prep, Priorities). The countdown and planner cards were fixed after this check.
- **Bugs found and fixed while testing:**
  - stale Term V tasks dominating today
  - today's capacity ignoring classes and time already gone
  - notes scheduled as tasks
  - readings done via email still showing as missed
  - the next action recommending unreceived material
  - internal channels shown as syncs
  - catalogue seeding before migrations on a fresh database
  - the planner crashing without an hours setting
  - completion looking tasks up at the wrong time

### Remaining issues / not done
- **AI Tutor chat:** open-ended conversation ("explain this differently", "analyse this case with me") needs a live AI model connected to the app. None is set up (no API key in the app). Practice is generated from stored summaries only. Decide whether to add an Anthropic API key, or keep using Claude Code for chat.
- **Slide Intelligence for Term VI:** no Term VI slides have arrived yet. Slide-wise extraction, concept explanations, revision notes and practice questions exist only for the Term V decks (MK-211, EC-235). The ingestion pipeline (`ingest/extract.py`) is unchanged and will handle new decks when they're shared.
- **Page references:** only where the source has page numbers (Puga, Acemoglu). The BC-227 book readings, the ETM handout and Geltner chapters haven't been received, so they show "Not received".
- **Older briefs:** briefs written before this upgrade are free-form. They display under "Questions and discussion points". New ones from the daily sync follow the structured format.
- **Conflict detection:** conflicts are detected for course names, duplicate tasks and weights that don't add up to 100%. Conflicts between an email and an outline on weights are only flagged when the sync records them; there is no automatic cross-source comparison yet.
- **"Expected improvement" factor:** it is computed per course (`gain`) but not yet shown or used in the label.
- **Planner assumptions:** the study day is taken to end at 23:00, and class time counts 75 minutes per session.
- **Phone layout:** checked in narrow frames on desktop Chrome, not on a real phone.
- **Session numbers:** still estimated from the timetable until confirmed by email, Courseweb or you ("This class is S2 ✓").

---

## 10 December 2026: WhatsApp class-group sync
- **New** `api/src/academiq/ingest/whatsapp.py`: reads WhatsApp Desktop's local store **read-only**. It only looks at groups named with the `whatsapp_group_prefix` setting (default `T6:`); personal chats are never opened. PDF/PPT files are matched to a session of the course plan from the caption, copied to `data/materials/<course>/`, extracted and registered with source `whatsapp:<message id>` (kind `manual`). Links are reported. Files not yet downloaded in WhatsApp are listed as waiting.
- `register.py`: WhatsApp sources are stored as kind `manual`, noted "Course material (WhatsApp class group)".
- `sync.py --context`: new `local_materials` (extracted files for upcoming sessions, with the `.md` text path).
- `sync_prompt.md` step 4b: summarise from `local_materials` first.
- `daily_sync.sh`: pass 0 (WhatsApp, no AI) runs before the Gmail pass.
- First run: MK-218 Vikatan (S1), Amul (S2), Dropbox (S4). Backup in `data/backup-pre-whatsapp-2026-12-10/`.
