# AcademIQ

A personal academic assistant for an MBA student: it tracks every course, assessment and deadline, works out what each remaining mark is worth for the CGPA, and prepares class briefs and exam kits from the course material.

It runs locally (FastAPI + SQLite backend, vanilla-JS frontend) and keeps itself up to date with a daily sync job.

## What it does

- **Grade and CGPA engine.** It handles component weights, "best n of m" tests and a 9-point grade scale. It projects the CGPA and gives the average needed to hit a target. Results are cross-checked against the official grade sheet.
- **Priority planner.** It ranks open assessments by CGPA impact per hour of effort and schedules deliverables before exams.
- **Source-linked course database.** Every fact (credits, weights, exam dates, venues) stores the email or document it came from. Conflicting sources are flagged rather than guessed.
- **Material ingestion.** It extracts PPTX, PDF and legacy PPT files with slide references, then builds exam kits from them: Leitner flashcards, numerical drills, timed mocks and revision guides.
- **Daily class prep.** It produces pre-read summaries of each case and reading, a session calendar, a timetable and course outlines.
- **Daily sync.** A launchd job runs every morning. It reads course emails and the course portal (read-only), adds new deadlines and material, and sends reminders.

## Layout

```
api/            FastAPI app (Python 3.12, uv)
  src/academiq/
    engine/     grade/CGPA maths and priority scoring
    ingest/     material extraction, grade loading, daily sync
    seed*.py    term facts with their sources (format example)
  tests/        pytest suite
web/            single-page frontend (index.html, app.js, styles.css)
scripts/        daily sync job, launchd installer, sync prompts
```

## Run it

```bash
cd api
uv sync
uv run python -m academiq.seed && uv run python -m academiq.seed_term6   # optional sample term data
uv run academiq-api                                                    # http://127.0.0.1:8100
```

## Tests

```bash
cd api && uv run pytest && uv run ruff check src tests
```

## Privacy

All personal data (grades, marks, synced material, the SQLite database) lives in `data/`, which is git-ignored. In this public copy, the seed files have personal identifiers and marks replaced with placeholders. Course material and documents are not included.
