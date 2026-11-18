"""Course grading and CGPA engine. Pure functions over exact Decimals; no I/O.

Principles
- A component's mark is either KNOWN (from a source), PENDING (not yet assessed) or HELD_UNKNOWN (assessed, but
  the mark hasn't reached AcademIQ). Unknown marks are never guessed: they widen the result into a range
  [worst, best] unless the student supplies an explicit, labelled estimate.
- Percent → letter grade is NOT assumed. IIM Calcutta grades relatively; a grade scale is only used when one is
  supplied, and each boundary carries its own status (confirmed / estimated / unknown).
- CGPA is credit-weighted: Σ(points × credits) ÷ Σ credits — never an average of term GPAs.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

D = Decimal
ZERO, HUNDRED = D(0), D(100)


class Status(StrEnum):
    KNOWN = "known"
    PENDING = "pending"  # not yet assessed
    HELD_UNKNOWN = "held_unknown"  # assessed, mark not available to us


@dataclass(frozen=True)
class Item:
    """One assessed piece (e.g. Quiz 2). `out_of` is the raw scale it was marked on."""

    name: str
    out_of: Decimal
    obtained: Decimal | None = None
    status: Status = Status.PENDING
    estimate_pct: Decimal | None = None  # student's own estimate (0–100), clearly labelled; never a source fact

    def pct(self) -> Decimal | None:
        if self.status is Status.KNOWN and self.obtained is not None:
            return self.obtained / self.out_of * HUNDRED
        return None


@dataclass(frozen=True)
class Component:
    """A weighted part of the course grade. `best_of` = count only the best k items (e.g. best 2 of 3 quizzes)."""

    name: str
    weight: Decimal  # % of the course total
    items: tuple[Item, ...]
    best_of: int | None = None
    deduction: Decimal = ZERO  # marks of course-% deducted (e.g. attendance penalties already converted)
    is_end_term: bool = False


@dataclass(frozen=True)
class Range:
    low: Decimal
    high: Decimal
    expected: Decimal | None = None  # only when every unknown has an explicit estimate

    @property
    def exact(self) -> bool:
        return self.low == self.high


def _q(x: Decimal, places: str = "0.01") -> Decimal:
    return x.quantize(D(places), rounding=ROUND_HALF_UP)


def component_range(c: Component, end_term_pct: Decimal | None = None) -> Range:
    """Contribution of a component to the course % (0..weight), as a range over unknown items."""
    lows, highs, exps = [], [], []
    all_estimable = True
    for it in c.items:
        if c.is_end_term and end_term_pct is not None and it.status is not Status.KNOWN:
            lo = hi = ex = end_term_pct
        elif it.status is Status.KNOWN:
            lo = hi = ex = it.pct()  # type: ignore[assignment]
        else:
            lo, hi = ZERO, HUNDRED
            ex = it.estimate_pct
            if ex is None:
                all_estimable = False
        lows.append(lo)
        highs.append(hi)
        exps.append(ex)
    k = c.best_of or len(c.items)

    def top(vals: list[Decimal]) -> Decimal:
        best = sorted(vals, reverse=True)[:k]
        return sum(best, ZERO) / k

    low = top(lows) * c.weight / HUNDRED - c.deduction
    high = top(highs) * c.weight / HUNDRED - c.deduction
    expected = top(exps) * c.weight / HUNDRED - c.deduction if all_estimable else None  # type: ignore[arg-type]
    return Range(max(ZERO, low), max(ZERO, high), None if expected is None else max(ZERO, expected))


@dataclass
class Standing:
    secured: Decimal  # course % already locked in by known marks
    known_weight: Decimal
    unknown_weight: Decimal  # held but mark unknown
    pending_weight: Decimal  # still to be assessed (incl. end-term)
    end_term_weight: Decimal
    final_now: Range  # course % range today (end-term unknown)
    deductions: Decimal
    notes: list[str] = field(default_factory=list)


def standing(components: list[Component]) -> Standing:
    total_w = sum((c.weight for c in components), ZERO)
    notes: list[str] = []
    if total_w != HUNDRED:
        notes.append(f"Weights add to {total_w}%, not 100%: check the evaluation scheme")
    secured = known_w = unknown_w = pending_w = end_w = ded = ZERO
    low = high = ZERO
    for c in components:
        r = component_range(c)
        low += r.low
        high += r.high
        ded += c.deduction
        if c.is_end_term:
            end_w += c.weight
        statuses = {i.status for i in c.items}
        if statuses == {Status.KNOWN}:
            known_w += c.weight
            secured += r.low
        elif Status.HELD_UNKNOWN in statuses:
            unknown_w += c.weight
        else:
            pending_w += c.weight
    return Standing(_q(secured), known_w, unknown_w, pending_w, end_w, Range(_q(low), _q(high)), ded, notes)


def final_with_end_term(components: list[Component], end_term_pct: Decimal) -> Range:
    """Course % if the end-term scores `end_term_pct`, as a range over remaining unknowns (and an expected value
    when all unknowns carry explicit estimates)."""
    lo = hi = ZERO
    ex: Decimal | None = ZERO
    for c in components:
        r = component_range(c, end_term_pct if c.is_end_term else None)
        lo += r.low
        hi += r.high
        ex = None if ex is None or r.expected is None else ex + r.expected
    return Range(_q(lo), _q(hi), None if ex is None else _q(ex))


@dataclass
class Required:
    target: Decimal
    needed_pct_worst: Decimal | None  # end-term % needed if every unknown turns out at its minimum
    needed_pct_best: Decimal | None  # ... at its maximum
    needed_pct_expected: Decimal | None  # ... at the student's own estimates (if all given)
    feasible: str  # "certain" | "possible" | "impossible"


def required_end_term(components: list[Component], target: Decimal) -> Required:
    """End-term % needed to reach a course total of `target` %. Linear in the end-term score, so solved exactly."""
    end = [c for c in components if c.is_end_term]
    if not end:
        raise ValueError("no end-term component")
    w_end = sum((c.weight for c in end), ZERO)
    base_lo = final_with_end_term(components, ZERO)
    base_ex = base_lo.expected

    def solve(base: Decimal) -> Decimal:
        return (target - base) / w_end * HUNDRED

    worst = solve(base_lo.low)
    best = solve(base_lo.high)
    exp = None if base_ex is None else solve(base_ex)

    def clip(x: Decimal | None) -> Decimal | None:
        return None if x is None else _q(x, "0.1")

    if best > HUNDRED:
        feas = "impossible"
    elif worst <= ZERO:
        feas = "certain"
    else:
        feas = "possible"
    return Required(target, clip(worst), clip(best), clip(exp), feas)


# ── Grade scale & CGPA ────────────────────────────────────────────────────────


class BoundaryStatus(StrEnum):
    CONFIRMED = "confirmed"
    ESTIMATED = "estimated"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class GradeBand:
    letter: str
    points: Decimal
    min_pct: Decimal | None  # None = boundary unknown (relative grading)
    status: BoundaryStatus


def grade_for(pct: Decimal, scale: list[GradeBand]) -> GradeBand | None:
    """Only answers when every boundary needed is known; returns None rather than guessing."""
    bands = sorted((b for b in scale if b.min_pct is not None), key=lambda b: b.min_pct, reverse=True)  # type: ignore[arg-type, return-value]
    if not bands or any(b.min_pct is None for b in scale):
        return None
    for b in bands:
        if pct >= b.min_pct:  # type: ignore[operator]
            return b
    return None


@dataclass(frozen=True)
class CourseResult:
    code: str
    credits: Decimal
    points: Decimal | None  # None = not graded yet


def cgpa(results: list[CourseResult]) -> Decimal | None:
    graded = [r for r in results if r.points is not None]
    credits = sum((r.credits for r in graded), ZERO)
    if credits == 0:
        return None
    return _q(sum((r.points * r.credits for r in graded), ZERO) / credits, "0.001")  # type: ignore[operator]


@dataclass
class CgpaOutlook:
    current: Decimal | None
    completed_credits: Decimal
    remaining_credits: Decimal
    min_possible: Decimal | None
    max_possible: Decimal | None


def cgpa_outlook(results: list[CourseResult], min_points: Decimal, max_points: Decimal) -> CgpaOutlook:
    done = [r for r in results if r.points is not None]
    todo = [r for r in results if r.points is None]
    c_done = sum((r.credits for r in done), ZERO)
    c_todo = sum((r.credits for r in todo), ZERO)
    total = c_done + c_todo
    acc = sum((r.points * r.credits for r in done), ZERO)  # type: ignore[operator]
    if total == 0:
        return CgpaOutlook(None, c_done, c_todo, None, None)
    return CgpaOutlook(
        cgpa(results),
        c_done,
        c_todo,
        _q((acc + min_points * c_todo) / total, "0.001"),
        _q((acc + max_points * c_todo) / total, "0.001"),
    )


def required_average_points(results: list[CourseResult], target: Decimal) -> Decimal | None:
    """Credit-weighted average grade points needed on the remaining (ungraded) courses to reach `target` CGPA."""
    done = [r for r in results if r.points is not None]
    c_done = sum((r.credits for r in done), ZERO)
    c_todo = sum((r.credits for r in results if r.points is None), ZERO)
    if c_todo == 0:
        return None
    acc = sum((r.points * r.credits for r in done), ZERO)  # type: ignore[operator]
    return _q((target * (c_done + c_todo) - acc) / c_todo, "0.001")
