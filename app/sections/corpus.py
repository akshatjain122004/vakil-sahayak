"""Bare-act corpus: every BNS section and NI Act s.138, read only from app/data/sections.json.

This file is the single source of section numbers and bare text for the finder. A ref the LLM returns is shown
only if normalize_ref() accepts it here; the text shown is always this file's, never the LLM's.
"""
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DATA_FILE = Path(__file__).resolve().parent.parent / "data" / "sections.json"
_REF = re.compile(r"^(BNS|NI)\s*(\d{1,3}[A-Z]?)\s*(?:\((\d{1,2})\))?$")
_ACT_ORDER = {"BNS": 0, "NI": 1}


@dataclass(frozen=True)
class Section:
    act: str
    section: str
    heading: str
    text: str
    subsections: tuple[str, ...]

    @property
    def ref(self) -> str:
        return f"{self.act} {self.section}"


@lru_cache
def _data() -> dict:
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


@lru_cache
def load() -> dict[str, Section]:
    """All sections keyed by section-level ref ("BNS 318"), BNS in numeric order, then NI 138."""
    rows = [
        Section(act=r["act"], section=r["section"], heading=r["heading"], text=r["text"],
                subsections=tuple(r["subsections"]))
        for r in _data()["sections"]
    ]
    rows.sort(key=lambda s: (_ACT_ORDER[s.act], int(re.match(r"\d+", s.section).group())))
    return {s.ref: s for s in rows}


def normalize_ref(ref: str) -> str | None:
    """'bns 318 (4)' → 'BNS 318(4)' if that act, section and sub-section exist; anything else → None."""
    m = _REF.match(re.sub(r"\s+", " ", (ref or "").strip()).upper())
    if not m:
        return None
    act, num, sub = m.groups()
    sec = load().get(f"{act} {num}")
    if sec is None:
        return None
    if sub is None:
        return sec.ref
    return f"{sec.ref}({sub})" if sub in sec.subsections else None


def known(ref: str) -> bool:
    return normalize_ref(ref) is not None


def section_key(ref: str) -> str:
    """'BNS 318(4)' → 'BNS 318'. The input is assumed canonical."""
    return ref.split("(", 1)[0].strip()


def get(ref: str) -> Section | None:
    """The section-level entry for any known ref, sub-section refs included."""
    canon = normalize_ref(ref)
    return load()[section_key(canon)] if canon else None


@lru_cache
def index_text() -> str:
    """One line per section, 'BNS 318 — Cheating': the fixed part of the shortlist prompt."""
    return "\n".join(f"{s.ref} — {s.heading}" for s in load().values())


def sources() -> list[dict]:
    """Where the bare text came from: [{act, title, url, read_on}]."""
    return [dict(s) for s in _data()["source"]]
