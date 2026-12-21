import json
from datetime import date, timedelta

import pytest
from sqlmodel import select

from app.cases.source import MockCaseSource
from app.models import Case, Deadline, Draft
from app.services.drafts import confirm_draft, create_draft, draft_docx, draft_timeline
from app.workspace import create_workspace
from tests.drafting.fakes import FakeExtractor, FakeWriter
from tests.drafting.sample_facts import S138

TODAY = date(2026, 12, 9)


@pytest.fixture
def adv(session):
    return create_workspace(session, MockCaseSource(rng_seed=1), TODAY)


def _form(**over):
    data = {k: ("" if v is None else str(v)) for k, v in S138.model_dump().items()}
    data.update(over)
    return data


def test_create_draft_stores_extracted_facts(session, adv):
    ex = FakeExtractor()
    d = create_draft(session, adv, doc_type="s138_notice", language="hi", transcript="t",
                     case_id=None, extractor=ex, today=TODAY)
    assert d.status == "pending" and d.advocate_id == adv.id
    facts = json.loads(d.facts_json)
    assert facts["amount"] == 250000 and facts["drawer_address"] is None
    assert ex.calls == [("s138_notice", "t", TODAY)]


def test_create_draft_prefills_advocate_name(session, adv):
    d = create_draft(session, adv, doc_type="s138_notice", language="hi", transcript="t", case_id=None,
                     extractor=FakeExtractor(drop=("advocate_name",)), today=TODAY)
    assert json.loads(d.facts_json)["advocate_name"] == adv.name


def test_confirm_parses_indian_amount_format(session, adv):
    d = create_draft(session, adv, doc_type="s138_notice", language="hi", transcript="t",
                     case_id=None, extractor=FakeExtractor(), today=TODAY)
    assert confirm_draft(session, adv, d, _form(amount="₹2,50,000"), FakeWriter(), TODAY) == []
    assert json.loads(d.facts_json)["amount"] == 250000


def test_confirm_future_date_is_an_issue(session, adv):
    d = create_draft(session, adv, doc_type="s138_notice", language="hi", transcript="t",
                     case_id=None, extractor=FakeExtractor(), today=TODAY)
    issues = confirm_draft(session, adv, d, _form(memo_date="2027-01-01"), FakeWriter(), TODAY)
    assert {(i.field, i.code) for i in issues} >= {("memo_date", "future_date")}
    assert d.status == "pending"


def test_confirm_on_existing_case_creates_no_case(session, adv):
    case = session.exec(select(Case).where(Case.advocate_id == adv.id)).first()
    n_cases = len(session.exec(select(Case)).all())
    d = create_draft(session, adv, doc_type="s138_notice", language="en", transcript="t",
                     case_id=case.id, extractor=FakeExtractor(), today=TODAY)
    assert confirm_draft(session, adv, d, _form(), FakeWriter(), TODAY) == []
    assert len(session.exec(select(Case)).all()) == n_cases
    assert d.case_id == case.id
    dls = session.exec(select(Deadline).where(Deadline.draft_id == d.id)).all()
    assert len(dls) == 5 and all(x.case_id == case.id and x.advocate_id == adv.id for x in dls)


def test_reconfirm_replaces_deadlines(session, adv):
    d = create_draft(session, adv, doc_type="s138_notice", language="hi", transcript="t",
                     case_id=None, extractor=FakeExtractor(), today=TODAY)
    confirm_draft(session, adv, d, _form(), FakeWriter(), TODAY)
    n_cases = len(session.exec(select(Case)).all())
    confirm_draft(session, adv, d, _form(), FakeWriter(), TODAY)
    assert len(session.exec(select(Deadline).where(Deadline.draft_id == d.id)).all()) == 5
    assert len(session.exec(select(Case)).all()) == n_cases


def test_timeline_and_docx(session, adv):
    w = FakeWriter()
    d = create_draft(session, adv, doc_type="s138_notice", language="hi", transcript="t",
                     case_id=None, extractor=FakeExtractor(), today=TODAY)
    confirm_draft(session, adv, d, _form(), w, TODAY)
    tl = draft_timeline(d, TODAY)
    assert [i.key for i in tl.items][0] == "notice_last_day"
    assert tl.items[0].due == date(2026, 12, 15)
    assert draft_docx(session, d, "hi", w)[:2] == b"PK"
    draft_docx(session, d, "en", w)
    draft_docx(session, d, "en", w)
    assert w.calls == [("s138_notice", "hi"), ("s138_notice", "en")]
    assert set(json.loads(d.narratives_json)) == {"hi", "en"}


def test_timeline_none_for_other_doc_types(session, adv):
    d = Draft(advocate_id=adv.id, doc_type="affidavit", language="hi", status="confirmed")
    assert draft_timeline(d, TODAY) is None


def test_hindi_text_uses_devanagari_facts_but_stored_facts_stay_latin(session, adv):
    from app.services.drafts import draft_text
    w = FakeWriter(facts_hi={"complainant_name": "सुरेश जैन", "drawer_name": "महेश कुमार"})
    d = create_draft(session, adv, doc_type="s138_notice", language="hi", transcript="t",
                     case_id=None, extractor=FakeExtractor(), today=TODAY)
    confirm_draft(session, adv, d, _form(), w, TODAY)
    hi = draft_text(session, d, "hi", w)
    assert "मेरे पक्षकार सुरेश जैन" in hi and "महेश कुमार" in hi and "Suresh Jain" not in hi
    assert "_facts" not in hi
    assert "Suresh Jain" in draft_text(session, d, "en", w)
    assert json.loads(d.facts_json)["complainant_name"] == "Suresh Jain"
    assert session.get(Case, d.case_id).title.startswith("Suresh Jain vs")


def test_old_hindi_cache_without_localized_facts_is_rewritten_once(session, adv):
    from app.services.drafts import draft_text
    w = FakeWriter()
    d = create_draft(session, adv, doc_type="s138_notice", language="hi", transcript="t",
                     case_id=None, extractor=FakeExtractor(), today=TODAY)
    confirm_draft(session, adv, d, _form(), w, TODAY)
    d.narratives_json = json.dumps({"hi": {"liability_paragraph": "old"}})  # cached before this fix
    draft_text(session, d, "hi", w)
    draft_text(session, d, "hi", w)
    assert w.calls == [("s138_notice", "hi"), ("s138_notice", "hi")]


# --- transit days come from settings, not a hard-coded 7 ---

def _confirmed_s138(session, adv):
    d = create_draft(session, adv, doc_type="s138_notice", language="hi", transcript="t",
                     case_id=None, extractor=FakeExtractor(), today=TODAY)
    confirm_draft(session, adv, d, _form(), FakeWriter(), TODAY)
    return d


def _due(tl, key):
    return next(i.due for i in tl.items if i.key == key)


def test_timeline_uses_given_transit_days(session, adv):
    d = _confirmed_s138(session, adv)
    week, fortnight = draft_timeline(d, TODAY, transit_days=7), draft_timeline(d, TODAY, transit_days=14)
    assert _due(fortnight, "delivery") - _due(week, "delivery") == timedelta(days=7)


def test_timeline_default_reads_assumed_transit_days_setting(session, adv, settings, monkeypatch):
    d = _confirmed_s138(session, adv)
    monkeypatch.setattr("app.services.drafts.get_settings",
                        lambda: settings.model_copy(update={"assumed_transit_days": 10}))
    assert _due(draft_timeline(d, TODAY), "delivery") == _due(draft_timeline(d, TODAY, transit_days=10), "delivery")
