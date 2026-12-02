import json
from datetime import date, datetime

import pytest

from academiq import db


@pytest.fixture()
def tmpdb(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    db.init()
    cal = [
        {"start": "2026-11-30", "end": "2027-01-03", "label": "Pre-mid classes", "kind": "classes"},
        {"start": "2027-01-04", "end": "2027-01-08", "label": "Mid-term exams", "kind": "exam"},
        {"start": "2027-01-11", "end": "2027-02-21", "label": "Post-mid classes", "kind": "classes"},
        {"start": "2027-02-05", "end": "2027-02-12", "label": "Final placements (no classes)", "kind": "admin"},
    ]
    with db.tx() as c:
        c.execute("insert into setting values ('current_term', 'T6'), ('term_calendar', ?)", (json.dumps(cal),))
        c.execute("insert into course (code, name, term, half, room) values ('PP-281', 'Real Estate', 'T6', 'full', 'L-4')")
        c.execute("insert into course (code, name, term, half, room) values ('EC/HR-263', 'ETM', 'T6', 'pre', 'N-22')")
        c.executemany("insert into class_slot (course_code, day, start) values (?,?,?)",
                      [("PP-281", "Mon", "16:15"), ("PP-281", "Wed", "14:30"), ("EC/HR-263", "Mon", "10:15"), ("EC/HR-263", "Wed", "10:15")])
        c.execute("insert into component (course_code, name, weight, status) values ('PP-281', 'Class participation', 10, 'confirmed')")
    return tmp_path


def test_sessions_numbered_from_timetable_skipping_exam_and_placement_weeks(tmpdb):
    from academiq.agenda import meetings

    with db.tx() as c:
        ms = meetings(c, "PP-281")
    assert [(m.session, m.day.isoformat()) for m in ms[:3]] == [(1, "2026-11-30"), (2, "2026-12-02"), (3, "2026-12-07")]
    days = {m.day.isoformat() for m in ms}
    assert "2027-01-04" not in days and "2027-02-08" not in days
    assert max(m.session or 0 for m in ms) == 20


def test_anchor_and_cancellation_renumber(tmpdb):
    from academiq.agenda import meetings

    with db.tx() as c:
        c.execute("insert into session_date (course_code, session_no, date, start, status) values ('PP-281', 2, '2026-12-02', '14:30', 'cancelled')")
        ms = meetings(c, "PP-281")
        assert [(m.session, m.day.isoformat()) for m in ms[:3]] == [(1, "2026-11-30"), (2, "2026-12-07"), (3, "2026-12-09")]
        c.execute("delete from session_date")
        c.execute("insert into session_date (course_code, session_no, date, start, status) values ('PP-281', 5, '2026-12-07', '16:15', 'held')")
        ms = meetings(c, "PP-281")
        assert [(m.session, m.confirmed) for m in ms[2:4]] == [(5, True), (6, False)]


def test_sync_is_idempotent_and_respects_user_status(tmpdb):
    from academiq.ingest.sync import load

    bundle = {
        "sources": [{"id": "gmail:x1", "kind": "email", "subject": "Readings"}],
        "items": [{"key": "gmail:x1#s2", "course": "PP-281", "kind": "reading", "title": "Puga 2010", "session": 2, "source": "gmail:x1"},
                  {"key": "gmail:x1#bad", "course": "ZZ-999", "kind": "reading", "title": "Unknown course"}],
        "sessions": [{"course": "PP-281", "session": 2, "title": "Why cities exist", "readings": [{"title": "Puga (2010), agglomeration", "kind": "reading"}]}],
        "run": {"channels": {"gmail": "ok", "courseweb": "skipped: logged out"}},
    }
    s1 = load(bundle)
    assert s1["new"] == 1 and len(s1["skipped"]) == 1
    with db.tx() as c:
        c.execute("update prep_item set status = 'done'")
    s2 = load(bundle)
    assert s2["new"] == 0 and s2["updated"] == 1
    with db.tx() as c:
        assert c.execute("select status from prep_item").fetchone()[0] == "done"
        assert {r[0] for r in c.execute("select status from sync_run")} == {"ok", "skipped"}


def test_brief_merges_emailed_reading_and_reports_cp(tmpdb):
    from academiq.agenda import IST, upcoming
    from academiq.ingest.sync import load

    load({"items": [{"key": "k1", "course": "PP-281", "kind": "reading", "title": "Puga (2010), The Magnitude...", "session": 2}],
          "sessions": [{"course": "PP-281", "session": 2, "title": "Why cities exist",
                        "readings": [{"title": "Puga (2010), Magnitude", "kind": "reading"}, {"title": "Geltner ch 3", "kind": "reading", "note": "recommended"}]}]})
    with db.tx() as c:
        b = next(x for x in upcoming(c, datetime(2026, 12, 2, 9, 0, tzinfo=IST), days=1) if x["code"] == "PP-281")
    assert b["session"] == 2 and b["items"] == []
    assert b["plan"]["readings"][0].get("itemId") and b["plan"]["readings"][1]["optional"]
    assert b["cp"]["weight"] == 10


def test_pre_class_reminder_fires_once(tmpdb, monkeypatch):
    from academiq import remind
    from academiq.agenda import IST

    sent = []
    monkeypatch.setattr(remind, "notify", lambda *a: sent.append(a))
    now = datetime(2026, 12, 2, 13, 45, tzinfo=IST)  # PP-281 at 14:30 is 45 min away
    assert remind.pre_class(now, dry=False) == 1
    assert remind.pre_class(now, dry=False) == 0
    assert sent[0][0].startswith("PP-281 S2")


def test_prereads_match_summaries_to_readings(tmpdb):
    from datetime import date

    from academiq.agenda import prereads
    from academiq.ingest.sync import load

    load({"sessions": [{"course": "PP-281", "session": 2, "title": "Why cities exist",
                        "readings": [{"title": "Puga (2010), Magnitude", "kind": "reading"}, {"title": "Geltner ch 3", "kind": "reading"}]}],
          "summaries": [{"course": "PP-281", "session": 2, "title": "Puga (2010), Magnitude", "basis": "full_text",
                         "read_minutes": 35, "body_md": "> **In one line:** x"}]})
    with db.tx() as c:
        p = prereads(c, date(2026, 12, 2))
    cls = next(x for x in p["classes"] if x["code"] == "PP-281")
    assert (cls["total"], cls["summarised"], cls["readMinutes"]) == (2, 1, 35)
    assert cls["readings"][0]["summary"]["basis"] == "full_text" and cls["readings"][1]["summary"] is None


def test_catalog_flags_uncertain_names_and_keeps_user_corrections(tmpdb):
    from academiq import catalog

    with db.tx() as c:
        c.execute("insert into term_result (term, course_code, credits, points, title) values ('Term IV', 'MOC', 3, 6, 'Management of Change')")
        catalog.seed(c)
        cat = catalog.catalog(c)
        assert cat["PP-281"]["status"] == "verified" and cat["PP-281"]["name"] == "Real Estate"
        assert cat["MOC"]["status"] == "needs_verification"
        catalog.set_name(c, "PP-281", "Development and Management of Real Estate", None)
        catalog.seed(c)  # a re-seed must not overwrite your correction
        assert catalog.name(c, "PP-281") == "Development and Management of Real Estate"
        assert c.execute("select name from course where code = 'PP-281'").fetchone()[0] == "Development and Management of Real Estate"


def test_planner_completion_persists_and_undo_restores(tmpdb):
    from academiq import planner
    from academiq.agenda import IST
    from academiq.ingest.sync import load

    load({"sessions": [{"course": "PP-281", "session": 3, "title": "Cities", "readings": [{"title": "Puga (2010), Magnitude", "kind": "reading"}]}]})
    now = datetime(2026, 12, 4, 9, 0, tzinfo=IST)  # PP-281 S3 is Mon 7 Dec 16:15
    with db.tx() as c:
        open_, _ = planner.pool(c, now)
        key = next(t.key for t in open_ if t.kind == "read")
        sched = planner.schedule(c, now)
        assert any(t["key"] == key for d in sched["days"] for t in d["tasks"])
        planner.complete(c, key, "done", 35, now.date())
        assert key not in {t.key for t in planner.pool(c, now)[0]}
        assert planner.schedule(c, now)["recentDone"][0]["title"].startswith("Puga")
        planner.undo(c, key)
        assert key in {t.key for t in planner.pool(c, now)[0]}


def test_missed_reading_and_day_capacity(tmpdb):
    from academiq import planner
    from academiq.agenda import IST
    from academiq.ingest.sync import load

    load({"sessions": [{"course": "PP-281", "session": 1, "title": "Rights", "readings": [{"title": "Cape Wind case", "kind": "case"}]}]})
    with db.tx() as c:
        _, missed = planner.pool(c, datetime(2026, 12, 1, 9, 0, tzinfo=IST))  # S1 was Mon 30 Nov
        assert [t.title for t in missed] == ["Cape Wind case"]
        planner.set_day_hours(c, date(2026, 12, 2), 2)
        assert planner._capacity(c, date(2026, 12, 2)) == 120


def test_checks_and_search(tmpdb):
    from academiq.home import checks, search
    from academiq.ingest.sync import load

    load({"items": [{"key": "a", "course": "PP-281", "kind": "assignment", "title": "Assignment 1", "due_at": "2026-12-10T23:59"},
                    {"key": "b", "course": "PP-281", "kind": "assignment", "title": "Assignment 1", "due_at": "2026-12-11T23:59"}],
          "sessions": [{"course": "PP-281", "session": 2, "title": "Why cities exist", "topics": "bid-rent theory", "readings": []}]})
    with db.tx() as c:
        cs = checks(c)
        assert any(x["area"] == "Tasks" and x["level"] == "problem" for x in cs)  # same task, different deadlines
        assert search(c, "bid-rent")[0]["type"] == "Session plan"
