from datetime import date, datetime, timezone

from app.deadlines.ics import timeline_to_ics
from app.deadlines.s138 import compute_s138_timeline

STAMP = datetime(2026, 12, 10, 4, 30, tzinfo=timezone.utc)


def test_ics_has_one_event_per_item():
    r = compute_s138_timeline(cheque_date=date(2026, 11, 1), presentation_date=None,
                              memo_date=date(2026, 11, 15), dispatch_date=date(2026, 11, 20),
                              delivery_date=None, today=date(2026, 11, 20))
    ics = timeline_to_ics("Suresh Jain vs Mahesh Kumar", r.items, draft_id=7, stamp=STAMP)
    assert ics.startswith("BEGIN:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == 5
    assert "DTSTART;VALUE=DATE:20270113" in ics
    assert "UID:complaint_last_day-2027-01-13-d7@vakilsahayak" in ics
    assert "\r\n" in ics and "\n" not in ics.replace("\r\n", "")
    assert ics.rstrip().endswith("END:VCALENDAR")
    assert "DTSTAMP:20261210T043000Z" in ics


def _uids(ics: str) -> set[str]:
    return {line for line in ics.split("\r\n") if line.startswith("UID:")}


def test_two_drafts_on_the_same_day_never_share_a_uid():
    """Importing a second matter's .ics must add events, not replace the first matter's."""
    kw = dict(cheque_date=date(2026, 11, 1), presentation_date=None, dispatch_date=date(2026, 11, 20),
              delivery_date=None, today=date(2026, 11, 20))
    a = compute_s138_timeline(memo_date=date(2026, 11, 15), **kw)
    b = compute_s138_timeline(memo_date=date(2026, 11, 12), **kw)
    ics_a = timeline_to_ics("A vs B", a.items, draft_id=1, stamp=STAMP)
    ics_b = timeline_to_ics("C vs D", b.items, draft_id=2, stamp=STAMP)
    assert len(_uids(ics_a)) == 5 and _uids(ics_a).isdisjoint(_uids(ics_b))
