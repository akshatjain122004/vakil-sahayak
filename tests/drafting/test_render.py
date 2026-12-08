import io
from datetime import date

import docx
import pytest
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from jinja2 import UndefinedError

from app.drafting.render import REVIEW_LABEL_EN, render_docx, render_draft_text
from tests.drafting.sample_facts import NARRATIVES, S138

TODAY = date(2026, 12, 9)


def test_s138_english_text():
    text = render_draft_text("s138_notice", "en", S138, NARRATIVES["s138_notice"], TODAY)
    for s in ["₹2,50,000", "Two Lakh Fifty Thousand Rupees Only", "01.11.2026", "Section 138",
              "NARRATIVE-LIABILITY", "Mahesh Kumar", "004512", "15.11.2026", "09.12.2026"]:
        assert s in text, s
    assert "v." not in text.replace("Adv.", "")


def test_s138_hindi_text():
    text = render_draft_text("s138_notice", "hi", S138, NARRATIVES["s138_notice"], TODAY)
    assert "दो लाख पचास हज़ार रुपये मात्र" in text
    assert "धारा 138" in text
    assert "NARRATIVE-LIABILITY" in text


def test_missing_narrative_raises():
    with pytest.raises(UndefinedError):
        render_draft_text("s138_notice", "en", S138, {}, TODAY)


def _open(data: bytes):
    return docx.Document(io.BytesIO(data))


def test_docx_label_alignment_and_font():
    text = render_draft_text("s138_notice", "hi", S138, NARRATIVES["s138_notice"], TODAY)
    d = _open(render_docx(text, "hi"))
    assert REVIEW_LABEL_EN in d.paragraphs[0].text
    assert any(p.alignment == WD_ALIGN_PARAGRAPH.CENTER for p in d.paragraphs)
    fonts = [r._element.rPr.rFonts.get(qn("w:cs")) for p in d.paragraphs for r in p.runs
             if r._element.rPr is not None and r._element.rPr.rFonts is not None]
    assert "Noto Sans Devanagari" in fonts


def test_docx_markup_prefix_removed_and_bold():
    d = _open(render_docx("[[center,bold]]LEGAL NOTICE\n\nBody line", "en"))
    heading = next(p for p in d.paragraphs if p.text == "LEGAL NOTICE")
    assert heading.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert all(r.bold for r in heading.runs)
    assert not any("[[" in p.text for p in d.paragraphs)


def test_docx_bold_applies_to_devanagari():
    d = _open(render_docx("[[center,bold]]शपथ पत्र", "hi"))
    run = next(p for p in d.paragraphs if p.text == "शपथ पत्र").runs[0]
    assert run._element.rPr.find(qn("w:bCs")) is not None
