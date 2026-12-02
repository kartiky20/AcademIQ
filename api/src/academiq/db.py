"""SQLite store (single user, local). Source facts and AI/derived content live in separate tables."""

from __future__ import annotations

import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

DB_PATH = Path(os.environ.get("ACADEMIQ_DB", Path(__file__).resolve().parents[3] / "data" / "academiq.db"))

SCHEMA = """
pragma foreign_keys = on;

create table if not exists source (
  id          text primary key,              -- e.g. gmail:<message id>, drive:<file id>, manual:<uuid>
  kind        text not null check (kind in ('email','drive','manual','derived')),
  url         text,
  sender      text,
  subject     text,                           -- email subject or file title
  sent_at     text,                           -- ISO timestamp of the email / file modification
  note        text,
  ingested_at text not null default (datetime('now'))
);

create table if not exists course (
  code          text primary key,
  name          text not null,
  credits       real,
  term          text not null,
  faculty       text,
  exam_at       text,                         -- ISO local datetime (IST)
  exam_end      text,
  exam_mode     text check (exam_mode in ('open_book','closed_book') or exam_mode is null),
  exam_venue    text,
  exam_notes    text,
  credits_source text references source(id),
  exam_source   text references source(id),
  outline_source text references source(id)
);

create table if not exists component (
  id          integer primary key,
  course_code text not null references course(code) on delete cascade,
  name        text not null,
  weight      real not null check (weight >= 0 and weight <= 100),
  best_of     integer,
  is_end_term integer not null default 0,
  deduction   real not null default 0,
  status      text not null check (status in ('confirmed','conflict','estimated','missing')),
  source_id   text references source(id),
  note        text,
  sort        integer not null default 0
);

create table if not exists item (
  id           integer primary key,
  component_id integer not null references component(id) on delete cascade,
  name         text not null,
  out_of       real not null check (out_of > 0),
  obtained     real check (obtained is null or obtained >= 0),
  status       text not null check (status in ('known','pending','held_unknown')),
  estimate_pct real check (estimate_pct is null or (estimate_pct between 0 and 100)),
  due_at       text,
  source_id    text references source(id),
  updated_at   text not null default (datetime('now')),
  check (status <> 'known' or obtained is not null),
  check (obtained is null or obtained <= out_of)
);

create table if not exists conflict (
  id          integer primary key,
  course_code text not null references course(code) on delete cascade,
  topic       text not null,
  used_source text references source(id),
  other_source text references source(id),
  resolution  text not null
);

create table if not exists prep (
  course_code text primary key references course(code) on delete cascade,
  prep_level  real not null default 0.3 check (prep_level between 0 and 1),
  difficulty  real not null default 1.0 check (difficulty between 0.5 and 1.5),
  updated_at  text not null default (datetime('now'))
);

create table if not exists setting (key text primary key, value text not null);

create table if not exists grade_band (
  letter    text primary key,
  points    real not null,
  min_pct   real,
  status    text not null check (status in ('confirmed','estimated','unknown')),
  source_id text references source(id)
);

create table if not exists term_result (
  term        text not null,
  course_code text not null,
  credits     real not null check (credits > 0),
  points      real,
  source_id   text references source(id),
  primary key (term, course_code)
);

create table if not exists material (
  id          integer primary key,
  course_code text not null references course(code) on delete cascade,
  title       text not null,
  kind        text not null,                  -- slides | reading | case | outline | other
  session     text,
  source_id   text not null references source(id),
  pages       integer,
  status      text not null check (status in ('listed','extracted','inaccessible','skipped')),
  status_note text,
  content_sha text,
  unique (course_code, source_id, title)
);

create table if not exists derived (
  id          integer primary key,
  course_code text not null references course(code) on delete cascade,
  kind        text not null,                  -- notes | questions | case_brief | topic_map
  title       text not null,
  body_md     text not null,
  cites       text not null,                  -- JSON list of material ids / page refs used
  generated_by text not null,                 -- model or 'manual'
  created_at  text not null default (datetime('now'))
);

create table if not exists card_review (
  course_code text not null references course(code) on delete cascade,
  card_idx    integer not null,
  box         integer not null default 1 check (box between 1 and 5),
  due_at      text not null default (datetime('now')),
  reviews     integer not null default 0,
  lapses      integer not null default 0,
  last_grade  text,
  updated_at  text not null default (datetime('now')),
  primary key (course_code, card_idx)
);

create table if not exists mock_attempt (
  id          integer primary key,
  course_code text not null references course(code) on delete cascade,
  kind        text not null,                 -- mock | numerical
  started_at  text not null,
  minutes     real,
  score_pct   real check (score_pct is null or score_pct between 0 and 100),
  detail      text
);

create table if not exists topic_status (
  course_code text not null,
  topic_id    text not null,
  confidence  integer not null check (confidence between 0 and 3),  -- 0 not started, 1 shaky, 2 okay, 3 solid
  reviews     integer not null default 0,
  updated_at  text not null default (datetime('now')),
  primary key (course_code, topic_id)
);

create table if not exists task (
  id          integer primary key,
  course_code text not null,                 -- may be a course without an exam (not in course table)
  title       text not null,
  due_at      text not null,
  hours       real not null check (hours > 0),
  weight      real,
  source      text,
  done        integer not null default 0
);

create table if not exists audit_log (
  id     integer primary key,
  at     text not null default (datetime('now')),
  actor  text not null,
  action text not null,
  detail text
);
"""


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("pragma foreign_keys = on")
    return conn


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


MIGRATIONS = (
    "alter table term_result add column title text",
    "alter table term_result add column grade text",
    "alter table course add column exam_kind text",  # 'End-term' | 'Mid-term' | null (no sit-down exam)
    "alter table course add column exam_tba integer not null default 0",  # 1 = only the exam week is known
    "alter table course add column half text",  # 'full' | 'pre' | 'post'
    "alter table course add column enrolment text not null default 'confirmed'",  # 'confirmed' | 'requested'
    "alter table course add column room text",
    "alter table class_slot add column dates text",  # comma-separated ISO dates; null = every week of the course's half
)

CLASS_SLOT = """
create table if not exists class_slot (
  course_code text not null references course(code) on delete cascade,
  day         text not null check (day in ('Mon','Tue','Wed','Thu','Fri','Sat','Sun')),
  start       text not null,                  -- HH:MM, IST
  room        text,
  source_id   text references source(id),
  primary key (course_code, day, start)
);
"""


PREP = """
-- Session plan from course outlines (what each numbered session covers and what to read for it).
create table if not exists session_plan (
  course_code text not null references course(code) on delete cascade,
  session_no  integer not null,
  title       text not null,
  topics      text,
  readings    text not null default '[]',     -- JSON list of {title, kind: reading|case|listening|exercise|video, note}
  activity    text,                           -- in-class format: case discussion, simulation, game, live exercise, presentation
  deliverable text,
  source_id   text references source(id),
  primary key (course_code, session_no)
);

-- Known date of a numbered session (from an email, Courseweb, or you). Anchors the estimated session calendar.
create table if not exists session_date (
  course_code text not null references course(code) on delete cascade,
  session_no  integer not null,
  date        text not null,                  -- ISO date
  start       text,                           -- HH:MM; null = the course's usual slot that day
  status      text not null default 'scheduled' check (status in ('scheduled','held','cancelled','rescheduled')),
  note        text,
  source_id   text references source(id),
  primary key (course_code, session_no)
);

-- Things to do before a class or a deadline: case/readings, assignments, quizzes, submissions, presentations.
create table if not exists prep_item (
  id          integer primary key,
  ext_key     text not null unique,           -- stable key from the sync (e.g. gmail:<msg>#1) so reruns update, not duplicate
  course_code text,                           -- null = programme-wide
  kind        text not null check (kind in ('reading','case','assignment','quiz','submission','presentation','exam','admin','other')),
  title       text not null,
  detail      text,
  session_no  integer,                        -- due before this session (when the email says so)
  due_at      text,                           -- ISO local datetime (IST) when an explicit deadline exists
  due_text    text,                           -- deadline as written
  component   text,                           -- which graded component it feeds (e.g. 'Assignments 40%')
  status      text not null default 'open' check (status in ('open','done','dismissed')),
  source_id   text references source(id),
  first_seen  text not null default (datetime('now')),
  updated_at  text not null default (datetime('now'))
);

-- Claude-written prep brief for one session: what to read, the questions likely to come up, CP talking points.
create table if not exists session_brief (
  course_code text not null references course(code) on delete cascade,
  session_no  integer not null,
  body_md     text not null,
  generated_by text not null,
  created_at  text not null default (datetime('now')),
  primary key (course_code, session_no)
);

-- Structured summary of one pre-reading (case, article, chapter) for a session.
create table if not exists reading_summary (
  id          integer primary key,
  course_code text not null references course(code) on delete cascade,
  session_no  integer not null,
  title       text not null,                  -- as in the session plan, so it can be matched to the reading
  kind        text not null default 'reading' check (kind in ('reading','case','chapter','listening','video','note')),
  basis       text not null check (basis in ('full_text','partial_text','general_knowledge')),
  read_minutes integer,                       -- time to read the original
  body_md     text not null,
  source_ref  text,                           -- local file or URL the summary was written from
  generated_by text not null,
  created_at  text not null default (datetime('now')),
  unique (course_code, session_no, title)
);

create table if not exists sync_run (
  id          integer primary key,
  started_at  text not null,
  finished_at text not null default (datetime('now')),
  channel     text not null,                  -- gmail | courseweb | outline | manual
  status      text not null check (status in ('ok','partial','skipped','failed')),
  summary     text,
  new_items   integer not null default 0,
  updated_items integer not null default 0
);

create table if not exists reminder_log (
  key     text primary key,                   -- e.g. class:PP-281:2026-12-02T14:30
  sent_at text not null default (datetime('now'))
);
"""


def init() -> None:
    with tx() as c:
        c.executescript(SCHEMA)
        c.executescript(CLASS_SLOT)
        c.executescript(PREP)
        for m in MIGRATIONS:
            table, rest = m.removeprefix("alter table ").split(" add column ")
            col = rest.split()[0]
            if col not in {r[1] for r in c.execute(f"pragma table_info({table})")}:
                c.execute(m)
        from academiq import catalog

        catalog.seed(c)  # after migrations: it reads term_result.title


def current_term(c: sqlite3.Connection) -> str:
    r = c.execute("select value from setting where key = 'current_term'").fetchone()
    return r[0] if r else "Term V 2026-27"


def audit(c: sqlite3.Connection, actor: str, action: str, detail: str = "") -> None:
    c.execute("insert into audit_log (actor, action, detail) values (?,?,?)", (actor, action, detail))
