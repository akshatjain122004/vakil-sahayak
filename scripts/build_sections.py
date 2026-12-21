"""Build app/data/sections.json from the official BNS PDF (one-off, dev only).

    uv run python scripts/build_sections.py --bns /path/to/a2023-45.pdf

The PDF is India Code's copy of the Bharatiya Nyaya Sanhita, 2023 (Act 45 of 2023). The script:
- reads the "Arrangement of Sections" to learn every section number, chapter title and group heading;
- walks the body, starting a section only when the next expected number (1, 2, ... 358) begins a line;
- drops the watermark, page numbers, chapter/group headings, the single footnote and everything after s.358;
- unwraps the PDF's line breaks into paragraphs, keeping sub-sections, clauses, explanations and illustrations.

NI Act s.138 is copied by hand from India Code's copy of the Negotiable Instruments Act, 1881 (constant below).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pypdf import PdfReader  # noqa: E402

from app.clock import today_ist  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "app" / "data" / "sections.json"
BNS_COUNT = 358

SOURCES = [
    {
        "act": "BNS",
        "title": "The Bharatiya Nyaya Sanhita, 2023 (Act No. 45 of 2023)",
        "url": "https://indiacode.gov.in/server/api/core/bitstreams/8007a80e-259b-429d-9ca4-1a2f474b5000/content",
    },
    {
        "act": "NI",
        "title": "The Negotiable Instruments Act, 1881 (Act No. 26 of 1881), section 138",
        "url": "https://indiacode.gov.in/server/api/core/bitstreams/82bf1927-5e52-4aab-a876-50552c5952cd/content",
    },
]

# India Code's text as amended (Act 66 of 1988, Act 55 of 2002). Footnote markers removed; "thecheque" in the
# PDF is printed with its space restored. "debt of other liability" is the enacted wording and is kept.
NI_138 = {
    "act": "NI",
    "section": "138",
    "heading": "Dishonour of cheque for insufficiency, etc., of funds in the account",
    "text": (
        "Where any cheque drawn by a person on an account maintained by him with a banker for payment of any "
        "amount of money to another person from out of that account for the discharge, in whole or in part, of "
        "any debt or other liability, is returned by the bank unpaid, either because of the amount of money "
        "standing to the credit of that account is insufficient to honour the cheque or that it exceeds the "
        "amount arranged to be paid from that account by an agreement made with that bank, such person shall "
        "be deemed to have committed an offence and shall, without prejudice to any other provision of this "
        "Act, be punished with imprisonment for a term which may be extended to two years’, or with fine "
        "which may extend to twice the amount of the cheque, or with both:\n"
        "Provided that nothing contained in this section shall apply unless—\n"
        "(a) the cheque has been presented to the bank within a period of six months from the date on which "
        "it is drawn or within the period of its validity, whichever is earlier;\n"
        "(b) the payee or the holder in due course of the cheque, as the case may be, makes a demand for the "
        "payment of the said amount of money by giving a notice; in writing, to the drawer of the cheque, "
        "within thirty days of the receipt of information by him from the bank regarding the return of the "
        "cheque as unpaid; and\n"
        "(c) the drawer of such cheque fails to make the payment of the said amount of money to the payee or, "
        "as the case may be, to the holder in due course of the cheque, within fifteen days of the receipt of "
        "the said notice.\n"
        "Explanation.—For the purposes of this section, “debt of other liability” means a legally enforceable "
        "debt or other liability."
    ),
    "subsections": [],
}

WATERMARK = "IndiaCode"
CHAPTER = re.compile(r"^CHAPTER [IVXLC]+$")
TOC_ENTRY = re.compile(r"^(\d{1,3})\.\s+(.*)$")
# A heading ends at the first dash run, optionally preceded by a full stop: "Cheating.—", "Punishments. —", ".––"
HEAD_SEP = re.compile(r"\s*\.?\s*(?:—|––|–)\s*")
# Lines that begin a new paragraph in the bare text.
PARA_START = re.compile(
    r"^(?:\(\d{1,2}\)|\([a-z]{1,2}\)|\([ivxl]+\)|Explanation|Illustration|Exception|Provided|"
    r"(?:First|Second|Third|Fourth|Fifth|Sixth|Seventh|Eighth|Ninth|Tenth)ly|“?[A-Z][a-z]*\.?—)"
)
# "sub-sections (2),\n(3), (4) and (5) of section 310": a line that ends mid-reference continues onto the next.
MID_REFERENCE = re.compile(r"(?:\bsub-sections?|\bclauses?|\bsections?|\)\s*,|\)\s+and|\)\s+or)$")
SUBSECTION = re.compile(r"^\((\d{1,2})\)\s+\S")


def pdf_lines(pdf: Path) -> list[str]:
    """Every text line of the PDF, without the watermark or the page number at the top of each page."""
    lines: list[str] = []
    for page in PdfReader(pdf).pages:
        page_lines = [ln.rstrip() for ln in page.extract_text().splitlines()]
        while page_lines and (not page_lines[0].strip() or page_lines[0].strip().isdigit()):
            page_lines.pop(0)
        lines += [ln for ln in page_lines if ln.strip() and ln.strip() != WATERMARK]
    return lines


def split_toc(lines: list[str]) -> tuple[dict[int, str], set[str], int]:
    """Section headings and heading lines (chapter titles, group headings) from the Arrangement of Sections.

    Returns (headings by number, lines to drop from the body, index where the body starts)."""
    start = next(i for i, ln in enumerate(lines) if ln.strip() == "ARRANGEMENT OF SECTIONS")
    body = next(i for i, ln in enumerate(lines) if ln.strip().startswith("ACT NO. 45 OF 2023"))
    headings: dict[int, str] = {}
    noise: set[str] = set()
    last: int | None = None
    for raw in lines[start + 1 : body]:
        ln = raw.strip()
        if ln.startswith("_") or ln == "SECTIONS" or CHAPTER.match(ln) or ln.startswith("THE BHARATIYA"):
            last = None
            continue
        m = TOC_ENTRY.match(ln)
        if m and int(m.group(1)) == len(headings) + 1:
            last = int(m.group(1))
            headings[last] = m.group(2)
        elif ln.isupper() or ln.startswith(("Of ", "of ")):
            noise.add(ln)
            last = None
        elif last is not None:  # a long heading wrapped onto the next line
            headings[last] += " " + ln
    headings = {n: h.strip().rstrip(".").strip() for n, h in headings.items()}
    return headings, noise, body


def unwrap(lines: list[str]) -> str:
    """Join the PDF's wrapped lines into paragraphs, one paragraph per line."""
    paras: list[str] = []
    prev = ""
    for ln in (x.strip() for x in lines):
        if not paras or (PARA_START.match(ln) and not MID_REFERENCE.search(prev)):
            paras.append(ln)
        elif paras[-1].endswith("-"):
            paras[-1] += ln
        else:
            paras[-1] += " " + ln
        prev = ln
    return "\n".join(re.sub(r"\s{2,}", " ", p) for p in paras)


def subsections(text: str) -> list[str]:
    """Numbered sub-sections in order: (1), (2), ... at the start of a paragraph."""
    found: list[str] = []
    for para in text.splitlines():
        m = SUBSECTION.match(para)
        if m and int(m.group(1)) == len(found) + 1:
            found.append(m.group(1))
    return found


def parse_bns(pdf: Path) -> list[dict]:
    lines = pdf_lines(pdf)
    toc, noise, body_start = split_toc(lines)
    if len(toc) != BNS_COUNT:
        raise SystemExit(f"arrangement of sections lists {len(toc)} sections, expected {BNS_COUNT}")

    body = lines[body_start:]
    end = next(i for i, ln in enumerate(body) if ln.strip() == "STATEMENT OF OBJECTS AND REASONS")
    body = body[:end]

    blocks: dict[int, list[str]] = {}
    current = 0
    in_chapter_title = False
    for raw in body:
        ln = raw.strip()
        if CHAPTER.match(ln):
            in_chapter_title = True
            continue
        nxt = current + 1
        if re.match(rf"^{nxt}\.\s*\S", ln) and nxt <= BNS_COUNT:
            current = nxt
            blocks[current] = [ln]
            in_chapter_title = False
            continue
        if in_chapter_title and ln.isupper():
            continue  # chapter title, possibly over two lines
        in_chapter_title = False
        if ln in noise or current == 0:
            continue
        blocks[current].append(ln)

    if sorted(blocks) != list(range(1, BNS_COUNT + 1)):
        raise SystemExit(f"found {len(blocks)} sections in the body, expected {BNS_COUNT}")

    # The one footnote in the act: s.1(2) "such date1" and its note at the foot of the page.
    blocks[1] = [ln.replace("such date1 as", "such date as") for ln in blocks[1]
                 if not ln.startswith(("1. 1st day of July, 2024", "February, 2024, see Gazette"))]

    sections = []
    for n, block in blocks.items():
        joined = unwrap(block)
        rest = re.sub(rf"^{n}\.\s*(?:—|–)?\s*", "", joined)  # s.255 is printed "255.—Public servant..."
        m = HEAD_SEP.search(rest)
        if not m:
            raise SystemExit(f"section {n}: no heading separator")
        heading = re.sub(r"\s+", " ", rest[: m.start()]).strip().rstrip(".").strip()
        text = rest[m.end():].strip()
        if _norm(heading) != _norm(toc[n]):
            print(f"note: s.{n} heading differs from the arrangement: {heading!r} vs {toc[n]!r}")
        sections.append({"act": "BNS", "section": str(n), "heading": heading, "text": text,
                         "subsections": subsections(text)})
    return sections


def _norm(s: str) -> str:
    return re.sub(r"[\s.,]+", " ", s).strip().lower()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--bns", type=Path, required=True, help="India Code PDF of the BNS, 2023")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()

    read_on = today_ist().isoformat()
    data = {
        "source": [dict(s, read_on=read_on) for s in SOURCES],
        "sections": parse_bns(args.bns) + [NI_138],
    }
    args.out.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {len(data['sections'])} sections to {args.out}")


if __name__ == "__main__":
    main()
