from datetime import date, timedelta

from app.cases.source import MockCaseSource
from app.models import Advocate, Case

TODAY = date(2026, 12, 9)  # Wednesday


def _adv():
    return Advocate(id=1, name="Adv. Test", token="t", telegram_link_token="l")


def test_seed_shape():
    pairs = MockCaseSource(rng_seed=1).seed(_adv(), TODAY)
    cases = [c for _, c in pairs]
    assert len(cases) == 15
    assert sum(c.next_date == TODAY for c in cases) == 4
    assert sum(c.next_date < TODAY for c in cases) == 2
    assert all(c.next_date.weekday() != 6 for c in cases)
    assert all(c.next_date <= TODAY + timedelta(days=16) for c in cases)
    assert all(c.cnr and len(c.cnr) == 16 and c.cnr.startswith("RJUD01") for c in cases)
    assert all(c.court and c.court.startswith("Court ") for c in cases)
    assert len({c.cnr for c in cases}) == 15


def test_seed_clients_have_no_real_phone_numbers():
    pairs = MockCaseSource(rng_seed=1).seed(_adv(), TODAY)
    assert all(cl.phone is None for cl, _ in pairs)
    assert all(cl.link_token for cl, _ in pairs)


def test_seed_on_sunday_has_no_sunday_dates():
    sunday = date(2026, 12, 13)
    cases = [c for _, c in MockCaseSource(rng_seed=2).seed(_adv(), sunday)]
    assert all(c.next_date.weekday() != 6 for c in cases)


def test_fetch_update_past_due():
    case = Case(advocate_id=1, client_id=1, title="A vs B", case_type="civil suit", stage="evidence",
                next_date=TODAY - timedelta(days=1), cnr="RJUD010000012026", court="Court 1")
    up = MockCaseSource(rng_seed=3).fetch_update(case, TODAY)
    assert up.hearing_date == TODAY - timedelta(days=1)
    assert up.next_date > TODAY and up.next_date.weekday() != 6
    assert up.stage and up.outcome


def test_fetch_update_future_case_returns_none():
    case = Case(advocate_id=1, client_id=1, title="A vs B", case_type="x", stage="y", next_date=TODAY)
    assert MockCaseSource(rng_seed=3).fetch_update(case, TODAY) is None
    case.next_date = None
    assert MockCaseSource(rng_seed=3).fetch_update(case, TODAY) is None
