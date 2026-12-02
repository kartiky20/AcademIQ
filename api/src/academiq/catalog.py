"""Central course catalogue: the one place course names come from.

Every page, notification and export renders a course through this table, so correcting a name here (PUT /api/catalog/{code})
updates it everywhere. Each row records where the name came from and whether it is verified. Uncertain mappings are kept
but flagged ('needs_verification' or 'conflict'), never silently guessed. Rows you edit (source 'manual:student') are never
overwritten by a re-seed.
"""

from __future__ import annotations

import json
import sqlite3

SCHEMA = """
create table if not exists course_name (
  code        text primary key,
  name        text not null,                 -- full official name, shown prominently
  short_name  text,                          -- compact label for chips and narrow spaces
  term        text,
  status      text not null check (status in ('verified','needs_verification','conflict')),
  source      text not null,                 -- where the name was read
  note        text,                          -- why it is flagged, or the conflicting variant
  updated_at  text not null default (datetime('now'))
);
"""

# Compact labels for long names: always the leading part of the official title (before its colon), never a rewording.
SHORT = {
    "BC-227": "Applied Imagination",
    "BC-222": "Inside Storytelling",
}

# Term V courses taken with the 62nd batch that have no row in `course` (no end-term). Names as shown on Courseweb (2 Dec 2026).
EXTRA = [
    ("BC-222", "Inside Storytelling: Theories and Praxis for Communication and Management", "Term V 2026-27", "verified",
     "Courseweb course list (2 Dec 2026)", None),
    ("MK-229", "Marketing Theory and Contemporary Issues", "Term V 2026-27", "verified", "Courseweb course list (2 Dec 2026)", None),
    ("PP-259", "Consumption Culture & Markets", "Term V 2026-27", "verified", "Courseweb course list (2 Dec 2026)", None),
    ("BC-221", "Managerial Excellence (Indian Philosophy)", "Term V 2026-27", "needs_verification", "AcademIQ notes (Nov 2026)",
     "Not on the Courseweb course list and no outline seen; name and code not confirmed."),
]

# Known disagreements between sources: keep the official-list name, show the variant.
CONFLICTS = {
    "BC-227": "The course outline (Drive, Oct 2026) titles it 'Applied Imagination: Lessons from Indian Classical Music'; "
              "the official Term VI course list says 'Applied Imagination: Music, Improvisation and the Architecture of Resonance'.",
}

# Past-result rows whose code is a placeholder (AMS screenshot cut the codes off).
PLACEHOLDER_NOTE = "Placeholder code: the AMS screenshot cut off course codes; the name was matched via Courseweb grades. Confirm the code."


def init(c: sqlite3.Connection) -> None:
    c.executescript(SCHEMA)


def _upsert(c, code, name, term, status, source, note):
    c.execute(
        "insert into course_name (code, name, short_name, term, status, source, note) values (?,?,?,?,?,?,?) "
        "on conflict(code) do update set name=excluded.name, short_name=excluded.short_name, term=excluded.term, "
        "status=excluded.status, source=excluded.source, note=excluded.note, updated_at=datetime('now') "
        "where course_name.source <> 'manual:student'",
        (code, name, SHORT.get(code), term, status, source, note),
    )


def seed(c: sqlite3.Connection) -> int:
    """(Re)build the catalogue from the course table, past results and the extra list. Safe to rerun."""
    init(c)
    n = 0
    for r in c.execute("select code, name, term from course"):
        conflict = CONFLICTS.get(r["code"])
        _upsert(c, r["code"], r["name"], r["term"], "conflict" if conflict else "verified",
                "Official course list / outline (course table)", conflict)
        n += 1
    placeholder = {"HDA-PRE", "MC-PRE", "MOC", "PM-2027", "SM-B"}
    for r in c.execute("select t.term, t.course_code, t.title, t.source_id from term_result t"):
        if c.execute("select 1 from course_name where code = ? and source like 'Official%'", (r["course_code"],)).fetchone():
            continue
        title = r["title"] or r["course_code"]
        if r["course_code"] in placeholder:
            _upsert(c, r["course_code"], title, r["term"], "needs_verification", "AMS screenshot + Courseweb grade match", PLACEHOLDER_NOTE)
        else:
            src = "Grade sheet Year 1" if r["term"] in ("Term I", "Term II", "Term III") else "AMS + Courseweb (AY 2025-26)"
            _upsert(c, r["course_code"], title, r["term"], "verified", src, None)
        n += 1
    rec = c.execute("select value from setting where key = 'records'").fetchone()
    if rec:
        for term, code, title in json.loads(rec[0]).get("passFail", []):
            if code == "IDT":
                _upsert(c, code, "Term IV pass/fail course (likely the IDT)", term, "needs_verification", "AMS screenshot",
                        "AMS shows a 0-credit pass/fail row; which course it is hasn't been confirmed.")
            else:
                _upsert(c, code, title, term, "verified", "Grade sheet Year 1 (pass/fail)", None)
            n += 1
    for row in EXTRA:
        _upsert(c, *row)
        n += 1
    return n


def catalog(c: sqlite3.Connection) -> dict[str, dict]:
    init(c)
    return {r["code"]: dict(r) for r in c.execute("select * from course_name")}


def name(c: sqlite3.Connection, code: str | None, short: bool = False) -> str:
    """Display name for a code; falls back to the code itself (and the data-check page lists it as unmapped)."""
    if not code:
        return "All courses"
    r = c.execute("select name, short_name from course_name where code = ?", (code,)).fetchone()
    if not r:
        return code
    return (r["short_name"] or r["name"]) if short else r["name"]


def set_name(c: sqlite3.Connection, code: str, full: str, short: str | None) -> None:
    init(c)
    c.execute(
        "insert into course_name (code, name, short_name, status, source, note) values (?,?,?,'verified','manual:student',"
        "'Corrected by you') on conflict(code) do update set name=excluded.name, short_name=excluded.short_name, "
        "status='verified', source='manual:student', note='Corrected by you', updated_at=datetime('now')",
        (code, full, short),
    )
    c.execute("update course set name = ? where code = ?", (full, code))
