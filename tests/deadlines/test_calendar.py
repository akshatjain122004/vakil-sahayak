from datetime import date

from app.deadlines.calendar import add_months, is_court_holiday, next_working_day


def test_add_months_clamps():
    assert add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert add_months(date(2026, 3, 10), 1) == date(2026, 4, 10)
    assert add_months(date(2026, 11, 30), 3) == date(2027, 2, 28)


def test_holidays():
    assert is_court_holiday(date(2027, 1, 24))  # Sunday
    assert is_court_holiday(date(2027, 1, 26))  # Republic Day
    assert not is_court_holiday(date(2027, 1, 25))
    assert next_working_day(date(2027, 1, 31)) == date(2027, 2, 1)
    assert next_working_day(date(2027, 1, 25)) == date(2027, 1, 25)
