"""Facts extracted on 2026-11-18 from the student's IIM Calcutta Gmail and Google Drive (read-only).

Every value below cites its source row. Nothing here is inferred: where a mark isn't in any email it is stored as
`held_unknown` (assessed, mark not available) rather than guessed.
"""

from __future__ import annotations

from academiq.db import audit, init, tx

GM = "https://mail.google.com/mail/#all/"

SOURCES = [
    # id, kind, url, sender, subject, sent_at, note
    ("drive:10zKbUiTe0e7YYIdh0bAPAu_BFyDoNLAF", "drive", "https://drive.google.com/file/d/10zKbUiTe0e7YYIdh0bAPAu_BFyDoNLAF/view",
     "pgprep@email.iimcal.ac.in", "TERM-V (2026-27) Course List_62nd Batch.xlsx", "2026-08-09T10:51:18Z", "Official list of optional courses with credits"),
    ("drive:165xeHsmWzx8keL9gWBLA296fErRVWWgo", "drive", "https://drive.google.com/file/d/165xeHsmWzx8keL9gWBLA296fErRVWWgo/view",
     "pgprep@email.iimcal.ac.in", "EC-235_The Economics of Corporate Sustainability_2026-27.pdf", "2026-07-21T09:21:14Z", "Course outline"),
    ("drive:1egvEhYz1cNbDUmNf6q6ufMt5EKB4_L8X", "drive", "https://drive.google.com/file/d/1egvEhYz1cNbDUmNf6q6ufMt5EKB4_L8X/view",
     "pgprep@email.iimcal.ac.in", "MK-211_Integrated Marketing Communication_2026-27.doc", "2026-07-21T10:00:08Z", "Course registration outline"),
    ("gmail:1a1d4164c7f206e6", "email", GM + "thread-f:1881732120417797862", "pgpoffice@iimcal.ac.in",
     "End-Term Examination Schedule for MBA Term-V (2026-27) - MBA 62nd Batch", "2026-11-13T08:46:21Z",
     "Attachment: End-Term Examination Schedule for Term-V (2026-27)_62nd Batch (Revised).xlsx, dated 10 Nov 2026"),
    ("gmail:1a08f2ed5420f611", "email", GM + "thread-f:1876016345932428817", "ta@example.edu",
     "Reminder: Team Formation, Case Analysis, Project & Attendance Deadlines", "2026-09-11T06:36:05Z", None),
    ("gmail:1a1ca117974408b4", "email", GM + "thread-f:1881555867028162740", "ta@example.edu",
     "Case presentation assessment – Group 24", "2026-11-11T10:04:26Z", None),
    ("gmail:1a1ede21becbb353", "email", GM + "thread-f:1882185930803753811", "ta@example.edu",
     "HP case submission - Group 24", "2026-11-18T08:59:03Z", None),
    ("gmail:1a1ee8499e58cf54", "email", GM + "thread-f:1882197097174323028", "ta@example.edu",
     "Final marks (out of 20) - Group 24", "2026-11-18T11:56:32Z", None),
    ("gmail:1a1490dbc5b2df97", "email", GM + "thread-f:1879286218109411223", "ta@example.edu",
     "Group Assignments, White Paper Project and Upcoming Class Schedule", "2026-10-17T08:50:39Z", None),
    ("gmail:1a1daa854aacf531", "email", GM + "thread-f:1881847708770956593", "faculty@example.edu",
     "End-term exams: calculators", "2026-11-14T15:23:07Z", None),
    ("gmail:1a1da5974f2d2076", "email", GM + "thread-f:1881842288597737590", "faculty@example.edu",
     "3rd class test plus case discussion", "2026-11-14T13:56:57Z", None),
    ("gmail:1a1dae566545e4fc", "email", GM + "thread-f:1876236826949980841", "faculty@example.edu",
     "Re: Group assignments", "2026-11-14T16:29:50Z", "Group report deadline 23:59, 13 Nov 2026"),
]  # fmt: skip

COURSES = [
    dict(code="EC-235", name="The Economics of Corporate Sustainability", credits=3, term="Term V 2026-27",
         faculty="Prof. Runa Sarkar (CC); TA", exam_at="2026-11-23T18:00", exam_end="2026-11-23T19:30",
         exam_mode="open_book", exam_venue="Amphi (East-150), A-105, A-104", exam_notes=None,
         credits_source="drive:10zKbUiTe0e7YYIdh0bAPAu_BFyDoNLAF", exam_source="gmail:1a1d4164c7f206e6",
         outline_source="drive:165xeHsmWzx8keL9gWBLA296fErRVWWgo"),
    dict(code="MK-211", name="Integrated Marketing Communication", credits=3, term="Term V 2026-27",
         faculty="Prof. Koushiki Choudhury (CC); Prof. D P Ghosh (VF); TA",
         exam_at="2026-11-25T10:00", exam_end="2026-11-25T11:30", exam_mode="closed_book", exam_venue="L-3, A-105",
         exam_notes="Bring your own calculator; sharing not permitted; no phones (D P Ghosh, 14 Nov)",
         credits_source="drive:10zKbUiTe0e7YYIdh0bAPAu_BFyDoNLAF", exam_source="gmail:1a1d4164c7f206e6",
         outline_source="drive:1egvEhYz1cNbDUmNf6q6ufMt5EKB4_L8X"),
]  # fmt: skip

# (course, name, weight, best_of, is_end_term, status, source, note, items[(name, out_of, obtained, status, source, due)])
COMPONENTS = [
    ("EC-235", "Case analyses (2 × 5%) + case presentation (10%)", 20, None, False, "confirmed",
     "drive:165xeHsmWzx8keL9gWBLA296fErRVWWgo",
     "Case presentation + HP case submission; final combined mark (out of 20) comes from the TA's email.",
     [("Case component total", 20, None, "pending", "gmail:1a1ee8499e58cf54", None)]),
    ("EC-235", "Team project: white paper + presentation", 30, None, False, "conflict",
     "gmail:1a08f2ed5420f611",
     ("Outline (Jul) says report 20% + presentation 10%; TA email (11 Sep, newer) says 15 + 15 marks. Total 30 either way. "
      "Absence from sessions 17, 19, 20 deducts 0.5 marks per person per class from the group mark."),
     [("White paper (submitted 18 Nov)", 15, None, "pending", "gmail:1a08f2ed5420f611", "2026-11-18"),
      ("Team presentation (18/20 Nov)", 15, None, "pending", "gmail:1a08f2ed5420f611", "2026-11-20")]),
    ("EC-235", "End-term (open book)", 50, None, True, "confirmed", "drive:165xeHsmWzx8keL9gWBLA296fErRVWWgo",
     "Mon 23 Nov 2026, 6:00–7:30 PM", [("End-term", 100, None, "pending", "gmail:1a1d4164c7f206e6", "2026-11-23T18:00")]),
    ("MK-211", "Class participation", 15, None, False, "confirmed", "drive:1egvEhYz1cNbDUmNf6q6ufMt5EKB4_L8X",
     "Case discussions (Ariel, Crescent Pure, Under Armour, Dove, Old Spice) are evaluated for participation.",
     [("Class participation", 100, None, "held_unknown", "drive:1egvEhYz1cNbDUmNf6q6ufMt5EKB4_L8X", None)]),
    ("MK-211", "Class tests (best 2 of 3)", 20, 2, False, "confirmed", "drive:1egvEhYz1cNbDUmNf6q6ufMt5EKB4_L8X",
     "Third and last test held 17 Nov on the Old Spice case. Marks not found in email: enter them when known (scale assumed /100 until you enter the real one).",
     [("Class test 1", 100, None, "held_unknown", "drive:1egvEhYz1cNbDUmNf6q6ufMt5EKB4_L8X", None),
      ("Class test 2", 100, None, "held_unknown", "drive:1egvEhYz1cNbDUmNf6q6ufMt5EKB4_L8X", None),
      ("Class test 3 (Old Spice, 17 Nov)", 100, None, "held_unknown", "gmail:1a1da5974f2d2076", "2026-11-17")]),
    ("MK-211", "Group assignment (consumer research report)", 25, None, False, "confirmed", "drive:1egvEhYz1cNbDUmNf6q6ufMt5EKB4_L8X",
     "Group 3; report due 23:59, 13 Nov 2026.",
     [("Group report", 100, None, "held_unknown", "gmail:1a1dae566545e4fc", "2026-11-13")]),
    ("MK-211", "End-term (closed book)", 40, None, True, "confirmed", "drive:1egvEhYz1cNbDUmNf6q6ufMt5EKB4_L8X",
     "Wed 25 Nov 2026, 10:00–11:30 AM. Calculators required.",
     [("End-term", 100, None, "pending", "gmail:1a1d4164c7f206e6", "2026-11-25T10:00")]),
]  # fmt: skip

CONFLICTS = [
    ("EC-235", "Project split between report and presentation", "gmail:1a08f2ed5420f611", "drive:165xeHsmWzx8keL9gWBLA296fErRVWWgo",
     "Used the newer TA email (15 + 15). Doesn't change any calculation: both parts are still pending and total 30%."),
]  # fmt: skip

SETTINGS = {"hours_per_day": "7", "target_pct": "70"}


def run() -> None:
    init()
    with tx() as c:
        for s in SOURCES:
            c.execute(
                "insert into source (id, kind, url, sender, subject, sent_at, note) values (?,?,?,?,?,?,?) "
                "on conflict(id) do update set url=excluded.url, subject=excluded.subject, note=excluded.note",
                s,
            )
        for co in COURSES:
            cols = ", ".join(co)
            c.execute(
                f"insert into course ({cols}) values ({', '.join('?' for _ in co)}) on conflict(code) do update set "
                + ", ".join(f"{k}=excluded.{k}" for k in co if k != "code"),
                tuple(co.values()),
            )
            c.execute("insert into prep (course_code) values (?) on conflict do nothing", (co["code"],))
        if c.execute("select count(*) from component").fetchone()[0] == 0:  # don't clobber entered marks
            for i, (code, name, w, best, end, status, src, note, items) in enumerate(COMPONENTS):
                cid = c.execute(
                    "insert into component (course_code, name, weight, best_of, is_end_term, status, source_id, note, sort) "
                    "values (?,?,?,?,?,?,?,?,?)",
                    (code, name, w, best, int(end), status, src, note, i),
                ).lastrowid
                for iname, out_of, obt, st, isrc, due in items:
                    c.execute(
                        "insert into item (component_id, name, out_of, obtained, status, source_id, due_at) values (?,?,?,?,?,?,?)",
                        (cid, iname, out_of, obt, st, isrc, due),
                    )
            for code, topic, used, other, res in CONFLICTS:
                c.execute(
                    "insert into conflict (course_code, topic, used_source, other_source, resolution) values (?,?,?,?,?)",
                    (code, topic, used, other, res),
                )
        for k, v in SETTINGS.items():
            c.execute("insert into setting (key, value) values (?,?) on conflict do nothing", (k, v))
        audit(c, "system", "seed", "facts from Gmail + Drive extracted 2026-11-18")


if __name__ == "__main__":
    run()
    print("seeded")
