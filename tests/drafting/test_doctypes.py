from datetime import date

import pytest

from app.drafting.doctypes import DOC_TYPES, S138Facts, validate_facts

TODAY = date(2026, 12, 9)


def complete_s138(**kw) -> S138Facts:
    base = dict(
        complainant_name="Suresh Jain", complainant_address="12, Hiran Magri, Udaipur",
        drawer_name="Mahesh Kumar", drawer_address="45, Sector 4, Udaipur",
        cheque_number="004512", cheque_date=date(2026, 11, 1), amount=250000,
        bank_name="State Bank of India", bank_branch="Town Hall, Udaipur",
        presentation_date=date(2026, 11, 10), memo_date=date(2026, 11, 15),
        return_reason="Funds Insufficient", debt_description="loan given in June 2026",
        advocate_name="Adv. Rajendra Rathore", client_phone=None,
    )
    base.update(kw)
    return S138Facts(**base)


def test_complete_s138_has_no_issues():
    assert validate_facts("s138_notice", complete_s138(), TODAY) == []


def test_missing_required_field():
    issues = validate_facts("s138_notice", complete_s138(drawer_name=None), TODAY)
    assert [(i.field, i.code) for i in issues] == [("drawer_name", "missing")]
    assert issues[0].message_en and issues[0].message_hi


def test_blank_string_counts_as_missing():
    issues = validate_facts("s138_notice", complete_s138(drawer_name="  "), TODAY)
    assert [(i.field, i.code) for i in issues] == [("drawer_name", "missing")]


def test_optional_fields_may_be_empty():
    facts = complete_s138(bank_branch=None, presentation_date=None, client_phone=None)
    assert validate_facts("s138_notice", facts, TODAY) == []


def test_cheque_after_memo_is_order_issue():
    issues = validate_facts("s138_notice", complete_s138(cheque_date=date(2026, 12, 1)), TODAY)
    assert ("cheque_date", "order") in [(i.field, i.code) for i in issues]


def test_presentation_after_memo_is_order_issue():
    issues = validate_facts("s138_notice", complete_s138(presentation_date=date(2026, 11, 20)), TODAY)
    assert ("presentation_date", "order") in [(i.field, i.code) for i in issues]


def test_future_date_flagged():
    issues = validate_facts("s138_notice", complete_s138(memo_date=date(2026, 12, 20)), TODAY)
    assert ("memo_date", "future_date") in [(i.field, i.code) for i in issues]


@pytest.mark.parametrize("key", list(DOC_TYPES))
def test_registry_fields_exist(key):
    dt = DOC_TYPES[key]
    fields = dt.facts_model.model_fields
    for name in dt.required + [dt.client_name_field]:
        assert name in fields, f"{key}: {name}"
    assert dt.narrative_slots
    assert dt.label_en and dt.label_hi


def test_registry_keys_and_slots():
    assert set(DOC_TYPES) == {"s138_notice", "legal_notice", "affidavit", "bail_application"}
    assert DOC_TYPES["s138_notice"].narrative_slots == ["liability_paragraph"]
    assert DOC_TYPES["s138_notice"].has_s138_timeline
    assert not DOC_TYPES["affidavit"].has_s138_timeline
    assert "client_phone" not in DOC_TYPES["bail_application"].required
    assert "drawer_address" in DOC_TYPES["s138_notice"].required


@pytest.mark.parametrize("amount", [0, -5000])
def test_amount_zero_or_negative_is_invalid(amount):
    issues = validate_facts("s138_notice", complete_s138(amount=amount), TODAY)
    assert [(i.field, i.code) for i in issues] == [("amount", "invalid")]
    assert issues[0].message_en and issues[0].message_hi


def test_age_and_demand_days_must_be_positive():
    from app.drafting.doctypes import LegalNoticeFacts
    from tests.drafting.sample_facts import AFFIDAVIT, LEGAL_NOTICE

    affidavit = AFFIDAVIT.model_copy(update={"age": 0})
    assert ("age", "invalid") in [(i.field, i.code) for i in validate_facts("affidavit", affidavit, TODAY)]
    notice = LEGAL_NOTICE.model_copy(update={"demand_days": -1})
    assert ("demand_days", "invalid") in [(i.field, i.code)
                                          for i in validate_facts("legal_notice", notice, TODAY)]
    assert isinstance(notice, LegalNoticeFacts)
