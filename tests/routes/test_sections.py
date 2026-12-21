"""Section finder pages: stored queries, bare text, safety labels, on-demand explanations. Fakes only, $0."""
import json

import pytest
from sqlmodel import select

from app.deps import get_explainer, get_shortlister
from app.drafting.llm import LLMUnavailable
from app.limits import LIMIT_MESSAGE
from app.models import Advocate, FinderQuery, Usage
from app.sections.corpus import get
from app.sections.finder import clean_shortlist
from app.workspace import delete_workspace
from tests.drafting.fakes import FakeExplainer, FakeShortlister
from tests.sections.test_explain import expl
from tests.sections.test_finder import raw

STORY = "He took 2 lakh promising my son a railway job and switched off his phone."


@pytest.fixture
def fakes(client):
    f = {"shortlister": FakeShortlister(clean_shortlist(raw(("BNS 318(4)", "took money on a false promise"),
                                                            ("BNS 316(2)", "kept the money")))),
         "explainer": FakeExplainer(expl(summary="Cheating fits well."))}
    o = client.app.dependency_overrides
    o[get_shortlister] = lambda: f["shortlister"]
    o[get_explainer] = lambda: f["explainer"]
    return f


def _find(client, story=STORY) -> int:
    r = client.post("/sections", data={"transcript": story}, follow_redirects=False)
    assert r.status_code == 303, r.text
    return int(r.headers["location"].rsplit("/", 1)[1])


def _llm_count(session) -> int:
    session.expire_all()
    return sum(u.count for u in session.exec(select(Usage).where(Usage.kind == "llm",
                                                                 Usage.scope.startswith("ws:"))).all())


def test_find_creates_query_and_redirects(client, session, fakes):
    qid = _find(client)
    q = session.get(FinderQuery, qid)
    assert q.story == STORY and q.language == "en"
    assert fakes["shortlister"].calls == [(STORY, "en")]
    assert _llm_count(session) == 1


def test_new_page_has_form_and_recorder(client, fakes):
    r = client.get("/sections")
    assert r.status_code == 200
    assert 'action="/sections"' in r.text and 'name="transcript"' in r.text and 'id="rec-btn"' in r.text


def test_result_page_shows_candidates_bare_text_and_labels(client, fakes):
    qid = _find(client)
    html = client.get(f"/sections/{qid}").text
    assert "BNS 318(4)" in html and "Cheating" in html and "took money on a false promise" in html
    assert get("BNS 318").text[:60] in html
    assert "BNS 316(2)" in html and "deception" in html
    assert "verify against the bare act" in html and "not legal advice" in html
    assert "Explain fit" in html


def test_result_never_renders_unknown_ref(client, fakes):
    fakes["shortlister"].result = clean_shortlist(raw(("BNS 999", "x"), ("BNS 318", "y")))
    html = client.get(f"/sections/{_find(client)}").text
    assert "BNS 999" not in html and "BNS 318" in html


def test_no_match_message(client, fakes):
    fakes["shortlister"].result = clean_shortlist(raw(("BNS 318", "y"), no_match=True))
    html = client.get(f"/sections/{_find(client)}").text
    assert "No confident match" in html and "Explain fit" not in html
    assert "verify against the bare act" in html and "not legal advice" in html


def test_empty_and_too_long_story_rejected(client, session, fakes):
    r = client.post("/sections", data={"transcript": "   "})
    assert r.status_code == 422 and "Please describe the problem first." in r.text
    r = client.post("/sections", data={"transcript": "x" * 4001})
    assert r.status_code == 422 and "4,000 characters" in r.text
    assert fakes["shortlister"].calls == [] and session.exec(select(FinderQuery)).all() == []


def test_story_of_exactly_4000_chars_accepted(client, fakes):
    _find(client, "x" * 4000)


def test_hindi_story_and_hindi_ui(client, session, fakes):
    client.get("/")
    client.post("/settings/language", data={"lang": "hi", "next": "/"})
    qid = _find(client, "उसने नौकरी के नाम पर दो लाख रुपये लिए")
    assert session.get(FinderQuery, qid).language == "hi"
    assert fakes["shortlister"].calls[-1][1] == "hi"
    html = client.get(f"/sections/{qid}").text
    assert "सुझाव — मूल अधिनियम से जाँच लें" in html and "सुझाव — विधिक सलाह नहीं" in html
    assert "उसने नौकरी के नाम पर दो लाख रुपये लिए" in html


def test_quota_refused_creates_nothing(client, session, fakes, settings):
    settings.ws_daily_llm = 0
    r = client.post("/sections", data={"transcript": STORY})
    assert r.status_code == 429 and LIMIT_MESSAGE[0] in r.text
    assert fakes["shortlister"].calls == [] and session.exec(select(FinderQuery)).all() == []


def test_llm_down_on_find(client, session, fakes):
    fakes["shortlister"].error = LLMUnavailable("x")
    r = client.post("/sections", data={"transcript": STORY})
    assert r.status_code == 503 and "unavailable" in r.text
    assert session.exec(select(FinderQuery)).all() == []
    assert STORY in r.text   # the story is kept in the form


def test_explain_charges_once_and_caches(client, session, fakes):
    qid = _find(client)
    before = _llm_count(session)
    for _ in range(2):
        r = client.post(f"/sections/{qid}/explain", data={"ref": "BNS 318(4)"}, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == f"/sections/{qid}#fit-0"
    assert fakes["explainer"].calls == [(STORY, "BNS 318(4)", "en")]
    assert _llm_count(session) == before + 1
    html = client.get(f"/sections/{qid}").text
    assert "Cheating fits well." in html and "Was a receipt given?" in html


def test_explain_htmx_returns_partial(client, fakes):
    qid = _find(client)
    r = client.post(f"/sections/{qid}/explain", data={"ref": "BNS 316(2)"}, headers={"HX-Request": "true"})
    assert r.status_code == 200 and "<html" not in r.text
    assert "element 0" in r.text and "Cheating fits well." in r.text


def test_explain_ref_not_in_shortlist_is_404_no_charge(client, session, fakes):
    qid = _find(client)
    before = _llm_count(session)
    for ref in ("BNS 303", "BNS 999", "318(4)"):
        assert client.post(f"/sections/{qid}/explain", data={"ref": ref}).status_code == 404, ref
    assert fakes["explainer"].calls == [] and _llm_count(session) == before


def test_other_workspace_query_is_404(client, session, fakes):
    qid = _find(client)
    owner = session.exec(select(Advocate)).one().token
    client.cookies.clear()
    assert client.get(f"/sections/{qid}").status_code == 404
    assert client.post(f"/sections/{qid}/explain", data={"ref": "BNS 318(4)"}).status_code == 404
    assert fakes["explainer"].calls == []
    session.expire_all()
    assert {a.token for a in session.exec(select(Advocate)).all()} - {owner}   # a second workspace did the asking


def test_explain_llm_down_caches_nothing(client, session, fakes):
    qid = _find(client)
    fakes["explainer"].error = LLMUnavailable("down")
    r = client.post(f"/sections/{qid}/explain", data={"ref": "BNS 318(4)"}, headers={"HX-Request": "true"})
    assert "unavailable" in r.text
    session.expire_all()
    assert session.get(FinderQuery, qid).explanations_json == "{}"


def test_explain_quota_refused_caches_nothing(client, session, fakes, settings):
    qid = _find(client)
    settings.ws_daily_llm = 1
    r = client.post(f"/sections/{qid}/explain", data={"ref": "BNS 318(4)"}, headers={"HX-Request": "true"})
    assert LIMIT_MESSAGE[0] in r.text and fakes["explainer"].calls == []
    session.expire_all()
    assert session.get(FinderQuery, qid).explanations_json == "{}"


def test_cleanup_deletes_finder_queries(client, session, fakes):
    _find(client)
    adv = session.exec(select(Advocate)).one()
    delete_workspace(session, adv)
    session.commit()
    assert session.exec(select(FinderQuery)).all() == []


def test_htmx_self_hosted(client, fakes):
    html = client.get("/").text
    assert "/static/htmx.min.js" in html and "unpkg" not in html
    assert client.get("/static/htmx.min.js").status_code == 200


def test_sections_post_rate_limited(client, fakes):
    client.app.state.rate_limiter.per_minute = 0
    assert client.post("/sections", data={"transcript": STORY}).status_code == 429
    assert fakes["shortlister"].calls == []


def test_accuracy_figure_shown(client, fakes, monkeypatch):
    monkeypatch.setattr("app.routes.sections.load_eval", lambda: {"cases": 50, "main_hit": 0.84})
    for html in (client.get("/sections").text, client.get(f"/sections/{_find(client)}").text):
        assert "84%" in html and "50 cases" in html


def test_accuracy_hidden_without_file(client, fakes, monkeypatch):
    monkeypatch.setattr("app.routes.sections.load_eval", lambda: None)
    assert "Tested on" not in client.get("/sections").text


def test_home_links_finder(client, fakes):
    html = client.get("/").text
    assert 'href="/sections"' in html and "Section finder" in html


def test_overlapping_explains_keep_both(client, session, engine, fakes):
    """Row 2 is explained while row 1's call is still running: both explanations must survive."""
    from sqlmodel import Session as S

    qid = _find(client)
    real = fakes["explainer"]

    class Overlapping:
        calls = []

        def explain(self, story, ref, lang):
            self.calls.append(ref)
            if ref == "BNS 318(4)":   # while this call runs, another request stores row 2
                with S(engine) as other:
                    q = other.get(FinderQuery, qid)
                    q.explanations_json = json.dumps({"BNS 316(2)": real.explanation.model_dump_json()})
                    other.add(q)
                    other.commit()
            return real.explanation

    client.app.dependency_overrides[get_explainer] = lambda: Overlapping()
    client.post(f"/sections/{qid}/explain", data={"ref": "BNS 318(4)"}, headers={"HX-Request": "true"})
    session.expire_all()
    assert set(json.loads(session.get(FinderQuery, qid).explanations_json)) == {"BNS 318(4)", "BNS 316(2)"}


# --- v2.1 polish: refunds, retry, hint, sub-section fallback, double submit ---

def test_llm_down_on_find_refunds_quota(client, session, fakes):
    fakes["shortlister"].error = LLMUnavailable("x")
    client.post("/sections", data={"transcript": STORY})
    assert _llm_count(session) == 0


def test_explain_llm_down_refunds_quota(client, session, fakes):
    qid = _find(client)
    before = _llm_count(session)
    fakes["explainer"].error = LLMUnavailable("down")
    client.post(f"/sections/{qid}/explain", data={"ref": "BNS 318(4)"}, headers={"HX-Request": "true"})
    assert _llm_count(session) == before


def test_explain_error_partial_has_retry_button(client, fakes):
    qid = _find(client)
    fakes["explainer"].error = LLMUnavailable("down")
    r = client.post(f"/sections/{qid}/explain", data={"ref": "BNS 316(2)"}, headers={"HX-Request": "true"})
    assert "unavailable" in r.text
    assert f'hx-post="/sections/{qid}/explain"' in r.text and 'value="BNS 316(2)"' in r.text
    assert 'hx-target="#fit-1-body"' in r.text and "Try again" in r.text


def test_finder_errors_do_not_show_the_recording_hint(client, fakes):
    fakes["shortlister"].error = LLMUnavailable("x")
    for data in ({"transcript": STORY}, {"transcript": ""}):
        r = client.post("/sections", data=data)
        assert r.status_code in (422, 503) and "Record again" not in r.text


def test_recorder_error_keeps_the_recording_hint(client, fakes, settings):
    """The finder's mic posts to /drafts/transcribe; a failed recording should still suggest recording again."""
    settings.ws_daily_stt = 0
    r = client.post("/drafts/transcribe", files={"audio": ("a.webm", b"x", "audio/webm")}, data={"typed": ""})
    assert LIMIT_MESSAGE[0] in r.text and "Record again" in r.text


def test_explain_while_same_ref_in_flight_charges_once(client, session, fakes):
    """A no-JS double click: the second POST arrives while the first call is still running."""
    qid = _find(client)
    real = fakes["explainer"]
    seen = {}

    class Slow:
        calls = []

        def explain(self, story, ref, lang):
            self.calls.append(ref)
            if len(self.calls) == 1:   # the second click lands now
                seen["second"] = client.post(f"/sections/{qid}/explain", data={"ref": ref}, follow_redirects=False)
            return real.explanation

    slow = Slow()
    client.app.dependency_overrides[get_explainer] = lambda: slow
    before = _llm_count(session)
    first = client.post(f"/sections/{qid}/explain", data={"ref": "BNS 318(4)"}, follow_redirects=False)
    assert first.status_code == 303
    assert slow.calls == ["BNS 318(4)"] and _llm_count(session) == before + 1
    assert seen["second"].status_code == 200 and "being prepared" in seen["second"].text
    session.expire_all()
    assert set(json.loads(session.get(FinderQuery, qid).explanations_json)) == {"BNS 318(4)"}


def test_stale_in_flight_marker_does_not_block(client, session, fakes):
    """A claim left by a crashed request expires, so the row can still be explained."""
    qid = _find(client)
    q = session.get(FinderQuery, qid)
    q.explanations_json = json.dumps({"_pending": {"BNS 318(4)": "2000-01-01T00:00:00+00:00"}})
    session.add(q)
    session.commit()
    r = client.post(f"/sections/{qid}/explain", data={"ref": "BNS 318(4)"}, follow_redirects=False)
    assert r.status_code == 303 and fakes["explainer"].calls == [(STORY, "BNS 318(4)", "en")]
    session.expire_all()
    assert set(json.loads(session.get(FinderQuery, qid).explanations_json)) == {"BNS 318(4)"}
