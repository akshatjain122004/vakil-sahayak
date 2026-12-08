from datetime import date

from app.deadlines.ics import timeline_to_ics
from app.deadlines.s138 import compute_s138_timeline


def test_ics_has_one_event_per_item():
    r = compute_s138_timeline(cheque_date=date(2026, 11, 1), presentation_date=None,
                              memo_date=date(2026, 11, 15), dispatch_date=date(2026, 11, 20),
                              delivery_date=None, today=date(2026, 11, 20))
    ics = timeline_to_ics("Suresh Jain vs Mahesh Kumar", r.items)
    assert ics.startswith("BEGIN:VCALENDAR\r\n")
    assert ics.count("BEGIN:VEVENT") == 5
    assert "DTSTART;VALUE=DATE:20270113" in ics
    assert "UID:complaint_last_day-2027-01-13@vakilsahayak" in ics
    assert "\r\n" in ics and "\n" not in ics.replace("\r\n", "")
    assert ics.rstrip().endswith("END:VCALENDAR")
