"""Hearings: record what happened at a hearing and move the case to its next date."""
from datetime import date

from sqlmodel import Session

from app.cases.source import CaseSource
from app.models import Advocate, Case, Hearing


def record_hearing(session: Session, advocate: Advocate, case: Case, *, hearing_date: date, stage: str,
                   outcome: str, next_date: date, notifier=None) -> tuple[Hearing, None]:
    """Save the hearing and update the case. The client update (notifier → Delivery) is wired in Task 14."""
    if case.advocate_id != advocate.id:
        raise ValueError("case belongs to another workspace")
    hearing = Hearing(advocate_id=advocate.id, case_id=case.id, date=hearing_date, stage=stage, outcome=outcome,
                      next_date=next_date)
    case.next_date, case.stage = next_date, stage
    session.add(hearing)
    session.add(case)
    session.commit()
    session.refresh(hearing)
    session.refresh(case)
    return hearing, None


def refresh_case(session: Session, advocate: Advocate, case: Case, source: CaseSource, today: date,
                 notifier=None) -> Hearing | None:
    """Ask the case source (mock eCourts) for news on a past-due case. None when there is no update."""
    update = source.fetch_update(case, today)
    if update is None:
        return None
    hearing, _ = record_hearing(session, advocate, case, hearing_date=update.hearing_date, stage=update.stage,
                                outcome=update.outcome, next_date=update.next_date, notifier=notifier)
    return hearing
