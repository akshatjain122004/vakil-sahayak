from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.deps import get_today
from app.models import Advocate, Case, Client, Deadline, Hearing

TODAY = date(2026, 12, 9)  # a Wednesday


@pytest.fixture
def ws(client, session):
    client.app.dependency_overrides[get_today] = lambda: TODAY
    client.get("/")
    return session.exec(select(Advocate)).one()


def _cases(session, adv, **where):
    q = select(Case).where(Case.advocate_id == adv.id)
    for k, v in where.items():
        q = q.where(getattr(Case, k) == v)
    return session.exec(q).all()


def _past_due(session, adv):
    return [c for c in _cases(session, adv) if c.next_date and c.next_date < TODAY]


def test_home_lists_today_by_court_and_past_due(client, session, ws):
    html = client.get("/").text
    today = _cases(session, ws, next_date=TODAY)
    assert len(today) == 4
    for c in today:
        assert c.title in html and c.court in html
    section_today = html.split('id="today"')[1].split("</section>")[0]
    assert sum(c.title in section_today for c in today) == 4
    section_due = html.split('id="past-due"')[1].split("</section>")[0]
    due = _past_due(session, ws)
    assert len(due) == 2 and all(c.title in section_due for c in due)
    assert section_due.count("/refresh") == 2
    assert "Demo only — do not enter real client data. Voice clips are deleted right after transcription." in html
    assert 'href="/drafts/new"' in html and 'action="/reset"' in html


def test_home_shows_deadlines_in_next_7_days(client, session, ws):
    case = _cases(session, ws)[0]
    session.add(Deadline(advocate_id=ws.id, case_id=case.id, key="notice_last_day", label_en="Notice soon",
                         label_hi="सूचना", due=TODAY + timedelta(days=6)))
    session.add(Deadline(advocate_id=ws.id, case_id=case.id, key="complaint_last_day", label_en="Far away",
                         label_hi="दूर", due=TODAY + timedelta(days=30)))
    session.commit()
    html = client.get("/").text
    assert "Notice soon" in html and "Far away" not in html and "verify before relying" in html


def test_refresh_past_due_creates_hearing(client, session, ws):
    case = _past_due(session, ws)[0]
    r = client.post(f"/cases/{case.id}/refresh", follow_redirects=False)
    assert r.status_code == 303
    session.refresh(case)
    assert case.next_date > TODAY
    hearings = session.exec(select(Hearing).where(Hearing.case_id == case.id)).all()
    assert len(hearings) == 1 and hearings[0].advocate_id == ws.id


def test_refresh_with_no_update(client, session, ws):
    case = _cases(session, ws, next_date=TODAY)[0]
    r = client.post(f"/cases/{case.id}/refresh")
    assert r.status_code == 200 and "no new update" in r.text


def test_simulate_hearing_sets_next_date(client, session, ws):
    case = _cases(session, ws, next_date=TODAY)[0]
    r = client.post(f"/cases/{case.id}/hearing", follow_redirects=False,
                    data={"next_date": "2026-12-14", "stage": "arguments", "outcome": "Arguments heard in part"})
    assert r.status_code == 303
    session.refresh(case)
    assert case.next_date == date(2026, 12, 14) and case.stage == "arguments"
    h = session.exec(select(Hearing).where(Hearing.case_id == case.id)).one()
    assert h.date == TODAY and h.next_date == date(2026, 12, 14)
    assert "Arguments heard in part" in client.get(f"/cases/{case.id}").text


def test_simulate_hearing_rejects_past_next_date(client, session, ws):
    case = _cases(session, ws, next_date=TODAY)[0]
    r = client.post(f"/cases/{case.id}/hearing", data={"next_date": "2026-12-01", "stage": "x", "outcome": "y"})
    assert r.status_code == 400


def test_case_detail(client, session, ws):
    case = _cases(session, ws)[0]
    html = client.get(f"/cases/{case.id}").text
    assert case.title in html and f"/clients/{case.client_id}" in html
    assert f'href="/drafts/new?case_id={case.id}"' in html


def test_add_cnr(client, session, ws):
    case = _cases(session, ws)[0]
    case.cnr = None
    session.add(case)
    session.commit()
    assert 'action="/cases/%d/cnr"' % case.id in client.get(f"/cases/{case.id}").text
    assert client.post(f"/cases/{case.id}/cnr", data={"cnr": "rjud01-123"}).status_code == 400
    r = client.post(f"/cases/{case.id}/cnr", data={"cnr": " rjud010012342026 "}, follow_redirects=False)
    assert r.status_code == 303
    session.refresh(case)
    assert case.cnr == "RJUD010012342026"


def test_edit_client(client, session, ws):
    cl = session.exec(select(Client).where(Client.advocate_id == ws.id)).first()
    assert client.get(f"/clients/{cl.id}").status_code == 200
    r = client.post(f"/clients/{cl.id}", data={"phone": "+91 98290 12345", "preferred_channel": "telegram"},
                    follow_redirects=False)
    assert r.status_code == 303
    session.refresh(cl)
    assert cl.phone == "+91 98290 12345" and cl.preferred_channel == "telegram"
    assert client.post(f"/clients/{cl.id}", data={"phone": "12ab", "preferred_channel": "whatsapp"}).status_code == 400
    assert client.post(f"/clients/{cl.id}", data={"phone": "", "preferred_channel": "sms"}).status_code == 400


def test_other_workspace_gets_404(client, session, ws):
    case = _cases(session, ws)[0]
    client.cookies.clear()
    assert client.get(f"/cases/{case.id}").status_code == 404
    assert client.get(f"/clients/{case.client_id}").status_code == 404
    for path in ["hearing", "refresh", "cnr"]:
        data = {"next_date": "2026-12-14", "stage": "a", "outcome": "b", "cnr": "RJUD010012342026"}
        assert client.post(f"/cases/{case.id}/{path}", data=data).status_code == 404, path
    assert client.post(f"/clients/{case.client_id}", data={"phone": "", "preferred_channel": "whatsapp"}).status_code == 404


def test_reset(client, session, ws):
    case = _cases(session, ws)[0]
    session.delete(case)
    session.commit()
    assert len(_cases(session, ws)) == 14
    r = client.post("/reset", follow_redirects=False)
    assert r.status_code == 303
    session.expire_all()
    assert len(_cases(session, ws)) == 15


def test_language_toggle(client, session, ws):
    r = client.post("/settings/language", data={"lang": "en", "next": "/cases/1"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/cases/1"
    session.refresh(ws)
    assert ws.language == "en"
    assert "Today&#39;s cause list" in client.get("/").text  # Jinja escapes the apostrophe
    r = client.post("/settings/language", data={"lang": "hi", "next": "//evil.example"}, follow_redirects=False)
    assert r.headers["location"] == "/"
    assert "आज की वाद सूची" in client.get("/").text
    assert client.post("/settings/language", data={"lang": "fr"}).status_code == 422


def test_home_diary_hangs_every_matter_of_the_next_14_days(client, session, ws):
    html = client.get("/").text
    assert html.count('type="radio" name="day"') == 14
    soon = [c for c in _cases(session, ws) if c.next_date and TODAY < c.next_date <= TODAY + timedelta(days=13)]
    for c in soon:
        panel = html.split(f'id="day-{c.next_date.isoformat()}"')[1].split("</section>")[0]
        assert c.title in panel


def test_home_uses_no_outside_fonts(client, ws):
    html = client.get("/").text
    assert "googleapis" not in html and "gstatic" not in html
