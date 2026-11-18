from datetime import date, datetime
from decimal import Decimal as D

import pytest

from academiq.engine.grades import (
    BoundaryStatus,
    Component,
    CourseResult,
    GradeBand,
    Item,
    Status,
    cgpa,
    cgpa_outlook,
    component_range,
    final_with_end_term,
    grade_for,
    required_average_points,
    required_end_term,
    standing,
)
from academiq.engine.priority import CourseInput, plan, priorities

K, P, H = Status.KNOWN, Status.PENDING, Status.HELD_UNKNOWN


def ecs(project_estimate=None):
    return [
        Component("Case component", D(20), (Item("Case total", D(20), D("11.5"), K),)),
        Component("Team project", D(30), (Item("Project", D(30), None, P, project_estimate),)),
        Component("End-term", D(50), (Item("End-term", D(100)),), is_end_term=True),
    ]


class TestCourse:
    def test_standing_ecs(self):
        s = standing(ecs())
        assert s.secured == D("11.50") and s.known_weight == 20 and s.pending_weight == 80 and s.end_term_weight == 50
        assert (s.final_now.low, s.final_now.high) == (D("11.50"), D("91.50"))

    def test_required_end_term_is_exact_and_ranges_over_unknown_project(self):
        r = required_end_term(ecs(), D(70))
        assert r.needed_pct_worst == D("117.0") and r.needed_pct_best == D("57.0") and r.feasible == "possible"
        assert r.needed_pct_expected is None  # no estimate given → no single number
        r2 = required_end_term(ecs(D(75)), D(70))
        assert r2.needed_pct_expected == D("72.0")  # 70 − 11.5 − 22.5 = 36 → 36/50

    def test_impossible_and_certain(self):
        assert required_end_term(ecs(), D(95)).feasible == "impossible"  # max is 91.5
        assert required_end_term(ecs(), D(5)).feasible == "certain"

    def test_scenarios(self):
        r = final_with_end_term(ecs(D(80)), D(60))
        assert (r.low, r.high, r.expected) == (D("41.50"), D("71.50"), D("65.50"))

    def test_best_two_of_three_and_deduction(self):
        c = Component(
            "Quizzes", D(20), (Item("Q1", D(10), D(6), K), Item("Q2", D(10), D(9), K), Item("Q3", D(10), D(3), K)), best_of=2
        )
        assert component_range(c).low == D(15)  # (90+60)/2 = 75% of 20
        c2 = Component("Proj", D(10), (Item("P", D(10), D(8), K),), deduction=D("0.5"))
        assert component_range(c2).low == D("7.5")

    def test_held_unknown_quizzes_widen_range(self):
        c = Component("Quizzes", D(20), tuple(Item(f"Q{i}", D(10), None, H) for i in (1, 2, 3)), best_of=2)
        r = component_range(c)
        assert (r.low, r.high, r.expected) == (D(0), D(20), None)

    def test_weights_must_sum_to_100(self):
        assert standing(ecs()[:2]).notes


class TestCgpa:
    def test_credit_weighted_not_simple_average(self):
        # term A: 6 credits at 4.0; term B: 3 credits at 2.0 → (24+6)/9 = 3.333, not (4+2)/2 = 3
        rs = [CourseResult("A1", D(3), D(4)), CourseResult("A2", D(3), D(4)), CourseResult("B1", D(3), D(2))]
        assert cgpa(rs) == D("3.333")

    def test_outlook_and_required(self):
        rs = [CourseResult("A", D(6), D(3)), CourseResult("X", D(3), None), CourseResult("Y", D(3), None)]
        o = cgpa_outlook(rs, D(0), D("4.33"))
        assert o.current == D("3.000") and o.remaining_credits == 6
        assert o.min_possible == D("1.500") and o.max_possible == D("3.665")
        assert required_average_points(rs, D("3.5")) == D("4.000")  # (3.5×12 − 18)/6

    def test_no_grade_without_known_boundaries(self):
        scale = [GradeBand("A", D(4), None, BoundaryStatus.UNKNOWN), GradeBand("B", D(3), D(60), BoundaryStatus.ESTIMATED)]
        assert grade_for(D(80), scale) is None
        known = [GradeBand("A", D(4), D(80), BoundaryStatus.CONFIRMED), GradeBand("B", D(3), D(60), BoundaryStatus.CONFIRMED)]
        assert grade_for(D(80), known).letter == "A" and grade_for(D(59), known) is None


class TestPriority:
    ECS = CourseInput("EC-235", "ECS", 3, 0.5, datetime(2026, 11, 23, 18), closed_book=False, prep_level=0.3)
    IMC = CourseInput("MK-211", "IMC", 3, 0.4, datetime(2026, 11, 25, 10), closed_book=True, prep_level=0.3)

    def test_sooner_heavier_exam_ranks_first_but_factors_are_explicit(self):
        p = priorities([self.ECS, self.IMC], date(2026, 11, 19))
        assert p[0].code == "EC-235" and set(p[0].factors) == {"leverage", "stake", "gap", "mode", "difficulty", "urgency"}
        assert p[0].factors["urgency"] == 0.25 and p[1].factors["urgency"] == pytest.approx(0.1667, abs=1e-4)

    def test_plan_eve_rule_and_no_study_after_exam(self):
        days = plan([self.ECS, self.IMC], date(2026, 11, 19), 8.0)
        by = {d.date: d for d in days}
        eve = by[date(2026, 11, 22)]
        ecs_hours = sum(b.hours for b in eve.blocks if b.course == "EC-235")
        assert ecs_hours >= 0.6 * 8 - 0.1
        after = by[date(2026, 11, 24)]
        assert all(b.course == "MK-211" for b in after.blocks)
        assert by[date(2026, 11, 25)].blocks == [] and by[date(2026, 11, 25)].exams == ["MK-211"]
