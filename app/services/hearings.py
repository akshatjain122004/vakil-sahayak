"""Hearings: record what happened at a hearing, move the case to its next date, and tell the client."""
from datetime import date

from sqlmodel import Session

from app.cases.source import CaseSource
from app.messaging.messages import client_update_text
from app.messaging.notifier import Delivery, Notifier, Recipient
from app.models import Advocate, Case, Client, Hearing


def client_recipient(client: Client) -> Recipient:
    return Recipient(name=client.name, phone=client.phone, telegram_chat_id=client.telegram_chat_id,
                     preferred_channel=client.preferred_channel)


def client_update_for(session: Session, advocate: Advocate, case: Case) -> tuple[Client, str] | None:
    """The client and the Hindi next-date message for this case, or None when there is no next date."""
    client = session.get(Client, case.client_id)
    if client is None or client.advocate_id != advocate.id or case.next_date is None:
        return None
    return client, client_update_text(client.name, case.title, case.next_date, advocate.name)


def record_hearing(session: Session, advocate: Advocate, case: Case, *, hearing_date: date, stage: str,
                   outcome: str, next_date: date | None, notifier: Notifier | None = None
                   ) -> tuple[Hearing, Delivery | None]:
    """Save the hearing and update the case. With a notifier and a next date, the client gets the update."""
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
    delivery = None
    if notifier is not None and next_date is not None:
        update = client_update_for(session, advocate, case)
        if update is not None:
            client, text = update
            delivery = notifier.send(client_recipient(client), text)
    return hearing, delivery


def refresh_case(session: Session, advocate: Advocate, case: Case, source: CaseSource, today: date,
                 notifier: Notifier | None = None) -> tuple[Hearing, Delivery | None] | None:
    """Ask the case source (mock eCourts) for news on a past-due case. None when there is no update."""
    update = source.fetch_update(case, today)
    if update is None:
        return None
    return record_hearing(session, advocate, case, hearing_date=update.hearing_date, stage=update.stage,
                          outcome=update.outcome, next_date=update.next_date, notifier=notifier)
