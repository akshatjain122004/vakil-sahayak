"""The advocate's daily briefing: build it from the workspace and send it through the Notifier."""
from datetime import date, timedelta

from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, delete, select

from app.messaging.messages import DEADLINE_WINDOW_DAYS, briefing_text
from app.messaging.notifier import Delivery, Notifier, Recipient
from app.models import Advocate, BriefingLog, Case, Deadline


def build_briefing(session: Session, advocate: Advocate, today: date) -> str:
    cases = session.exec(select(Case).where(Case.advocate_id == advocate.id, Case.next_date == today)
                         .order_by(Case.court, Case.title)).all()
    deadlines = session.exec(select(Deadline).where(
        Deadline.advocate_id == advocate.id, Deadline.due >= today,
        Deadline.due <= today + timedelta(days=DEADLINE_WINDOW_DAYS)).order_by(Deadline.due)).all()
    ids = {d.case_id for d in deadlines if d.case_id is not None}
    titles = dict(session.exec(select(Case.id, Case.title).where(Case.advocate_id == advocate.id,
                                                                 Case.id.in_(ids))).all()) if ids else {}
    return briefing_text(advocate.name, advocate.language, today, list(cases), list(deadlines), titles)


def advocate_recipient(advocate: Advocate) -> Recipient:
    channel = "telegram" if advocate.telegram_chat_id is not None else "whatsapp"
    return Recipient(name=advocate.name, phone=advocate.phone, telegram_chat_id=advocate.telegram_chat_id,
                     preferred_channel=channel)


def send_briefing(session: Session, advocate: Advocate, notifier: Notifier, today: date) -> Delivery:
    return notifier.send(advocate_recipient(advocate), build_briefing(session, advocate, today))


def run_daily_briefings(session: Session, notifier: Notifier, today: date) -> int:
    """Send today's briefing to every Telegram-linked workspace, at most once per day each.

    The BriefingLog row is claimed before sending (unique advocate_id + day), so a repeated or concurrent
    cron call skips it. A failed send releases the claim so the next call retries. Returns the number sent.
    """
    sent = 0
    ids = session.exec(select(Advocate.id).where(Advocate.telegram_chat_id.is_not(None))
                       .order_by(Advocate.id)).all()
    for advocate_id in ids:
        try:
            session.add(BriefingLog(advocate_id=advocate_id, day=today))
            session.commit()
        except IntegrityError:
            session.rollback()
            continue
        advocate = session.get(Advocate, advocate_id)
        delivery = None
        try:
            delivery = send_briefing(session, advocate, notifier, today)
        finally:
            if delivery is None or delivery.status != "sent":
                session.exec(delete(BriefingLog).where(BriefingLog.advocate_id == advocate_id,
                                                       BriefingLog.day == today))
                session.commit()
        if delivery.status == "sent":
            sent += 1
    return sent
