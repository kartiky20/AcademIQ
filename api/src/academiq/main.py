"""FastAPI app: JSON API + the static dashboard. Binds to 127.0.0.1 only (personal, local tool)."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator

from academiq import db
from academiq import service
from academiq.service import course_view, dashboard

WEB = Path(__file__).resolve().parents[3] / "web"

app = FastAPI(title="AcademIQ", docs_url=None, redoc_url=None, openapi_url=None)


@app.on_event("startup")
def _startup() -> None:
    db.init()


@app.get("/api/dashboard")
def get_dashboard() -> dict:
    with db.tx() as c:
        return dashboard(c)


@app.get("/api/courses/{code:path}")
def get_course(code: str) -> dict:
    with db.tx() as c:
        if not c.execute("select 1 from course where code = ?", (code,)).fetchone():
            raise HTTPException(404, "unknown course")
        return course_view(c, code)


class ItemUpdate(BaseModel):
    obtained: float | None = Field(default=None, ge=0)
    outOf: float | None = Field(default=None, gt=0)
    estimatePct: float | None = Field(default=None, ge=0, le=100)
    clearMark: bool = False

    @model_validator(mode="after")
    def _check(self):
        if self.obtained is not None and self.outOf is not None and self.obtained > self.outOf:
            raise ValueError("obtained cannot exceed out-of")
        return self


@app.put("/api/items/{item_id}")
def update_item(item_id: int, body: ItemUpdate) -> dict:
    with db.tx() as c:
        it = c.execute("select * from item where id = ?", (item_id,)).fetchone()
        if not it:
            raise HTTPException(404, "unknown item")
        out_of = body.outOf if body.outOf is not None else it["out_of"]
        if body.obtained is not None and body.obtained > out_of:
            raise HTTPException(422, "obtained cannot exceed out-of")
        obtained, status = it["obtained"], it["status"]
        if body.clearMark:
            obtained, status = None, "held_unknown" if it["status"] != "pending" else "pending"
        elif body.obtained is not None:
            obtained, status = body.obtained, "known"
        estimate = body.estimatePct if body.estimatePct is not None else it["estimate_pct"]
        c.execute(
            "update item set obtained = ?, out_of = ?, status = ?, estimate_pct = ?, "
            "source_id = case when ? then 'manual:student' else source_id end, updated_at = datetime('now') where id = ?",
            (obtained, out_of, status, estimate, body.obtained is not None, item_id),
        )
        c.execute(
            "insert into source (id, kind, subject, note) values ('manual:student', 'manual', 'Entered by you', "
            "'Marks typed into AcademIQ') on conflict do nothing"
        )
        db.audit(c, "student", "item.update", f"item {item_id}: obtained={obtained} outOf={out_of} est={estimate}")
        return {"ok": True}


class Settings(BaseModel):
    hoursPerDay: float | None = Field(default=None, ge=0, le=16)
    targetPct: float | None = Field(default=None, ge=0, le=100)


@app.put("/api/settings")
def update_settings(body: Settings) -> dict:
    with db.tx() as c:
        if body.hoursPerDay is not None:
            c.execute("update setting set value = ? where key = 'hours_per_day'", (str(body.hoursPerDay),))
        if body.targetPct is not None:
            c.execute("update setting set value = ? where key = 'target_pct'", (str(body.targetPct),))
        db.audit(c, "student", "settings.update", body.model_dump_json())
        return {"ok": True}


@app.get("/api/materials")
def materials(course: str | None = None) -> list[dict]:
    with db.tx() as c:
        q = ("select m.*, s.url as source_url, s.subject as source_subject, s.sent_at as source_date, s.sender as source_sender "
             "from material m join source s on s.id = m.source_id where (? is null or m.course_code = ?) order by m.course_code, "
             "cast(m.session as integer), m.title")
        return [dict(r) for r in c.execute(q, (course, course))]


@app.get("/api/derived")
def derived_list(course: str | None = None) -> list[dict]:
    with db.tx() as c:
        return [
            dict(r)
            for r in c.execute(
                "select id, course_code, kind, title, generated_by, created_at from derived "
                "where (? is null or course_code = ?) order by created_at desc",
                (course, course),
            )
        ]


@app.get("/api/derived/{did}")
def derived_get(did: int) -> dict:
    with db.tx() as c:
        r = c.execute("select * from derived where id = ?", (did,)).fetchone()
        if not r:
            raise HTTPException(404, "not found")
        return dict(r)


class Review(BaseModel):
    idx: int = Field(ge=0)
    grade: str


@app.get("/api/prep/{code}/flashcards")
def flashcards(code: str) -> dict:
    from academiq.prep import state

    with db.tx() as c:
        return state(c, code)


@app.post("/api/prep/{code}/review")
def flashcard_review(code: str, body: Review) -> dict:
    from academiq.prep import review, sync_prep_level

    with db.tx() as c:
        try:
            out = review(c, code, body.idx, body.grade)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        out["prepLevel"] = sync_prep_level(c, code)
        return out


class TopicConf(BaseModel):
    confidence: int = Field(ge=0, le=3)


@app.get("/api/prep/{code}/topics")
def get_topics(code: str) -> dict:
    from academiq.prep import topics

    with db.tx() as c:
        return topics(c, code)


@app.put("/api/prep/{code}/topics/{topic_id}")
def put_topic(code: str, topic_id: str, body: TopicConf) -> dict:
    from academiq.prep import set_topic, sync_prep_level, topics

    with db.tx() as c:
        if topic_id not in {t["id"] for t in topics(c, code)["topics"]}:
            raise HTTPException(404, "unknown topic")
        set_topic(c, code, topic_id, body.confidence)
        db.audit(c, "student", "topic.set", f"{code} {topic_id} {body.confidence}")
        return {"ok": True, "prepLevel": sync_prep_level(c, code)}


class PrepUpdate(BaseModel):
    level: float = Field(ge=0, le=1)
    difficulty: float = Field(default=1.0, ge=0.5, le=1.5)


@app.put("/api/prep/{code:path}")
def update_prep(code: str, body: PrepUpdate) -> dict:
    with db.tx() as c:
        n = c.execute(
            "update prep set prep_level = ?, difficulty = ?, updated_at = datetime('now') where course_code = ?",
            (body.level, body.difficulty, code),
        ).rowcount
        if not n:
            raise HTTPException(404, "unknown course")
        db.audit(c, "student", "prep.update", f"{code}: {body.level} / {body.difficulty}")
        return {"ok": True}


class Attempt(BaseModel):
    kind: str = Field(pattern="^(mock|numerical)$")
    startedAt: str
    minutes: float | None = Field(default=None, ge=0, le=600)
    scorePct: float | None = Field(default=None, ge=0, le=100)
    detail: str | None = Field(default=None, max_length=20000)


@app.post("/api/prep/{code}/attempts")
def add_attempt(code: str, body: Attempt) -> dict:
    from academiq.prep import sync_prep_level

    with db.tx() as c:
        c.execute(
            "insert into mock_attempt (course_code, kind, started_at, minutes, score_pct, detail) values (?,?,?,?,?,?)",
            (code, body.kind, body.startedAt, body.minutes, body.scorePct, body.detail),
        )
        db.audit(c, "student", "attempt.add", f"{code} {body.kind} {body.scorePct}")
        return {"ok": True, "prepLevel": sync_prep_level(c, code)}


@app.get("/api/prep/{code}/attempts")
def list_attempts(code: str) -> list[dict]:
    with db.tx() as c:
        return [dict(r) for r in c.execute("select * from mock_attempt where course_code = ? order by started_at desc", (code,))]


@app.get("/api/maximize")
def maximize() -> dict:
    with db.tx() as c:
        return service.maximize_view(c)


@app.get("/api/maximize/current")
def maximize_current() -> dict:
    with db.tx() as c:
        return service.maximize_current(c)


@app.get("/api/timetable")
def timetable() -> dict:
    with db.tx() as c:
        return service.timetable_view(c)


@app.get("/api/agenda")
def agenda() -> dict:
    from academiq.agenda import agenda_view

    with db.tx() as c:
        return agenda_view(c)


@app.get("/api/prereads")
def prereads(day: str | None = None) -> dict:
    """Pre-reading summaries for every class on a day (default today, IST)."""
    from datetime import date as _date

    from academiq.agenda import prereads as _prereads
    from academiq.service import today_ist

    try:
        d = _date.fromisoformat(day) if day else today_ist()
    except ValueError:
        raise HTTPException(422, "day must be YYYY-MM-DD") from None
    with db.tx() as c:
        return _prereads(c, d)


@app.get("/api/outlines")
def outlines() -> dict:
    from academiq.agenda import outlines_view

    with db.tx() as c:
        return outlines_view(c)


@app.get("/api/sessions/{code:path}")
def sessions(code: str) -> dict:
    """Full session calendar of one course: numbered meetings with plan, readings and brief."""
    from academiq.agenda import brief, meetings

    with db.tx() as c:
        if not c.execute("select 1 from course where code = ?", (code,)).fetchone():
            raise HTTPException(404, "unknown course")
        return {"code": code, "sessions": [brief(c, m) for m in meetings(c, code)]}


class PrepStatus(BaseModel):
    status: str = Field(pattern="^(open|done|dismissed)$")


@app.put("/api/prep-items/{item_id}")
def prep_item_status(item_id: int, body: PrepStatus) -> dict:
    with db.tx() as c:
        if not c.execute("update prep_item set status = ?, updated_at = datetime('now') where id = ?", (body.status, item_id)).rowcount:
            raise HTTPException(404, "unknown item")
        db.audit(c, "student", "prep_item.status", f"{item_id} -> {body.status}")
        return {"ok": True}


class SessionHeld(BaseModel):
    course: str
    session: int = Field(ge=1, le=40)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    start: str | None = Field(default=None, pattern=r"^\d{2}:\d{2}$")
    status: str = Field(default="held", pattern="^(scheduled|held|cancelled|rescheduled)$")


@app.put("/api/session-dates")
def set_session_date(body: SessionHeld) -> dict:
    """Correct the session count ('today was session 4', 'Friday's class is cancelled')."""
    with db.tx() as c:
        if not c.execute("select 1 from course where code = ?", (body.course,)).fetchone():
            raise HTTPException(404, "unknown course")
        c.execute("insert into source (id, kind, subject, note) values ('manual:student', 'manual', 'Entered by you', "
                  "'Typed into AcademIQ') on conflict do nothing")
        c.execute("insert into session_date (course_code, session_no, date, start, status, source_id) values (?,?,?,?,?, 'manual:student') "
                  "on conflict(course_code, session_no) do update set date=excluded.date, start=excluded.start, status=excluded.status, "
                  "source_id='manual:student'", (body.course, body.session, body.date, body.start, body.status))
        db.audit(c, "student", "session_date.set", body.model_dump_json())
        return {"ok": True}


# ── Central course catalogue ─────────────────────────────────────────────
@app.get("/api/catalog")
def get_catalog() -> dict:
    from academiq import catalog

    with db.tx() as c:
        return catalog.catalog(c)


class CourseName(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    shortName: str | None = Field(default=None, max_length=80)


@app.put("/api/catalog/{code:path}")
def put_catalog(code: str, body: CourseName) -> dict:
    from academiq import catalog

    with db.tx() as c:
        catalog.set_name(c, code, body.name.strip(), (body.shortName or "").strip() or None)
        db.audit(c, "student", "catalog.set", f"{code}: {body.name}")
        return {"ok": True}


# ── Shared task list, planner, priorities, home ───────────────────────────
@app.get("/api/home")
def get_home() -> dict:
    from academiq.home import home

    with db.tx() as c:
        return home(c)


@app.get("/api/plan")
def get_plan() -> dict:
    from academiq.planner import schedule

    with db.tx() as c:
        return schedule(c)


@app.get("/api/course-priorities")
def get_course_priorities() -> list[dict]:
    from academiq.planner import course_priorities

    with db.tx() as c:
        return course_priorities(c)


class TaskDone(BaseModel):
    key: str = Field(min_length=3, max_length=300)
    status: str = Field(default="done", pattern="^(done|skipped|undo)$")
    minutes: int | None = Field(default=None, ge=0, le=900)


@app.post("/api/tasks/complete")
def task_complete(body: TaskDone) -> dict:
    from academiq import planner

    with db.tx() as c:
        if body.status == "undo":
            planner.undo(c, body.key)
        else:
            planner.complete(c, body.key, body.status, body.minutes)
        db.audit(c, "student", "task." + body.status, body.key)
        return {"ok": True}


class DayHours(BaseModel):
    day: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    hours: float | None = Field(default=None, ge=0, le=16)


@app.put("/api/plan/day-hours")
def day_hours(body: DayHours) -> dict:
    from datetime import date as _date

    from academiq import planner

    with db.tx() as c:
        planner.set_day_hours(c, _date.fromisoformat(body.day), body.hours)
        return {"ok": True}


@app.get("/api/checks")
def get_checks() -> list[dict]:
    from academiq.home import checks

    with db.tx() as c:
        return checks(c)


@app.get("/api/search")
def get_search(q: str = "") -> list[dict]:
    from academiq.home import search

    with db.tx() as c:
        return search(c, q[:200])


@app.get("/api/sources")
def sources() -> list[dict]:
    with db.tx() as c:
        return [dict(r) for r in c.execute("select * from source order by sent_at desc")]


app.mount("/static", StaticFiles(directory=WEB), name="static")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str) -> FileResponse:
    return FileResponse(WEB / "index.html")


def run() -> None:
    import uvicorn

    uvicorn.run("academiq.main:app", host="127.0.0.1", port=8100, server_header=False)
