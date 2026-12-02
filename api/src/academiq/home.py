"""Command Center summary and data-accuracy checks. Both read the same sources as every other page."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import datetime, timedelta

from academiq import catalog, planner
from academiq.agenda import IST, _key, deadlines, prereads, upcoming
from academiq.db import current_term


def home(c: sqlite3.Connection, now: datetime | None = None) -> dict:
    now = now or datetime.now(IST)
    plan = planner.schedule(c, now)
    today_tasks = plan["days"][0]["tasks"]
    classes = [b for b in upcoming(c, now, days=1) if b["date"] == now.date().isoformat()]
    pr = prereads(c, now.date())
    dl = [d for d in deadlines(c, now) if d["kind"] not in ("reading", "case") and not (d["kind"] == "other" and not d["needBy"])]
    soon = [d for d in dl if d["needBy"] and d["needBy"] <= (now + timedelta(days=7)).strftime("%Y-%m-%dT%H:%M")]
    term = current_term(c)
    exams = []
    for r in c.execute("select code, exam_kind, exam_at, exam_end, exam_tba, exam_mode from course where term = ? and exam_at is not null "
                       "and enrolment = 'confirmed' order by exam_at", (term,)):
        at = datetime.fromisoformat(r["exam_at"]).replace(tzinfo=IST)
        if at.date() < now.date() and not r["exam_end"]:
            continue
        exams.append({"code": r["code"], "name": catalog.name(c, r["code"]), "kind": r["exam_kind"], "at": r["exam_at"],
                      "end": r["exam_end"], "tba": bool(r["exam_tba"]), "mode": r["exam_mode"],
                      "days": max(0, (at.date() - now.date()).days)})
    cov = planner.revision_coverage(c, now)
    week_reads = [t for d in plan["days"] for t in d["tasks"] if t["kind"] == "read"]
    done = planner.done_keys(c)
    reads_done_week = sum(1 for k, v in done.items() if k.startswith("read:") and v["day"] >= (now.date() - timedelta(days=6)).isoformat())
    # recommend something you can actually start: material in hand, fits today; else fall back to the top task
    nxt = next((t for t in today_tasks if t["material"] and "over capacity" not in t["flags"]), today_tasks[0] if today_tasks else None)
    if nxt is None and plan["days"][1]["tasks"]:
        nxt = plan["days"][1]["tasks"][0]
    return {
        "now": now.strftime("%Y-%m-%dT%H:%M"),
        "term": term,
        "classes": [{k: b[k] for k in ("code", "name", "faculty", "date", "start", "room", "session", "sessionConfirmed", "plan", "cp")}
                    | {"readings": next((x["readings"] for x in pr["classes"] if x["code"] == b["code"] and x["start"] == b["start"]), [])}
                    for b in classes],
        "readingMinutes": sum(x["readMinutes"] for x in pr["classes"]),
        "deadlines": [d | {"courseName": catalog.name(c, d["course_code"])} for d in soon[:8]],
        "exams": exams,
        "progress": {"todayDoneMin": plan["today"]["doneMin"], "todayPlannedMin": plan["today"]["plannedMin"],
                     "todayCapacityMin": plan["today"]["capacityMin"], "readsDoneWeek": reads_done_week,
                     "readsOpenWeek": len(week_reads), "revision": cov, "week": plan["week"]},
        "topTasks": today_tasks[:5],
        "nextAction": nxt,
        "missed": plan["missed"],
    }


def checks(c: sqlite3.Connection, now: datetime | None = None) -> list[dict]:
    """Data-accuracy problems worth your attention. Each: level (problem | check | info), area, message, fix."""
    now = now or datetime.now(IST)
    out: list[dict] = []
    cat = catalog.catalog(c)
    for code, r in cat.items():
        if r["status"] != "verified":
            out.append({"level": "check", "area": "Course names", "message": f"{r['name']} ({code}): {r['note'] or r['status']}",
                        "fix": "Correct it on this page if you know the official name/code."})
    seen = set()
    for t, col in (("prep_item", "course_code"), ("material", "course_code"), ("derived", "course_code"), ("task", "course_code"),
                   ("term_result", "course_code")):
        for r in c.execute(f"select distinct {col} as code from {t} where {col} is not null"):
            if r["code"] not in cat and r["code"] not in seen:
                seen.add(r["code"])
                out.append({"level": "problem", "area": "Course names", "message": f"Course code {r['code']} (in {t}) has no name in the catalogue",
                            "fix": "Add its official name on this page."})
    # duplicate open items: same course and near-identical title
    items = c.execute("select id, course_code, title, due_at from prep_item where status = 'open'").fetchall()
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if a["course_code"] == b["course_code"] and _key(a["title"]) == _key(b["title"]):
                level = "problem" if a["due_at"] != b["due_at"] else "check"
                out.append({"level": level, "area": "Tasks",
                            "message": f"Possible duplicate: '{a['title']}' appears twice" + (f" with different deadlines ({a['due_at']} vs {b['due_at']})" if level == "problem" else ""),
                            "fix": "Dismiss the copy you don't need on Class prep."})
    # estimated / conflicting grading
    term = current_term(c)
    est: dict[str, list] = {}
    for r in c.execute("select k.course_code, k.name, k.weight, k.status, k.note from component k join course o on o.code = k.course_code "
                       "where o.term = ? and k.status <> 'confirmed' order by k.sort", (term,)):
        est.setdefault(r["course_code"], []).append(f"{r['name']} {r['weight']:g}%")
    for code, parts in est.items():
        note = c.execute("select note from component where course_code = ? and status <> 'confirmed' and note is not null limit 1", (code,)).fetchone()
        out.append({"level": "check", "area": "Assessment weights",
                    "message": f"{catalog.name(c, code)}: weights are estimates ({'; '.join(parts)})" + (f". {note[0]}" if note else ""),
                    "fix": "Replaced automatically when this year's outline arrives; correct them in the Marks calculator meanwhile."})
    tot = {r[0]: r[1] for r in c.execute("select k.course_code, sum(k.weight) from component k join course o on o.code = k.course_code "
                                          "where o.term = ? group by k.course_code", (term,))}
    for code, w in tot.items():
        if abs(w - 100) > 0.01:
            out.append({"level": "problem", "area": "Assessment weights", "message": f"{catalog.name(c, code)}: weights add up to {w:g}%, not 100%",
                        "fix": "Check the outline."})
    for r in c.execute("select course_code, topic, resolution from conflict"):
        out.append({"level": "check", "area": "Conflicting sources", "message": f"{catalog.name(c, r['course_code'])}: {r['topic']}", "fix": r["resolution"]})
    # missing readings for the next 3 days
    for b in upcoming(c, now, days=3):
        pr = prereads(c, datetime.fromisoformat(b["at"]).date())
        cls = next((x for x in pr["classes"] if x["code"] == b["code"] and x["start"] == b["start"]), None)
        if cls:
            missing = [x["title"] for x in cls["readings"] if not x.get("optional") and x.get("kind") != "exercise"
                       and not (x["summary"] and x["summary"]["basis"] != "general_knowledge") and not x.get("itemId")]
            if missing:
                out.append({"level": "info", "area": "Missing readings",
                            "message": f"{catalog.name(c, b['code'])} S{b['session']} ({b['date']}): no text received for " + "; ".join(m[:60] for m in missing[:3])
                            + (f" (+{len(missing) - 3} more)" if len(missing) > 3 else ""),
                            "fix": "Use the handout or library copy; the sync adds it if it's emailed or posted."})
    # stale sync
    last = c.execute("select max(finished_at) from sync_run where channel = 'gmail' and status = 'ok'").fetchone()[0]
    if not last or datetime.fromisoformat(last).replace(tzinfo=None) < (now.replace(tzinfo=None) - timedelta(hours=36) - timedelta(hours=5, minutes=30)):
        out.append({"level": "problem", "area": "Sync", "message": f"Last successful Gmail sync: {last or 'never'} (UTC)",
                    "fix": "Run scripts/daily_sync.sh or check data/logs/."})
    # results recorded elsewhere but not in CGPA records
    if c.execute("select 1 from source where id = 'courseweb:4621'").fetchone():
        out.append({"level": "check", "area": "Grades", "message": "Courseweb shows 2025-26 grades for Product Management (MK-218, B-) and "
                    "Development and Management of Real Estate (PP-280, B-) that aren't in your CGPA records",
                    "fix": "Confirm with the PGP Office whether they count (and whether this term's MK-218/PP-281 count as repeats)."})
    order = {"problem": 0, "check": 1, "info": 2}
    return sorted(out, key=lambda x: (order[x["level"]], x["area"]))


def search(c: sqlite3.Connection, q: str, limit: int = 40) -> list[dict]:
    """Search across session plans, reading summaries, briefs, generated notes, materials and email items."""
    q = q.strip()
    if len(q) < 2:
        return []
    terms = [t for t in re.split(r"\s+", q.lower()) if t]
    hits = []

    def score(text: str) -> int:
        t = (text or "").lower()
        return sum(t.count(w) for w in terms) if all(w in t for w in terms) else 0

    def snip(text: str) -> str:
        t = re.sub(r"\*\*|__|^#+\s*|^>\s*|\*|`|\|", " ", text or "", flags=re.MULTILINE)
        i = t.lower().find(terms[0])
        i = max(0, i - 80)
        return ("…" if i else "") + re.sub(r"\s+", " ", t[i:i + 240]) + "…"

    for r in c.execute("select course_code, session_no, title, topics, readings from session_plan"):
        reads = "; ".join(x.get("title", "") for x in json.loads(r["readings"] or "[]"))
        txt = " ".join([r["title"] or "", "·", r["topics"] or "", "· Readings:", reads])
        if (s := score(txt)):
            hits.append({"score": s + 2, "type": "Session plan", "course": r["course_code"], "title": f"S{r['session_no']}: {r['title']}",
                         "snippet": snip(txt), "link": f"#/sessions/{r['course_code']}"})
    for r in c.execute("select course_code, session_no, title, body_md, basis from reading_summary"):
        if (s := score(r["title"] + " " + r["body_md"])):
            hits.append({"score": s + 3, "type": "Reading summary", "course": r["course_code"], "title": r["title"],
                         "snippet": snip(r["body_md"]), "link": f"#/reading/{r['course_code']}/{r['session_no']}/{_key(r['title'])}"})
    for r in c.execute("select course_code, session_no, body_md from session_brief"):
        if (s := score(r["body_md"])):
            hits.append({"score": s, "type": "Class brief", "course": r["course_code"], "title": f"S{r['session_no']} brief",
                         "snippet": snip(r["body_md"]), "link": f"#/sessions/{r['course_code']}"})
    for r in c.execute("select id, course_code, kind, title, body_md from derived"):
        if (s := score(r["title"] + " " + r["body_md"])):
            hits.append({"score": s, "type": "Notes / exam kit", "course": r["course_code"], "title": r["title"],
                         "snippet": snip(r["body_md"]), "link": f"#/slides/{r['id']}"})
    for r in c.execute("select course_code, title, kind, session from material"):
        if (s := score(r["title"])):
            hits.append({"score": s, "type": "Material", "course": r["course_code"], "title": r["title"], "snippet": r["kind"],
                         "link": "#/library"})
    for r in c.execute("select course_code, kind, title, detail from prep_item"):
        if (s := score((r["title"] or "") + " " + (r["detail"] or ""))):
            hits.append({"score": s, "type": "Email / Courseweb item", "course": r["course_code"], "title": r["title"],
                         "snippet": snip(r["detail"] or r["title"]), "link": "#/agenda"})
    for h in hits:
        h["courseName"] = catalog.name(c, h["course"])
    return sorted(hits, key=lambda h: -h["score"])[:limit]
