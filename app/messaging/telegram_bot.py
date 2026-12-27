"""Telegram bot: linking (/start adv_… / cli_…), /today, /draft and voice note → draft, help.
Runs from the webhook or the local poller."""
import logging
from dataclasses import dataclass
from datetime import UTC, date, timedelta
from typing import Any

from sqlmodel import Session, select

from app.clock import today_ist, utcnow
from app.config import Settings, get_settings
from app.drafting.doctypes import DOC_TYPES
from app.drafting.llm import LLMUnavailable
from app.drafting.render import review_label
from app.limits import LIMIT_MESSAGE, QuotaExceeded, consume_quota, refund_quota
from app.messaging.messages import deadline_line
from app.messaging.notifier import Notifier, TelegramChannel, TelegramError
from app.models import Advocate, ChatDraftChoice, Client, Draft
from app.services import drafts as svc
from app.services.briefing import build_briefing
from app.stt.audio import AudioError, AudioTooLong
from app.stt.sarvam import TranscriptionFailed
from app.workspace import login_link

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
        "/draft s138|notice|affidavit|bail — फिर तथ्य वॉइस नोट में बोलें\n"
        "Vakil Sahayak\n/today — today's cases and upcoming deadlines\n"
        "/draft s138|notice|affidavit|bail — then speak the facts in a voice note")
# The menu Telegram shows on "/" (registered by scripts/set_webhook.py). "en" is the default menu; Telegram
# shows "hi" to users whose app is in Hindi. Every command here must be handled in handle_update.
BOT_COMMANDS = {
    "en": [("draft", "Choose the draft for your next voice note: s138, notice, affidavit, bail"),
           ("today", "Today's cases and upcoming deadlines"),
           ("help", "What this bot can do")],
    "hi": [("draft", "अगले वॉइस नोट का ड्राफ्ट चुनें: s138, notice, affidavit, bail"),
           ("today", "आज के केस और आगामी समय-सीमा"),
           ("help", "यह बॉट क्या कर सकता है")],
}
PROCESSING = "सुन रहा हूँ… / Processing…"
DRAFT_CHOICES = ("कौन-सा ड्राफ्ट? /draft s138 · /draft notice · /draft affidavit · /draft bail\n"
                 "Which draft? /draft s138, /draft notice, /draft affidavit or /draft bail")
DRAFT_SET = ("ठीक है: {hi}। अब 10 मिनट के भीतर तथ्य वॉइस नोट में भेजें।\n"
             "OK: {en}. Now send the facts as a voice note within 10 minutes.")
TOO_LARGE = ("रिकॉर्डिंग बहुत बड़ी है।", "The recording is too large.")
NO_DOWNLOAD = ("वॉइस नोट डाउनलोड नहीं हो सका, कृपया दोबारा भेजें।", "Could not fetch the voice note, please send it again.")
NO_TRANSCRIPT = ("रिकॉर्डिंग को लिखित रूप में नहीं बदला जा सका।", "Could not transcribe the recording.")
LLM_DOWN = ("ड्राफ्ट सेवा अभी उपलब्ध नहीं है, थोड़ी देर बाद फिर कोशिश करें।",
            "The drafting service is unavailable right now, please try again in a few minutes.")
NO_DOCUMENT = ("ड्राफ्ट फ़ाइल नहीं भेजी जा सकी। यहाँ खोलें (24 घंटे मान्य): {link}\n"
               "Could not send the draft file. Open it here (valid 24 hours): {link}")
INCOMPLETE = ("कुछ जानकारी अधूरी है:\n{hi}\nयहाँ पूरा करें: {link}\n"
              "Some details are missing:\n{en}\nComplete them here: {link}")

DRAFT_TTL = timedelta(minutes=10)
MAX_VOICE_BYTES = 10 * 1024 * 1024
_ALIASES = {"s138": "s138_notice", "notice": "legal_notice", "affidavit": "affidavit", "bail": "bail_application"}


def _pick(session: Session, chat_id: int) -> str:
    """The /draft choice if made in the last 10 minutes, else the s138 notice. Stored in the database because
    the free Render service restarts and sleeps."""
    choice = session.get(ChatDraftChoice, chat_id)
    if choice is None:
        return "s138_notice"
    chosen_at = choice.chosen_at if choice.chosen_at.tzinfo else choice.chosen_at.replace(tzinfo=UTC)
    if utcnow() - chosen_at <= DRAFT_TTL:
        return choice.doc_type
    return "s138_notice"


def _both(msg: tuple[str, str]) -> str:
    """(hi, en) → one bilingual reply. LIMIT_MESSAGE-style tuples are (en, hi)."""
    return f"{msg[0]}\n{msg[1]}"


@dataclass
class BotDeps:
    notifier: Notifier
    telegram: TelegramChannel | None
    source: Any = None
    today: date | None = None
    transcriber: Any = None
    extractor: Any = None
    writer: Any = None
    settings: Settings | None = None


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


def _linked(session: Session, chat_id: int) -> Advocate | None:
    return session.exec(select(Advocate).where(Advocate.telegram_chat_id == chat_id)).first()


def _touch(session: Session, chat_id: int) -> None:
    """Any message from a linked chat counts as use: cleanup must not delete a Telegram-only workspace."""
    adv = _linked(session, chat_id)
    if adv is not None:
        adv.last_seen_at = utcnow()
        session.add(adv)
        session.commit()


def _timeline_text(draft: Draft, today) -> str | None:
    timeline = svc.draft_timeline(draft, today)
    if not timeline:
        return None
    hi = draft.language == "hi"
    lines = ["समय-सीमा (धारा 138):" if hi else "Timeline (Section 138):"]
    lines += [deadline_line(it.due, it.label_hi if hi else it.label_en, draft.language, estimated=it.estimated,
                            filing_allowed_on=it.filing_allowed_on) for it in timeline.items]
    lines.append("(भरोसा करने से पहले जाँच लें)" if hi else "(verify before relying)")
    lines.append(review_label(draft.language))
    return "\n".join(lines)


def _voice_to_draft(session: Session, deps: BotDeps, chat_id: int, media: dict) -> None:
    adv = _linked(session, chat_id)
    if adv is None:
        _reply(deps, chat_id, NOT_LINKED)
        return
    if deps.telegram is None:
        return
    settings = deps.settings or get_settings()
    today = deps.today or today_ist()
    doc_type = _pick(session, chat_id)
    _reply(deps, chat_id, PROCESSING)
    if (media.get("file_size") or 0) > MAX_VOICE_BYTES:
        _reply(deps, chat_id, _both(TOO_LARGE))
        return

    charged: list[str] = []

    def charge(kind: str) -> None:
        consume_quota(session, adv.id, kind, today, settings)
        charged.append(kind)

    def refund_last() -> None:
        """The step that just failed was the last one charged: give that call back."""
        if charged:
            refund_quota(session, adv.id, charged.pop(), today)

    try:
        charge("stt")
        data = deps.telegram.download(media["file_id"])
        transcript = deps.transcriber.transcribe(data, max_seconds=settings.max_audio_seconds)
        charge("llm")
        draft = svc.create_draft(session, adv, doc_type=doc_type, language=adv.language, transcript=transcript,
                                 case_id=None, extractor=deps.extractor, today=today)
        form = {k: "" if v is None else str(v) for k, v in svc.facts_of(draft).model_dump().items()}
        issues = svc.confirm_draft(session, adv, draft, form, deps.writer, today, charge=lambda: charge("llm"))
        if not issues:
            docx = svc.draft_docx(session, draft, draft.language, deps.writer)
    except QuotaExceeded:
        _reply(deps, chat_id, _both(LIMIT_MESSAGE[::-1]))
        return
    except AudioTooLong as e:
        refund_last()
        _reply(deps, chat_id, f"रिकॉर्डिंग {e.limit} सेकंड से लंबी है। कृपया छोटी रिकॉर्डिंग भेजें।\n"
                              f"The recording is longer than {e.limit} s. Please send a shorter one.")
        return
    except (TranscriptionFailed, AudioError):
        refund_last()
        _reply(deps, chat_id, _both(NO_TRANSCRIPT))
        return
    except LLMUnavailable:
        refund_last()
        _reply(deps, chat_id, _both(LLM_DOWN))
        return
    except TelegramError as e:
        log.warning("voice download failed: %s", e)
        refund_last()
        _reply(deps, chat_id, _both(NO_DOWNLOAD))
        return

    if issues:
        link = settings.public_base_url.rstrip("/") + login_link(settings, adv, f"/drafts/{draft.id}/confirm")
        _reply(deps, chat_id, INCOMPLETE.format(link=link, hi="\n".join(f"• {i.message_hi}" for i in issues),
                                                en="\n".join(f"• {i.message_en}" for i in issues)))
        return
    filename = f"{draft.doc_type}_{draft.id}_{draft.language}.docx"
    try:
        deps.telegram.send_document(chat_id, filename, docx, review_label(draft.language))
    except TelegramError as e:
        log.warning("send draft failed: %s", e)
        link = settings.public_base_url.rstrip("/") + login_link(settings, adv, f"/drafts/{draft.id}")
        _reply(deps, chat_id, NO_DOCUMENT.format(link=link))
        return
    if text := _timeline_text(draft, today):
        _reply(deps, chat_id, text)


def _set_draft_type(session: Session, deps: BotDeps, chat_id: int, arg: str) -> None:
    doc_type = _ALIASES.get(arg.lower().strip())
    if doc_type is None:
        _reply(deps, chat_id, DRAFT_CHOICES)
        return
    choice = session.get(ChatDraftChoice, chat_id) or ChatDraftChoice(chat_id=chat_id, doc_type=doc_type)
    choice.doc_type, choice.chosen_at = doc_type, utcnow()
    session.add(choice)
    session.commit()
    dt = DOC_TYPES[doc_type]
    _reply(deps, chat_id, DRAFT_SET.format(hi=dt.label_hi, en=dt.label_en))


def handle_update(update: dict, session: Session, deps: BotDeps) -> None:
    message = update.get("message") or {}
    chat_id = (message.get("chat") or {}).get("id")
    if chat_id is None:
        return
    _touch(session, chat_id)
    media = message.get("voice") or message.get("audio")
    if isinstance(media, dict) and media.get("file_id"):
        _voice_to_draft(session, deps, chat_id, media)
        return
    text = message.get("text")
    if not text:
        return
    cmd, arg = _command(text)
    if cmd == "/start":
        if not arg:
            _reply(deps, chat_id, HELP)
        elif arg.startswith("adv_") and _link_advocate(session, chat_id, arg[4:]):
            _reply(deps, chat_id, LINKED_ADV)
        elif arg.startswith("cli_") and (client := _link_client(session, chat_id, arg[4:])):
            _reply(deps, chat_id, LINKED_CLIENT.format(name=client.name))
        else:
            _reply(deps, chat_id, EXPIRED)
    elif cmd == "/draft":
        if _linked(session, chat_id) is None:
            _reply(deps, chat_id, NOT_LINKED)
        else:
            _set_draft_type(session, deps, chat_id, arg)
    elif cmd == "/today":
        adv = _linked(session, chat_id)
        if adv is None:
            _reply(deps, chat_id, NOT_LINKED)
        else:
            _reply(deps, chat_id, build_briefing(session, adv, deps.today))
    else:
        _reply(deps, chat_id, HELP)
