import io

import docx
import pytest
from sqlmodel import select

from app.deps import get_extractor, get_narrative_writer, get_transcriber
from app.drafting.render import REVIEW_LABEL_EN
from app.models import Advocate, Case, Client, Deadline, Draft
from app.stt.audio import AudioTooLong
from tests.drafting.fakes import FAILING_TRANSCRIBER, FakeExtractor, FakeTranscriber, FakeWriter
from tests.drafting.sample_facts import S138


@pytest.fixture
def fakes(client):
    f = {"extractor": FakeExtractor(), "writer": FakeWriter(), "transcriber": FakeTranscriber()}
    o = client.app.dependency_overrides
    o[get_extractor] = lambda: f["extractor"]
    o[get_narrative_writer] = lambda: f["writer"]
    o[get_transcriber] = lambda: f["transcriber"]
    return f


def _form(**over) -> dict:
    data = {k: ("" if v is None else str(v)) for k, v in S138.model_dump().items()}
    data.update(over)
    return data


def _new_draft(client, **over) -> int:
    data = {"doc_type": "s138_notice", "language": "hi", "transcript": "Rathore dictation", "case_id": ""}
    data.update(over)
    r = client.post("/drafts", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    loc = r.headers["location"]
    assert loc.startswith("/drafts/") and loc.endswith("/confirm")
    return int(loc.split("/")[2])


def _confirmed_draft(client) -> int:
    draft_id = _new_draft(client)
    r = client.post(f"/drafts/{draft_id}/confirm", data=_form(), follow_redirects=False)
    assert r.status_code == 303, r.text
    return draft_id


def test_new_draft_page(client, fakes):
    r = client.get("/drafts/new")
    assert r.status_code == 200
    assert 'name="transcript"' in r.text and "record.js" in r.text
    assert 'value="s138_notice"' in r.text


def test_create_redirects_to_confirm_with_missing_field_flagged(client, fakes):
    draft_id = _new_draft(client)
    r = client.get(f"/drafts/{draft_id}/confirm")
    assert r.status_code == 200
    assert 'name="drawer_address"' in r.text
    assert 'class="field missing"' in r.text
    assert "Drawer address is required" in r.text
    assert "Suresh Jain" in r.text  # extracted values are prefilled


def test_confirm_without_missing_field_shows_error(client, fakes, session):
    draft_id = _new_draft(client)
    r = client.post(f"/drafts/{draft_id}/confirm", data=_form(drawer_address=""), follow_redirects=False)
    assert r.status_code == 200
    assert "Drawer address is required" in r.text
    assert session.get(Draft, draft_id).status == "pending"


def test_confirm_creates_case_client_and_deadlines(client, fakes, session):
    draft_id = _new_draft(client)
    r = client.post(f"/drafts/{draft_id}/confirm", data=_form(client_phone="9829012345"),
                    follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/drafts/{draft_id}"
    draft = session.get(Draft, draft_id)
    assert draft.status == "confirmed" and draft.case_id is not None
    case = session.get(Case, draft.case_id)
    assert case.stage == "pre-litigation" and case.cnr is None
    assert case.title == "Suresh Jain vs Mahesh Kumar (pre-litigation)"
    cl = session.get(Client, case.client_id)
    assert cl.name == "Suresh Jain" and cl.phone == "9829012345"
    assert len(session.exec(select(Deadline).where(Deadline.draft_id == draft_id)).all()) == 5


def test_confirm_with_invalid_number_shows_error(client, fakes):
    draft_id = _new_draft(client)
    r = client.post(f"/drafts/{draft_id}/confirm", data=_form(amount="dhai lakh"), follow_redirects=False)
    assert r.status_code == 200
    assert 'value="dhai lakh"' in r.text  # what was typed is kept


@pytest.mark.parametrize("amount", ["0", "-5000"])
def test_confirm_with_zero_or_negative_amount_shows_error(client, fakes, session, amount):
    draft_id = _new_draft(client)
    r = client.post(f"/drafts/{draft_id}/confirm", data=_form(amount=amount), follow_redirects=False)
    assert r.status_code == 200
    assert fakes["writer"].calls == []  # no LLM call, so no quota charged
    assert session.get(Draft, draft_id).status != "confirmed"


def test_result_page_shows_label_timeline_and_links(client, fakes):
    draft_id = _confirmed_draft(client)
    r = client.get(f"/drafts/{draft_id}")
    assert r.status_code == 200
    for s in ["Draft — for advocate review", "प्रारूप — अधिवक्ता द्वारा जाँच हेतु", "verify before relying",
              "अनुमानित / estimated", f"/drafts/{draft_id}/docx?lang=hi", f"/drafts/{draft_id}/docx?lang=en",
              f"/drafts/{draft_id}/ics", "NARRATIVE-LIABILITY"]:
        assert s in r.text, s


def test_docx_download(client, fakes):
    draft_id = _confirmed_draft(client)
    r = client.get(f"/drafts/{draft_id}/docx?lang=hi")
    assert r.status_code == 200
    assert r.headers["content-disposition"] == f'attachment; filename="s138_notice_{draft_id}_hi.docx"'
    d = docx.Document(io.BytesIO(r.content))
    assert d.paragraphs[0].text.startswith(REVIEW_LABEL_EN)


def test_docx_other_language_rewrites_narrative_once(client, fakes):
    draft_id = _confirmed_draft(client)
    assert fakes["writer"].calls == [("s138_notice", "hi")]
    assert client.get(f"/drafts/{draft_id}/docx?lang=en").status_code == 200
    assert client.get(f"/drafts/{draft_id}/docx?lang=en").status_code == 200
    assert fakes["writer"].calls == [("s138_notice", "hi"), ("s138_notice", "en")]
    assert client.get(f"/drafts/{draft_id}/docx?lang=xx").status_code == 422


def test_ics_download(client, fakes):
    draft_id = _confirmed_draft(client)
    r = client.get(f"/drafts/{draft_id}/ics")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/calendar")
    assert r.text.count("BEGIN:VEVENT") == 5


def test_unconfirmed_draft_result_redirects_to_confirm(client, fakes):
    draft_id = _new_draft(client)
    r = client.get(f"/drafts/{draft_id}", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/drafts/{draft_id}/confirm"


def test_other_workspace_gets_404_on_every_draft_route(client, fakes):
    draft_id = _confirmed_draft(client)
    client.cookies.clear()  # a different visitor
    for path in ["", "/confirm", "/docx?lang=hi", "/ics"]:
        assert client.get(f"/drafts/{draft_id}{path}").status_code == 404, path
    assert client.post(f"/drafts/{draft_id}/confirm", data=_form()).status_code == 404


def test_cannot_attach_draft_to_another_workspaces_case(client, fakes, session):
    client.get("/")
    other_case = session.exec(select(Case)).first()
    client.cookies.clear()
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi",
                                     "transcript": "x", "case_id": str(other_case.id)})
    assert r.status_code == 404


def test_advocate_name_prefilled_from_workspace(client, fakes, session):
    fakes["extractor"].drop = ("drawer_address", "advocate_name")
    draft_id = _new_draft(client)
    r = client.get(f"/drafts/{draft_id}/confirm")
    adv = session.exec(select(Advocate)).one()
    assert f'value="{adv.name}"' in r.text


def test_transcribe_returns_editable_transcript(client, fakes):
    r = client.post("/drafts/transcribe", files={"audio": ("a.webm", b"fake", "audio/webm")})
    assert r.status_code == 200
    assert '<textarea name="transcript"' in r.text
    assert "cheque dhai lakh ka bounce hua" in r.text


def test_transcribe_failure_offers_typed_input(client, fakes):
    fakes["transcriber"] = FAILING_TRANSCRIBER
    r = client.post("/drafts/transcribe", files={"audio": ("a.webm", b"x", "audio/webm")},
                    data={"typed": "already typed"})
    assert r.status_code == 200
    assert "type the facts instead" in r.text
    assert '<textarea name="transcript"' in r.text and "already typed" in r.text


def test_transcribe_too_long(client, fakes):
    fakes["transcriber"] = FakeTranscriber(error=AudioTooLong(120, 90))
    r = client.post("/drafts/transcribe", files={"audio": ("a.webm", b"x", "audio/webm")})
    assert r.status_code == 200 and "longer than 90 s" in r.text


@pytest.mark.parametrize("doc_type,title", [
    ("legal_notice", "Ramesh Agarwal vs Kailash Traders (pre-litigation)"),
    ("affidavit", "Sunita Sharma — Affidavit (pre-litigation)"),
    ("bail_application", "State vs Vikram Singh (bail)"),
])
def test_other_doc_types_flow(client, fakes, session, doc_type, title):
    from tests.drafting.sample_facts import FACTS
    fakes["extractor"].drop = ()
    assert f'value="{doc_type}"' in client.get("/drafts/new").text
    draft_id = _new_draft(client, doc_type=doc_type, language="en")
    data = {k: ("" if v is None else str(v)) for k, v in FACTS[doc_type].model_dump().items()}
    r = client.post(f"/drafts/{draft_id}/confirm", data=data, follow_redirects=False)
    assert r.status_code == 303, r.text
    draft = session.get(Draft, draft_id)
    assert session.get(Case, draft.case_id).title == title
    assert session.exec(select(Deadline).where(Deadline.draft_id == draft_id)).all() == []
    page = client.get(f"/drafts/{draft_id}").text
    assert "verify before relying" not in page and "Draft — for advocate review" in page
    assert client.get(f"/drafts/{draft_id}/ics").status_code == 404
    d = docx.Document(io.BytesIO(client.get(f"/drafts/{draft_id}/docx?lang=hi").content))
    assert d.paragraphs[0].text.startswith(REVIEW_LABEL_EN)


def test_matter_picker_is_radio_list_not_long_select(client, session, fakes):
    """A 16-item <select> misbehaved on a phone; the matter is chosen from tap-able radio rows."""
    import re
    html = client.get("/drafts/new").text
    assert '<select name="case_id"' not in html
    assert re.search(r'<input type="radio" name="case_id" value=""[^>]*checked', html)
    adv = session.exec(select(Advocate)).one()
    case = session.exec(select(Case).where(Case.advocate_id == adv.id)).first()
    html = client.get(f"/drafts/new?case_id={case.id}").text
    assert re.search(rf'<input type="radio" name="case_id" value="{case.id}"[^>]*checked', html)
    assert not re.search(r'<input type="radio" name="case_id" value=""[^>]*checked', html)
    assert case.title in html


# --- a failed AI call gives its quota back (v2.1) ---

def _llm_used(session) -> int:
    from app.models import Usage
    session.expire_all()
    return sum(u.count for u in session.exec(select(Usage).where(Usage.kind == "llm",
                                                                 Usage.scope.startswith("ws:"))).all())


class _Down:
    def extract(self, *a):
        from app.drafting.llm import LLMUnavailable
        raise LLMUnavailable("openai 500")

    write = extract


def test_extract_failure_refunds_quota(client, session, fakes):
    client.app.dependency_overrides[get_extractor] = lambda: _Down()
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": "x", "case_id": ""})
    assert r.status_code == 503 and _llm_used(session) == 0


def test_narrative_failure_refunds_quota(client, session, fakes):
    draft_id = _new_draft(client)
    before = _llm_used(session)
    client.app.dependency_overrides[get_narrative_writer] = lambda: _Down()
    r = client.post(f"/drafts/{draft_id}/confirm", data=_form())
    assert r.status_code == 503 and _llm_used(session) == before


# --- v1 minors: odd case ids, length caps ---

@pytest.mark.parametrize("case_id", ["²", "12345678901234567890", "-1", "1.5"])
def test_odd_case_id_is_ignored_not_a_500(client, fakes, case_id):
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": "x",
                                     "case_id": case_id}, follow_redirects=False)
    assert r.status_code == 303


def test_case_id_of_nine_digits_still_looked_up(client, fakes):
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": "x",
                                     "case_id": "999999999"})
    assert r.status_code == 404   # parsed, then not found in this workspace


def test_transcript_over_5000_chars_rejected_without_charge(client, session, fakes):
    long = "क" * 5001
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": long, "case_id": ""})
    assert r.status_code == 422 and "5,000" in r.text
    assert fakes["extractor"].calls == [] and _llm_used(session) == 0
    ok = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": "क" * 5000,
                                      "case_id": ""}, follow_redirects=False)
    assert ok.status_code == 303


def test_confirm_field_over_5000_chars_rejected_without_charge(client, session, fakes):
    draft_id = _new_draft(client)
    before = _llm_used(session)
    r = client.post(f"/drafts/{draft_id}/confirm", data=_form(drawer_address="x" * 5001))
    assert r.status_code == 422 and "5,000" in r.text
    assert fakes["writer"].calls == [] and _llm_used(session) == before


def test_empty_draft_shows_its_error_once(client, fakes):
    r = client.post("/drafts", data={"doc_type": "s138_notice", "language": "hi", "transcript": "", "case_id": ""})
    assert r.status_code == 422 and r.text.count("Please record or type the facts first.") == 1
