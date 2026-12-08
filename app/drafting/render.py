"""Render draft templates to text, and text (with simple markup) to .docx."""
import io
import re
from datetime import date
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel

from app.drafting.amount import amount_in_words, format_inr

REVIEW_LABEL_EN = "Draft — for advocate review"
REVIEW_LABEL_HI = "प्रारूप — अधिवक्ता द्वारा जाँच हेतु"
DEVANAGARI_FONT = "Noto Sans Devanagari"
LATIN_FONT = "Times New Roman"

_TEMPLATES = Path(__file__).resolve().parent.parent / "templates" / "drafts"
_env = Environment(
    loader=FileSystemLoader(_TEMPLATES), undefined=StrictUndefined,
    keep_trailing_newline=False, trim_blocks=True, lstrip_blocks=True,
)


def fmt_date(d: date | None) -> str:
    return d.strftime("%d.%m.%Y") if d else ""


_env.filters["fmt_date"] = fmt_date
_MARKUP = re.compile(r"^\[\[([a-z,]+)\]\]")


def render_draft_text(doc_type: str, lang: str, facts: BaseModel, narratives: dict[str, str],
                      today: date) -> str:
    amount = getattr(facts, "amount", None)
    ctx = {
        "f": facts, "n": narratives, "today": today,
        "amount_inr": format_inr(amount) if amount else "",
        "amount_words": amount_in_words(amount, lang) if amount else "",
    }
    text = _env.get_template(f"{doc_type}/{lang}.txt.j2").render(**ctx)
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def review_label(lang: str) -> str:
    return f"{REVIEW_LABEL_EN} / {REVIEW_LABEL_HI}" if lang == "hi" else REVIEW_LABEL_EN


def _set_fonts(run, lang: str) -> None:
    rpr = run._element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.insert(0, fonts)
    latin = DEVANAGARI_FONT if lang == "hi" else LATIN_FONT
    for attr in ("w:ascii", "w:hAnsi"):
        fonts.set(qn(attr), latin)
    fonts.set(qn("w:cs"), DEVANAGARI_FONT)
    szcs = OxmlElement("w:szCs")
    szcs.set(qn("w:val"), "24")
    rpr.append(szcs)


def render_docx(text: str, lang: str) -> bytes:
    doc = Document()
    sec = doc.sections[0]
    sec.page_width, sec.page_height = Inches(8.27), Inches(11.69)  # A4
    for side in ("left_margin", "right_margin", "top_margin", "bottom_margin"):
        setattr(sec, side, Inches(1))
    doc.styles["Normal"].font.size = Pt(12)

    label = doc.add_paragraph()
    run = label.add_run(review_label(lang))
    run.italic = True
    run.font.color.rgb = RGBColor(0x80, 0x80, 0x80)
    run.font.size = Pt(9)
    _set_fonts(run, lang)

    for line in text.splitlines():
        flags: set[str] = set()
        m = _MARKUP.match(line)
        if m:
            flags = set(m.group(1).split(","))
            line = line[m.end():]
        p = doc.add_paragraph()
        if "center" in flags:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        elif "right" in flags:
            p.alignment = WD_ALIGN_PARAGRAPH.RIGHT
        else:
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.space_after = Pt(4)
        if line:
            r = p.add_run(line)
            r.bold = "bold" in flags
            _set_fonts(r, lang)
            if r.bold:  # Word bolds complex scripts (Devanagari) only via w:bCs
                r._element.get_or_add_rPr().append(OxmlElement("w:bCs"))

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
