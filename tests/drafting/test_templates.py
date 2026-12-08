import io
from datetime import date

import docx
import pytest

from app.drafting.render import REVIEW_LABEL_EN, REVIEW_LABEL_HI, render_docx, render_draft_text
from tests.drafting.sample_facts import BAIL, FACTS, NARRATIVES

TODAY = date(2026, 12, 9)
NEW_TYPES = ["legal_notice", "affidavit", "bail_application"]
# Optional fields per doc type: rendering must survive them being empty.
OPTIONAL = {"legal_notice": ["transaction_date", "client_phone"], "affidavit": ["place", "client_phone"],
            "bail_application": ["arrest_date", "fir_year", "client_phone"]}


@pytest.mark.parametrize("lang", ["en", "hi"])
@pytest.mark.parametrize("doc_type", NEW_TYPES)
def test_renders_with_narrative_and_docx_opens(doc_type, lang):
    text = render_draft_text(doc_type, lang, FACTS[doc_type], NARRATIVES[doc_type], TODAY)
    for marker in NARRATIVES[doc_type].values():
        assert marker.splitlines()[0] in text
    assert "09.12.2026" in text
    assert "{{" not in text and "{#" not in text and "verify" not in text  # template notes never leak
    d = docx.Document(io.BytesIO(render_docx(text, lang)))
    assert d.paragraphs[0].text.startswith(REVIEW_LABEL_EN)
    if lang == "hi":
        assert REVIEW_LABEL_HI in d.paragraphs[0].text


@pytest.mark.parametrize("lang", ["en", "hi"])
@pytest.mark.parametrize("doc_type", NEW_TYPES)
def test_renders_without_optional_fields(doc_type, lang):
    facts = FACTS[doc_type].model_copy(update={f: None for f in OPTIONAL[doc_type]})
    text = render_draft_text(doc_type, lang, facts, NARRATIVES[doc_type], TODAY)
    assert "None" not in text


@pytest.mark.parametrize("lang", ["en", "hi"])
def test_bail_section_by_court(lang):
    sessions = render_draft_text("bail_application", lang, BAIL, NARRATIVES["bail_application"], TODAY)
    magistrate = render_draft_text("bail_application", lang, BAIL.model_copy(update={"bail_kind": "magistrate"}),
                                   NARRATIVES["bail_application"], TODAY)
    assert "483" in sessions and "480" not in sessions
    assert "480" in magistrate and "483" not in magistrate
    for text in (sessions, magistrate):
        assert "214" in text and "Hiran Magri" in text and "BNS 115(2), 351(2)" in text


@pytest.mark.parametrize("lang", ["en", "hi"])
def test_legal_notice_amount_and_days(lang):
    text = render_draft_text("legal_notice", lang, FACTS["legal_notice"], NARRATIVES["legal_notice"], TODAY)
    assert "₹1,80,000" in text and "15" in text
    assert ("One Lakh Eighty Thousand Rupees Only" if lang == "en" else "एक लाख अस्सी हज़ार रुपये मात्र") in text


@pytest.mark.parametrize("lang", ["en", "hi"])
def test_affidavit_deponent_and_oath_note(lang):
    text = render_draft_text("affidavit", lang, FACTS["affidavit"], NARRATIVES["affidavit"], TODAY)
    assert "Sunita Sharma" in text and "Ramesh Sharma" in text and "42" in text
    assert ("DEPONENT" if lang == "en" else "अभिसाक्षी") in text
    assert ("Oath Commissioner" if lang == "en" else "शपथ आयुक्त") in text
