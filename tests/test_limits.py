from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.cases.source import MockCaseSource
from app.deps import get_extractor, get_narrative_writer, get_today, get_transcriber
from app.limits import QuotaExceeded, RateLimiter, client_ip, consume_quota, refund_quota
from app.models import Advocate, Usage
from app.stt.audio import AudioTooLong
from app.workspace import create_workspace
from tests.drafting.fakes import FakeExtractor, FakeTranscriber, FakeWriter
from tests.drafting.sample_facts import S138

TODAY = date(2026, 12, 9)
LIMIT_EN = "Demo limit reached for today"
LIMIT_HI = "आज की डेमो सीमा पूरी हुई"


def _ws(session, seed=1):
    return create_workspace(session, MockCaseSource(rng_seed=seed), TODAY)


# --- consume_quota ---

def _counts(session, adv_id, kind="llm"):
    session.expire_all()
    rows = {u.scope: u.count for u in session.exec(select(Usage).where(Usage.day == TODAY, Usage.kind == kind)).all()}
    return rows.get(f"ws:{adv_id}", 0), rows.get("global", 0)


def test_refund_gives_the_call_back(session, settings):
    a = _ws(session)
    for _ in range(20):
        consume_quota(session, a.id, "llm", TODAY, settings)
    refund_quota(session, a.id, "llm", TODAY)
    assert _counts(session, a.id) == (19, 19)
    consume_quota(session, a.id, "llm", TODAY, settings)   # the refunded call can be used again


def test_refund_never_goes_below_zero(session, settings):
    a = _ws(session)
    refund_quota(session, a.id, "llm", TODAY)
    assert _counts(session, a.id) == (0, 0)


def test_11th_stt_for_one_workspace_is_refused(session, settings):
    a, b = _ws(session, 1), _ws(session, 2)
    for _ in range(10):
        consume_quota(session, a.id, "stt", TODAY, settings)
    with pytest.raises(QuotaExceeded) as e:
        consume_quota(session, a.id, "stt", TODAY, settings)
    assert e.value.scope == "workspace"
    consume_quota(session, b.id, "stt", TODAY, settings)  # another workspace still can
    consume_quota(session, a.id, "llm", TODAY, settings)  # limits are per kind


def test_llm_limit_is_separate(session, settings):
    a = _ws(session)
    for _ in range(20):
        consume_quota(session, a.id, "llm", TODAY, settings)
    with pytest.raises(QuotaExceeded):
        consume_quota(session, a.id, "llm", TODAY, settings)


def test_refused_call_is_not_counted(session, settings):
    a = _ws(session)
    for _ in range(12):
        try:
            consume_quota(session, a.id, "stt", TODAY, settings)
        except QuotaExceeded:
            pass
    row = session.exec(select(Usage).where(Usage.scope == f"ws:{a.id}", Usage.kind == "stt")).one()
    assert row.count == 10


def test_global_cap_counts_both_kinds_across_workspaces(session, settings):
    settings.global_daily_cap = 3
    a, b = _ws(session, 1), _ws(session, 2)
    consume_quota(session, a.id, "stt", TODAY, settings)
    consume_quota(session, b.id, "llm", TODAY, settings)
    consume_quota(session, b.id, "stt", TODAY, settings)
    with pytest.raises(QuotaExceeded) as e:
        consume_quota(session, a.id, "llm", TODAY, settings)
    assert e.value.scope == "global"


def test_new_day_resets(session, settings):
    settings.global_daily_cap = 3
    a = _ws(session)
    for _ in range(3):
        consume_quota(session, a.id, "stt", TODAY, settings)
    with pytest.raises(QuotaExceeded):
        consume_quota(session, a.id, "stt", TODAY, settings)
    consume_quota(session, a.id, "stt", TODAY + timedelta(days=1), settings)


# --- rate limiter ---

def test_rate_limiter_sliding_window():
    rl = RateLimiter(per_minute=3)
    assert all(rl.allow("1.2.3.4", now=t) for t in (0, 1, 2))
    assert not rl.allow("1.2.3.4", now=3)
    assert rl.allow("5.6.7.8", now=3)
    assert rl.allow("1.2.3.4", now=60.5)


class _Req:
    def __init__(self, headers, host="10.0.0.1"):
        self.headers = headers
        self.client = type("C", (), {"host": host})()


def test_client_ip_prefers_edge_headers():
    # Render sits behind Cloudflare, which overwrites these; a client-sent X-Forwarded-For is only appended to.
    assert client_ip(_Req({"true-client-ip": "49.36.9.9", "cf-connecting-ip": "1.1.1.1",
                           "x-forwarded-for": "6.6.6.6, 49.36.9.9"})) == "49.36.9.9"
    assert client_ip(_Req({"cf-connecting-ip": "49.36.9.8", "x-forwarded-for": "6.6.6.6"})) == "49.36.9.8"


def test_client_ip_prefers_forwarded_for():
    assert client_ip(_Req({"x-forwarded-for": "49.36.1.2, 10.1.1.1"})) == "49.36.1.2"
    assert client_ip(_Req({})) == "10.0.0.1"


# --- routes ---

@pytest.fixture
def fakes(client):
    f = {"extractor": FakeExtractor(), "writer": FakeWriter(), "transcriber": FakeTranscriber()}
    o = client.app.dependency_overrides
    o[get_extractor] = lambda: f["extractor"]
    o[get_narrative_writer] = lambda: f["writer"]
    o[get_transcriber] = lambda: f["transcriber"]
    o[get_today] = lambda: TODAY
    client.get("/")
    return f


def _audio():
    return {"audio": ("clip.webm", b"fake-audio", "audio/webm")}


def test_31st_post_in_a_minute_is_429(client, fakes):
    for i in range(30):
        r = client.post("/drafts/transcribe", files=_audio(), data={"typed": "x"})
        assert r.status_code == 200, i
    r = client.post("/drafts/transcribe", files=_audio(), data={"typed": "x"})
    assert r.status_code == 429
    assert "Too many requests" in r.text
    assert client.get("/bns").status_code == 200  # GETs are not limited


def test_rate_limit_is_per_ip(client, fakes):
    for _ in range(30):
        client.post("/drafts/transcribe", files=_audio(), headers={"X-Forwarded-For": "1.1.1.1"})
    assert client.post("/drafts/transcribe", files=_audio(),
                       headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 429
    assert client.post("/drafts/transcribe", files=_audio(),
                       headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200


class CountingTranscriber(FakeTranscriber):
    calls = 0

    def transcribe(self, data, max_seconds=90):
        self.calls += 1
        return super().transcribe(data, max_seconds)


def test_transcribe_over_quota_shows_limit_and_skips_stt(client, session, fakes, settings):
    settings.ws_daily_stt = 1
    counting = CountingTranscriber()
    client.app.dependency_overrides[get_transcriber] = lambda: counting
    client.post("/drafts/transcribe", files=_audio())
    r = client.post("/drafts/transcribe", files=_audio(), data={"typed": "kept"})
    assert r.status_code == 200 and LIMIT_EN in r.text and "kept" in r.text
    assert counting.calls == 1


def test_extract_over_quota_shows_limit(client, fakes, settings):
    settings.ws_daily_llm = 0
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": "facts",
                                     "case_id": ""}, follow_redirects=False)
    assert r.status_code == 429 and LIMIT_EN in r.text and "facts" in r.text


def _form(**over):
    data = {k: ("" if v is None else str(v)) for k, v in S138.model_dump().items()}
    data.update(over)
    return data


def test_confirm_over_quota_shows_limit_and_only_counts_llm_calls(client, session, fakes, settings):
    settings.ws_daily_llm = 2
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": "facts",
                                     "case_id": ""}, follow_redirects=False)
    draft_id = int(r.headers["location"].split("/")[2])
    # An incomplete form makes no LLM call, so it must not use quota.
    r = client.post(f"/drafts/{draft_id}/confirm", data=_form(drawer_name=""), follow_redirects=False)
    assert r.status_code == 200 and LIMIT_EN not in r.text
    assert client.post(f"/drafts/{draft_id}/confirm", data=_form(), follow_redirects=False).status_code == 303
    r = client.post(f"/drafts/{draft_id}/confirm", data=_form(), follow_redirects=False)
    assert r.status_code == 429 and LIMIT_EN in r.text


def test_mapper_cases_and_briefing_work_after_global_cap(client, session, fakes, settings):
    settings.global_daily_cap = 0
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": "facts",
                                     "case_id": ""}, follow_redirects=False)
    assert r.status_code == 429 and LIMIT_EN in r.text
    assert client.get("/bns", params={"q": "420"}).status_code == 200
    assert "318(4)" in client.get("/bns", params={"q": "420"}).text
    assert client.get("/").status_code == 200
    assert client.post("/briefing/send").status_code == 200


def test_hindi_ui_limit_message(client, session, fakes, settings):
    settings.ws_daily_llm = 0
    adv = session.exec(select(Advocate)).one()
    adv.language = "hi"
    session.add(adv)
    session.commit()
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": "facts",
                                     "case_id": ""}, follow_redirects=False)
    assert LIMIT_HI in r.text


def test_privacy_notice_on_home_and_new_draft(client, fakes):
    notice = "Demo only — do not enter real client data. Voice clips are deleted right after transcription."
    notice_hi = "केवल डेमो — असली मुवक्किल की जानकारी न डालें।"
    for path in ("/", "/drafts/new"):
        html = client.get(path).text
        assert notice in html or notice_hi in html


def test_too_long_audio_names_the_90_second_limit(client, fakes):
    fakes["transcriber"] = FakeTranscriber(error=AudioTooLong(120, 90))
    client.app.dependency_overrides[get_transcriber] = lambda: fakes["transcriber"]
    r = client.post("/drafts/transcribe", files=_audio())
    assert "90 सेकंड" in r.text or "90 s" in r.text


def test_confirm_refused_by_quota_leaves_confirmed_draft_unchanged(client, session, fakes, settings):
    from app.models import Draft
    settings.ws_daily_llm = 2
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": "facts",
                                     "case_id": ""}, follow_redirects=False)
    draft_id = int(r.headers["location"].split("/")[2])
    assert client.post(f"/drafts/{draft_id}/confirm", data=_form(), follow_redirects=False).status_code == 303
    before = session.get(Draft, draft_id).facts_json
    # Next day, with no quota: the refused call has to create that day's usage rows (a commit) first.
    client.app.dependency_overrides[get_today] = lambda: TODAY + timedelta(days=1)
    settings.ws_daily_llm = 0
    r = client.post(f"/drafts/{draft_id}/confirm", data=_form(drawer_name="Somebody Else"), follow_redirects=False)
    assert r.status_code == 429
    session.expire_all()
    d = session.get(Draft, draft_id)
    assert d.facts_json == before and d.status == "confirmed"


# --- web transcription failures give the stt call back ---

def _stt_used(session):
    session.expire_all()
    return sum(u.count for u in session.exec(select(Usage).where(Usage.kind == "stt",
                                                                 Usage.scope.startswith("ws:"))).all())


@pytest.mark.parametrize("error", ["too_long", "failed"])
def test_failed_transcription_refunds_stt(client, session, fakes, error):
    from app.stt.sarvam import TranscriptionFailed
    exc = AudioTooLong(120, 90) if error == "too_long" else TranscriptionFailed("sarvam HTTP 500")
    client.app.dependency_overrides[get_transcriber] = lambda: FakeTranscriber(error=exc)
    client.post("/drafts/transcribe", files=_audio())
    assert _stt_used(session) == 0


def test_upload_over_10_mb_refused_before_reading(client, session, fakes):
    big = b"x" * (10 * 1024 * 1024 + 300 * 1024)
    r = client.post("/drafts/transcribe", files={"audio": ("clip.webm", big, "audio/webm")})
    assert r.status_code == 413 and _stt_used(session) == 0
