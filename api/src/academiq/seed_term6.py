"""Term VI 2026-27 facts (read 26–27 Nov 2026 from the MBA reps' Drive folder, the PGP Office class schedule and email).

Run once: `uv run python -m academiq.seed_term6`. It adds the six Term VI courses (MK-218 replaced the requested MI-296 on 29 Nov), their evaluation components (all
pending), weekly class slots and exam windows, and makes Term VI the current term. Term V rows are left untouched:
their grades are still awaited and keep feeding the CGPA pages.
"""

from __future__ import annotations

from academiq.db import audit, init, tx

TERM = "Term VI 2026-27"
DRV = "https://drive.google.com/file/d/{}/view"
GM = "https://mail.google.com/mail/#all/"

SOURCES = [
    ("drive:1ZP-98OA6lSMgKVlbSdXGxWjUtz3uD4oz", "drive", DRV.format("1ZP-98OA6lSMgKVlbSdXGxWjUtz3uD4oz"), "pgprep@email.iimcal.ac.in",
     "TERM-VI (2026-27) Course List_62nd Batch.xlsx", "2026-10-24T07:48:22Z", "Official Term VI course list with credits"),
    ("manual:term6-class-schedule", "manual", None, "PGP Office",
     "Class Schedule for Term-VI (2026-27)_62nd Batch.xlsx", "2026-11-13T00:00:00Z",
     "Dated 9 Nov 2026; email attachment saved to Downloads. Weekly slots, rooms and the term calendar (mid-terms 4–8 Jan, end-terms 22–26 Feb)."),
    ("gmail:1a21bbb61ef13d02", "email", GM + "thread-f:1881744922955711734|msg-f:1882992510095146242", "pgpoffice@iimcal.ac.in",
     "Re: Class Schedule for MBA Term-VI (AY: 2026-27)", "2026-11-27T06:39:37Z",
     "Re-issued schedule with day-wise dates for outstation visiting faculty. Weekly grid identical to the 9 Nov version."),
    ("manual:edtex-confirmed", "manual", None, "Edtex", "Edtex confirmed courses (screenshot)", "2026-11-26T00:00:00Z",
     "BC-227, EC/HR-263, EC-265, PP-281, PP-265 confirmed (26 Nov)"),
    ("gmail:1a216c450f3713ee", "email", GM + "thread-f:1a2144b4ae471314", "pgprep@email.iimcal.ac.in",
     "Urgent – Credits Below Minimum Requirement – Course Addition", "2026-11-26T00:00:00Z",
     "Course-addition form (first come, first served). Allotment gave MK-218 Product Management (user, 29 Nov 2026)."),
    ("drive:1fTqaaOoevtrcDyIu8huOUpwfeONw4qAb", "drive", DRV.format("1fTqaaOoevtrcDyIu8huOUpwfeONw4qAb"), "pgprep@email.iimcal.ac.in",
     "Course Outline_Applied Imagination_ Lessons from Indian Classical Music_MBA_Term V_2026.pdf", "2026-10-16T05:29:20Z", "Course outline (content says 2026-27 Term VI)"),
    ("drive:1lZ0q3bGVV1hCbbosWp1uo11HaCj37O1P", "drive", DRV.format("1lZ0q3bGVV1hCbbosWp1uo11HaCj37O1P"), "pgprep@email.iimcal.ac.in",
     "ETM_Outline_Term6_2026.pdf", "2026-10-16T05:36:37Z", "Course outline"),
    ("drive:1azU-u38Fs0h854sTWA5iLMW6k-30fmcX", "drive", DRV.format("1azU-u38Fs0h854sTWA5iLMW6k-30fmcX"), "pgprep@email.iimcal.ac.in",
     "Sim_Eco_DM_MBA_Term6_PostMid.pdf", "2026-10-19T02:58:57Z", "Course outline"),
    ("drive:1VMMv-syheQYId_-agkK514lAMVYcUBD0", "drive", DRV.format("1VMMv-syheQYId_-agkK514lAMVYcUBD0"), "pgprep@email.iimcal.ac.in",
     "Develoment and Management of Real Estate 2026-27.docx", "2026-10-18T11:10:20Z", "Course outline"),
    ("drive:1PhLPoG8t-yCdIzuOMQqXMqJJzxiyNzvi", "drive", DRV.format("1PhLPoG8t-yCdIzuOMQqXMqJJzxiyNzvi"), "pgprep@email.iimcal.ac.in",
     "Course Outline_IBH _MBA_Term_VI_2026-27.docx", "2026-10-18T00:47:42Z", "Course outline (2026-27: adds a closed-book mid-term)"),
    ("manual:edtex-confirmed-29nov", "manual", None, "Edtex", "Edtex confirmed courses (screenshot, 29 Nov)", "2026-11-29T00:00:00Z",
     "Six confirmed courses incl. MK-218 Product Management (Prof. Prashant Mishra CC, Prof. Vishal Haria VF, 3 cr); MI-296 not allotted"),
    ("drive:1ALvjVOUVuRuR4hOWEBUrxnwOe9Xjge6l", "drive", DRV.format("1ALvjVOUVuRuR4hOWEBUrxnwOe9Xjge6l"), "pgprep@email.iimcal.ac.in",
     "MK-218_Product Management_2025-26.docx", "2025-10-18T12:20:56Z", "Last year's outline (61st batch); no 2026-27 outline found yet"),
]  # fmt: skip

LIST, SCHED = "drive:1ZP-98OA6lSMgKVlbSdXGxWjUtz3uD4oz", "gmail:1a21bbb61ef13d02"

SCHEDULE_NOTE = ("Re-issued by the PGP Office on 27 Nov 2026: the weekly grid is unchanged (checked cell by cell against the 9 Nov "
                 "version). It adds exact dates for six visiting-faculty courses, including your MK-218 Product Management (allotted "
                 "on the course-addition form in place of MI-296): Thu 16:15 & 18:00 and Fri 10:15 & 12:00 in Amphi East-150, "
                 "only in visit weeks 10–11 Dec, 17–18 Dec, 14–15 Jan, 21–22 Jan and 28–29 Jan.")

COURSES = [
    dict(code="BC-227", name="Applied Imagination: Music, Improvisation and the Architecture of Resonance", credits=3,
         faculty="Prof. Nandita Roy (CC); Dr. Rajeeb Chakraborty (VF)", half="full", room="MCHV", enrolment="confirmed",
         exam_at=None, exam_end=None, exam_mode=None, exam_kind=None, exam_tba=0,
         exam_notes="No written exam. The mid-term is a live 'Tuned Pitch' performance (25%).",
         outline_source="drive:1fTqaaOoevtrcDyIu8huOUpwfeONw4qAb"),
    dict(code="EC/HR-263", name="Economics of Talent Management", credits=1.5, faculty="Prof. Tanika Chakraborty",
         half="pre", room="N-22", enrolment="confirmed",
         exam_at="2027-01-04T09:00", exam_end="2027-01-08T18:00", exam_mode=None, exam_kind="End-term", exam_tba=1,
         exam_notes="Pre-mid course: its end-term falls in the mid-term week, 4–8 Jan. Exact date and mode not announced yet.",
         outline_source="drive:1lZ0q3bGVV1hCbbosWp1uo11HaCj37O1P"),
    dict(code="EC-265", name="Simulations of Economic Decision Making", credits=1.5, faculty="Prof. Somdeep Chatterjee",
         half="post", room="FinLab", enrolment="confirmed",
         exam_at=None, exam_end=None, exam_mode=None, exam_kind=None, exam_tba=0,
         exam_notes="No exam. MobLab simulations every class; bring a laptop or tablet.",
         outline_source="drive:1azU-u38Fs0h854sTWA5iLMW6k-30fmcX"),
    dict(code="PP-281", name="Development and Management of Real Estate", credits=3, faculty="Prof. Rima Mondal",
         half="full", room="L-4", enrolment="confirmed",
         exam_at="2027-02-22T09:00", exam_end="2027-02-26T18:00", exam_mode=None, exam_kind="End-term", exam_tba=1,
         exam_notes="End-term week 22–26 Feb. Exact date and mode not announced yet.",
         outline_source="drive:1VMMv-syheQYId_-agkK514lAMVYcUBD0"),
    dict(code="PP-265", name="Indian Business History", credits=3,
         faculty="Prof. Rajesh Bhattacharya (CC); Prof. Raj Sekhar Basu (VF)", half="full", room="L-51", enrolment="confirmed",
         exam_at="2027-01-04T09:00", exam_end="2027-01-08T18:00", exam_mode="closed_book", exam_kind="Mid-term", exam_tba=1,
         exam_notes="In-class, closed-book mid-term in the mid-term week, 4–8 Jan. No end-term exam.",
         outline_source="drive:1PhLPoG8t-yCdIzuOMQqXMqJJzxiyNzvi"),
    dict(code="MK-218", name="Product Management", credits=3,
         faculty="Prof. Prashant Mishra (CC); Prof. Vishal Haria (VF)", half="full", room="Amphi East-150", enrolment="confirmed",
         exam_at="2027-02-22T09:00", exam_end="2027-02-26T18:00", exam_mode=None, exam_kind="End-term", exam_tba=1,
         exam_notes="Visiting-faculty course: 20 sessions in 5 two-day visits (10–11 Dec, 17–18 Dec, 14–15 Jan, 21–22 Jan, 28–29 Jan). End-term (40% in last year's outline) in the 22–26 Feb week; date and mode not announced yet.",
         outline_source="drive:1ALvjVOUVuRuR4hOWEBUrxnwOe9Xjge6l"),
]  # fmt: skip

# course, component, weight, is_exam, status, note
COMPONENTS = [
    ("BC-227", "Class participation & live exercises", 20, False, "confirmed", None),
    ("BC-227", "Riyaz (practice) journal", 15, False, "confirmed", None),
    ("BC-227", "The Tuned Pitch (mid-term performance)", 25, False, "confirmed", "Live pitch, not a written exam."),
    ("BC-227", "Capstone project presentation", 40, False, "confirmed", "Sessions 19–20."),
    ("EC/HR-263", "In-class games", 10, False, "confirmed", None),
    ("EC/HR-263", "Project presentation", 30, False, "confirmed", "Session 9."),
    ("EC/HR-263", "End-term exam", 60, True, "confirmed", "Mid-term week, 4–8 Jan."),
    ("EC-265", "Class participation", 10, False, "confirmed", None),
    ("EC-265", "Take-home assignments", 40, False, "confirmed", None),
    ("EC-265", "Group project", 50, False, "confirmed", "Presented in session 10."),
    ("PP-281", "Class participation", 10, False, "confirmed", None),
    ("PP-281", "Assignments", 40, False, "confirmed", None),
    ("PP-281", "Project presentation", 15, False, "confirmed", "Session 20."),
    ("PP-281", "End-term exam", 35, True, "confirmed", "End-term week, 22–26 Feb."),
    ("PP-265", "Mid-term exam (in-class, closed book)", 40, True, "confirmed", "Mid-term week, 4–8 Jan. New this year."),
    ("PP-265", "Group project presentation & report", 40, False, "confirmed", "Sessions 18–20."),
    ("PP-265", "Class participation", 20, False, "confirmed", None),
    ("MK-218", "Individual assignments / quiz / class participation", 30, False, "estimated", "From the 2025-26 outline."),
    ("MK-218", "Group project", 30, False, "estimated", "From the 2025-26 outline."),
    ("MK-218", "End-term exam", 40, True, "estimated", "From the 2025-26 outline. End-term week, 22–26 Feb."),
]  # fmt: skip

MK218_THU = "2026-12-10,2026-12-17,2027-01-14,2027-01-21,2027-01-28"
MK218_FRI = "2026-12-11,2026-12-18,2027-01-15,2027-01-22,2027-01-29"

# course, day, start[, dates] (dates = only these days; omitted = every week of the course's half)
SLOTS = [
    ("EC/HR-263", "Mon", "10:15"), ("EC/HR-263", "Wed", "10:15"),
    ("MK-218", "Thu", "16:15", MK218_THU), ("MK-218", "Thu", "18:00", MK218_THU),
    ("MK-218", "Fri", "10:15", MK218_FRI), ("MK-218", "Fri", "12:00", MK218_FRI),
    ("EC-265", "Tue", "14:30"), ("EC-265", "Thu", "14:30"),
    ("PP-281", "Mon", "16:15"), ("PP-281", "Wed", "14:30"),
    ("BC-227", "Wed", "16:15"), ("BC-227", "Fri", "14:30"),
    ("PP-265", "Wed", "18:00"), ("PP-265", "Sat", "14:30"),
]  # fmt: skip

CALENDAR = [
    ("2026-11-30", "2026-12-02", "Pay the Term VI fee (₹4,07,000) through the IIMC Payment Gateway", "admin"),
    ("2026-11-30", "2027-01-03", "Pre-mid classes", "classes"),
    ("2026-12-05", None, "Shopping-week drop window closes, 8:59 pm", "admin"),
    ("2027-01-04", "2027-01-08", "Mid-term exams: Talent Management end-term, Indian Business History mid-term", "exam"),
    ("2027-01-11", "2027-02-21", "Post-mid classes", "classes"),
    ("2027-02-05", "2027-02-12", "Final placements (no classes)", "admin"),
    ("2026-12-10", "2026-12-11", "Product Management visit 1 (Thu–Fri, sessions 1–4)", "classes"),
    ("2026-12-17", "2026-12-18", "Product Management visit 2 (sessions 5–8)", "classes"),
    ("2027-01-14", "2027-01-15", "Product Management visit 3 (sessions 9–12)", "classes"),
    ("2027-01-21", "2027-01-22", "Product Management visit 4 (sessions 13–16)", "classes"),
    ("2027-01-28", "2027-01-29", "Product Management visit 5 (sessions 17–20)", "classes"),
    ("2027-02-22", "2027-02-26", "End-term exams: Real Estate, Product Management", "exam"),
]


def run() -> None:
    import json

    init()
    with tx() as c:
        # MI-296 was requested but not allotted; MK-218 replaced it (29 Nov 2026). Cascades to its components, slots, prep.
        c.execute("delete from course where code = 'MI-296'")
        c.execute("delete from source where id = 'drive:1AuEdvi8p0sA2Fvr4wUDqTenp7SQVlR4p'")
        for s in SOURCES:
            c.execute(
                "insert into source (id, kind, url, sender, subject, sent_at, note) values (?,?,?,?,?,?,?) "
                "on conflict(id) do update set url=excluded.url, subject=excluded.subject, note=excluded.note",
                s,
            )
        for co in COURSES:
            row = {**co, "term": TERM, "credits_source": LIST,
                   "exam_source": SCHED if co["exam_at"] else co["outline_source"]}
            cols = ", ".join(row)
            c.execute(
                f"insert into course ({cols}) values ({', '.join('?' for _ in row)}) on conflict(code) do update set "
                + ", ".join(f"{k}=excluded.{k}" for k in row if k != "code"),
                tuple(row.values()),
            )
            c.execute("insert into prep (course_code) values (?) on conflict do nothing", (co["code"],))
        codes = [co["code"] for co in COURSES]
        have = {r[0] for r in c.execute(
            f"select distinct course_code from component where course_code in ({','.join('?' * len(codes))})", codes)}
        src = {co["code"]: co["outline_source"] for co in COURSES}
        for i, (code, name, w, exam, status, note) in enumerate(COMPONENTS):
            if code in have:  # never clobber marks entered later
                continue
            cid = c.execute(
                "insert into component (course_code, name, weight, is_end_term, status, source_id, note, sort) values (?,?,?,?,?,?,?,?)",
                (code, name, w, int(exam), status, src[code], note, i),
            ).lastrowid
            c.execute("insert into item (component_id, name, out_of, status, source_id) values (?,?,?,?,?)",
                      (cid, name, 100, "pending", src[code]))
        for code, day, start, *dates in SLOTS:
            room = next(co["room"] for co in COURSES if co["code"] == code)
            c.execute("insert into class_slot (course_code, day, start, room, source_id, dates) values (?,?,?,?,?,?) "
                      "on conflict do update set room=excluded.room, source_id=excluded.source_id, dates=excluded.dates",
                      (code, day, start, room, SCHED, dates[0] if dates else None))
        c.execute("insert into setting (key, value) values ('schedule_note', ?) on conflict(key) do update set value=excluded.value", (SCHEDULE_NOTE,))
        c.execute("insert into setting (key, value) values ('current_term', ?) on conflict(key) do update set value=excluded.value", (TERM,))
        c.execute("insert into setting (key, value) values ('term_calendar', ?) on conflict(key) do update set value=excluded.value",
                  (json.dumps([dict(zip(("start", "end", "label", "kind"), x)) for x in CALENDAR]),))
        audit(c, "system", "seed.term6", "Term VI courses, components, slots and calendar; current term set to Term VI")


if __name__ == "__main__":
    run()
    print("Term VI seeded")
