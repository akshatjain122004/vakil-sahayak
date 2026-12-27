from datetime import date, timedelta
from urllib.parse import quote

from sqlmodel import select

from app.cases.source import MockCaseSource
from app.messaging.messages import client_update_text
from app.messaging.notifier import Notifier
from app.models import Case, Client, Deadline
from app.services.briefing import build_briefing, send_briefing
from app.services.hearings import record_hearing, refresh_case
from app.workspace import create_workspace
from tests.messaging.fakes import FakeTelegram

TODAY = date(2026, 12, 9)
NEXT = date(2026, 12, 14)


def _ws(session):
    return create_workspace(session, MockCaseSource(rng_seed=1), TODAY)


def test_build_briefing_today_cases_and_week_deadlines(session):
    adv = _ws(session)
    case = session.exec(select(Case).where(Case.advocate_id == adv.id)).first()
    session.add(Deadline(advocate_id=adv.id, case_id=case.id, key="a", label_en="Soon", label_hi="जल्द",
                         due=TODAY + timedelta(days=7)))
    session.add(Deadline(advocate_id=adv.id, case_id=case.id, key="b", label_en="Late", label_hi="देर",
                         due=TODAY + timedelta(days=8)))
    adv.language = "hi"
    session.commit()
    text = build_briefing(session, adv, TODAY)
    assert "आपके 4 केस हैं" in text and "जल्द" in text and "देर" not in text
    adv.language = "en"
    assert "you have 4 cases" in build_briefing(session, adv, TODAY)


def test_build_briefing_scoped_to_workspace(session):
    adv = _ws(session)
    other = create_workspace(session, MockCaseSource(rng_seed=9), TODAY)
    other_titles = {c.title for c in session.exec(select(Case).where(Case.advocate_id == other.id))}
    mine = {c.title for c in session.exec(select(Case).where(Case.advocate_id == adv.id))}
    text = build_briefing(session, adv, TODAY)
    assert "you have 4 cases" in text
    assert not any(t in text for t in other_titles - mine)


def test_send_briefing_unlinked_gives_link(session):
    adv = _ws(session)
    d = send_briefing(session, adv, Notifier(FakeTelegram()), TODAY)
    assert d.status == "link" and d.url.startswith("https://wa.me/")


def test_send_briefing_linked_sends_telegram(session):
    adv = _ws(session)
    adv.telegram_chat_id = 42
    tg = FakeTelegram()
    d = send_briefing(session, adv, Notifier(tg), TODAY)
    assert d.status == "sent" and tg.sent[0][0] == 42 and "you have 4 cases" in tg.sent[0][1]


def _case_and_client(session, adv):
    case = session.exec(select(Case).where(Case.advocate_id == adv.id)).first()
    return case, session.get(Client, case.client_id)


def test_record_hearing_sends_update_to_telegram_client(session):
    adv = _ws(session)
    case, client = _case_and_client(session, adv)
    client.telegram_chat_id, client.preferred_channel = 99, "telegram"
    tg = FakeTelegram()
    _, d = record_hearing(session, adv, case, hearing_date=TODAY, stage="evidence", outcome="x", next_date=NEXT,
                          notifier=Notifier(tg))
    assert d.status == "sent"
    assert tg.sent == [(99, client_update_text(client.name, case.title, NEXT, adv.name))]


def test_record_hearing_whatsapp_client_gets_link(session):
    adv = _ws(session)
    case, client = _case_and_client(session, adv)
    client.phone = "09829012345"
    _, d = record_hearing(session, adv, case, hearing_date=TODAY, stage="evidence", outcome="x", next_date=NEXT,
                          notifier=Notifier(None))
    text = client_update_text(client.name, case.title, NEXT, adv.name)
    assert d.status == "link" and d.url.startswith("https://wa.me/919829012345?text=")
    assert quote(text, safe="") in d.url


def test_record_hearing_telegram_failure_falls_back(session):
    adv = _ws(session)
    case, client = _case_and_client(session, adv)
    client.telegram_chat_id, client.preferred_channel = 99, "telegram"
    _, d = record_hearing(session, adv, case, hearing_date=TODAY, stage="evidence", outcome="x", next_date=NEXT,
                          notifier=Notifier(FakeTelegram(fail=True)))
    assert d.status == "link" and d.error and d.url.startswith("https://wa.me/")


def test_refresh_case_passes_delivery_through(session):
    adv = _ws(session)
    due = next(c for c in session.exec(select(Case).where(Case.advocate_id == adv.id)) if c.next_date < TODAY)
    result = refresh_case(session, adv, due, MockCaseSource(rng_seed=3), TODAY, notifier=Notifier(None))
    hearing, d = result
    assert hearing.case_id == due.id and d.status == "link"


def test_build_briefing_names_the_deadline_case(session):
    adv = _ws(session)
    case = session.exec(select(Case).where(Case.advocate_id == adv.id)).first()
    session.add(Deadline(advocate_id=adv.id, case_id=case.id, key="k", label_en="Reply due", label_hi="जवाब",
                         due=TODAY + timedelta(days=2)))
    session.commit()
    assert f"Reply due — {case.title}" in build_briefing(session, adv, TODAY)
