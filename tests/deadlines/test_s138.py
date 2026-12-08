from datetime import date

from app.deadlines.s138 import compute_s138_timeline


def _t(**kw):
    base = dict(cheque_date=date(2026, 11, 1), presentation_date=date(2026, 11, 10),
                memo_date=date(2026, 11, 15), dispatch_date=date(2026, 11, 20),
                delivery_date=None, transit_days=7, today=date(2026, 11, 20))
    base.update(kw)
    return {i.key: i for i in compute_s138_timeline(**base).items}


def test_item_order():
    r = compute_s138_timeline(cheque_date=date(2026, 11, 1), presentation_date=None,
                              memo_date=date(2026, 11, 15), dispatch_date=date(2026, 11, 20),
                              delivery_date=None, today=date(2026, 11, 20))
    assert [i.key for i in r.items] == ["notice_last_day", "delivery", "payment_last_day",
                                        "cause_of_action", "complaint_last_day"]
    assert all(i.label_en and i.label_hi for i in r.items)


def test_estimated_delivery_path():
    t = _t()
    assert t["notice_last_day"].due == date(2026, 12, 15)
    assert not t["notice_last_day"].estimated
    assert t["delivery"].due == date(2026, 11, 27) and t["delivery"].estimated
    assert t["payment_last_day"].due == date(2026, 12, 12)
    assert t["cause_of_action"].due == date(2026, 12, 13)
    assert t["complaint_last_day"].due == date(2027, 1, 13)
    assert t["complaint_last_day"].filing_allowed_on == date(2027, 1, 13)
    assert t["complaint_last_day"].estimated
    assert t["payment_last_day"].filing_allowed_on is None


def test_no_dispatch_estimates_from_today():
    t = _t(dispatch_date=None, today=date(2026, 11, 18))
    assert t["delivery"].due == date(2026, 11, 25) and t["delivery"].estimated


def test_actual_delivery_holiday_rollover():
    t = _t(delivery_date=date(2026, 12, 10))
    assert not t["complaint_last_day"].estimated
    assert not t["delivery"].estimated
    assert t["complaint_last_day"].due == date(2027, 1, 26)
    assert t["complaint_last_day"].filing_allowed_on == date(2027, 1, 27)


def test_sunday_rollover():
    t = _t(delivery_date=date(2026, 12, 15))
    assert t["complaint_last_day"].due == date(2027, 1, 31)
    assert t["complaint_last_day"].filing_allowed_on == date(2027, 2, 1)


def test_warnings():
    r = compute_s138_timeline(cheque_date=date(2026, 8, 1), presentation_date=date(2026, 11, 2),
                              memo_date=date(2026, 11, 15), dispatch_date=date(2026, 12, 16),
                              delivery_date=None, today=date(2026, 12, 16))
    assert set(r.warnings) == {"cheque_stale", "notice_late"}
    ok = compute_s138_timeline(cheque_date=date(2026, 8, 1), presentation_date=date(2026, 11, 1),
                               memo_date=date(2026, 11, 15), dispatch_date=None, delivery_date=None,
                               today=date(2026, 12, 20))
    assert ok.warnings == ["notice_deadline_passed"]
