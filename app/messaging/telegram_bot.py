"""Telegram bot: linking (/start adv_… / cli_…), /today, help. Runs from the webhook or the local poller."""
import logging
from dataclasses import dataclass
from datetime import date
from typing import Any

from sqlmodel import Session, select

from app.messaging.notifier import Notifier, TelegramChannel, TelegramError
from app.models import Advocate, Client
from app.services.briefing import build_briefing

log = logging.getLogger(__name__)

LINKED_ADV = ("✅ आपकी 7 बजे की ब्रीफ़िंग इस टेलीग्राम से जुड़ गई है। आज के केस देखने के लिए /today भेजें।\n"
              "✅ Your 7 am briefing is now linked to this chat. Send /today for today's cases.")
LINKED_CLIENT = ("नमस्ते {name} जी 🙏 आपके केस की अगली तारीख की सूचना अब यहीं टेलीग्राम पर मिलेगी।\n"
                 "You will now get your next-date updates here.")
EXPIRED = ("यह लिंक पुराना हो गया है। ऐप से लिंक दोबारा खोलें।\n"
           "This link has expired. Open the link from the app again.")
NOT_LINKED = ("यह चैट अभी किसी वर्कस्पेस से नहीं जुड़ी है। ऐप के होम पेज पर "
              "\"Get your briefing on Telegram\" दबाएँ।\n"
              "This chat isn't linked yet. On the app's home page, tap \"Get your briefing on Telegram\".")
HELP = ("वकील सहायक 🙏\n/today — आज के केस और आगामी समय-सीमा\n"
        "Vakil Sahayak\n/today — today's cases and upcoming deadlines")


@dataclass
class BotDeps:
    notifier: Notifier
    telegram: TelegramChannel | None
    source: Any = None
    today: date | None = None
    transcriber: Any = None   # used from Task 18 (voice → draft)
    extractor: Any = None
    writer: Any = None


def _reply(deps: BotDeps, chat_id: int, text: str) -> None:
    if deps.telegram is None:
        return
    try:
        deps.telegram.send(chat_id, text)
    except TelegramError as e:
        log.warning("telegram reply failed: %s", e)


def _link_advocate(session: Session, chat_id: int, token: str) -> bool:
    adv = session.exec(select(Advocate).where(Advocate.telegram_link_token == token)).first()
    if adv is None:
        return False
    # One chat belongs to one workspace: move it off any other.
    for other in session.exec(select(Advocate).where(Advocate.telegram_chat_id == chat_id,
                                                     Advocate.id != adv.id)).all():
        other.telegram_chat_id = None
        session.add(other)
    adv.telegram_chat_id = chat_id
    session.add(adv)
    session.commit()
    return True


def _link_client(session: Session, chat_id: int, token: str) -> Client | None:
    client = session.exec(select(Client).where(Client.link_token == token)).first()
    if client is None:
        return None
    client.telegram_chat_id, client.preferred_channel = chat_id, "telegram"
    session.add(client)
    session.commit()
    return client


def _command(text: str) -> tuple[str, str]:
    head, _, arg = text.strip().partition(" ")
    return head.split("@", 1)[0].lower(), arg.strip()


def handle_update(update: dict, session: Session, deps: BotDeps) -> None:
    message = update.get("message") or {}
    chat_id = (message.get("chat") or {}).get("id")
    text = message.get("text")
    if chat_id is None or not text:
        return
    cmd, arg = _command(text)
    if cmd == "/start":
        if arg.startswith("adv_") and _link_advocate(session, chat_id, arg[4:]):
            _reply(deps, chat_id, LINKED_ADV)
        elif arg.startswith("cli_") and (client := _link_client(session, chat_id, arg[4:])):
            _reply(deps, chat_id, LINKED_CLIENT.format(name=client.name))
        else:
            _reply(deps, chat_id, EXPIRED)
    elif cmd == "/today":
        adv = session.exec(select(Advocate).where(Advocate.telegram_chat_id == chat_id)).first()
        if adv is None:
            _reply(deps, chat_id, NOT_LINKED)
        else:
            _reply(deps, chat_id, build_briefing(session, adv, deps.today))
    else:
        _reply(deps, chat_id, HELP)
