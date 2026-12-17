"""Read models: load facts from the DB, run the engines, return JSON-ready dicts with provenance."""

from __future__ import annotations

import re
import sqlite3
from datetime import date, datetime
from decimal import Decimal as D
from zoneinfo import ZoneInfo

from academiq.engine.grades import (
    Component,
    Item,
    Status,
    final_with_end_term,
    required_end_term,
    standing,
)
from academiq.engine.priority import CourseInput, plan, priorities

IST = ZoneInfo("Asia/Kolkata")
SCENARIOS = [D(x) for x in (40, 50, 60, 70, 80, 90, 100)]
TARGETS = [D(x) for x in (50, 60, 70, 80, 90)]


def today_ist() -> date:
    return datetime.now(IST).date()


def _num(x: D | None) -> float | None:
    return None if x is None else float(x)


def _components(c: sqlite3.Connection, code: str) -> tuple[list[Component], list[dict]]:
    comps, raw = [], []
    for row in c.execute("select * from component where course_code = ? order by sort", (code,)):
        items = c.execute("select * from item where component_id = ? order by id", (row["id"],)).fetchall()
        comps.append(
            Component(
                row["name"],
                D(str(row["weight"])),
                tuple(
                    Item(
                        it["name"],
                        D(str(it["out_of"])),
                        None if it["obtained"] is None else D(str(it["obtained"])),
                        Status(it["status"]),
                        None if it["estimate_pct"] is None else D(str(it["estimate_pct"])),
                    )
                    for it in items
                ),
                row["best_of"],
                D(str(row["deduction"])),
                bool(row["is_end_term"]),
            )
        )
        raw.append({**dict(row), "items": [dict(i) for i in items]})
    return comps, raw


def _source(c: sqlite3.Connection, sid: str | None) -> dict | None:
    if not sid:
        return None
    r = c.execute("select id, kind, url, sender, subject, sent_at from source where id = ?", (sid,)).fetchone()
    return dict(r) if r else {"id": sid, "missing": True}


def course_view(c: sqlite3.Connection, code: str) -> dict:
    co = c.execute("select * from course where code = ?", (code,)).fetchone()
    comps, raw = _components(c, code)
    st = standing(comps)
    prep = c.execute("select prep_level, difficulty from prep where course_code = ?", (code,)).fetchone()
    target = D(c.execute("select value from setting where key = 'target_pct'").fetchone()[0])
    has_exam = any(x.is_end_term for x in comps)
    req = required_end_term(comps, target) if has_exam else None
    gaps = []
    for comp in raw:
        for it in comp["items"]:
            if it["status"] == "held_unknown":
                gaps.append(f"{comp['name']}: {it['name']} has been assessed but its mark isn't in your email. Enter it to narrow the projection.")
    return {
        "code": code,
        "name": co["name"],
        "credits": co["credits"],
        "faculty": co["faculty"],
        "term": co["term"],
        "half": co["half"] or "full",
        "room": co["room"],
        "enrolment": co["enrolment"],
        "slots": [dict(r) for r in c.execute("select day, start, room, dates from class_slot where course_code = ? order by start", (code,))],
        "hasExam": has_exam,
        "exam": {
            "kind": co["exam_kind"] or ("End-term" if has_exam else None),
            "tba": bool(co["exam_tba"]),
            "at": co["exam_at"],
            "end": co["exam_end"],
            "mode": co["exam_mode"],
            "venue": co["exam_venue"],
            "notes": co["exam_notes"],
            "source": _source(c, co["exam_source"]),
        },
        "creditsSource": _source(c, co["credits_source"]),
        "outlineSource": _source(c, co["outline_source"]),
        "components": [
            {
                "id": r["id"],
                "name": r["name"],
                "weight": r["weight"],
                "bestOf": r["best_of"],
                "isEndTerm": bool(r["is_end_term"]),
                "status": r["status"],
                "note": r["note"],
                "source": _source(c, r["source_id"]),
                "items": [
                    {
                        "id": i["id"],
                        "name": i["name"],
                        "outOf": i["out_of"],
                        "obtained": i["obtained"],
                        "status": i["status"],
                        "estimatePct": i["estimate_pct"],
                        "dueAt": i["due_at"],
                        "source": _source(c, i["source_id"]),
                    }
                    for i in r["items"]
                ],
            }
            for r in raw
        ],
        "standing": {
            "secured": _num(st.secured),
            "knownWeight": _num(st.known_weight),
            "unknownWeight": _num(st.unknown_weight),
            "pendingWeight": _num(st.pending_weight),
            "endTermWeight": _num(st.end_term_weight),
            "rangeNow": [_num(st.final_now.low), _num(st.final_now.high)],
            "notes": st.notes,
        },
        "scenarios": [
            {"endTerm": _num(x), **_range(final_with_end_term(comps, x))} for x in SCENARIOS
        ] if has_exam else [],
        "required": [_req(required_end_term(comps, t)) for t in TARGETS] if has_exam else [],
        "requiredForTarget": _req(req) if req else None,
        "conflicts": [dict(r) for r in c.execute("select topic, used_source, other_source, resolution from conflict where course_code = ?", (code,))],
        "prep": {"level": prep["prep_level"], "difficulty": prep["difficulty"]},
        "gaps": gaps,
        "grade": {
            "status": "unknown",
            "note": "IIM Calcutta grades relatively; no grade boundaries are in your email or the outlines, so no letter grade is projected.",
        },
    }


def _range(r) -> dict:
    return {"low": _num(r.low), "high": _num(r.high), "expected": _num(r.expected)}


def _req(r) -> dict:
    return {
        "target": _num(r.target),
        "worst": _num(r.needed_pct_worst),
        "best": _num(r.needed_pct_best),
        "expected": _num(r.needed_pct_expected),
        "feasible": r.feasible,
    }


def dashboard(c: sqlite3.Connection, today: date | None = None) -> dict:
    from academiq.db import current_term

    today = today or today_ist()
    term = current_term(c)
    codes = [r["code"] for r in c.execute(
        "select code from course where term = ? order by exam_at is null, exam_at, code", (term,))]
    courses = [course_view(c, code) for code in codes]
    inputs = [
        CourseInput(
            v["code"],
            v["name"],
            v["credits"] or 0,
            v["standing"]["endTermWeight"] / 100,
            datetime.fromisoformat(v["exam"]["at"]) if v["exam"]["at"] else None,
            None if v["exam"]["mode"] is None else v["exam"]["mode"] == "closed_book",
            v["prep"]["level"],
            v["prep"]["difficulty"],
        )
        for v in courses
        if v["hasExam"]  # priorities and the study plan cover sit-down exams; other courses are tracked on their pages
    ]
    hours = float(c.execute("select value from setting where key = 'hours_per_day'").fetchone()[0])
    pr = priorities(inputs, today)
    from academiq.engine.priority import Task

    tasks = [
        Task(r["course_code"], r["title"], datetime.fromisoformat(r["due_at"]), r["hours"])
        for r in c.execute("select * from task where done = 0 and due_at >= ?", (today.isoformat(),))
    ]
    days = plan(inputs, today, hours, tasks)
    target = float(c.execute("select value from setting where key = 'target_pct'").fetchone()[0])
    return {
        "today": today.isoformat(),
        "term": term,
        "settings": {"hoursPerDay": hours, "targetPct": target},
        "courses": courses,
        "priorities": [p.__dict__ for p in pr],
        "plan": [
            {"date": d.date.isoformat(), "hours": d.hours, "exams": d.exams, "deadlines": d.deadlines, "blocks": [b.__dict__ for b in d.blocks]}
            for d in days
        ],
        "cgpa": cgpa_view(c),
        "dataGaps": [g for v in courses for g in v["gaps"]],
    }


# ── CGPA intelligence (from past results + pending end-term courses) ─────────
def cgpa_view(c: sqlite3.Connection) -> dict:
    import json
    from decimal import Decimal as Dec

    from academiq.engine.grades import CourseResult, cgpa, cgpa_outlook, required_average_points

    rows = [dict(r) for r in c.execute("select rowid, * from term_result order by rowid")]
    if not rows:
        return {"status": "needs_input", "note": "Add your past term grades and credits to compute CGPA."}
    scale = {r["letter"]: float(r["points"]) for r in c.execute("select letter, points from grade_band order by points desc")}
    rec = json.loads((c.execute("select value from setting where key='records'").fetchone() or ["{}"])[0])
    graded_codes = {r["course_code"] for r in rows}
    from academiq.db import current_term

    cur = current_term(c)
    pending = [dict(r) for r in c.execute("select code, name, credits from course where term <> ? order by exam_at", (cur,))
               if r["code"] not in graded_codes]
    pending += [p for p in (rec.get("pendingExtra") or []) if p["code"] not in graded_codes]
    expected = rec.get("expected") or {}

    terms: list[dict] = []
    for r in rows:
        if not terms or terms[-1]["term"] != r["term"]:
            terms.append({"term": r["term"], "courses": []})
        terms[-1]["courses"].append(r)
    acc_pts = acc_cr = 0.0
    out_terms = []
    for t in terms:
        cr = sum(x["credits"] for x in t["courses"])
        pts = sum(x["credits"] * x["points"] for x in t["courses"])
        acc_pts, acc_cr = acc_pts + pts, acc_cr + cr
        off = rec.get("official", {}).get(t["term"], {})
        out_terms.append({
            "term": t["term"], "credits": cr, "gradePoints": pts, "gpa": round(pts / cr, 3), "cgpa": round(acc_pts / acc_cr, 3),
            "officialGpa": off.get("gpa"), "officialCgpa": off.get("cgpa"),
            "matches": off == {} or (abs(pts / cr - off["gpa"]) <= 0.0051 and abs(acc_pts / acc_cr - off["cgpa"]) <= 0.0051),
            "courses": [{k: x[k] for k in ("course_code", "title", "credits", "grade", "points", "source_id")} for x in t["courses"]],
        })

    results = [CourseResult(r["course_code"], Dec(str(r["credits"])), Dec(str(r["points"]))) for r in rows]
    results += [CourseResult(p["code"], Dec(str(p["credits"])), None) for p in pending]
    hi, lo = Dec(str(max(scale.values()))), Dec(str(min(scale.values())))
    o = cgpa_outlook(results, lo, hi)
    total = float(o.completed_credits + o.remaining_credits)
    letters = [g for g in scale if g != "F"] + ["F"]
    matrix = None
    ex_codes = [p for p in pending if p["code"] in ("EC-235", "MK-211")]
    if len(ex_codes) == 2:
        a, b = ex_codes
        others = sum(p["credits"] * scale[expected.get(p["code"], {}).get("grade", "B")] for p in pending if p not in ex_codes)
        matrix = {
            "rows": a["code"], "cols": b["code"], "letters": letters,
            "heldAt": {p["code"]: expected.get(p["code"], {}).get("grade", "B") for p in pending if p not in ex_codes},
            "cells": [[round((acc_pts + others + a["credits"] * scale[x] + b["credits"] * scale[y]) / total, 2) for y in letters] for x in letters],
        }
    targets = []
    for t in (4.9, 5.0, 5.25, 5.5, 6.0):
        need = required_average_points(results, Dec(str(t)))
        nf = float(need) if need is not None else None
        letter = next((g for g in reversed(letters[:-1]) if scale[g] >= nf), None) if nf is not None and nf <= max(scale.values()) else None
        targets.append({"target": t, "avgPoints": nf, "atLeast": letter if nf is not None and nf > 0 else "any pass",
                        "feasible": nf is not None and nf <= max(scale.values())})

    rules = rec.get("rules", {})
    by_term = {t["term"]: t["credits"] for t in out_terms}
    t4 = by_term.get("Term IV", 0) + rules.get("idtCredits", 0)
    t5 = by_term.get("Term V", 0)
    now = sum(p["credits"] for p in pending)
    y2 = t4 + t5 + now
    short = max(0, rules.get("year2Min", 0) - y2) if rules else None
    return {
        "status": "ok",
        "official": rec.get("official", {}),
        "current": float(cgpa(results) or 0),
        "completedCredits": float(o.completed_credits),
        "pending": pending,
        "afterPending": {"min": float(o.min_possible), "max": float(o.max_possible)},
        "stepPerGrade": {p["code"]: round(p["credits"] / total, 3) for p in pending},
        "expected": _expected(pending, expected, scale, acc_pts, acc_cr, total),
        "calibration": rec.get("calibration") or [],
        "terms": out_terms,
        "matrix": matrix,
        "targets": targets,
        "scale": scale,
        "passFail": rec.get("passFail", []),
        "credits": {"rules": rules, "termIV": t4, "termV": t5, "current": now, "year2": y2, "short": short,
                    "assumption": f"Term IV counts the pass/fail IDT as {rules.get('idtCredits')} credits (rule: mandatory 3-credit IDT); the result page shows it as 0.00."} if rules else None,
        "caveats": [
            "AMS's 'Term V' block holds four courses you took in AY 2025-26 (matched on Courseweb), so your all-in CGPA is ~4.83 even though the Term IV row says 4.90. The current term's five courses will be added when graded.",
            "Grades are relative; the % needed for each letter grade is not published, so marks can't be converted to a grade.",
        ],
    }


def _expected(pending: list[dict], expected: dict, scale: dict, acc_pts: float, acc_cr: float, total: float) -> dict:
    rows, pts, lo, hi = [], 0.0, 0.0, 0.0
    for p in pending:
        e = expected.get(p["code"], {"grade": "B", "range": ["B-", "B+"], "why": "No information; your most common grade."})
        pts += p["credits"] * scale[e["grade"]]
        lo += p["credits"] * scale[e["range"][0]]
        hi += p["credits"] * scale[e["range"][1]]
        rows.append({**p, **e})
    cr = sum(p["credits"] for p in pending) or 1
    return {
        "courses": rows,
        "termGpa": round(pts / cr, 2), "termGpaRange": [round(lo / cr, 2), round(hi / cr, 2)],
        "cgpa": round((acc_pts + pts) / total, 2), "cgpaRange": [round((acc_pts + lo) / total, 2), round((acc_pts + hi) / total, 2)],
    }


# ── CGPA Maximizer ──────────────────────────────────────────────────────────
def maximize_view(c: sqlite3.Connection, now: datetime | None = None) -> dict:
    import json
    import statistics
    from pathlib import Path

    now = now or datetime.now()
    g = cgpa_view(c)
    if g.get("status") != "ok":
        return {"status": "needs_input"}
    total_now = g["completedCredits"] + sum(p["credits"] for p in g["pending"])
    step = round(3 / total_now, 3)
    pts_exp = g["expected"]["cgpa"] * total_now

    # Term VI lever: final CGPA for Term VI credits × Term VI GPA, starting from the expected post-Term-V position
    need = (g.get("credits") or {}).get("short") or 0
    vi_credits = sorted({max(9, need), 12, 15, 18})
    vi = [{"credits": cr, "byGpa": {str(x): round((pts_exp + cr * x) / (total_now + cr), 2) for x in (4, 5, 6, 7)}} for cr in vi_credits]

    # Open items ranked: weight still open × urgency (sooner deadlines first), each with concrete actions
    items = json.loads((c.execute("select value from setting where key='open_items'").fetchone() or ["[]"])[0])
    ranked = []
    for it in items:
        due = datetime.fromisoformat(it["due"]) if it.get("due") else None
        hours_left = (due - now).total_seconds() / 3600 if due else None
        urgency = 0.0 if due is None or hours_left < 0 else 1 / (1 + max(hours_left, 0) / 24)
        score = round(it["weight"] / 100 * step * 100 * (0.5 + urgency), 3)
        kind = it.get("kind", "act")
        status = kind if kind in ("verify", "info") else ("passed" if hours_left is not None and hours_left < 0 else "open")
        ranked.append({**it, "hoursLeft": None if hours_left is None else round(hours_left, 1), "status": status, "score": score})
    order = {"verify": 0, "open": 1, "passed": 2, "info": 3}
    ranked.sort(key=lambda x: (order[x["status"]], -x["score"]))

    # Scoring profile from Courseweb components (rank → position from the top of class, lower is better)
    rows = json.loads((Path(__file__).resolve().parents[3] / "data" / "records" / "courseweb_components.json").read_text())
    kinds = {"quiz": "Class tests / quizzes", "project": "Group projects", "assignment": "Individual assignments", "exam": "Mid / end-term exams", "cp": "Class participation"}
    prof = []
    for k, label in kinds.items():
        v = [round(100 * (r - 0.5) / n) for _, _, t, r, n in rows if t == k]
        if v:
            prof.append({"type": k, "label": label, "n": len(v), "median": statistics.median(v), "best": min(v), "worst": max(v),
                         "items": [f"{cs} {comp}: {r}/{n}" for cs, comp, t, r, n in rows if t == k]})
    prof.sort(key=lambda x: x["median"])
    return {
        "status": "ok", "step": step, "current": g["current"], "expected": g["expected"], "termVi": vi, "creditsShort": need,
        "items": ranked, "profile": prof,
        "source": "Courseweb grade reports (19 Nov 2026), course outlines, faculty/TA emails",
    }


# ── Timetable (current term) ────────────────────────────────────────────────
def timetable_view(c: sqlite3.Connection) -> dict:
    import json

    from academiq.db import current_term

    term = current_term(c)
    courses = [course_view(c, r["code"]) for r in c.execute("select code from course where term = ? order by code", (term,))]
    cal = json.loads((c.execute("select value from setting where key = 'term_calendar'").fetchone() or ["[]"])[0])
    src = c.execute("select id, kind, url, sender, subject, sent_at from source where id = 'gmail:1a21bbb61ef13d02'").fetchone()
    note = c.execute("select value from setting where key = 'schedule_note'").fetchone()
    return {
        "term": term,
        "days": ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"],
        "slots": ["08:30", "10:15", "12:00", "14:30", "16:15", "18:00"],
        "courses": [
            {k: v[k] for k in ("code", "name", "credits", "faculty", "half", "room", "enrolment", "slots", "hasExam", "exam")}
            | {"components": [{"name": x["name"], "weight": x["weight"], "isExam": x["isEndTerm"], "status": x["status"]} for x in v["components"]],
               "outlineSource": v["outlineSource"]}
            for v in courses
        ],
        "credits": {"confirmed": sum(v["credits"] for v in courses if v["enrolment"] == "confirmed"),
                    "requested": sum(v["credits"] for v in courses if v["enrolment"] != "confirmed")},
        "calendar": cal,
        "source": dict(src) if src else None,
        "note": note[0] if note else None,
        "pdf": "/static/files/Term6_Timetable_PreMid_PostMid.pdf",
    }


# ── CGPA Maximizer: current-term view (Term VI) ─────────────────────────────
def maximize_current(c: sqlite3.Connection) -> dict:
    """Per current-term course: every assessment with weight, marks and provenance; what is still open; the CGPA value of
    one grade step. Nothing here converts % to a letter grade: IIMC grades relatively and no boundaries are published."""
    from academiq import catalog
    from academiq.db import current_term

    g = cgpa_view(c)
    term = current_term(c)
    cur = [dict(r) for r in c.execute("select code, credits from course where term = ? and enrolment = 'confirmed'", (term,))]
    done_cr = g.get("completedCredits", 0) if g.get("status") == "ok" else 0
    pend_cr = sum(p["credits"] for p in g.get("pending", [])) if g.get("status") == "ok" else 0
    cur_cr = sum(x["credits"] or 0 for x in cur)
    total = done_cr + pend_cr + cur_cr
    base_pts = g["expected"]["cgpa"] * (done_cr + pend_cr) if g.get("status") == "ok" else 0
    courses = []
    for x in cur:
        v = course_view(c, x["code"])
        comps = []
        for k in v["components"]:
            known = [i for i in k["items"] if i["status"] == "known"]
            est = [i for i in k["items"] if i["status"] != "known" and i["estimatePct"] is not None]
            prov = "verified" if k["status"] == "confirmed" else "estimate"
            comps.append({"name": k["name"], "weight": k["weight"], "isExam": k["isEndTerm"], "provenance": prov, "note": k["note"],
                          "marks": [{"name": i["name"], "obtained": i["obtained"], "outOf": i["outOf"],
                                     "provenance": "your entry" if (i["source"] or {}).get("id") == "manual:student" else "verified"} for i in known],
                          "estimate": [{"name": i["name"], "pct": i["estimatePct"], "provenance": "your estimate"} for i in est],
                          "open": not known})
        open_w = sum(k["weight"] for k in comps if k["open"])
        big = sorted([k for k in comps if k["open"]], key=lambda k: -k["weight"])[:2]
        step = round((x["credits"] or 0) / total, 3) if total else None
        action = []
        for k in big:
            if k["isExam"]:
                action.append(f"{k['name']} ({k['weight']:g}%): start revision early; your exam ranks have been your weakest format")
            elif re.search(r"participation|games|live", k["name"], re.IGNORECASE):
                action.append(f"{k['name']} ({k['weight']:g}%): prepare 2 points per class and speak in the first 30 minutes")
            elif re.search(r"quiz|assignment", k["name"], re.IGNORECASE):
                action.append(f"{k['name']} ({k['weight']:g}%): never miss one; read before every class (in-class quizzes are likely)")
            elif re.search(r"group", k["name"], re.IGNORECASE):
                action.append(f"{k['name']} ({k['weight']:g}%): agree the scope with your group early and own one visible part")
            else:
                action.append(f"{k['name']} ({k['weight']:g}%): start a draft early and rehearse it with feedback before the due date")
        courses.append({"code": x["code"], "name": catalog.name(c, x["code"]), "credits": x["credits"], "components": comps,
                        "openWeight": open_w, "securedPct": v["standing"]["secured"], "stepCgpa": step,
                        "required": v["required"], "hasExam": v["hasExam"], "actions": action,
                        "estimated": any(k["provenance"] == "estimate" for k in comps)})
    courses.sort(key=lambda r: -(r["stepCgpa"] or 0) * r["openWeight"])
    scen = {str(gpa): round((base_pts + cur_cr * gpa) / total, 2) for gpa in (4, 5, 6, 7)} if total else {}
    return {
        "term": term, "credits": cur_cr, "totalCredits": total, "courses": courses, "finalCgpaByTermGpa": scen,
        "assumptions": [
            f"Final CGPA scenarios start from the expected Term V outcome ({g['expected']['cgpa'] if g.get('status') == 'ok' else '—'}), which is itself an estimate until Term V grades are released.",
            "One grade step (e.g. B → B+) is worth 1 grade point × the course's credits ÷ total credits.",
            "Percent-to-grade is not projected: grading is relative and no boundaries are published.",
            "Whether Product Management and Real Estate count for credit this year (you took both in 2025-26) is unconfirmed.",
        ] + [f"{x['name']}: some weights are estimates until this year's outline arrives." for x in courses if x["estimated"]],
    }
