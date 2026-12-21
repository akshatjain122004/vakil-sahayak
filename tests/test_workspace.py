from datetime import date
import pytest

from sqlmodel import select

from app.cases.source import MockCaseSource
from app.models import Advocate, Case, Draft
from app.workspace import COOKIE_NAME, create_workspace, delete_workspace, reset_workspace


def _count(session, model, **where):
    q = select(model)
    for k, v in where.items():
        q = q.where(getattr(model, k) == v)
    return len(session.exec(q).all())


def test_first_visit_creates_seeded_workspace(client, session):
    r = client.get("/")
    assert r.status_code == 200
    assert COOKIE_NAME in r.cookies
    assert _count(session, Advocate) == 1
    assert _count(session, Case) == 15


def test_second_visit_reuses_workspace(client, session):
    client.get("/")
    client.get("/")
    assert _count(session, Advocate) == 1


def test_cookie_for_deleted_workspace_gets_fresh_one(client, session):
    client.get("/")
    adv = session.exec(select(Advocate)).one()
    delete_workspace(session, adv)
    session.commit()
    r = client.get("/")
    assert r.status_code == 200
    session.expire_all()
    advs = session.exec(select(Advocate)).all()
    assert len(advs) == 1 and advs[0].token != adv.token  # SQLite may reuse the id


def test_tampered_cookie_gets_fresh_workspace(client, session):
    client.get("/")
    client.cookies.clear()
    client.cookies.set(COOKIE_NAME, "1.forged-signature")
    client.get("/")
    assert _count(session, Advocate) == 2


def test_workspaces_are_isolated(session):
    a = create_workspace(session, MockCaseSource(rng_seed=1), date(2026, 12, 9))
    b = create_workspace(session, MockCaseSource(rng_seed=2), date(2026, 12, 9))
    assert _count(session, Case, advocate_id=a.id) == 15
    assert _count(session, Case, advocate_id=b.id) == 15


def test_reset_workspace(session):
    a = create_workspace(session, MockCaseSource(rng_seed=1), date(2026, 12, 9))
    case = session.exec(select(Case).where(Case.advocate_id == a.id)).first()
    session.add(Draft(advocate_id=a.id, case_id=case.id, doc_type="s138_notice", language="hi",
                      transcript="x", facts_json="{}"))
    session.commit()
    reset_workspace(session, a, MockCaseSource(rng_seed=5), date(2026, 12, 9))
    assert _count(session, Case, advocate_id=a.id) == 15
    assert _count(session, Draft, advocate_id=a.id) == 0
    assert session.get(Advocate, a.id) is not None


def test_magic_link_sets_cookie(client, session, settings):
    from app.workspace import login_link
    a = create_workspace(session, MockCaseSource(rng_seed=1), date(2026, 12, 9))
    r = client.get(login_link(settings, a), follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert COOKIE_NAME in r.cookies
    assert client.get(f"/w/unknown-token", follow_redirects=False).status_code == 404


def test_new_workspace_defaults_to_english(client):
    r = client.get("/")
    assert '<html lang="en">' in r.text
    assert "New draft — speak the facts" in r.text


def test_magic_link_honours_local_next_path(client, session, settings):
    from app.workspace import login_link
    client.get("/")
    adv = session.exec(select(Advocate)).one()
    client.cookies.clear()
    r = client.get(login_link(settings, adv).split("?")[0] + "?next=/drafts/5/confirm", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/drafts/5/confirm"


@pytest.mark.parametrize("nxt", ["//evil.example", "https://evil.example", "/\\evil.example", "drafts/5"])
def test_magic_link_ignores_unsafe_next(client, session, settings, nxt):
    from app.workspace import login_link
    client.get("/")
    adv = session.exec(select(Advocate)).one()
    r = client.get(login_link(settings, adv).split("?")[0], params={"next": nxt}, follow_redirects=False)
    assert r.headers["location"] == "/"


def _advocates(session) -> int:
    session.expire_all()
    return len(session.exec(select(Advocate)).all())


def test_new_workspaces_are_limited_per_ip(client, session, settings):
    """Crawlers and link previews must not fill the database: each cookieless visit seeds 31 rows."""
    settings.ws_new_per_hour = 3
    ip = {"CF-Connecting-IP": "203.0.113.7"}
    for _ in range(3):
        client.cookies.clear()
        assert client.get("/", headers=ip).status_code == 200
    client.cookies.clear()
    r = client.get("/", headers=ip)
    assert r.status_code == 429 and "Too many" in r.text
    assert _advocates(session) == 3
    client.cookies.clear()
    assert client.get("/", headers={"CF-Connecting-IP": "203.0.113.8"}).status_code == 200  # other IP


def test_existing_workspace_is_not_limited(client, session, settings):
    settings.ws_new_per_hour = 1
    ip = {"CF-Connecting-IP": "203.0.113.9"}
    assert client.get("/", headers=ip).status_code == 200
    for _ in range(5):
        assert client.get("/", headers=ip).status_code == 200  # cookie kept, nothing new created
    assert _advocates(session) == 1


# --- one redirect check; expiring sign-in links instead of the master token in URLs ---

@pytest.mark.parametrize("nxt", ["//evil.example", "https://evil.example", "/\\evil.example", "drafts/5",
                                 "/\t/evil.example", "/\n/evil.example"])
def test_language_switch_ignores_unsafe_next(client, nxt):
    r = client.post("/settings/language", data={"lang": "hi", "next": nxt}, follow_redirects=False)
    assert r.headers["location"] == "/"


def test_only_one_redirect_sanitiser():
    import app.routes.pages as pages
    from app.workspace import local_path
    assert not hasattr(pages, "safe_next") and local_path("/cases") == "/cases"


def test_master_token_no_longer_signs_in(client, session):
    client.get("/")
    adv = session.exec(select(Advocate)).one()
    assert client.get(f"/w/{adv.token}", follow_redirects=False).status_code == 404


def test_login_link_signs_in_without_the_master_token(client, session, settings):
    from app.workspace import login_link
    client.get("/")
    adv = session.exec(select(Advocate)).one()
    link = login_link(settings, adv, "/drafts/5/confirm")
    assert adv.token not in link and link.startswith("/w/")
    client.cookies.clear()
    r = client.get(link, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/drafts/5/confirm"
    session.expire_all()
    assert client.get("/").status_code == 200
    assert len(session.exec(select(Advocate)).all()) == 1   # the same workspace, not a new one


def test_login_link_expires_after_a_day(client, session, settings, monkeypatch):
    import app.workspace as ws
    client.get("/")
    adv = session.exec(select(Advocate)).one()
    link = ws.login_link(settings, adv)
    monkeypatch.setattr(ws, "LOGIN_LINK_MAX_AGE", -1)
    assert client.get(link, follow_redirects=False).status_code == 404


def test_access_log_hides_sign_in_codes():
    import logging
    from app.main import RedactLoginPaths
    rec = logging.LogRecord("uvicorn.access", logging.INFO, "", 0, '%s - "%s %s HTTP/%s" %d',
                            ("1.2.3.4", "GET", "/w/abc.def.ghi?next=/x", "1.1", 303), None)
    RedactLoginPaths().filter(rec)
    assert "abc.def" not in rec.getMessage() and "/w/…" in rec.getMessage()
