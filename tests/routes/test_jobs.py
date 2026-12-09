from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.cases.source import MockCaseSource
from app.clock import IST, utcnow
from app.deps import get_notifier, get_today
from app.messaging.notifier import Notifier, TelegramError
from app.models import Advocate, BriefingLog, Case, Client, Usage
from app.services.briefing import run_daily_briefings
from app.workspace import cleanup_workspaces, create_workspace
from tests.messaging.fakes import FakeTelegram

TODAY = date(2026, 12, 9)
H = {"X-Jobs-Secret": "jobs-secret"}


class FlakyTelegram(FakeTelegram):
    """Fails for the chat ids in `bad` until they are removed."""

    def __init__(self, bad):
        super().__init__()
        self.bad = set(bad)

    def send(self, chat_id, text):
        if chat_id in self.bad:
            raise TelegramError("sendMessage: HTTP 403 Forbidden")
        super().send(chat_id, text)


@pytest.fixture
def tg():
    return FakeTelegram()


@pytest.fixture
def jobs(client, tg):
    client.app.dependency_overrides[get_today] = lambda: TODAY
    client.app.dependency_overrides[get_notifier] = lambda: Notifier(tg)
    return client


def _linked(session, chat_id, seed):
    adv = create_workspace(session, MockCaseSource(rng_seed=seed), TODAY)
    adv.telegram_chat_id = chat_id
    session.add(adv)
    session.commit()
    return adv


@pytest.mark.parametrize("path", ["/jobs/briefing", "/jobs/cleanup"])
@pytest.mark.parametrize("headers", [{}, {"X-Jobs-Secret": "wrong"}, {"X-Jobs-Secret": ""}])
def test_jobs_need_secret(jobs, path, headers):
    assert jobs.post(path, headers=headers).status_code == 403


@pytest.mark.parametrize("path", ["/jobs/briefing", "/jobs/cleanup"])
def test_jobs_refuse_when_secret_unset(jobs, settings, path):
    settings.jobs_secret = ""
    assert jobs.post(path, headers={"X-Jobs-Secret": ""}).status_code == 403


def test_briefing_job_is_idempotent(jobs, session, tg):
    _linked(session, 101, 1)
    _linked(session, 102, 2)
    create_workspace(session, MockCaseSource(rng_seed=3), TODAY)  # not linked: never sent
    assert jobs.post("/jobs/briefing", headers=H).json() == {"sent": 2}
    assert jobs.post("/jobs/briefing", headers=H).json() == {"sent": 0}
    assert sorted(c for c, _ in tg.sent) == [101, 102]
    assert all("you have 4 cases" in text for _, text in tg.sent)
    assert len(session.exec(select(BriefingLog)).all()) == 2


def test_failed_briefing_is_retried_for_that_advocate_only(session):
    a = _linked(session, 201, 1)
    _linked(session, 202, 2)
    flaky = FlakyTelegram(bad={201})
    assert run_daily_briefings(session, Notifier(flaky), TODAY) == 1
    assert [c for c, _ in flaky.sent] == [202]
    assert session.exec(select(BriefingLog).where(BriefingLog.advocate_id == a.id)).first() is None
    flaky.bad.clear()
    assert run_daily_briefings(session, Notifier(flaky), TODAY) == 1
    assert [c for c, _ in flaky.sent] == [202, 201]
    assert run_daily_briefings(session, Notifier(flaky), TODAY) == 0


def test_next_day_sends_again(session):
    _linked(session, 301, 1)
    tg = FakeTelegram()
    assert run_daily_briefings(session, Notifier(tg), TODAY) == 1
    assert run_daily_briefings(session, Notifier(tg), TODAY + timedelta(days=1)) == 1


def test_cleanup_deletes_idle_workspaces(jobs, session):
    old = create_workspace(session, MockCaseSource(rng_seed=1), TODAY)
    fresh = create_workspace(session, MockCaseSource(rng_seed=2), TODAY)
    old.last_seen_at = utcnow() - timedelta(days=8)
    fresh.last_seen_at = utcnow() - timedelta(days=1)
    session.add_all([old, fresh])
    session.add(BriefingLog(advocate_id=old.id, day=TODAY))
    session.commit()
    old_id, old_token, fresh_token = old.id, old.token, fresh.token
    assert jobs.post("/jobs/cleanup", headers=H).json() == {"deleted": 1}
    session.expire_all()
    tokens = {a.token for a in session.exec(select(Advocate))}
    assert tokens == {fresh_token} and old_token not in tokens
    assert session.exec(select(Case).where(Case.advocate_id == old_id)).all() == []
    assert session.exec(select(Client).where(Client.advocate_id == old_id)).all() == []
    assert session.exec(select(BriefingLog)).all() == []
    assert len(session.exec(select(Case)).all()) == 15


def test_cleanup_deletes_old_usage_rows(session):
    now = utcnow()
    today = now.astimezone(IST).date()
    for d in (0, 1, 2, 3, 10):
        session.add(Usage(scope="global", day=today - timedelta(days=d), kind="llm", count=1))
    session.commit()
    assert cleanup_workspaces(session, now) == 0
    days = sorted((today - u.day).days for u in session.exec(select(Usage)))
    assert days == [0, 1, 2]
