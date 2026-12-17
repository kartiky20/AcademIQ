"""Load one sync bundle (JSON written by the daily Claude sync, or by hand) into the DB. Idempotent: rerunning updates rows.

    uv run python -m academiq.ingest.sync ../data/inbox/sync-2026-12-02.json

Bundle shape (every key optional):
{
  "run":      {"started_at": ISO, "channels": {"gmail": "ok", "courseweb": "skipped: logged out"}, "summary": str},
  "sources":  [{"id": "gmail:<msg id>", "kind": "email|drive|manual", "url", "sender", "subject", "sent_at", "note"}],
  "items":    [{"key": stable str, "course": code|null, "kind": reading|case|assignment|quiz|submission|presentation|exam|admin|other,
                "title", "detail", "session": int, "due_at": "YYYY-MM-DDTHH:MM", "due_text", "component", "status": open|done|dismissed,
                "source": source id}],
  "sessions": [{"course", "session": int, "title", "topics", "readings": [{"title","kind","note"}], "activity", "deliverable", "source"}],
  "session_dates": [{"course", "session": int, "date": "YYYY-MM-DD", "start": "HH:MM"|null, "status", "note", "source"}],
  "briefs":   [{"course", "session": int, "body_md", "generated_by"}],
  "grading":  [{"course", "components": [{"name", "weight", "is_exam": bool, "note"}], "source", "status": "confirmed|estimated"}]
}
A user-set status on an item ('done'/'dismissed') is never reopened by a later sync.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

from academiq.db import audit, init, tx

KINDS = {"reading", "case", "assignment", "quiz", "submission", "presentation", "exam", "admin", "other"}


def _source(c, s: dict) -> None:
    c.execute(
        "insert into source (id, kind, url, sender, subject, sent_at, note) values (?,?,?,?,?,?,?) on conflict(id) do update set "
        "url=coalesce(excluded.url, url), sender=coalesce(excluded.sender, sender), subject=coalesce(excluded.subject, subject), "
        "sent_at=coalesce(excluded.sent_at, sent_at), note=coalesce(excluded.note, note)",
        (s["id"], s.get("kind", "email"), s.get("url"), s.get("sender"), s.get("subject"), s.get("sent_at"), s.get("note")),
    )


def _known(c, code: str | None) -> str | None:
    if code and not c.execute("select 1 from course where code = ?", (code,)).fetchone():
        return None
    return code


def load(bundle: dict) -> dict:
    init()
    stats = {"new": 0, "updated": 0, "sessions": 0, "dates": 0, "briefs": 0, "grading": 0, "skipped": []}
    with tx() as c:
        for s in bundle.get("sources", []):
            _source(c, s)
        src_ok = lambda sid: sid if sid and c.execute("select 1 from source where id = ?", (sid,)).fetchone() else None

        for it in bundle.get("items", []):
            kind = it.get("kind", "other")
            if kind not in KINDS:
                kind = "other"
            code = _known(c, it.get("course"))
            if it.get("course") and code is None:
                stats["skipped"].append(f"item {it.get('key')}: unknown course {it.get('course')}")
                continue
            row = c.execute("select id, status from prep_item where ext_key = ?", (it["key"],)).fetchone()
            vals = (code, kind, it["title"], it.get("detail"), it.get("session"), it.get("due_at"), it.get("due_text"),
                    it.get("component"), src_ok(it.get("source")))
            if row:
                c.execute("update prep_item set course_code=?, kind=?, title=?, detail=?, session_no=?, due_at=?, due_text=?, component=?, "
                          "source_id=coalesce(?, source_id), updated_at=datetime('now') where id=?", (*vals, row["id"]))
                # a sync may close an item (e.g. 'submission received'), but never reopens one you closed
                if it.get("status") in ("done", "dismissed") and row["status"] == "open":
                    c.execute("update prep_item set status=? where id=?", (it["status"], row["id"]))
                stats["updated"] += 1
            else:
                c.execute("insert into prep_item (ext_key, course_code, kind, title, detail, session_no, due_at, due_text, component, "
                          "source_id, status) values (?,?,?,?,?,?,?,?,?,?,?)", (it["key"], *vals, it.get("status", "open")))
                stats["new"] += 1

        for s in bundle.get("sessions", []):
            if not _known(c, s["course"]):
                stats["skipped"].append(f"session {s['course']} {s['session']}: unknown course")
                continue
            c.execute(
                "insert into session_plan (course_code, session_no, title, topics, readings, activity, deliverable, source_id) "
                "values (?,?,?,?,?,?,?,?) on conflict(course_code, session_no) do update set title=excluded.title, topics=excluded.topics, "
                "readings=excluded.readings, activity=excluded.activity, deliverable=excluded.deliverable, "
                "source_id=coalesce(excluded.source_id, source_id)",
                (s["course"], s["session"], s["title"], s.get("topics"), json.dumps(s.get("readings", [])), s.get("activity"),
                 s.get("deliverable"), src_ok(s.get("source"))),
            )
            stats["sessions"] += 1

        for d in bundle.get("session_dates", []):
            if not _known(c, d["course"]):
                continue
            c.execute(
                "insert into session_date (course_code, session_no, date, start, status, note, source_id) values (?,?,?,?,?,?,?) "
                "on conflict(course_code, session_no) do update set date=excluded.date, start=excluded.start, status=excluded.status, "
                "note=coalesce(excluded.note, note), source_id=coalesce(excluded.source_id, source_id)",
                (d["course"], d["session"], d["date"], d.get("start"), d.get("status", "scheduled"), d.get("note"), src_ok(d.get("source"))),
            )
            stats["dates"] += 1

        for b in bundle.get("briefs", []):
            if not _known(c, b["course"]):
                continue
            c.execute(
                "insert into session_brief (course_code, session_no, body_md, generated_by) values (?,?,?,?) on conflict(course_code, "
                "session_no) do update set body_md=excluded.body_md, generated_by=excluded.generated_by, created_at=datetime('now')",
                (b["course"], b["session"], b["body_md"], b.get("generated_by", "claude")),
            )
            stats["briefs"] += 1

        for s in bundle.get("summaries", []):
            if not _known(c, s["course"]):
                stats["skipped"].append(f"summary {s['course']} {s.get('title')}: unknown course")
                continue
            c.execute(
                "insert into reading_summary (course_code, session_no, title, kind, basis, read_minutes, body_md, source_ref, "
                "generated_by) values (?,?,?,?,?,?,?,?,?) on conflict(course_code, session_no, title) do update set kind=excluded.kind, "
                "basis=excluded.basis, read_minutes=excluded.read_minutes, body_md=excluded.body_md, source_ref=excluded.source_ref, "
                "generated_by=excluded.generated_by, created_at=datetime('now')",
                (s["course"], s["session"], s["title"], s.get("kind", "reading"), s.get("basis", "full_text"), s.get("read_minutes"),
                 s["body_md"], s.get("source_ref"), s.get("generated_by", "claude")),
            )
            stats["summaries"] = stats.get("summaries", 0) + 1

        for g in bundle.get("grading", []):
            code = _known(c, g["course"])
            if not code:
                continue
            if c.execute("select 1 from item i join component k on k.id = i.component_id where k.course_code = ? and i.status = 'known'",
                         (code,)).fetchone():
                stats["skipped"].append(f"grading {code}: marks already entered; change components by hand")
                continue
            c.execute("delete from component where course_code = ?", (code,))
            for i, x in enumerate(g["components"]):
                cid = c.execute(
                    "insert into component (course_code, name, weight, is_end_term, status, source_id, note, sort) values (?,?,?,?,?,?,?,?)",
                    (code, x["name"], x["weight"], int(x.get("is_exam", False)), g.get("status", "confirmed"), src_ok(g.get("source")),
                     x.get("note"), i)).lastrowid
                c.execute("insert into item (component_id, name, out_of, status, source_id) values (?,?,?,?,?)",
                          (cid, x["name"], 100, "pending", src_ok(g.get("source"))))
            stats["grading"] += 1

        run = bundle.get("run", {})
        started = run.get("started_at") or datetime.now().isoformat(timespec="seconds")
        for channel, status in (run.get("channels") or {"manual": "ok"}).items():
            st = status.split(":")[0].strip()
            st = st if st in ("ok", "partial", "skipped", "failed") else "partial"
            c.execute("insert into sync_run (started_at, channel, status, summary, new_items, updated_items) values (?,?,?,?,?,?)",
                      (started, channel, st, f"{status}. {run.get('summary', '')}".strip(), stats["new"], stats["updated"]))
        audit(c, "sync", "sync.load", json.dumps({k: v for k, v in stats.items() if k != "skipped"}))
    return stats


def context(days: int = 4) -> dict:
    """What the sync agent needs to know before reading mail: courses, what's already captured, which classes need briefs."""
    from academiq.agenda import upcoming
    from academiq.db import current_term

    init()
    with tx() as c:
        term = current_term(c)
        courses = [dict(r) for r in c.execute(
            "select code, name, faculty, half, room from course where term = ? and enrolment = 'confirmed'", (term,))]
        for co in courses:
            co["components"] = [f"{r['name']} {r['weight']:g}%" for r in c.execute(
                "select name, weight from component where course_code = ? order by sort", (co["code"],))]
            co["mailing_list"] = co["code"].lower().replace("/", "-") + "-2027@email.iimcal.ac.in"
        last = c.execute("select max(started_at) from sync_run where channel = 'gmail' and status in ('ok','partial')").fetchone()[0]
        items = [dict(r) for r in c.execute("select ext_key, course_code, kind, title, session_no, due_at, status from prep_item "
                                             "where status = 'open' or updated_at > datetime('now', '-14 days')")]
        classes = [{"course": b["code"], "session": b["session"], "date": b["date"], "start": b["start"],
                    "title": b["plan"]["title"] if b["plan"] else None,
                    "readings": [r["title"] for r in (b["plan"] or {}).get("readings", [])],
                    "has_brief": bool(b["brief"]), "session_confirmed": b["sessionConfirmed"]}
                   for b in upcoming(c, days=days)]
        summarised = [f"{r[0]} S{r[1]}: {r[2]}" for r in c.execute(
            "select course_code, session_no, title from reading_summary where created_at > datetime('now', '-30 days')")]
        # course files already on disk (e.g. cases picked up from the WhatsApp class groups) for the classes coming up
        from academiq.ingest.register import MATERIALS
        upcoming_keys = {(k["course"], str(k["session"])) for k in classes if k["session"] is not None}
        local = []
        for r in c.execute("select course_code, session, title, kind, source_id from material "
                           "where status = 'extracted' and session is not null"):
            if (r["course_code"], str(r["session"])) in upcoming_keys:
                md = MATERIALS / r["course_code"] / (r["title"] + ".md")
                if md.exists():
                    local.append({"course": r["course_code"], "session": r["session"], "title": r["title"],
                                  "kind": r["kind"], "text_file": str(md), "source": r["source_id"]})
    return {"term": term, "last_gmail_sync": last, "courses": courses, "known_items": items, "upcoming_classes": classes,
            "summarised_titles": summarised, "local_materials": local}


def main() -> None:
    if sys.argv[1:] == ["--context"]:
        print(json.dumps(context(), indent=1, ensure_ascii=False))
        return
    if len(sys.argv) != 2:
        sys.exit("usage: python -m academiq.ingest.sync <bundle.json> | --context")
    stats = load(json.loads(Path(sys.argv[1]).read_text()))
    print(json.dumps(stats, indent=1))


if __name__ == "__main__":
    main()
