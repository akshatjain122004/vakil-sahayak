"""The court diary on the home page: the next 14 days, each with its listed matters and deadlines."""
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.messaging.messages import hindi_date
from app.models import Case, Deadline

DIARY_DAYS = 14
WEEKDAYS_HI = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]
WEEKDAYS_HI_SHORT = ["सोम", "मंगल", "बुध", "गुरु", "शुक्र", "शनि", "रवि"]


def day_label(d: date) -> tuple[str, str]:
    """(English, Hindi) long date with the weekday."""
    return f"{d:%A}, {d.day} {d:%B %Y}", f"{WEEKDAYS_HI[d.weekday()]}, {hindi_date(d)}"


def weekday_short(d: date) -> tuple[str, str]:
    return f"{d:%a}", WEEKDAYS_HI_SHORT[d.weekday()]


@dataclass
class Day:
    date: date
    cases: list[Case] = field(default_factory=list)
    deadlines: list[Deadline] = field(default_factory=list)


@dataclass
class Diary:
    days: list[Day]
    later: int                 # matters listed after the last day shown
    next_listed: Day | None    # the first day after today with a matter


def court_no(court: str | None) -> str:
    """'Court 12' → '12'; '' when the court has no number."""
    last = (court or "").split()[-1:]
    return last[0] if last and last[0].isdigit() else ""


def _by_court(case: Case) -> tuple:
    number = court_no(case.court)
    return (0, int(number), case.title) if number else (1, 0, case.title)


def build_diary(cases: list[Case], deadlines: list[Deadline], today: date) -> Diary:
    days = [Day(today + timedelta(days=i)) for i in range(DIARY_DAYS)]
    by_date = {d.date: d for d in days}
    later = 0
    for c in cases:
        if c.next_date in by_date:
            by_date[c.next_date].cases.append(c)
        elif c.next_date and c.next_date > days[-1].date:
            later += 1
    for d in deadlines:
        if d.due in by_date:
            by_date[d.due].deadlines.append(d)
    for d in days:
        d.cases.sort(key=_by_court)
    return Diary(days, later, next((d for d in days[1:] if d.cases), None))
