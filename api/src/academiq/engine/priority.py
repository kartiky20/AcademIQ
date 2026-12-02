"""Study prioritisation and day-by-day planning. Transparent arithmetic; every factor is returned with the result.

Priority of a course (before its exam):
    leverage   = credits ÷ total credits of courses still being prepared  (how much the course moves CGPA)
    stake      = end-term weight (fraction of the course decided by the exam still to come)
    gap        = 1 − preparation level (0–1, self-rated or from mock scores)
    mode       = 1.15 for closed-book (recall must be built), 1.0 open-book (organised notes matter more)
    difficulty = self-rated 0.8–1.3, default 1.0
    urgency    = 1 ÷ max(1, study days left before the exam)
    score      = leverage × stake × gap × mode × difficulty × urgency
It deliberately does NOT favour the lowest-marked course: a course with little weight left can't move the grade.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta


@dataclass(frozen=True)
class CourseInput:
    code: str
    name: str
    credits: float
    end_term_weight: float  # 0–1
    exam_at: datetime | None
    closed_book: bool | None  # None = mode not announced
    prep_level: float = 0.3  # 0–1
    difficulty: float = 1.0


@dataclass
class Priority:
    code: str
    score: float
    factors: dict[str, float]
    days_left: int | None
    reason: str


def study_days_left(exam_at: datetime | None, today: date) -> int | None:
    if exam_at is None:
        return None
    return max(0, (exam_at.date() - today).days)


def priorities(courses: list[CourseInput], today: date) -> list[Priority]:
    live = [c for c in courses if c.exam_at is None or c.exam_at.date() >= today]
    total_credits = sum(c.credits for c in live) or 1.0
    out = []
    for c in live:
        days = study_days_left(c.exam_at, today)
        f = {
            "leverage": c.credits / total_credits,
            "stake": c.end_term_weight,
            "gap": max(0.0, 1 - c.prep_level),
            "mode": 1.15 if c.closed_book else 1.0,
            "difficulty": c.difficulty,
            "urgency": 1 / max(1, days if days is not None else 14),
        }
        score = 1.0
        for v in f.values():
            score *= v
        why = [f"{c.end_term_weight * 100:.0f}% of the course still rides on the exam"]
        if days is not None:
            why.append(f"exam in {days} day{'s' if days != 1 else ''}")
        why.append(f"preparation {c.prep_level * 100:.0f}%")
        if c.closed_book is not None:
            why.append("closed book: recall must be built" if c.closed_book else "open book: organised notes decide speed")
        out.append(Priority(c.code, round(score, 5), {k: round(v, 4) for k, v in f.items()}, days, "; ".join(why)))
    return sorted(out, key=lambda p: -p.score)


@dataclass
class Block:
    course: str
    hours: float
    kind: str  # "learn" | "recall" | "practice" | "mock" | "final-review" | "deliverable"
    label: str = ""


@dataclass
class Task:
    """A fixed deliverable (project, presentation, note) with its own deadline and an hours estimate."""

    course: str
    title: str
    due: datetime
    hours: float


@dataclass
class Day:
    date: date
    hours: float
    blocks: list[Block] = field(default_factory=list)
    exams: list[str] = field(default_factory=list)
    deadlines: list[str] = field(default_factory=list)


def _task_hours(tasks: list[Task], d: date, hrs: float, done: dict[int, float]) -> list[Block]:
    """Spread each unfinished task evenly over the days left before its deadline (due-day counts only if due after 2 PM).
    Deliverables take at most half of any day so exam preparation never stops."""
    blocks, budget = [], hrs * 0.5
    for i, t in enumerate(sorted(tasks, key=lambda t: t.due)):
        left = t.hours - done.get(i, 0.0)
        last_day = t.due.date() if t.due.hour >= 14 else t.due.date() - timedelta(days=1)
        if left <= 0 or d > last_day or budget <= 0:
            continue
        days_avail = (last_day - d).days + 1
        h = round(min(left / days_avail if days_avail > 1 else left, budget), 1)
        if h >= 0.5:
            blocks.append(Block(t.course, h, "deliverable", t.title))
            done[i] = done.get(i, 0.0) + h
            budget -= h
    return blocks


def plan(
    courses: list[CourseInput], start: date, hours_per_day: dict[date, float] | float = 6.0, tasks: list[Task] | None = None
) -> list[Day]:
    """Allocate study hours day by day until the last exam.

    Rules: fixed deliverables are scheduled first (spread before their deadlines, ≤ 50% of a day); a course is studied
    only on days before its exam; on the eve of an exam that course gets at least 60% of the remaining hours (final
    review + mock); remaining hours split by priority score recomputed for each day.
    """
    tasks = tasks or []
    done: dict[int, float] = {}
    exams = [c for c in courses if c.exam_at is not None]
    if not exams:
        return []
    last = max(c.exam_at.date() for c in exams)  # type: ignore[union-attr]
    days: list[Day] = []
    d = start
    while d <= last:
        hrs = hours_per_day.get(d, 6.0) if isinstance(hours_per_day, dict) else hours_per_day
        day = Day(d, hrs, exams=[c.code for c in exams if c.exam_at.date() == d])  # type: ignore[union-attr]
        day.deadlines = [f"{t.course}: {t.title}" for t in tasks if t.due.date() == d]
        if hrs > 0:
            day.blocks.extend(_task_hours(tasks, d, hrs, done))
            hrs = round(hrs - sum(b.hours for b in day.blocks), 1)
        upcoming = [c for c in exams if c.exam_at.date() > d or (c.exam_at.date() == d and c.exam_at.hour >= 14)]  # type: ignore[union-attr]
        if upcoming and hrs > 0:
            eve = [c for c in upcoming if (c.exam_at.date() - d).days <= 1]  # type: ignore[union-attr]
            remaining = hrs
            for c in eve:
                share = round(hrs * (0.6 if len(eve) == 1 else 0.4), 1)
                day.blocks.append(Block(c.code, round(share * 0.5, 1), "final-review"))
                day.blocks.append(Block(c.code, round(share * 0.5, 1), "mock"))
                remaining -= share
            rest = [c for c in upcoming if c not in eve]
            if rest and remaining > 0:
                pr = priorities(rest, d)
                total = sum(p.score for p in pr) or 1
                for p in pr:
                    h = round(remaining * p.score / total, 1)
                    if h >= 0.5:
                        kind = "learn" if (p.days_left or 0) > 3 else "recall"
                        day.blocks.append(Block(p.code, h, kind))
            elif remaining > 0 and eve:
                day.blocks.append(Block(eve[0].code, round(remaining, 1), "practice"))
        days.append(day)
        d += timedelta(days=1)
    return days
