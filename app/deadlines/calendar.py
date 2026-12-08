import calendar
import json
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

_HOLIDAYS_FILE = Path(__file__).resolve().parent.parent / "data" / "court_holidays.json"


def add_months(d: date, n: int) -> date:
    """Same day number n calendar months later, clamped to the month's last day."""
    month_index = d.month - 1 + n
    year, month = d.year + month_index // 12, month_index % 12 + 1
    day = min(d.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


@lru_cache
def _listed_holidays() -> frozenset[date]:
    data = json.loads(_HOLIDAYS_FILE.read_text(encoding="utf-8"))
    return frozenset(date.fromisoformat(s) for s in data["dates"])


def is_court_holiday(d: date) -> bool:
    return d.weekday() == 6 or d in _listed_holidays()


def next_working_day(d: date) -> date:
    while is_court_holiday(d):
        d += timedelta(days=1)
    return d
