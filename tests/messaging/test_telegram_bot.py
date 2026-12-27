from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.cases.source import MockCaseSource
from app.deps import get_bot_deps, get_today
from app.messaging.notifier import Notifier
from app.messaging.telegram_bot import BotDeps, handle_update
from app.models import Advocate, Client
from app.clock import utcnow
from app.workspace import cleanup_workspaces, create_workspace
from tests.messaging.fakes import FakeTelegram

TODAY = date(2026, 12, 9)
CHAT = 6123456789  # real Telegram ids exceed 32 bits


@pytest.fixture
def tg():
    return FakeTelegram()


@pytest.fixture
def deps(tg):
    return BotDeps(notifier=Notifier(tg), telegram=tg, source=MockCaseSource(rng_seed=1), today=TODAY)


@pytest.fixture
def adv(session):
    return create_workspace(session, MockCaseSource(rng_seed=1), TODAY)


def _msg(text, chat=CHAT, update_id=1):
    return {"update_id": update_id, "message": {"message_id": 1, "chat": {"id": chat, "type": "private"},
                                                "from": {"id": chat}, "text": text}}


def test_start_adv_links_and_today_sends_briefing(session, adv, deps, tg):
    handle_update(_msg(f"/start adv_{adv.telegram_link_token}"), session, deps)
    session.refresh(adv)
    assert adv.telegram_chat_id == CHAT
    assert tg.sent[-1][0] == CHAT and "ब्रीफ़िंग" in tg.sent[-1][1]
    handle_update(_msg("/today"), session, deps)
    assert tg.sent[-1][0] == CHAT and "you have 4 cases" in tg.sent[-1][1]


def test_linking_a_chat_moves_it_off_any_other_workspace(session, adv, deps, tg):
    other = create_workspace(session, MockCaseSource(rng_seed=2), TODAY)
    handle_update(_msg(f"/start adv_{other.telegram_link_token}"), session, deps)
    handle_update(_msg(f"/start adv_{adv.telegram_link_token}"), session, deps)
    session.refresh(adv)
    session.refresh(other)
    assert adv.telegram_chat_id == CHAT and other.telegram_chat_id is None


def test_start_cli_switches_client_to_telegram(session, adv, deps, tg):
    client = session.exec(select(Client).where(Client.advocate_id == adv.id)).first()
    handle_update(_msg(f"/start cli_{client.link_token}", chat=777), session, deps)
    session.refresh(client)
    assert client.telegram_chat_id == 777 and client.preferred_channel == "telegram"
    assert tg.sent[-1][0] == 777 and client.name in tg.sent[-1][1]


@pytest.mark.parametrize("text", ["/start adv_nope", "/start cli_nope", "/start garbage"])
def test_bad_token_replies_expired(session, adv, deps, tg, text):
    handle_update(_msg(text), session, deps)
    assert "expired" in tg.sent[-1][1]
    session.refresh(adv)
    assert adv.telegram_chat_id is None


def test_today_unlinked_explains_how_to_link(session, adv, deps, tg):
    handle_update(_msg("/today"), session, deps)
    assert "Get your briefing on Telegram" in tg.sent[-1][1]


def test_other_text_gets_help(session, adv, deps, tg):
    handle_update(_msg("hello"), session, deps)
    assert "/today" in tg.sent[-1][1]


def test_command_with_bot_suffix_and_hindi_briefing(session, adv, deps, tg):
    adv.language = "hi"
    session.add(adv)
    session.commit()
    handle_update(_msg(f"/start adv_{adv.telegram_link_token}"), session, deps)
    handle_update(_msg("/today@test_bot"), session, deps)
    assert "आपके 4 केस हैं" in tg.sent[-1][1]


@pytest.mark.parametrize("update", [{"update_id": 1}, {"update_id": 2, "edited_message": {"text": "x"}},
                                    {"update_id": 3, "message": {"chat": {"id": 1}}}])
def test_updates_without_text_are_ignored(session, adv, deps, tg, update):
    handle_update(update, session, deps)
    assert tg.sent == []


# --- webhook route ---

@pytest.fixture
def hooked(client, session, tg):
    adv = create_workspace(session, MockCaseSource(rng_seed=1), TODAY)
    client.app.dependency_overrides[get_today] = lambda: TODAY
    client.app.dependency_overrides[get_bot_deps] = lambda: BotDeps(
        notifier=Notifier(tg), telegram=tg, source=MockCaseSource(rng_seed=1), today=TODAY)
    return adv


def test_webhook_wrong_secret_403(client, hooked, tg):
    r = client.post("/telegram/webhook", json=_msg("/today"), headers={"X-Telegram-Bot-Api-Secret-Token": "bad"})
    assert r.status_code == 403
    assert client.post("/telegram/webhook", json=_msg("/today")).status_code == 403
    assert tg.sent == []


def test_webhook_right_secret_runs_handler(client, session, hooked, tg):
    r = client.post("/telegram/webhook", json=_msg(f"/start adv_{hooked.telegram_link_token}"),
                    headers={"X-Telegram-Bot-Api-Secret-Token": "tg-secret"})
    assert r.status_code == 200
    session.refresh(hooked)
    assert hooked.telegram_chat_id == CHAT
    assert tg.sent and tg.sent[-1][0] == CHAT


def test_webhook_disabled_when_secret_unset(client, hooked, tg, settings):
    settings.telegram_webhook_secret = ""
    r = client.post("/telegram/webhook", json=_msg("/today"), headers={"X-Telegram-Bot-Api-Secret-Token": ""})
    assert r.status_code == 403


# ---- Task 18: voice note → draft ------------------------------------------------------------------------

import importlib  # noqa: E402
from datetime import timedelta  # noqa: E402

from app.drafting.llm import LLMUnavailable  # noqa: E402
from app.drafting.render import REVIEW_LABEL_EN  # noqa: E402
from app.messaging import telegram_bot  # noqa: E402
from app.models import ChatDraftChoice, Draft  # noqa: E402
from app.stt.audio import AudioTooLong  # noqa: E402
from app.stt.sarvam import TranscriptionFailed  # noqa: E402
from tests.drafting.fakes import FakeExtractor, FakeTranscriber, FakeWriter  # noqa: E402
from tests.messaging.fakes import OGG, FakeTelegramFiles  # noqa: E402


@pytest.fixture
def vtg():
    return FakeTelegramFiles()


@pytest.fixture
def vdeps(vtg, settings):
    return BotDeps(notifier=Notifier(vtg), telegram=vtg, source=MockCaseSource(rng_seed=1), today=TODAY,
                   transcriber=FakeTranscriber(), extractor=FakeExtractor(drop=()), writer=FakeWriter(),
                   settings=settings)


@pytest.fixture
def linked(session, adv):
    adv.telegram_chat_id = CHAT
    session.add(adv)
    session.commit()
    return adv


def _voice(chat=CHAT, kind="voice", file_id="voice-1"):
    return {"update_id": 9, "message": {"message_id": 2, "chat": {"id": chat, "type": "private"},
                                        "from": {"id": chat}, kind: {"file_id": file_id, "duration": 20}}}


class RecordingTranscriber(FakeTranscriber):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.calls = []

    def transcribe(self, data, max_seconds=90):
        self.calls.append(data)
        return super().transcribe(data, max_seconds)


def test_voice_with_complete_facts_sends_docx_with_review_caption(session, linked, vdeps, vtg):
    rec = RecordingTranscriber()
    vdeps.transcriber = rec
    handle_update(_voice(), session, vdeps)
    assert rec.calls == [OGG]
    assert vtg.sent[0] == (CHAT, telegram_bot.PROCESSING)
    assert len(vtg.documents) == 1
    chat, filename, data, caption = vtg.documents[0]
    assert chat == CHAT and filename.endswith(".docx") and data[:2] == b"PK"
    assert REVIEW_LABEL_EN in caption
    draft = session.exec(select(Draft).where(Draft.advocate_id == linked.id)).one()
    assert draft.status == "confirmed" and draft.doc_type == "s138_notice" and draft.language == linked.language
    timeline = vtg.sent[-1][1]
    assert "verify before relying" in timeline and "." in timeline  # dated lines from app.deadlines


def test_audio_message_is_handled_like_voice(session, linked, vdeps, vtg):
    handle_update(_voice(kind="audio"), session, vdeps)
    assert len(vtg.documents) == 1


def test_voice_with_missing_field_sends_confirm_link_and_no_document(session, linked, vdeps, vtg):
    vdeps.extractor = FakeExtractor(drop=("drawer_address",))
    handle_update(_voice(), session, vdeps)
    assert vtg.documents == []
    draft = session.exec(select(Draft).where(Draft.advocate_id == linked.id)).one()
    reply = vtg.sent[-1][1]
    assert "http://testserver/w/" in reply and f"?next=/drafts/{draft.id}/confirm" in reply
    assert linked.token not in reply   # never the master token in a URL
    assert "आहर्ता का पता" in reply or "drawer" in reply.lower()
    assert draft.status == "pending"


def test_voice_from_unlinked_chat_is_not_processed(session, adv, vdeps, vtg):
    rec = RecordingTranscriber()
    vdeps.transcriber = rec
    handle_update(_voice(), session, vdeps)
    assert rec.calls == [] and vtg.downloads == [] and vtg.documents == []
    assert vtg.sent[-1][1] == telegram_bot.NOT_LINKED


def test_voice_over_quota_replies_with_limit_message(session, linked, vdeps, vtg, settings):
    vdeps.settings = settings.model_copy(update={"ws_daily_stt": 0})
    rec = RecordingTranscriber()
    vdeps.transcriber = rec
    handle_update(_voice(), session, vdeps)
    assert rec.calls == [] and vtg.documents == []
    assert "Demo limit reached" in vtg.sent[-1][1]


@pytest.mark.parametrize("error, words", [
    (AudioTooLong(120, 90), "longer than 90 s"),
    (TranscriptionFailed("sarvam HTTP 500"), "transcribe"),
])
def test_audio_errors_get_friendly_replies(session, linked, vdeps, vtg, error, words):
    vdeps.transcriber = FakeTranscriber(error=error)
    handle_update(_voice(), session, vdeps)
    assert vtg.documents == [] and words in vtg.sent[-1][1]


def test_llm_down_gets_friendly_reply(session, linked, vdeps, vtg):
    class DownExtractor:
        def extract(self, *a):
            raise LLMUnavailable("openai 500")
    vdeps.extractor = DownExtractor()
    handle_update(_voice(), session, vdeps)
    assert vtg.documents == [] and "try again" in vtg.sent[-1][1].lower()


def test_draft_command_sets_doc_type_for_next_voice_note(session, linked, vdeps, vtg):
    vdeps.extractor = ext = FakeExtractor(drop=())
    handle_update(_msg("/draft affidavit"), session, vdeps)
    assert "affidavit" in vtg.sent[-1][1].lower()
    handle_update(_voice(), session, vdeps)
    assert ext.calls[0][0] == "affidavit"


def _age_choice(session, minutes):
    choice = session.get(ChatDraftChoice, CHAT)
    choice.chosen_at = choice.chosen_at - timedelta(minutes=minutes)
    session.add(choice)
    session.commit()


def test_draft_choice_survives_a_restart(session, linked, vdeps, vtg):
    """Render restarts and sleeps on the free tier: the choice lives in the database, not in process memory."""
    vdeps.extractor = ext = FakeExtractor(drop=())
    handle_update(_msg("/draft affidavit"), session, vdeps)
    importlib.reload(telegram_bot)  # a fresh process: no module state carries over
    handle_update(_voice(), session, vdeps)
    assert ext.calls[0][0] == "affidavit"


def test_draft_choice_still_applies_within_ten_minutes(session, linked, vdeps, vtg):
    vdeps.extractor = ext = FakeExtractor(drop=())
    handle_update(_msg("/draft bail"), session, vdeps)
    _age_choice(session, 9)
    handle_update(_voice(), session, vdeps)
    assert ext.calls[0][0] == "bail_application"


def test_draft_choice_expires_after_ten_minutes(session, linked, vdeps, vtg):
    vdeps.extractor = ext = FakeExtractor(drop=())
    handle_update(_msg("/draft bail"), session, vdeps)
    _age_choice(session, 11)
    handle_update(_voice(), session, vdeps)
    assert ext.calls[0][0] == "s138_notice"


def test_draft_command_with_unknown_type_lists_choices(session, linked, vdeps, vtg):
    handle_update(_msg("/draft will"), session, vdeps)
    assert "s138" in vtg.sent[-1][1] and "bail" in vtg.sent[-1][1]


# ---- the "/" command menu ------------------------------------------------------------------------------

def test_command_menu_lists_draft_today_help_in_both_languages():
    for lang in ("en", "hi"):
        menu = telegram_bot.BOT_COMMANDS[lang]
        assert [c for c, _ in menu] == ["draft", "today", "help"]
        assert all(0 < len(d) <= 256 for _, d in menu)


def test_every_menu_command_gets_its_own_answer(session, linked, vdeps, vtg):
    """A menu entry the bot doesn't understand would just print the help text."""
    handle_update(_msg("/draft"), session, vdeps)
    assert vtg.sent[-1][1] == telegram_bot.DRAFT_CHOICES
    handle_update(_msg("/today"), session, vdeps)
    assert "4 cases" in vtg.sent[-1][1]
    handle_update(_msg("/help"), session, vdeps)
    assert vtg.sent[-1][1] == telegram_bot.HELP


@pytest.mark.parametrize("text", ["/today", "/help", "/draft bail"])
def test_using_the_bot_keeps_the_workspace_alive(session, adv, deps, tg, text):
    """A workspace used only through Telegram must not be cleaned up as idle."""
    handle_update(_msg(f"/start adv_{adv.telegram_link_token}"), session, deps)
    adv.last_seen_at = utcnow() - timedelta(days=8)
    session.add(adv)
    session.commit()
    handle_update(_msg(text), session, deps)
    assert cleanup_workspaces(session, utcnow()) == 0
    assert session.exec(select(Advocate).where(Advocate.token == adv.token)).first() is not None


# ---- remaining minors: /start help, failed document, timeline marks, quota refunds ----------------------

from app.messaging.notifier import TelegramError  # noqa: E402
from app.models import Usage  # noqa: E402


def _used(session, adv, kind):
    session.expire_all()
    row = session.exec(select(Usage).where(Usage.scope == f"ws:{adv.id}", Usage.kind == kind)).first()
    return row.count if row else 0


def test_start_without_payload_shows_help(session, deps, tg):
    handle_update(_msg("/start"), session, deps)
    assert tg.sent[-1][1] == telegram_bot.HELP


def test_start_with_bad_payload_still_says_expired(session, deps, tg):
    handle_update(_msg("/start adv_nope"), session, deps)
    assert tg.sent[-1][1] == telegram_bot.EXPIRED


def test_failed_document_send_tells_the_user(session, linked, vdeps, vtg):
    def broken(*a):
        raise TelegramError("sendDocument: HTTP 413")
    vtg.send_document = broken
    handle_update(_voice(), session, vdeps)
    draft = session.exec(select(Draft).where(Draft.advocate_id == linked.id)).one()
    reply = vtg.sent[-1][1]
    assert "Could not send the draft file" in reply and f"/drafts/{draft.id}" in reply


def test_bot_timeline_marks_estimated_dates(session, linked, vdeps, vtg):
    handle_update(_voice(), session, vdeps)
    timeline = vtg.sent[-1][1]
    assert "(estimated)" in timeline


def test_bot_timeline_shows_holiday_filing_date(session, linked, vdeps, vtg, monkeypatch):
    from app.deadlines.s138 import S138Timeline, TimelineItem
    tl = S138Timeline(items=[TimelineItem("complaint_last_day", "Last day to file complaint", "परिवाद",
                                          date(2026, 12, 13), filing_allowed_on=date(2026, 12, 14))])
    monkeypatch.setattr(telegram_bot.svc, "draft_timeline", lambda *a, **k: tl)
    handle_update(_voice(), session, vdeps)
    assert "holiday: may be filed on 14.12.2026" in vtg.sent[-1][1]


@pytest.mark.parametrize("error", [AudioTooLong(120, 90), TranscriptionFailed("sarvam HTTP 500")])
def test_failed_transcription_refunds_stt(session, linked, vdeps, vtg, error):
    vdeps.transcriber = FakeTranscriber(error=error)
    handle_update(_voice(), session, vdeps)
    assert _used(session, linked, "stt") == 0


def test_failed_download_refunds_stt(session, linked, vdeps, vtg):
    handle_update(_voice(file_id="missing"), session, vdeps)
    assert "Could not fetch" in vtg.sent[-1][1] and _used(session, linked, "stt") == 0


def test_llm_down_refunds_only_the_failed_llm_call(session, linked, vdeps, vtg):
    class DownExtractor:
        def extract(self, *a):
            raise LLMUnavailable("openai 500")
    vdeps.extractor = DownExtractor()
    handle_update(_voice(), session, vdeps)
    assert _used(session, linked, "stt") == 1 and _used(session, linked, "llm") == 0
