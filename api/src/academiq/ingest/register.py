"""Register downloaded course files: copy into data/materials, extract, store page-referenced markdown + DB rows."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

from academiq.db import DB_PATH, audit, init, tx
from academiq.ingest.extract import extract, to_markdown

MATERIALS = DB_PATH.parent / "materials"
GM = "https://mail.google.com/mail/#all/"


def register(manifest: list[dict]) -> list[dict]:
    """manifest rows: course, title, kind, session, file, source{id,url,sender,subject,sent_at}"""
    init()
    report = []
    for m in manifest:
        src_path = Path(m["file"])
        dest_dir = MATERIALS / m["course"]
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / m["title"]
        status, note, pages, sha = "inaccessible", None, None, None
        try:
            shutil.copyfile(src_path, dest)
            e = extract(dest)
            pages, sha = len(e.units), e.sha256
            md = to_markdown(m["title"], e)
            (dest_dir / (m["title"] + ".md")).write_text(md)
            status = "extracted" if e.units else "inaccessible"
            note = "; ".join(e.warnings + ([f"image-only slides: {e.image_only}"] if e.image_only else [])) or None
        except Exception as ex:  # noqa: BLE001 - record the failure; never skip silently
            note = f"{type(ex).__name__}: {ex}"[:300]
        s = m["source"]
        with tx() as c:
            c.execute(
                "insert into source (id, kind, url, sender, subject, sent_at, note) values (?,?,?,?,?,?,?) "
                "on conflict(id) do nothing",
                (s["id"], "email" if s["id"].startswith("gmail:") else "manual" if s["id"].startswith("whatsapp:") else "drive",
                 s.get("url"), s.get("sender"), s.get("subject"), s.get("sent_at"),
                 "Course material (WhatsApp class group)" if s["id"].startswith("whatsapp:") else "Course material"),
            )
            c.execute(
                "insert into material (course_code, title, kind, session, source_id, pages, status, status_note, content_sha) "
                "values (?,?,?,?,?,?,?,?,?) on conflict(course_code, source_id, title) do update set "
                "pages=excluded.pages, status=excluded.status, status_note=excluded.status_note, content_sha=excluded.content_sha",
                (m["course"], m["title"], m["kind"], m.get("session"), s["id"], pages, status, note, sha),
            )
            audit(c, "system", "material.register", f"{m['course']} {m['title']}: {status}")
        report.append({"title": m["title"], "status": status, "units": pages, "note": note})
    return report


if __name__ == "__main__":
    rows = json.loads(Path(sys.argv[1]).read_text())
    for r in register(rows):
        print(f"{r['status']:12} {r['units']!s:>4}  {r['title']}  {r['note'] or ''}")
