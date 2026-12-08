"""OpenAI-backed fact extraction and narrative writing.

The LLM never decides legal structure, dates or citations: it extracts facts into a fixed
schema, and writes only the narrative slots a doc type declares. Narrative output is
passed through strip_citations before use.
"""
import re
from datetime import date

import openai
from pydantic import BaseModel, create_model

from app.drafting.doctypes import DOC_TYPES, FIELD_LABELS


class LLMUnavailable(Exception):
    pass


_CITATION = re.compile(
    r"\b(AIR|SCC|SCR|SCALE|Cri\.?\s?L\.?\s?J|All\s?LJ|RLW|RLR|MANU)\b"
    r"|\b\w+\s+(v\.|vs\.?|versus)\s+\w+"
    r"|बनाम",
    re.IGNORECASE,
)
_ABBREV = {"v", "vs", "adv", "dr", "mr", "mrs", "ms", "smt", "shri", "sh", "no", "nos", "sec",
           "ltd", "co", "pvt", "st", "s", "u", "r", "w", "d", "rs", "ch"}
_BOUNDARY = re.compile(r"(?<=[.!?।])\s+")


def _sentences(line: str) -> list[str]:
    out, start = [], 0
    for m in _BOUNDARY.finditer(line):
        before = line[start:m.start()]
        last_word = re.findall(r"([A-Za-z]+)\.$", before)
        if last_word and last_word[0].lower() in _ABBREV:
            continue
        out.append(before)
        start = m.end()
    out.append(line[start:])
    return [s for s in out if s.strip()]


def strip_citations(text: str) -> str:
    lines = []
    for line in text.splitlines():
        kept = [s.strip() for s in _sentences(line) if not _CITATION.search(s)]
        if kept:
            lines.append(" ".join(kept))
    return "\n".join(lines).strip()


def _parse(client, model: str, system: str, user: str, response_format: type[BaseModel]) -> BaseModel:
    try:
        completion = client.chat.completions.parse(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format=response_format,
        )
    except openai.APIError as e:  # timeouts, connection errors, HTTP errors
        raise LLMUnavailable(str(e)) from e
    message = completion.choices[0].message
    if getattr(message, "refusal", None) or message.parsed is None:
        raise LLMUnavailable("model returned no parsed output")
    return message.parsed


_EXTRACT_SYSTEM = """You extract facts for an Indian legal document from an advocate's dictation.
The dictation may be in Hinglish (Hindi-English mix), Hindi (Devanagari) or English.
Rules:
- Fill only facts that are actually stated. Use null for anything not stated. Never invent or guess.
- Convert spoken amounts to an integer number of rupees: "dhai lakh" / "ढाई लाख" / "2.5 lakh" -> 250000.
- Dates as ISO YYYY-MM-DD. Today is {today}. A date spoken without a year is the most recent such date on or before today.
- Write names and addresses in Latin script, as spoken.
- Do not add legal sections, case law or commentary.
Fields: {fields}"""


class FactExtractor:
    def __init__(self, client, model: str):
        self.client, self.model = client, model

    def extract(self, doc_type: str, transcript: str, today: date) -> BaseModel:
        dt = DOC_TYPES[doc_type]
        fields = "; ".join(f"{name} = {FIELD_LABELS.get(name, (name,))[0]}" for name in dt.facts_model.model_fields)
        system = _EXTRACT_SYSTEM.format(today=today.isoformat(), fields=fields)
        user = f"Document type: {dt.label_en}\nDictation:\n{transcript}"
        return _parse(self.client, self.model, system, user, dt.facts_model)


_WRITE_SYSTEM = """You write narrative paragraphs for an Indian district-court {doc_label}, in {language}.
Rules:
- Formal court register.{hindi_note}
- Use ONLY the facts given. Do not invent facts, dates, amounts or names.
- No case law, no citations, no judgments, no section numbers other than those in the facts.
- Plain text, no markdown. Each paragraph in a notice starts with "That" (English) or "यह कि" (Hindi).
- For list slots (statements, grounds) write numbered lines "1. ...", "2. ..." - one point per line.
Slots to write:
{slots}"""

_SLOT_HELP = {
    "liability_paragraph": "one paragraph stating the legally enforceable debt or liability for which the cheque was issued",
    "facts_paragraphs": "one to three paragraphs narrating the transaction and the amount due",
    "statements": "numbered statements of the deponent, in first person",
    "grounds": "numbered grounds for grant of bail",
}


class NarrativeWriter:
    def __init__(self, client, model: str):
        self.client, self.model = client, model

    def write(self, doc_type: str, lang: str, facts: BaseModel) -> dict[str, str]:
        dt = DOC_TYPES[doc_type]
        slots_model = create_model(f"{doc_type}_narratives", **{s: (str, ...) for s in dt.narrative_slots})
        system = _WRITE_SYSTEM.format(
            doc_label=dt.label_en,
            language="Hindi (Devanagari script)" if lang == "hi" else "English",
            hindi_note=" Use standard court Hindi (e.g. परिवादी, अभियुक्त, आहर्ता, निवेदन है कि)." if lang == "hi" else "",
            slots="\n".join(f"- {s}: {_SLOT_HELP.get(s, s)}" for s in dt.narrative_slots),
        )
        user = "Facts (JSON):\n" + facts.model_dump_json(exclude_none=True)
        parsed = _parse(self.client, self.model, system, user, slots_model)
        return {s: strip_citations(getattr(parsed, s)) for s in dt.narrative_slots}
