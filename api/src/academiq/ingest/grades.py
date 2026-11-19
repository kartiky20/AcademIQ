"""Load past results from data/records/grades.json (transcribed from the student's grade sheet and AMS screenshot).

Usage: uv run python -m academiq.ingest.grades
Only graded courses enter CGPA; P (pass) courses are listed but carry no grade points, as on the official sheet.
"""

from __future__ import annotations

import json
from pathlib import Path

from academiq import db

PATH = Path(__file__).resolve().parents[4] / "data" / "records" / "grades.json"


def load(path: Path = PATH) -> dict:
    d = json.loads(path.read_text())
    db.init()
    with db.tx() as c:
        for sid, s in d["sources"].items():
            c.execute(
                "insert into source (id, kind, subject, note) values (?, 'manual', ?, ?) "
                "on conflict(id) do update set subject = excluded.subject, note = excluded.note",
                (sid, s["subject"], s["note"]),
            )
        for letter, pts in d["scale"].items():
            c.execute(
                "insert into grade_band (letter, points, min_pct, status, source_id) values (?, ?, null, 'unknown', 'manual:gradesheet-y1') "
                "on conflict(letter) do update set points = excluded.points, source_id = excluded.source_id",
                (letter, pts),
            )
        c.execute("delete from term_result")
        for term, code, title, credits, grade, src in d["results"]:
            c.execute(
                "insert into term_result (term, course_code, title, credits, grade, points, source_id) values (?,?,?,?,?,?,?)",
                (term, code, title, credits, grade, d["scale"][grade], src),
            )
        c.execute("insert into setting (key, value) values ('records', ?) on conflict(key) do update set value = excluded.value",
                  (json.dumps({k: d.get(k) for k in ("official", "passFail", "rules", "pendingExtra", "expected", "calibration")}),))
        db.audit(c, "student", "grades.load", f"{len(d['results'])} graded results from {path.name}")
    return {"results": len(d["results"])}


if __name__ == "__main__":
    print(load())
