"""Section 138 NI Act statutory timeline. Pure code — never computed by an LLM.

Counting rules (verify before relying): the starting day is excluded (General Clauses
Act s.9); "month" is a calendar month (s.3(35)); a complaint whose last day falls on a
Sunday/holiday may be filed on the next working day (Limitation Act s.4).
"""
from dataclasses import dataclass, field
from datetime import date, timedelta

from app.deadlines.calendar import add_months, next_working_day

NOTICE_DAYS = 30
PAYMENT_DAYS = 15


@dataclass
class TimelineItem:
    key: str
    label_en: str
    label_hi: str
    due: date
    filing_allowed_on: date | None = None
    estimated: bool = False


@dataclass
class S138Timeline:
    items: list[TimelineItem]
    warnings: list[str] = field(default_factory=list)


def compute_s138_timeline(
    *,
    cheque_date: date,
    presentation_date: date | None,
    memo_date: date,
    dispatch_date: date | None,
    delivery_date: date | None,
    transit_days: int = 7,
    today: date,
) -> S138Timeline:
    notice_last = memo_date + timedelta(days=NOTICE_DAYS)

    estimated = delivery_date is None
    delivery = delivery_date or (dispatch_date or today) + timedelta(days=transit_days)
    payment_last = delivery + timedelta(days=PAYMENT_DAYS)
    cause_of_action = payment_last + timedelta(days=1)
    complaint_last = add_months(cause_of_action, 1)

    items = [
        TimelineItem("notice_last_day", "Last day to send demand notice",
                     "माँग सूचना भेजने की अंतिम तिथि", notice_last),
        TimelineItem("delivery", "Notice received by drawer",
                     "आहर्ता को सूचना प्राप्त", delivery, estimated=estimated),
        TimelineItem("payment_last_day", "Last day for drawer to pay",
                     "आहर्ता द्वारा भुगतान की अंतिम तिथि", payment_last, estimated=estimated),
        TimelineItem("cause_of_action", "Cause of action arises",
                     "वाद-कारण उत्पन्न", cause_of_action, estimated=estimated),
        TimelineItem("complaint_last_day", "Last day to file complaint",
                     "परिवाद दायर करने की अंतिम तिथि", complaint_last,
                     filing_allowed_on=next_working_day(complaint_last), estimated=estimated),
    ]

    warnings: list[str] = []
    if presentation_date and presentation_date > add_months(cheque_date, 3):
        warnings.append("cheque_stale")
    if dispatch_date and dispatch_date > notice_last:
        warnings.append("notice_late")
    if dispatch_date is None and today > notice_last:
        warnings.append("notice_deadline_passed")
    return S138Timeline(items=items, warnings=warnings)
