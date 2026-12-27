from datetime import date
from types import SimpleNamespace

import httpx
import openai
import pytest

from app.drafting.doctypes import S138Facts
from app.drafting.llm import FactExtractor, LLMUnavailable, NarrativeWriter, strip_citations
from tests.drafting.sample_facts import S138


class StubOpenAI:
    """Records parse() calls and returns a canned parsed object (or raises)."""

    def __init__(self, parsed=None, exc=None):
        self.calls = []
        self._parsed, self._exc = parsed, exc
        self.chat = SimpleNamespace(completions=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        if self._exc:
            raise self._exc
        parsed = self._parsed(kwargs["response_format"]) if callable(self._parsed) else self._parsed
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(parsed=parsed, refusal=None))])


def _prompt_text(call) -> str:
    return "\n".join(m["content"] for m in call["messages"])


def test_strip_citations():
    text = ("The debt is admitted. As held in Rangappa v. Sri Mohan, (2010) 11 SCC 441, "
            "presumption applies. Pay now.")
    assert strip_citations(text) == "The debt is admitted. Pay now."


def test_strip_citations_keeps_clean_text_and_lines():
    assert strip_citations("1. First ground.\n2. Second ground.") == "1. First ground.\n2. Second ground."
    assert strip_citations("Relied on AIR 1999 SC 123 here. Fine.") == "Fine."


@pytest.mark.parametrize("text", [
    "That the guidelines laid down in Arnesh Kumar's case apply.",
    "That as per 2014 Cr.L.J. 123 the applicant deserves bail.",
    "That the Hon'ble Supreme Court has held that bail is the rule.",
    "That the Hon'ble High Court of Rajasthan granted bail on similar facts.",
    "That this precedent squarely covers the present matter.",
    "That 2021 SCC OnLine SC 123 applies.",
    "यह कि माननीय सर्वोच्च न्यायालय ने अर्नेश कुमार के मामले में दिशा-निर्देश दिए हैं।",
    "यह कि माननीय उच्च न्यायालय ने समान तथ्यों पर ज़मानत दी है।",
    "यह कि यह विधि व्यवस्था प्रतिपादित की गई है।",
    "यह कि उक्त न्याय दृष्टांत लागू होता है।",
])
def test_strip_citations_removes_case_law_references(text):
    assert strip_citations(text) == ""


@pytest.mark.parametrize("text", [
    "That the applicant has been held in custody since 28.11.2026.",
    "That in the case of the applicant no recovery has been made.",
    "That the applicant's case is fit for grant of bail.",
    "That the Applicant's case rests on documents already seized.",
    "That the Prosecution's case is false.",
    "That the applicant has no history of crimes.",
    "That the applicant will abide by any condition imposed by this Hon'ble Court.",
    "That the applicant will remain present till the judgment of the trial.",
    "यह कि प्रार्थी के मामले में कोई बरामदगी नहीं हुई है।",
    "यह कि प्रार्थी इस माननीय न्यायालय द्वारा लगाई गई सभी शर्तों का पालन करेगा।",
    "यह कि प्रार्थी विचारण के निर्णय तक उपस्थित रहेगा।",
])
def test_strip_citations_keeps_ordinary_grounds(text):
    assert strip_citations(text) == text


def test_extractor_returns_parsed_model_and_passes_today():
    stub = StubOpenAI(parsed=S138)
    out = FactExtractor(stub, "m").extract("s138_notice", "Client ka naam Suresh Jain", date(2026, 12, 9))
    assert out == S138
    call = stub.calls[0]
    assert call["response_format"] is S138Facts
    assert call["model"] == "m"
    assert "Today is 2026-12-09" in _prompt_text(call)
    assert "Client ka naam Suresh Jain" in _prompt_text(call)


def test_writer_returns_slots_with_citations_stripped():
    def make(model_cls):
        return model_cls(liability_paragraph="That the cheque was for a loan. See Rangappa v. Mohan for this. It is due.")
    stub = StubOpenAI(parsed=make)
    out = NarrativeWriter(stub, "m").write("s138_notice", "en", S138)
    assert out == {"liability_paragraph": "That the cheque was for a loan. It is due."}
    assert "English" in _prompt_text(stub.calls[0])


def _hindi(cls, **facts_hi):
    model = cls.model_fields["facts_hi"].annotation
    return cls(liability_paragraph="यह कि चेक ऋण हेतु था।",
               facts_hi=model(**{n: facts_hi.get(n) for n in model.model_fields}))


def test_writer_hindi_prompt():
    stub = StubOpenAI(parsed=lambda cls: _hindi(cls))
    out = NarrativeWriter(stub, "m").write("s138_notice", "hi", S138)
    assert out["liability_paragraph"] == "यह कि चेक ऋण हेतु था।"
    assert "Hindi" in _prompt_text(stub.calls[0])


def test_writer_hindi_returns_devanagari_facts_with_digit_guard():
    stub = StubOpenAI(parsed=lambda cls: _hindi(
        cls, complainant_name="सुरेश जैन", complainant_address="12, हिरण मगरी, उदयपुर",
        drawer_address="99, सेक्टर 4, उदयपुर",  # digits changed: must be rejected
        bank_name="स्टेट बैंक ऑफ इंडिया"))
    out = NarrativeWriter(stub, "m").write("s138_notice", "hi", S138)
    assert out["_facts"] == {"complainant_name": "सुरेश जैन", "complainant_address": "12, हिरण मगरी, उदयपुर",
                             "bank_name": "स्टेट बैंक ऑफ इंडिया"}
    schema = stub.calls[0]["response_format"].model_fields["facts_hi"].annotation.model_fields
    assert "complainant_name" in schema and "return_reason" in schema
    for ident in ("cheque_number", "client_phone", "amount", "cheque_date"):
        assert ident not in schema


def test_writer_english_has_no_localized_facts():
    stub = StubOpenAI(parsed=lambda cls: cls(liability_paragraph="That it was a loan."))
    out = NarrativeWriter(stub, "m").write("s138_notice", "en", S138)
    assert "_facts" not in out and "facts_hi" not in stub.calls[0]["response_format"].model_fields


def test_writer_prompt_has_display_dates_and_notice_register():
    stub = StubOpenAI(parsed=lambda cls: _hindi(cls))
    NarrativeWriter(stub, "m").write("s138_notice", "hi", S138)
    prompt = _prompt_text(stub.calls[0])
    assert "01.11.2026" in prompt and "₹2,50,000" in prompt and "2026-11-01" not in prompt
    assert "मेरे पक्षकार" in prompt and "my client" in prompt
    assert "Adv. -> अधिवक्ता" in prompt


def test_timeout_becomes_llm_unavailable():
    req = httpx.Request("POST", "https://api.openai.com")
    stub = StubOpenAI(exc=openai.APITimeoutError(request=req))
    with pytest.raises(LLMUnavailable):
        NarrativeWriter(stub, "m").write("s138_notice", "en", S138)
    with pytest.raises(LLMUnavailable):
        FactExtractor(stub, "m").extract("s138_notice", "x", date(2026, 12, 9))


def test_refusal_or_empty_parse_becomes_llm_unavailable():
    stub = StubOpenAI(parsed=None)
    with pytest.raises(LLMUnavailable):
        FactExtractor(stub, "m").extract("s138_notice", "x", date(2026, 12, 9))


def test_writer_hindi_prompt_gives_amount_in_hindi_words():
    stub = StubOpenAI(parsed=lambda cls: _hindi(cls))
    NarrativeWriter(stub, "m").write("s138_notice", "hi", S138)
    prompt = _prompt_text(stub.calls[0])
    assert "₹2,50,000 (दो लाख पचास हज़ार रुपये मात्र)" in prompt
    assert "Two Lakh Fifty Thousand" not in prompt


def test_writer_english_prompt_keeps_amount_in_english_words():
    stub = StubOpenAI(parsed=lambda cls: cls(liability_paragraph="That it was a loan."))
    NarrativeWriter(stub, "m").write("s138_notice", "en", S138)
    assert "₹2,50,000 (Two Lakh Fifty Thousand Rupees Only)" in _prompt_text(stub.calls[0])


def test_writer_hindi_replaces_english_amount_words_that_slip_through():
    """Seen live: the Hindi notice said "₹2,50,000 (Two Lakh Fifty Thousand Rupees Only)"."""
    def make(cls):
        out = _hindi(cls)
        out.liability_paragraph = "यह कि राशि ₹2,50,000 (Two Lakh Fifty Thousand Rupees Only) उधार दी गई।"
        return out
    out = NarrativeWriter(StubOpenAI(parsed=make), "m").write("s138_notice", "hi", S138)
    assert out["liability_paragraph"] == "यह कि राशि ₹2,50,000 (दो लाख पचास हज़ार रुपये मात्र) उधार दी गई।"


def test_extractor_prompt_turns_spoken_numbers_into_digits():
    """Seen live: "Forty Five, Sector Eleven, Hiran Magri" went into the drawer's address."""
    stub = StubOpenAI(parsed=S138)
    FactExtractor(stub, "m").extract("s138_notice", "x", date(2026, 12, 9))
    prompt = _prompt_text(stub.calls[0])
    assert "Forty Five, Sector Eleven" in prompt and "45, Sector 11" in prompt


# --- strip_citations: the draft's own parties may appear as "X vs Y"; empty slots get a placeholder ---

def test_own_parties_vs_kept_other_cases_dropped():
    text = "That the matter Suresh Jain vs Mahesh Kumar is pending. As in Rangappa vs Mohan, pay."
    assert strip_citations(text, parties=("Suresh Jain", "Mahesh Kumar")) == \
        "That the matter Suresh Jain vs Mahesh Kumar is pending."


def test_state_vs_accused_kept_for_own_accused():
    assert strip_citations("That in State vs Ramesh the applicant is in custody.", parties=("Ramesh",)) == \
        "That in State vs Ramesh the applicant is in custody."


def test_parties_do_not_unlock_law_reports_or_courts():
    text = "That Suresh vs Mahesh, AIR 1999 SC 1 applies."
    assert strip_citations(text, parties=("Suresh", "Mahesh")) == ""


def test_without_parties_vs_still_dropped():
    assert strip_citations("That Suresh Jain vs Mahesh Kumar is pending.") == ""


def test_writer_keeps_own_parties_vs_sentence():
    def make(cls):
        return cls(liability_paragraph="That Suresh Jain vs Mahesh Kumar concerns a loan. See Rangappa v. Mohan.")
    out = NarrativeWriter(StubOpenAI(parsed=make), "m").write("s138_notice", "en", S138)
    assert out["liability_paragraph"] == "That Suresh Jain vs Mahesh Kumar concerns a loan."


@pytest.mark.parametrize("lang,placeholder", [("en", "[To be completed by the advocate]"),
                                              ("hi", "[अधिवक्ता द्वारा भरा जाए]")])
def test_slot_emptied_by_filter_gets_placeholder(lang, placeholder):
    def make(cls):
        kw = {"liability_paragraph": "As held in Rangappa v. Mohan, (2010) 11 SCC 441, it is due."}
        if lang == "hi":
            model = cls.model_fields["facts_hi"].annotation
            kw["facts_hi"] = model(**{n: None for n in model.model_fields})
        return cls(**kw)
    out = NarrativeWriter(StubOpenAI(parsed=make), "m").write("s138_notice", lang, S138)
    assert out["liability_paragraph"] == placeholder


def test_devanagari_fact_with_citation_is_dropped():
    stub = StubOpenAI(parsed=lambda cls: _hindi(cls, complainant_name="सुरेश जैन",
                                                bank_name="स्टेट बैंक बनाम महेश"))
    out = NarrativeWriter(stub, "m").write("s138_notice", "hi", S138)
    assert out["_facts"] == {"complainant_name": "सुरेश जैन"}
