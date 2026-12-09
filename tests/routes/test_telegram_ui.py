from datetime import date
from urllib.parse import quote

import pytest
from sqlmodel import select

from app.deps import get_notifier, get_today
from app.messaging.messages import client_update_text
from app.messaging.notifier import Notifier
from app.models import Advocate, Case, Client
from tests.messaging.fakes import FakeTelegram

TODAY = date(2026, 12, 9)
NEXT = date(2026, 12, 21)


@pytest.fixture
def tg():
    return FakeTelegram()


@pytest.fixture
def ws(client, session, tg):
    client.app.dependency_overrides[get_today] = lambda: TODAY
    client.app.dependency_overrides[get_notifier] = lambda: Notifier(tg)
    client.get("/")
    return session.exec(select(Advocate)).one()


def _first_case(session, adv):
    case = session.exec(select(Case).where(Case.advocate_id == adv.id).order_by(Case.id)).first()
    return case, session.get(Client, case.client_id)


def test_home_has_telegram_deep_link_and_briefing_button(client, ws):
    html = client.get("/").text
    assert f"https://t.me/test_bot?start=adv_{ws.telegram_link_token}" in html
    assert 'action="/briefing/send"' in html


def test_home_shows_linked_state(client, session, ws):
    ws.telegram_chat_id = 1
    session.add(ws)
    session.commit()
    html = client.get("/").text
    assert "start=adv_" not in html
    assert "Telegram" in html


def test_send_briefing_unlinked_shows_whatsapp_button(client, ws):
    r = client.post("/briefing/send")
    assert r.status_code == 200
    assert "https://wa.me/?text=" in r.text
    assert "you have 4 cases" in r.text


def test_send_briefing_linked_reports_sent(client, session, ws, tg):
    ws.telegram_chat_id = 42
    session.add(ws)
    session.commit()
    r = client.post("/briefing/send")
    assert r.status_code == 200 and tg.sent[0][0] == 42
    assert "wa.me" not in r.text and "Briefing sent to your Telegram." in r.text


def test_client_card_has_telegram_deep_link(client, session, ws):
    case, cl = _first_case(session, ws)
    assert f"https://t.me/test_bot?start=cli_{cl.link_token}" in client.get(f"/cases/{case.id}").text


def test_hearing_whatsapp_client_shows_send_button(client, session, ws):
    case, cl = _first_case(session, ws)
    cl.phone = "9829012345"
    session.add(cl)
    session.commit()
    r = client.post(f"/cases/{case.id}/hearing", data={"next_date": NEXT.isoformat(), "stage": "evidence",
                                                         "outcome": "Adjourned"})
    assert r.status_code == 200
    text = client_update_text(cl.name, case.title, NEXT, ws.name)
    assert f"https://wa.me/919829012345?text={quote(text, safe='')}" in r.text


def test_hearing_telegram_client_reports_sent(client, session, ws, tg):
    case, cl = _first_case(session, ws)
    cl.telegram_chat_id, cl.preferred_channel = 77, "telegram"
    session.add(cl)
    session.commit()
    r = client.post(f"/cases/{case.id}/hearing", data={"next_date": NEXT.isoformat(), "stage": "evidence",
                                                         "outcome": "Adjourned"})
    assert r.status_code == 200 and tg.sent[0][0] == 77
    assert "wa.me" not in r.text and "sent to the client on Telegram" in r.text


def test_hearing_telegram_failure_shows_fallback(client, session, ws):
    client.app.dependency_overrides[get_notifier] = lambda: Notifier(FakeTelegram(fail=True))
    case, cl = _first_case(session, ws)
    cl.telegram_chat_id, cl.preferred_channel = 77, "telegram"
    session.add(cl)
    session.commit()
    r = client.post(f"/cases/{case.id}/hearing", data={"next_date": NEXT.isoformat(), "stage": "evidence",
                                                         "outcome": "Adjourned"})
    assert "https://wa.me/?text=" in r.text
    assert "Telegram could not deliver" in r.text


def test_sent_query_cannot_inject_a_url(client, session, ws):
    case, _ = _first_case(session, ws)
    html = client.get(f"/cases/{case.id}?sent=https://evil.example").text
    assert "evil.example" not in html and "wa.me" not in html
