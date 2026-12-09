from datetime import date

from sqlmodel import select

from app.cases.source import MockCaseSource
from app.models import Case, Hearing
from app.services.hearings import record_hearing, refresh_case
from app.workspace import create_workspace

TODAY = date(2026, 12, 9)


def test_record_hearing_updates_case(session):
    adv = create_workspace(session, MockCaseSource(rng_seed=1), TODAY)
    case = session.exec(select(Case).where(Case.advocate_id == adv.id)).first()
    hearing, delivery = record_hearing(session, adv, case, hearing_date=TODAY, stage="evidence",
                                       outcome="Witness examined", next_date=date(2026, 12, 20))
    assert delivery is None
    assert hearing.id and hearing.case_id == case.id and hearing.advocate_id == adv.id
    assert case.next_date == date(2026, 12, 20) and case.stage == "evidence"


def test_refresh_case_only_when_past_due(session):
    adv = create_workspace(session, MockCaseSource(rng_seed=1), TODAY)
    cases = session.exec(select(Case).where(Case.advocate_id == adv.id)).all()
    due = next(c for c in cases if c.next_date < TODAY)
    current = next(c for c in cases if c.next_date == TODAY)
    src = MockCaseSource(rng_seed=3)
    assert refresh_case(session, adv, current, src, TODAY) is None
    h, delivery = refresh_case(session, adv, due, src, TODAY)
    assert delivery is None
    assert h is not None and h.date < TODAY and due.next_date > TODAY
    assert len(session.exec(select(Hearing)).all()) == 1
