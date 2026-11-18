"""Read models: load facts from the DB, run the engines, return JSON-ready dicts with provenance."""

from __future__ import annotations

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
    req = required_end_term(comps, target)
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
        "exam": {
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
        ],
        "required": [_req(required_end_term(comps, t)) for t in TARGETS],
        "requiredForTarget": _req(req),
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
    today = today or today_ist()
    codes = [r["code"] for r in c.execute("select code from course order by exam_at")]
    courses = [course_view(c, code) for code in codes]
    inputs = [
        CourseInput(
            v["code"],
            v["name"],
            v["credits"] or 0,
            v["standing"]["endTermWeight"] / 100,
            datetime.fromisoformat(v["exam"]["at"]) if v["exam"]["at"] else None,
            v["exam"]["mode"] == "closed_book",
            v["prep"]["level"],
            v["prep"]["difficulty"],
        )
        for v in courses
    ]
    hours = float(c.execute("select value from setting where key = 'hours_per_day'").fetchone()[0])
    pr = priorities(inputs, today)
    days = plan(inputs, today, hours)
    target = float(c.execute("select value from setting where key = 'target_pct'").fetchone()[0])
    terms = c.execute("select count(*) from term_result").fetchone()[0]
    return {
        "today": today.isoformat(),
        "settings": {"hoursPerDay": hours, "targetPct": target},
        "courses": courses,
        "priorities": [p.__dict__ for p in pr],
        "plan": [
            {"date": d.date.isoformat(), "hours": d.hours, "exams": d.exams, "blocks": [b.__dict__ for b in d.blocks]}
            for d in days
        ],
        "cgpa": {
            "status": "needs_input" if terms == 0 else "ok",
            "note": "Add your past term grades and credits (or the official grade-point scale) to compute CGPA. "
            "None were found in your email.",
        },
        "dataGaps": [g for v in courses for g in v["gaps"]],
    }
