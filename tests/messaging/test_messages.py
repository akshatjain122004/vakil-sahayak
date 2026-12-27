from datetime import date

import pytest

from app.messaging.messages import briefing_text, client_update_text, normalize_in_phone
from app.models import Case, Deadline

TODAY = date(2026, 12, 9)


@pytest.mark.parametrize("raw", ["+91 98290 12345", "09829012345", "9829012345", "919829012345", "+91-98290-12345",
                                 "0091 98290 12345", "+91 098290 12345", "0091-098290-12345"])
def test_normalize_in_phone_valid(raw):
    assert normalize_in_phone(raw) == "919829012345"


@pytest.mark.parametrize("raw", ["12345", None, "", "5829012345", "19829012345", "9198290123456", "abc",
                                 "0092 98290 12345", "910 5829012345"])
def test_normalize_in_phone_invalid(raw):
    assert normalize_in_phone(raw) is None


def test_client_update_text_exact():
    assert client_update_text("Suresh", "Jain vs Kumar", date(2026, 12, 14), "Adv. Rathore") == (
        "नमस्ते Suresh जी, आपके केस Jain vs Kumar की अगली तारीख 14 दिसंबर 2026 है। — Adv. Rathore")


@pytest.mark.parametrize("month,name", [(1, "जनवरी"), (2, "फ़रवरी"), (9, "सितंबर"), (12, "दिसंबर")])
def test_client_update_hindi_months(month, name):
    assert f"5 {name} 2027" in client_update_text("A", "B", date(2027, month, 5), "C")


def _case(title, court, stage="evidence"):
    return Case(advocate_id=1, client_id=1, title=title, court=court, case_type="Civil Suit", stage=stage,
                next_date=TODAY)


CASES = [_case("Sharma vs Verma", "Court 3"), _case("Jain vs Mehta", "Court 3", "arguments"),
         _case("Joshi vs Dave", "Court 7", "appearance")]


def test_briefing_hindi_grouped_by_court():
    text = briefing_text("Rathore", "hi", TODAY, CASES, [])
    assert text.startswith("सुप्रभात Rathore जी 🙏\nआज (09.12.2026) आपके 3 केस हैं।")
    assert "कोर्ट 3: Sharma vs Verma (साक्ष्य); Jain vs Mehta (बहस)" in text
    assert "कोर्ट 7: Joshi vs Dave (उपस्थिति)" in text
    assert text.rstrip().endswith("प्रारूप — अधिवक्ता द्वारा जाँच हेतु")


def test_briefing_english_mirrors():
    text = briefing_text("Rathore", "en", TODAY, CASES, [])
    assert text.startswith("Good morning Rathore 🙏\nToday (09.12.2026) you have 3 cases.")
    assert "Court 3: Sharma vs Verma (evidence); Jain vs Mehta (arguments)" in text
    assert "Court 7: Joshi vs Dave (appearance)" in text
    assert text.rstrip().endswith("Draft — for advocate review")


def test_briefing_no_cases():
    assert "आज कोई केस सूचीबद्ध नहीं है।" in briefing_text("R", "hi", TODAY, [], [])
    assert "No cases listed today." in briefing_text("R", "en", TODAY, [], [])


def test_briefing_case_without_court():
    text = briefing_text("R", "en", TODAY, [_case("A vs B", None)], [])
    assert "No court: A vs B (evidence)" in text


def _dl(label_en, label_hi, due):
    return Deadline(advocate_id=1, case_id=1, key="k", label_en=label_en, label_hi=label_hi, due=due)


def test_briefing_lists_deadlines_in_next_7_days_only():
    dls = [_dl("Payment due", "भुगतान की अंतिम तिथि", date(2026, 12, 12)),
           _dl("Complaint", "परिवाद", date(2026, 12, 16)),
           _dl("Far", "दूर", date(2026, 12, 17)),
           _dl("Past", "बीता", date(2026, 12, 8))]
    hi = briefing_text("R", "hi", TODAY, [], dls)
    assert "आगामी समय-सीमा:" in hi
    assert "12.12.2026 — भुगतान की अंतिम तिथि" in hi
    assert "16.12.2026 — परिवाद" in hi
    assert "दूर" not in hi and "बीता" not in hi
    en = briefing_text("R", "en", TODAY, [], dls)
    assert "Upcoming deadlines:" in en and "12.12.2026 — Payment due" in en


def test_briefing_no_deadline_section_when_none():
    assert "आगामी समय-सीमा" not in briefing_text("R", "hi", TODAY, CASES, [])


# --- briefing deadline lines name the case and say "estimated" / holiday filing date ---

def test_briefing_deadline_names_case_and_marks_estimated():
    dl = Deadline(advocate_id=1, case_id=5, key="complaint_last_day", label_en="Last day to file complaint",
                  label_hi="परिवाद दायर करने की अंतिम तिथि", due=date(2026, 12, 13),
                  filing_allowed_on=date(2026, 12, 14), estimated=True)
    en = briefing_text("R", "en", TODAY, [], [dl], case_titles={5: "Jain vs Kumar"})
    assert "13.12.2026 — Last day to file complaint — Jain vs Kumar (estimated)" in en
    assert "holiday: may be filed on 14.12.2026" in en
    hi = briefing_text("R", "hi", TODAY, [], [dl], case_titles={5: "Jain vs Kumar"})
    assert "13.12.2026 — परिवाद दायर करने की अंतिम तिथि — Jain vs Kumar (अनुमानित)" in hi
    assert "अवकाश: 14.12.2026 को दायर कर सकते हैं" in hi


def test_briefing_deadline_without_case_title_or_estimate_is_unchanged():
    dl = _dl("Payment due", "भुगतान की अंतिम तिथि", date(2026, 12, 12))
    assert "• 12.12.2026 — Payment due\n" in briefing_text("R", "en", TODAY, [], [dl])
