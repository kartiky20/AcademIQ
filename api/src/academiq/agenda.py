"""Class agenda: which numbered session falls on which date, what to prepare for it, and what it is worth.

Session numbers are estimated from the weekly timetable (class_slot) and the term calendar: the n-th scheduled meeting of a
course is session n. A known date for a session (session_date, from an email, Courseweb or you) re-anchors the count from that
point on, and a cancelled session drops out. Every brief says whether its session number is confirmed or estimated.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from academiq.db import current_term

IST = ZoneInfo("Asia/Kolkata")
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
CLASS_MINUTES = 75
CP_WORDS = re.compile(r"participation|in-class games|live exercises", re.IGNORECASE)


@dataclass
class Meeting:
    code: str
    day: date
    start: str  # HH:MM
    room: str | None
    session: int | None = None
    confirmed: bool = False
    status: str = "scheduled"
    note: str | None = None

    @property
    def at(self) -> datetime:
        h, m = map(int, self.start.split(":"))
        return datetime(self.day.year, self.day.month, self.day.day, h, m, tzinfo=IST)


def _d(s: str) -> date:
    return date.fromisoformat(s[:10])


def _calendar(c: sqlite3.Connection) -> list[dict]:
    r = c.execute("select value from setting where key = 'term_calendar'").fetchone()
    return json.loads(r[0]) if r else []


def _windows(cal: list[dict]) -> tuple[dict[str, tuple[date, date]], list[tuple[date, date]]]:
    """Teaching windows per half, and blackout ranges (exam weeks, placement week)."""
    win, black = {}, []
    for e in cal:
        lab = e["label"].lower()
        if e["kind"] == "classes" and lab.startswith("pre-mid"):
            win["pre"] = (_d(e["start"]), _d(e["end"]))
        elif e["kind"] == "classes" and lab.startswith("post-mid"):
            win["post"] = (_d(e["start"]), _d(e["end"]))
        elif e["kind"] == "exam" or "no classes" in lab:
            black.append((_d(e["start"]), _d(e["end"] or e["start"])))
    if "pre" in win and "post" in win:
        win["full"] = (win["pre"][0], win["post"][1])
    return win, black


def _cap(c: sqlite3.Connection, code: str, half: str | None) -> int:
    planned = c.execute("select max(session_no) from session_plan where course_code = ?", (code,)).fetchone()[0] or 0
    return max(planned, 10 if half in ("pre", "post") else 20)


def meetings(c: sqlite3.Connection, code: str) -> list[Meeting]:
    """All meetings of a course this term, numbered."""
    course = c.execute("select half, room from course where code = ?", (code,)).fetchone()
    if not course:
        return []
    win, black = _windows(_calendar(c))
    lo, hi = win.get(course["half"] or "full", win.get("full", (None, None)))
    if lo is None:
        return []
    slots = c.execute("select day, start, room, dates from class_slot where course_code = ?", (code,)).fetchall()
    out: list[Meeting] = []
    d = lo
    while d <= hi:
        if not any(a <= d <= b for a, b in black):
            for s in slots:
                if s["day"] != DAYS[d.weekday()]:
                    continue
                if s["dates"] and d.isoformat() not in s["dates"].split(","):
                    continue
                out.append(Meeting(code, d, s["start"], s["room"] or course["room"]))
        d += timedelta(days=1)
    out.sort(key=lambda m: (m.day, m.start))

    # Anchors: known session dates. Insert extra classes, drop cancelled ones, renumber from each anchor.
    anchors = c.execute("select * from session_date where course_code = ? order by date, start", (code,)).fetchall()
    for a in anchors:
        ad, st = _d(a["date"]), a["start"]
        same_day = [m for m in out if m.day == ad]
        hit = next((m for m in same_day if st is None or m.start == st), None)
        if a["status"] == "cancelled":
            if hit:
                out.remove(hit)
            continue
        if hit is None:
            hit = Meeting(code, ad, st or (same_day[0].start if same_day else "00:00"), course["room"])
            out.append(hit)
            out.sort(key=lambda m: (m.day, m.start))
        hit.confirmed, hit.status, hit.note = True, a["status"], a["note"]
        hit.session = -a["session_no"]  # negative marks an anchor until numbering below

    n = 0
    for m in out:
        if m.session is not None and m.session < 0:
            n = -m.session
            m.session = n
        else:
            n += 1
            m.session = n
    cap = _cap(c, code, course["half"])
    for m in out:
        if m.session > cap:
            m.session = None  # buffer slot beyond the planned sessions
    return out


def _cp_weight(comps: list[sqlite3.Row]) -> tuple[float, str | None]:
    w, names = 0.0, []
    for x in comps:
        if CP_WORDS.search(x["name"]):
            w += x["weight"]
            names.append(f"{x['name']} {x['weight']:g}%")
    return w, "; ".join(names) or None


def _cp_tactics(code: str, activity: str, cp_w: float, readings: list[dict]) -> list[str]:
    """Rule-based CP tactics; the synced Claude brief adds session-specific talking points."""
    a = (activity or "").lower()
    kinds = {r.get("kind") for r in readings}
    t: list[str] = []
    if "case" in kinds or "case" in a:
        t += ["Walk in with a one-line answer to the case's decision question and two facts from the case that back it.",
              ("Have one number ready (a price, a cost, a growth rate) — numeric points get remembered and credited.")]
    if "reading" in kinds or "listening" in kinds:
        t += [("Note the reading's central claim in one sentence and one place where it fails or doesn't fit India — "
               "a reasoned disagreement scores higher than a summary.")]
    if any(k in a for k in ("simulation", "game", "moblab")):
        t += ["Play to win but note your choice and why; the debrief rewards people who can explain where they diverged from theory."]
    if any(k in a for k in ("exercise", "pitch", "performance", "workshop")):
        t += ["Volunteer early in live exercises: first volunteers get the most airtime and feedback."]
    if any(k in a for k in ("presentation",)):
        t += ["Ask one sharp question of another group — questions during presentations count as participation."]
    if cp_w >= 15:
        t.append(f"CP is {cp_w:g}% here: aim to speak at least once in the first 30 minutes, every session.")
    elif cp_w:
        t.append(f"CP is {cp_w:g}%: one quality contribution per session is enough; make it count.")
    return t


def _key(title: str) -> str:
    return re.sub(r"[^a-z]", "", title.lower().split("(")[0].split(",")[0])[:10]


def brief(c: sqlite3.Connection, m: Meeting) -> dict:
    co = c.execute("select code, name, faculty, room from course where code = ?", (m.code,)).fetchone()
    comps = c.execute("select name, weight, is_end_term, status, note from component where course_code = ? order by sort", (m.code,)).fetchall()
    plan = c.execute("select * from session_plan where course_code = ? and session_no = ?", (m.code, m.session)).fetchone() if m.session else None
    readings = json.loads(plan["readings"]) if plan else []
    cls_at = m.at.strftime("%Y-%m-%dT%H:%M")
    items = [dict(r) for r in c.execute(
        "select p.*, s.url as source_url, s.subject as source_subject from prep_item p left join source s on s.id = p.source_id "
        "where p.course_code = ? and p.status = 'open' and ((p.session_no = ?) or (p.session_no is null and p.due_at is not null "
        "and p.due_at <= ? and p.due_at >= ?)) order by p.due_at", (m.code, m.session or -1, cls_at, m.day.isoformat()))]
    cp_w, cp_names = _cp_weight(comps)
    # an emailed reading that is also in the outline is shown once, as the outline entry marked 'sent by email'
    emailed = {_key(i["title"]): i for i in items if i["kind"] in ("reading", "case")}
    for r in readings:
        hit = emailed.pop(_key(r["title"]), None)
        if hit:
            r["itemId"], r["sourceUrl"], r["detail"] = hit["id"], hit["source_url"], hit["detail"]
            items = [i for i in items if i["id"] != hit["id"]]
        r["optional"] = bool(re.search(r"recommended|reference", (r.get("note") or "") + r["title"], re.IGNORECASE))
    prev = c.execute("select session_no, title, topics from session_plan where course_code = ? and session_no = ?",
                     (m.code, m.session - 1)).fetchone() if m.session and m.session > 1 else None
    b = c.execute("select body_md, generated_by, created_at from session_brief where course_code = ? and session_no = ?",
                  (m.code, m.session)).fetchone() if m.session else None
    return {
        "code": m.code, "name": co["name"], "faculty": co["faculty"],
        "date": m.day.isoformat(), "start": m.start, "at": cls_at, "room": m.room,
        "session": m.session, "sessionConfirmed": m.confirmed, "status": m.status, "note": m.note,
        "plan": None if not plan else {k: plan[k] for k in ("title", "topics", "activity", "deliverable")} | {"readings": readings},
        "items": items,
        "cp": {"weight": cp_w, "components": cp_names, "tactics": _cp_tactics(m.code, plan["activity"] if plan else "", cp_w, readings)},
        "grading": [{"name": x["name"], "weight": x["weight"], "isExam": bool(x["is_end_term"]), "status": x["status"]} for x in comps],
        "brief": dict(b) if b else None,
        "prev": dict(prev) if prev else None,
    }


def upcoming(c: sqlite3.Connection, now: datetime | None = None, days: int = 7) -> list[dict]:
    now = now or datetime.now(IST)
    end = now + timedelta(days=days)
    term = current_term(c)
    out = []
    for r in c.execute("select code from course where term = ? and enrolment = 'confirmed'", (term,)):
        for m in meetings(c, r["code"]):
            if m.status != "cancelled" and now - timedelta(minutes=CLASS_MINUTES) <= m.at <= end:
                out.append(m)
    out.sort(key=lambda m: m.at)
    return [brief(c, m) for m in out]


def deadlines(c: sqlite3.Connection, now: datetime | None = None) -> list[dict]:
    """Open prep items, each with the date it's needed by (explicit deadline, or the date of the session it's for)."""
    now = now or datetime.now(IST)
    cache: dict[str, list[Meeting]] = {}
    out = []
    for r in c.execute("select p.*, s.url as source_url, s.subject as source_subject, s.sender as source_sender, s.sent_at as source_date "
                       "from prep_item p left join source s on s.id = p.source_id where p.status = 'open'"):
        d = dict(r)
        need = d["due_at"]
        if not need and d["session_no"] and d["course_code"]:
            ms = cache.setdefault(d["course_code"], meetings(c, d["course_code"]))
            m = next((m for m in ms if m.session == d["session_no"]), None)
            if m:
                need = m.at.strftime("%Y-%m-%dT%H:%M")
                d["sessionDateEstimated"] = not m.confirmed
        d["needBy"] = need
        d["overdue"] = bool(need and need < now.strftime("%Y-%m-%dT%H:%M"))
        out.append(d)
    out.sort(key=lambda d: (d["needBy"] is None, d["needBy"] or ""))
    return out


def cp_overview(c: sqlite3.Connection) -> list[dict]:
    term = current_term(c)
    out = []
    for r in c.execute("select code, name from course where term = ? and enrolment = 'confirmed' order by code", (term,)):
        comps = c.execute("select name, weight from component where course_code = ?", (r["code"],)).fetchall()
        w, names = _cp_weight(comps)
        nxt = next((m for m in meetings(c, r["code"]) if m.at >= datetime.now(IST) and m.status != "cancelled"), None)
        out.append({"code": r["code"], "name": r["name"], "weight": w, "components": names,
                    "next": None if not nxt else {"date": nxt.day.isoformat(), "start": nxt.start, "session": nxt.session}})
    out.sort(key=lambda x: -x["weight"])
    return out


def agenda_view(c: sqlite3.Connection, now: datetime | None = None) -> dict:
    now = now or datetime.now(IST)
    runs = [dict(r) for r in c.execute("select * from sync_run order by finished_at desc limit 8")]
    return {
        "now": now.strftime("%Y-%m-%dT%H:%M"),
        "classes": upcoming(c, now),
        "deadlines": deadlines(c, now),
        "cp": cp_overview(c),
        "lastSync": runs[0] if runs else None,
        "runs": runs,
    }


def prereads(c: sqlite3.Connection, day: date) -> dict:
    """All pre-readings for the classes on one day, each with its structured summary when one exists."""
    term = current_term(c)
    classes = []
    for r in c.execute("select code from course where term = ? and enrolment = 'confirmed'", (term,)):
        classes += [m for m in meetings(c, r["code"]) if m.day == day and m.status != "cancelled"]
    classes.sort(key=lambda m: m.start)
    out = []
    for m in classes:
        b = brief(c, m)
        sums = {_key(s["title"]): dict(s) for s in c.execute(
            "select * from reading_summary where course_code = ? and session_no = ?", (m.code, m.session or -1))}
        reads = []
        for rd in (b["plan"] or {}).get("readings", []):
            reads.append(rd | {"summary": sums.pop(_key(rd["title"]), None)})
        for it in b["items"]:  # readings that came only by email/Courseweb
            if it["kind"] in ("reading", "case"):
                reads.append({"title": it["title"], "kind": it["kind"], "summary": sums.pop(_key(it["title"]), None)})
        reads += [{"title": s["title"], "kind": s["kind"], "summary": s} for s in sums.values()]  # extra summaries
        mins = sum((x["summary"] or {}).get("read_minutes") or 0 for x in reads if not x.get("optional"))
        out.append({k: b[k] for k in ("code", "name", "faculty", "date", "start", "room", "session", "sessionConfirmed", "plan", "cp", "brief", "prev")}
                   | {"readings": reads, "readMinutes": mins,
                      "summarised": sum(1 for x in reads if x["summary"]), "total": len(reads)})
    from academiq.planner import done_keys

    done = {k for k, v in done_keys(c).items() if v["status"] == "done"}
    return {"date": day.isoformat(), "classes": out, "doneKeys": sorted(k for k in done if k.startswith(("read:", "cp:")))}


def outlines_view(c: sqlite3.Connection, now: datetime | None = None) -> dict:
    """Every current course: its outline link, the next class (topic + what to read) and the full session schedule."""
    from academiq import catalog

    now = now or datetime.now(IST)
    term = current_term(c)
    folder = c.execute("select value from setting where key = 'outline_folder'").fetchone()
    out = []
    for r in c.execute("select code, faculty, outline_source, half from course where term = ? and enrolment = 'confirmed' order by code", (term,)):
        src = c.execute("select id, url, subject, sent_at, note from source where id = ?", (r["outline_source"],)).fetchone()
        plans = {p["session_no"]: p for p in c.execute("select * from session_plan where course_code = ?", (r["code"],))}
        rows = []
        for m in meetings(c, r["code"]):
            if m.session is None or m.status == "cancelled":
                continue
            p = plans.get(m.session)
            rows.append({"session": m.session, "date": m.day.isoformat(), "start": m.start, "confirmed": m.confirmed,
                         "held": m.at + timedelta(minutes=CLASS_MINUTES) < now, "title": p["title"] if p else None,
                         "topics": p["topics"] if p else None, "activity": p["activity"] if p else None,
                         "deliverable": p["deliverable"] if p else None,
                         "readings": json.loads(p["readings"]) if p else []})
        nxt = next((x for x in rows if not x["held"]), None)
        comps = [f"{k['name']} {k['weight']:g}%" for k in c.execute("select name, weight from component where course_code = ? order by sort", (r["code"],))]
        out.append({"code": r["code"], "name": catalog.name(c, r["code"]), "faculty": r["faculty"], "half": r["half"],
                    "outline": dict(src) if src else None, "grading": comps, "next": nxt, "sessions": rows,
                    "planned": len(plans)})
    out.sort(key=lambda x: (x["next"] is None, (x["next"] or {}).get("date", ""), (x["next"] or {}).get("start", "")))
    return {"folder": folder[0] if folder else None, "courses": out, "now": now.strftime("%Y-%m-%dT%H:%M")}
