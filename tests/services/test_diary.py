from datetime import date, timedelta

from app.models import Case, Deadline
from app.services.diary import DIARY_DAYS, build_diary

TODAY = date(2026, 12, 28)


def _case(n, days, court="Court 1"):
    return Case(id=n, advocate_id=1, client_id=1, title=f"Case {n}", case_type="Civil Suit", stage="evidence",
                court=court, next_date=None if days is None else TODAY + timedelta(days=days))


def test_diary_covers_fourteen_days_from_today_even_when_empty():
    diary = build_diary([], [], TODAY)
    assert len(diary.days) == DIARY_DAYS == 14
    assert diary.days[0].date == TODAY and diary.days[-1].date == TODAY + timedelta(days=13)
    assert not any(d.cases or d.deadlines for d in diary.days) and diary.later == 0 and diary.next_listed is None


def test_cases_hang_on_their_day_in_court_order_and_past_or_undated_ones_do_not():
    cases = [_case(1, 0, "Court 12"), _case(2, 0, "Court 3"), _case(3, -1), _case(4, None), _case(5, 13), _case(6, 14)]
    diary = build_diary(cases, [], TODAY)
    assert [c.id for c in diary.days[0].cases] == [2, 1]   # 3 before 12, as numbers
    assert [c.id for c in diary.days[13].cases] == [5]
    assert sum(len(d.cases) for d in diary.days) == 3 and diary.later == 1


def test_next_listed_is_the_first_later_day_with_a_matter():
    diary = build_diary([_case(1, 3), _case(2, 5)], [], TODAY)
    assert diary.next_listed.date == TODAY + timedelta(days=3)


def test_deadlines_hang_on_their_due_day():
    d = Deadline(advocate_id=1, case_id=1, key="k", label_en="Notice", label_hi="सूचना", due=TODAY + timedelta(days=2))
    diary = build_diary([], [d], TODAY)
    assert diary.days[2].deadlines == [d]


def test_court_number():
    from app.services.diary import court_no
    assert court_no("Court 12") == "12" and court_no(None) == "" and court_no("Family Court") == ""
