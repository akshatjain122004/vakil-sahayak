from datetime import date

import pytest
from sqlmodel import select

from app.cases.source import MockCaseSource
from app.deps import get_bot_deps, get_today
from app.messaging.notifier import Notifier
from app.messaging.telegram_bot import BotDeps, handle_update
from app.models import Advocate, Client
from app.workspace import create_workspace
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


@pytest.mark.parametrize("text", ["/start adv_nope", "/start cli_nope", "/start", "/start garbage"])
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
