"""The advocate's daily briefing: build it from the workspace and send it through the Notifier."""
from datetime import date, timedelta

from sqlmodel import Session, select

from app.messaging.messages import DEADLINE_WINDOW_DAYS, briefing_text
from app.messaging.notifier import Delivery, Notifier, Recipient
from app.models import Advocate, Case, Deadline


def build_briefing(session: Session, advocate: Advocate, today: date) -> str:
    cases = session.exec(select(Case).where(Case.advocate_id == advocate.id, Case.next_date == today)
                         .order_by(Case.court, Case.title)).all()
    deadlines = session.exec(select(Deadline).where(
        Deadline.advocate_id == advocate.id, Deadline.due >= today,
        Deadline.due <= today + timedelta(days=DEADLINE_WINDOW_DAYS)).order_by(Deadline.due)).all()
    return briefing_text(advocate.name, advocate.language, today, list(cases), list(deadlines))


def advocate_recipient(advocate: Advocate) -> Recipient:
    channel = "telegram" if advocate.telegram_chat_id is not None else "whatsapp"
    return Recipient(name=advocate.name, phone=advocate.phone, telegram_chat_id=advocate.telegram_chat_id,
                     preferred_channel=channel)


def send_briefing(session: Session, advocate: Advocate, notifier: Notifier, today: date) -> Delivery:
    return notifier.send(advocate_recipient(advocate), build_briefing(session, advocate, today))
