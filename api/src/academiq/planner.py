"""Adaptive study planner and the single task list the whole app shares.

Task pool (rebuilt on every request from live data, so it adapts as soon as anything changes):
  • read   — every required pre-reading for classes in the next 7 days (outline + emailed), due at class time
  • prep   — open items from email/Courseweb (assignments, quizzes, submissions, presentations, admin)
  • cp     — 15-min discussion prep for classes where participation is ≥ 15% of the grade
  • task   — fixed deliverables in the `task` table
  • revise — one revision task per session already held, for courses with a sit-down exam, due at the exam
Completing a task writes a row to study_log (persisted); it then drops out of the pool and the schedule refills.
Tasks whose deadline passed without being done are reported as missed (readings) or overdue (deliverables).

Scheduling: earliest deadline first, then priority; each day has a study-hour budget (setting `hours_per_day`, or a
per-day override in day_hours). Revision fills leftover time, at most 2 revision tasks per day. A task that cannot fit
before its deadline is still placed on its last possible day and flagged 'over capacity'.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta

from academiq import catalog
from academiq.agenda import IST, _cp_weight, _key, brief, meetings
from academiq.db import current_term

SCHEMA = """
create table if not exists study_log (
  id       integer primary key,
  task_key text not null,
  day      text not null,                      -- ISO date the work was done (IST)
  minutes  integer not null default 0,
  status   text not null check (status in ('done','skipped')),
  at       text not null default (datetime('now')),
  unique (task_key)
);
create table if not exists day_hours (
  day   text primary key,
  hours real not null check (hours >= 0 and hours <= 16)
);
"""

READ_MIN = {"case": 60, "reading": 40, "chapter": 45, "listening": 10, "video": 20, "exercise": 20}
PREP_MIN = {"assignment": 180, "quiz": 120, "submission": 45, "presentation": 180, "exam": 240, "admin": 30, "other": 30}
HORIZON = 7


@dataclass
class Task:
    key: str
    kind: str                 # read | prep | cp | task | revise
    course: str | None
    title: str
    minutes: int
    due: str | None           # ISO local datetime
    why: str
    weight: float             # % of the course grade this feeds (0 if unknown)
    detail: str | None = None
    link: str | None = None   # hash route in the app
    material: bool = True     # False = the text/brief hasn't arrived yet
    score: float = 0.0
    label: str = "Low"
    day: str | None = None    # scheduled day
    flags: list[str] = field(default_factory=list)


def init(c: sqlite3.Connection) -> None:
    c.executescript(SCHEMA)
    cols = {r[1] for r in c.execute("pragma table_info(study_log)")}
    for col in ("title", "course"):
        if col not in cols:
            c.execute(f"alter table study_log add column {col} text")


def _now() -> datetime:
    return datetime.now(IST)


def _credits(c) -> dict[str, float]:
    term = current_term(c)
    return {r["code"]: r["credits"] or 0 for r in c.execute("select code, credits from course where term = ?", (term,))}


def done_keys(c) -> dict[str, dict]:
    init(c)
    return {r["task_key"]: dict(r) for r in c.execute("select * from study_log")}


def _exam_courses(c, term: str) -> list[sqlite3.Row]:
    return c.execute("select code, exam_at, exam_kind, exam_mode from course where term = ? and exam_at is not null "
                     "and enrolment = 'confirmed'", (term,)).fetchall()


def pool(c: sqlite3.Connection, now: datetime | None = None) -> tuple[list[Task], list[Task]]:
    """All open tasks, and the ones that were missed/overdue."""
    now = now or _now()
    init(c)
    term = current_term(c)
    done = done_keys(c)
    tasks: list[Task] = []
    horizon = now + timedelta(days=HORIZON)
    codes = [r["code"] for r in c.execute("select code from course where term = ? and enrolment = 'confirmed'", (term,))]
    summaries = {(r["course_code"], r["session_no"], _key(r["title"])): r for r in c.execute("select * from reading_summary")}
    materials = {(r["course_code"], _key(r["title"])) for r in c.execute("select course_code, title from material")}
    closed_items = {(r["course_code"], r["session_no"], _key(r["title"])) for r in c.execute(
        "select course_code, session_no, title from prep_item where status <> 'open' and kind in ('reading','case')")}

    for code in codes:
        comps = c.execute("select name, weight from component where course_code = ?", (code,)).fetchall()
        cp_w, _ = _cp_weight(comps)
        for m in meetings(c, code):
            if m.status == "cancelled" or m.session is None or not (now - timedelta(days=2) <= m.at <= horizon):
                continue
            b = brief(c, m)
            due = m.at.strftime("%Y-%m-%dT%H:%M")
            plan_title = b["plan"]["title"] if b["plan"] else b["name"]
            reads = [r for r in (b["plan"] or {}).get("readings", []) if not r.get("optional")]
            reads += [{"title": i["title"], "kind": i["kind"], "itemId": i["id"]} for i in b["items"] if i["kind"] in ("reading", "case")]
            for r in reads:
                if r.get("kind") == "exercise" and "laptop" in r["title"].lower():
                    continue
                key = f"read:{code}:{m.session}:{_key(r['title'])}"
                if (code, m.session, _key(r["title"])) in closed_items:
                    continue
                s = summaries.get((code, m.session, _key(r["title"])))
                have_text = bool(s and s["basis"] != "general_knowledge") or bool(r.get("itemId")) or (code, _key(r["title"])) in materials
                tasks.append(Task(
                    key, "read", code, r["title"],
                    (s["read_minutes"] if s and s["read_minutes"] else READ_MIN.get(r.get("kind") or "reading", 40)),
                    due, f"Pre-reading for S{m.session} ({plan_title}); class participation {cp_w:g}%" if cp_w else
                    f"Pre-reading for S{m.session} ({plan_title})", cp_w,
                    detail="Summary ready on the Pre-reads page" if s and s["basis"] != "general_knowledge" else None,
                    link=f"#/prereads/{m.day.isoformat()}", material=have_text))
            if cp_w >= 15:
                tasks.append(Task(f"cp:{code}:{m.session}", "cp", code, f"Prepare 2 discussion points for S{m.session}: {plan_title}",
                                  15, due, f"Class participation is {cp_w:g}% of this course", cp_w, link="#/agenda",
                                  material=bool(b["brief"] or reads)))

    for r in c.execute("select p.*, s.url from prep_item p left join source s on s.id = p.source_id where p.status = 'open'"):
        if r["kind"] in ("reading", "case"):
            continue  # handled as class readings above
        if r["course_code"] and r["course_code"] not in codes:
            continue
        if r["kind"] == "other" and not r["due_at"] and not r["session_no"]:
            continue  # a note (office hours, last year's pattern), shown on Class prep, not a study task
        due = r["due_at"]
        if not due and r["session_no"] and r["course_code"]:
            m = next((m for m in meetings(c, r["course_code"]) if m.session == r["session_no"]), None)
            due = m.at.strftime("%Y-%m-%dT%H:%M") if m else None
        w = 0.0
        if r["component"]:
            ws = [float(x) for x in re.findall(r"(\d+(?:\.\d+)?)\s*%", r["component"])]
            w = sum(ws)
        tasks.append(Task(f"prep:{r['id']}", "prep", r["course_code"], r["title"], PREP_MIN.get(r["kind"], 30), due,
                          r["due_text"] or (f"Counts toward {r['component']}" if r["component"] else "From your email/Courseweb"),
                          w, detail=r["detail"], link="#/agenda"))

    for r in c.execute("select * from task where done = 0"):
        if r["course_code"] not in codes:
            continue  # a deliverable from an earlier term
        tasks.append(Task(f"task:{r['id']}", "task", r["course_code"], r["title"], int(r["hours"] * 60), r["due_at"],
                          "Fixed deliverable", r["weight"] or 0))

    for e in _exam_courses(c, term):
        exam_at = datetime.fromisoformat(e["exam_at"]).replace(tzinfo=IST)
        if exam_at < now:
            continue
        ew = sum(x["weight"] for x in c.execute("select weight from component where course_code = ? and is_end_term = 1", (e["code"],)))
        for m in meetings(c, e["code"]):
            if m.session is None or m.at >= now or m.at >= exam_at or m.status == "cancelled":
                continue
            p = c.execute("select title from session_plan where course_code = ? and session_no = ?", (e["code"], m.session)).fetchone()
            if not p or re.search(r"presentation", p["title"], re.IGNORECASE):
                continue
            tasks.append(Task(f"rev:{e['code']}:{m.session}", "revise", e["code"], f"Revise S{m.session}: {p['title']}", 30,
                              exam_at.strftime("%Y-%m-%dT%H:%M"),
                              f"{e['exam_kind'] or 'Exam'} ({ew:g}%) on {exam_at:%d %b}"
                              + (" · closed book: write a recall card" if e["exam_mode"] == "closed_book" else ""),
                              ew, link=f"#/sessions/{e['code']}"))

    open_, missed = [], []
    nowk = now.strftime("%Y-%m-%dT%H:%M")
    for t in tasks:
        if t.key in done:
            continue
        if t.due and t.due < nowk:
            if t.kind in ("read", "cp"):
                if t.due >= (now - timedelta(days=2)).strftime("%Y-%m-%dT%H:%M"):
                    t.flags.append("missed")
                    missed.append(t)
                continue
            t.flags.append("overdue")
        open_.append(t)
    _score(c, open_ + missed, now)
    return open_, missed


def _score(c, tasks: list[Task], now: datetime) -> None:
    credits = _credits(c)
    tot = sum(credits.values()) or 1
    for t in tasks:
        days = 30.0
        if t.due:
            days = max(0.25, (datetime.fromisoformat(t.due).replace(tzinfo=IST) - now).total_seconds() / 86400)
        urgency = 1 / days
        stake = max(t.weight, 5) / 100
        lever = (credits.get(t.course or "", 1.5) / tot) * len(credits) if credits else 1
        bonus = 1.5 if t.kind == "prep" and "overdue" in t.flags else 1.0
        if t.kind == "prep" and t.course is None:
            stake = 0.3  # programme-wide admin (fees, registration): important regardless of course weight
        t.score = round(urgency * stake * lever * bonus, 4)
    for t in tasks:
        t.label = label(t.score)


def label(score: float) -> str:
    """Absolute thresholds on the task score (≈ stake ÷ days left): 1 day before a 10%-item ≈ 0.1."""
    if score >= 0.25:
        return "Very High"
    if score >= 0.08:
        return "High"
    if score >= 0.02:
        return "Medium"
    return "Low"


def _capacity(c, d: date) -> float:
    r = c.execute("select hours from day_hours where day = ?", (d.isoformat(),)).fetchone()
    if r:
        return r[0] * 60
    r = c.execute("select value from setting where key = 'hours_per_day'").fetchone()
    return float(r[0] if r else 6) * 60  # default 6 h when the setting hasn't been made yet


def schedule(c: sqlite3.Connection, now: datetime | None = None, days: int = HORIZON) -> dict:
    now = now or _now()
    open_, missed = pool(c, now)
    today = now.date()
    done = done_keys(c)
    done_today = sum(v["minutes"] for v in done.values() if v["day"] == today.isoformat() and v["status"] == "done")
    cal = [today + timedelta(days=i) for i in range(days)]
    cap = {d: _capacity(c, d) for d in cal}
    end = now.replace(hour=23, minute=0, second=0, microsecond=0)
    class_left = 0.0
    for code in [r["code"] for r in c.execute("select code from course where term = ? and enrolment = 'confirmed'", (current_term(c),))]:
        for m in meetings(c, code):
            if m.day == today and m.status != "cancelled" and m.at + timedelta(minutes=75) > now:
                class_left += (m.at + timedelta(minutes=75) - max(now, m.at)).total_seconds() / 60
    free_today = max(0.0, (end - now).total_seconds() / 60 - class_left)
    cap[today] = max(0.0, min(cap[today] - done_today, free_today))
    used = {d: 0.0 for d in cal}
    rev_count = {d: 0 for d in cal}
    placed: dict[date, list[Task]] = {d: [] for d in cal}

    def last_day(t: Task) -> date:
        if not t.due:
            return cal[-1]
        due = datetime.fromisoformat(t.due)
        ld = due.date() if due.hour >= 12 or t.kind in ("prep", "task") else due.date() - timedelta(days=1)
        return max(today, min(ld, cal[-1]))

    musts = sorted([t for t in open_ if t.kind != "revise"], key=lambda t: (t.due or "9999", -t.score))
    for t in musts:
        if t.due and datetime.fromisoformat(t.due).date() > cal[-1]:
            continue  # beyond the horizon; shown under Upcoming
        ld = last_day(t)
        spot = next((d for d in cal if d <= ld and used[d] + t.minutes <= cap[d]), None)
        if spot is None:
            spot = ld
            t.flags.append("over capacity")
        used[spot] += t.minutes
        t.day = spot.isoformat()
        placed[spot].append(t)

    revs = sorted([t for t in open_ if t.kind == "revise"], key=lambda t: (t.due or "9999", -t.score, t.key))
    for t in revs:
        spot = next((d for d in cal if rev_count[d] < 2 and used[d] + t.minutes <= cap[d] and d <= last_day(t)), None)
        if spot is None:
            continue
        used[spot] += t.minutes
        rev_count[spot] += 1
        t.day = spot.isoformat()
        placed[spot].append(t)

    plan_days = []
    for d in cal:
        ts = sorted(placed[d], key=lambda t: ({"Very High": 0, "High": 1, "Medium": 2, "Low": 3}[t.label], t.due or "9999"))
        plan_days.append({"date": d.isoformat(), "hoursSet": round(_capacity(c, d) / 60, 1), "capacityMin": round(cap[d] + (done_today if d == today else 0)),
                          "plannedMin": round(used[d]), "tasks": [_out(c, t) for t in ts]})
    later = sorted([t for t in open_ if t.day is None and t.kind != "revise"], key=lambda t: t.due or "9999")
    unscheduled_rev = [t for t in open_ if t.day is None and t.kind == "revise"]
    completed_today = [dict(v) for v in done.values() if v["day"] == today.isoformat()]
    return {
        "now": now.strftime("%Y-%m-%dT%H:%M"),
        "days": plan_days,
        "upcoming": [_out(c, t) for t in later],
        "revisionBacklog": len(unscheduled_rev),
        "missed": [_out(c, t) for t in missed],
        "today": {"plannedMin": round(used[today]) + done_today, "doneMin": done_today, "completed": completed_today,
                  "capacityMin": round(_capacity(c, today))},
        "week": _week(c, today),
        "recentDone": [dict(r) | {"courseName": catalog.name(c, r["course"])} for r in c.execute(
            "select task_key, day, minutes, status, title, course from study_log where day >= ? order by at desc",
            ((today - timedelta(days=7)).isoformat(),))],
    }


def _week(c, today: date) -> list[dict]:
    """Completed study minutes for the last 7 days (planned-vs-done history)."""
    out = []
    for i in range(6, -1, -1):
        d = today - timedelta(days=i)
        m = c.execute("select coalesce(sum(minutes),0) from study_log where day = ? and status = 'done'", (d.isoformat(),)).fetchone()[0]
        out.append({"date": d.isoformat(), "doneMin": m, "capacityMin": round(_capacity(c, d))})
    return out


def _out(c, t: Task) -> dict:
    d = asdict(t)
    d["courseName"] = catalog.name(c, t.course)
    return d


def complete(c: sqlite3.Connection, key: str, status: str = "done", minutes: int | None = None, day: date | None = None,
             now: datetime | None = None) -> None:
    init(c)
    now = now or (datetime.combine(day, datetime.min.time(), IST) + timedelta(hours=9) if day else _now())
    day = day or now.date()
    o, m = pool(c, now)
    t = next((t for t in o + m if t.key == key), None)
    if minutes is None:
        minutes = t.minutes if t and status == "done" else 0
    c.execute("insert into study_log (task_key, day, minutes, status, title, course) values (?,?,?,?,?,?) on conflict(task_key) do update set "
              "day=excluded.day, minutes=excluded.minutes, status=excluded.status, title=coalesce(excluded.title, title), "
              "course=coalesce(excluded.course, course), at=datetime('now')",
              (key, day.isoformat(), minutes, status, t.title if t else None, t.course if t else None))
    if key.startswith("prep:"):  # keep the email item list in step
        c.execute("update prep_item set status = ?, updated_at = datetime('now') where id = ?",
                  ("done" if status == "done" else "dismissed", int(key.split(":")[1])))
    if key.startswith("task:"):
        c.execute("update task set done = 1 where id = ?", (int(key.split(":")[1]),))


def undo(c: sqlite3.Connection, key: str) -> None:
    init(c)
    c.execute("delete from study_log where task_key = ?", (key,))
    if key.startswith("prep:"):
        c.execute("update prep_item set status = 'open' where id = ?", (int(key.split(":")[1]),))
    if key.startswith("task:"):
        c.execute("update task set done = 0 where id = ?", (int(key.split(":")[1]),))


def set_day_hours(c: sqlite3.Connection, d: date, hours: float | None) -> None:
    init(c)
    if hours is None:
        c.execute("delete from day_hours where day = ?", (d.isoformat(),))
    else:
        c.execute("insert into day_hours (day, hours) values (?,?) on conflict(day) do update set hours=excluded.hours", (d.isoformat(), hours))


def revision_coverage(c: sqlite3.Connection, now: datetime | None = None) -> list[dict]:
    """For each exam course: sessions held so far, how many revised, and the weakest (unrevised) topics."""
    now = now or _now()
    term = current_term(c)
    done = done_keys(c)
    out = []
    for e in _exam_courses(c, term):
        held = [m for m in meetings(c, e["code"]) if m.session and m.at < now and m.status != "cancelled"]
        topics = []
        for m in held:
            p = c.execute("select title from session_plan where course_code = ? and session_no = ?", (e["code"], m.session)).fetchone()
            if p and not re.search(r"presentation", p["title"], re.IGNORECASE):
                topics.append({"session": m.session, "title": p["title"], "revised": f"rev:{e['code']}:{m.session}" in done})
        out.append({"code": e["code"], "name": catalog.name(c, e["code"]), "examAt": e["exam_at"], "examKind": e["exam_kind"],
                    "held": len(topics), "revised": sum(t["revised"] for t in topics),
                    "weak": [t for t in topics if not t["revised"]][:5]})
    return out


def _json(x) -> str:
    return json.dumps(x, default=str)


def course_priorities(c: sqlite3.Connection, now: datetime | None = None) -> list[dict]:
    """Rank current-term courses. Built from the same task pool as the planner, plus what is left to assess.

    For each course: urgency-weighted stake of its open tasks (deadlines, readings, revision) + the exam still to come,
    scaled by credits, preparation gap and difficulty. Returned with a plain label and the reasons behind it.
    """
    from academiq.service import course_view

    now = now or _now()
    term = current_term(c)
    open_, _ = pool(c, now)
    cov = {x["code"]: x for x in revision_coverage(c, now)}
    credits = _credits(c)
    tot = sum(credits.values()) or 1
    rows = []
    for r in c.execute("select code from course where term = ? and enrolment = 'confirmed'", (term,)):
        code = r["code"]
        v = course_view(c, code)
        ts = [t for t in open_ if t.course == code]
        task_part = sum(t.score for t in ts)
        exam = v["exam"]
        days_to_exam = None
        exam_part = 0.0
        if exam["at"]:
            days_to_exam = max(0, (datetime.fromisoformat(exam["at"]).date() - now.date()).days)
            gap = 1 - v["prep"]["level"]
            exam_part = (v["standing"]["endTermWeight"] / 100) * gap * v["prep"]["difficulty"] * (1.15 if exam["mode"] == "closed_book" else 1) / max(1, days_to_exam)
        score = round((task_part + exam_part * 3) * (credits.get(code, 0) / tot) * len(credits), 4)
        nxt = min((t for t in ts if t.due), key=lambda t: t.due, default=None)
        need_min = sum(t.minutes for t in ts if t.due and t.due <= (now + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M"))
        why = []
        if nxt:
            why.append(f"Next: {nxt.title[:70]} (due {datetime.fromisoformat(nxt.due):%a %d %b, %H:%M})")
        pending = v["standing"]["pendingWeight"]
        why.append(f"{pending:g}% of the grade is still to be assessed" + (f", {v['standing']['endTermWeight']:g}% in the {(exam['kind'] or 'exam').lower()}" if exam["at"] else ""))
        if days_to_exam is not None:
            why.append(f"{exam['kind'] or 'Exam'} in {days_to_exam} days" + (" (closed book)" if exam["mode"] == "closed_book" else ""))
            cv = cov.get(code)
            if cv and cv["held"]:
                why.append(f"Revised {cv['revised']} of {cv['held']} sessions so far")
        why.append(f"{credits.get(code, 0):g} credits")
        if need_min:
            why.append(f"About {round(need_min / 60, 1)} h of work due in the next 3 days")
        cpw, _ = _cp_weight(c.execute("select name, weight from component where course_code = ?", (code,)).fetchall())
        if cpw >= 15:
            why.append(f"Class participation {cpw:g}%: prepare for every session")
        rows.append({"code": code, "name": catalog.name(c, code), "score": score, "prep": v["prep"], "hasExam": bool(exam["at"]),
                     "daysToExam": days_to_exam, "examKind": exam["kind"], "openTasks": len(ts), "needMinNext3Days": need_min,
                     "weak": (cov.get(code) or {}).get("weak", []), "why": why,
                     "gain": round((v["standing"]["pendingWeight"] / 100) * (1 - v["prep"]["level"]) * credits.get(code, 0), 2)})
    top = max((x["score"] for x in rows), default=0) or 1
    for x in rows:
        rel = (x["score"] / top) ** 0.5  # square-root scale so one very busy course doesn't flatten the rest
        x["label"] = "Very High" if rel >= 0.75 else "High" if rel >= 0.45 else "Medium" if rel >= 0.2 else "Low"
    return sorted(rows, key=lambda x: -x["score"])
