"""OpenAI-backed fact extraction and narrative writing.

The LLM never decides legal structure, dates or citations: it extracts facts into a fixed
schema, and writes only the narrative slots a doc type declares. Narrative output is
passed through strip_citations before use.
"""
import json
import re
from dataclasses import dataclass
from datetime import date

import openai
from pydantic import BaseModel, create_model

from app.drafting.amount import amount_in_words, format_inr
from app.drafting.doctypes import DOC_TYPES, FIELD_LABELS


class LLMUnavailable(Exception):
    pass


# gpt-5.4-mini list prices, US$ per token
PRICE_INPUT = 0.75e-6
PRICE_CACHED = 0.075e-6
PRICE_OUTPUT = 4.50e-6


@dataclass(frozen=True)
class TokenUsage:
    """Tokens one call used. `input` includes `cached` (OpenAI's prompt_tokens / cached_tokens)."""
    input: int
    cached: int
    output: int

    def cost_usd(self) -> float:
        return (self.input - self.cached) * PRICE_INPUT + self.cached * PRICE_CACHED + self.output * PRICE_OUTPUT


_CITATION = re.compile(
    # law reports and party-vs-party names
    r"\b(AIR|SCC|SCR|SCALE|Cri?\.?\s?L\.?\s?J|All\s?LJ|RLW|RLR|MANU|ILR|JT|DLT|RCR|MPLJ)\b"
    r"|\b\w+\s+(v\.|vs\.?|versus)\s+\w+"
    r"|बनाम"
    # appeals to higher courts or precedent ("this Hon'ble Court" and "held in custody" stay)
    r"|\b(Supreme|High|Apex)\s+Court\b|\bprecedents?\b|\blaid\s+down\b|\bheld\s+that\b|\brulings?\b"
    r"|(?-i:(?!(?:Applicant|Accused|Complainant|Petitioner|Respondent|Prosecution|Deponent|Client|Defence)\b)"
    r"[A-Z][a-z]+(?:\s+[A-Z][a-z]+)*['’]s\s+case\b)"  # "Arnesh Kumar's case", not "the Applicant's case"
    r"|सर्वोच्च\s+न्यायालय|उच्च\s+न्यायालय|उच्चतम\s+न्यायालय|न्याय\s?दृष्टांत|विधि\s?व्यवस्था"
    r"|प्रतिपादित|अभिनिर्धारित|नज़ीर|नजीर",
    re.IGNORECASE,
)
_ABBREV = {"v", "vs", "adv", "dr", "mr", "mrs", "ms", "smt", "shri", "sh", "no", "nos", "sec",
           "ltd", "co", "pvt", "st", "s", "u", "r", "w", "d", "rs", "ch", "l", "j", "cr", "cri"}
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


_VS = re.compile(r"(\w+)\s+(?:v\.|vs\.?|versus)\s+(\w+)", re.IGNORECASE)
PARTY_FIELDS = ("complainant_name", "drawer_name", "sender_name", "recipient_name", "deponent_name",
                "relation_name", "accused_name")   # people in this matter, never bank, court or advocate


def party_names(facts: BaseModel) -> tuple[str, ...]:
    return tuple(v for f in PARTY_FIELDS if isinstance(v := getattr(facts, f, None), str) and v.strip())


def _is_citation(sentence: str, party_words: set[str]) -> bool:
    """A sentence cites case law, unless its only 'X vs Y' is this matter's own parties (or State vs a party)."""
    def own(m: re.Match) -> str:
        left, right = m.group(1).lower(), m.group(2).lower()
        return "" if left in party_words and right in party_words else m.group(0)
    return bool(_CITATION.search(_VS.sub(own, sentence) if party_words else sentence))


def strip_citations(text: str, parties: tuple[str, ...] | list[str] = ()) -> str:
    """Drop every sentence that cites case law. `parties`: this draft's own party names, which may appear as
    'X vs Y' (the matter's own title); law reports, courts and precedent words are still dropped."""
    words = {w.lower() for p in parties for w in re.findall(r"\w+", p) if len(w) > 1}
    party_words = words | {"state"} if words else set()
    lines = []
    for line in text.splitlines():
        kept = [s.strip() for s in _sentences(line) if not _is_citation(s, party_words)]
        if kept:
            lines.append(" ".join(kept))
    return "\n".join(lines).strip()


def _usage(completion) -> TokenUsage:
    u = getattr(completion, "usage", None)
    if u is None:
        return TokenUsage(0, 0, 0)
    details = getattr(u, "prompt_tokens_details", None)
    return TokenUsage(input=u.prompt_tokens or 0, cached=(getattr(details, "cached_tokens", 0) or 0),
                      output=u.completion_tokens or 0)


def parse_with_usage(client, model: str, system: str, user: str, response_format: type[BaseModel],
                     **opts) -> tuple[BaseModel, TokenUsage]:
    """One structured-output call; `opts` (reasoning_effort, max_completion_tokens) go straight to the API."""
    try:
        completion = client.chat.completions.parse(
            model=model,
            messages=[{"role": "system", "content": system}, {"role": "user", "content": user}],
            response_format=response_format,
            **opts,
        )
    except openai.APIError as e:  # timeouts, connection errors, HTTP errors
        raise LLMUnavailable(str(e)) from e
    except (openai.LengthFinishReasonError, openai.ContentFilterFinishReasonError) as e:
        raise LLMUnavailable(type(e).__name__) from e   # hit max_completion_tokens, or filtered
    message = completion.choices[0].message
    if getattr(message, "refusal", None) or message.parsed is None:
        raise LLMUnavailable("model returned no parsed output")
    return message.parsed, _usage(completion)


def _parse(client, model: str, system: str, user: str, response_format: type[BaseModel]) -> BaseModel:
    return parse_with_usage(client, model, system, user, response_format)[0]


_EXTRACT_SYSTEM = """You extract facts for an Indian legal document from an advocate's dictation.
The dictation may be in Hinglish (Hindi-English mix), Hindi (Devanagari) or English.
Rules:
- Fill only facts that are actually stated. Use null for anything not stated. Never invent or guess.
- Convert spoken amounts to an integer number of rupees: "dhai lakh" / "ढाई लाख" / "2.5 lakh" -> 250000.
- Dates as ISO YYYY-MM-DD. Today is {today}. A date spoken without a year is the most recent such date on or before today.
- Write names and addresses in Latin script, as spoken.
- Numbers inside addresses and identifiers are written in digits, even when spoken as words in English or Hindi:
  "Forty Five, Sector Eleven, Hiran Magri" -> "45, Sector 11, Hiran Magri"; "paintalis number" -> "45".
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
- Voice: {voice}
- Use ONLY the facts given. Do not invent facts, dates, amounts or names.
- The document template already states the dates, amounts and numbers. Avoid repeating them; if you must,
  copy them exactly as given (e.g. dates as DD.MM.YYYY, amounts as ₹2,50,000).
- No case law, no citations, no judgments, no section numbers other than those in the facts.
- Plain text, no markdown. Each paragraph in a notice starts with "That" (English) or "यह कि" (Hindi).
- For list slots (statements, grounds) write numbered lines "1. ...", "2. ..." - one point per line.
Slots to write:
{slots}{facts_hi_rule}"""

_FACTS_HI_RULE = """
Also fill facts_hi: each given text fact rendered in Devanagari for the Hindi document.
- Names and place names: transliterate (Suresh Jain -> सुरेश जैन, Hiran Magri -> हिरण मगरी). Keep spellings faithful.
- Titles: translate, don't transliterate (Adv. -> अधिवक्ता, Shri -> श्री, Smt. -> श्रीमती, Dr. -> डॉ.).
- Common terms: standard Hindi (State Bank of India -> स्टेट बैंक ऑफ इंडिया, Funds Insufficient -> अपर्याप्त निधि).
- Keep every number exactly as given, in the same digits (house numbers, sectors, years).
- Do not add, drop or change any information. Use null for facts that were not given."""

_SLOT_HELP = {
    "liability_paragraph": "one paragraph stating the legally enforceable debt or liability for which the cheque was issued",
    "facts_paragraphs": "one to three paragraphs narrating the transaction and the amount due",
    "statements": "numbered statements of the deponent, in first person",
    "grounds": "numbered grounds for grant of bail",
}

_NOTICE_VOICE = ("the advocate writes to the recipient. Address the recipient as \"you\" (Hindi: आप) and the client "
                 "as \"my client\" (Hindi: मेरे पक्षकार). No case is filed yet: never call anyone \"complainant\" or "
                 "\"accused\" (परिवादी / अभियुक्त).")
_VOICE = {
    "s138_notice": _NOTICE_VOICE,
    "legal_notice": _NOTICE_VOICE,
    "affidavit": "first person, as the deponent (Hindi: मैं, अभिसाक्षी).",
    "bail_application": "the advocate for the applicant; refer to the accused as \"the applicant\" (Hindi: प्रार्थी).",
}

# Free-text facts that get a Devanagari rendering for Hindi drafts. Identifiers stay exactly as typed.
_KEEP_AS_TYPED = {"cheque_number", "fir_number", "client_phone", "sections", "bail_kind"}
_DIGITS = re.compile(r"[0-9०-९]+")
_DEVANAGARI_DIGITS = str.maketrans("०१२३४५६७८९", "0123456789")


def localizable_fields(doc_type: str) -> list[str]:
    model = DOC_TYPES[doc_type].facts_model
    return [n for n, f in model.model_fields.items() if f.annotation == (str | None) and n not in _KEEP_AS_TYPED]


def _same_digits(a: str, b: str) -> bool:
    return [d.translate(_DEVANAGARI_DIGITS) for d in _DIGITS.findall(a)] == \
           [d.translate(_DEVANAGARI_DIGITS) for d in _DIGITS.findall(b)]


def _display_facts(facts: BaseModel, lang: str) -> dict:
    """Facts as the document shows them: dates DD.MM.YYYY, amounts in figures and in words of the draft's language
    (the writer copies amounts exactly, so English words would end up inside a Hindi draft)."""
    out = {}
    for name, value in facts.model_dump(exclude_none=True).items():
        if isinstance(value, date):
            value = value.strftime("%d.%m.%Y")
        elif name == "amount":
            value = f"{format_inr(value)} ({amount_in_words(value, lang)})"
        out[name] = value
    return out


EMPTY_SLOT = {"en": "[To be completed by the advocate]", "hi": "[अधिवक्ता द्वारा भरा जाए]"}   # filter emptied it


class NarrativeWriter:
    def __init__(self, client, model: str):
        self.client, self.model = client, model

    def write(self, doc_type: str, lang: str, facts: BaseModel) -> dict:
        """Narrative slots (citations stripped). For Hindi, also "_facts": Devanagari text facts."""
        dt = DOC_TYPES[doc_type]
        fields = {s: (str, ...) for s in dt.narrative_slots}
        hindi = lang == "hi"
        if hindi:
            facts_hi = create_model(f"{doc_type}_facts_hi",
                                    **{n: (str | None, ...) for n in localizable_fields(doc_type)})
            fields["facts_hi"] = (facts_hi, ...)
        slots_model = create_model(f"{doc_type}_narratives_{lang}", **fields)
        system = _WRITE_SYSTEM.format(
            doc_label=dt.label_en,
            language="Hindi (Devanagari script)" if hindi else "English",
            hindi_note=" Use standard formal court Hindi (निवेदन है कि, विधिक रूप से प्रवर्तनीय)." if hindi else "",
            voice=_VOICE.get(doc_type, ""),
            slots="\n".join(f"- {s}: {_SLOT_HELP.get(s, s)}" for s in dt.narrative_slots),
            facts_hi_rule=_FACTS_HI_RULE if hindi else "",
        )
        user = "Facts (JSON):\n" + json.dumps(_display_facts(facts, lang), ensure_ascii=False)
        parsed = _parse(self.client, self.model, system, user, slots_model)
        parties = party_names(facts)
        out: dict = {s: strip_citations(getattr(parsed, s), parties) or EMPTY_SLOT[lang] for s in dt.narrative_slots}
        amount = getattr(facts, "amount", None)
        if hindi and amount:  # English amount words must never stay inside a Hindi draft
            en_words, hi_words = amount_in_words(amount, "en"), amount_in_words(amount, "hi")
            out = {s: re.sub(re.escape(en_words), hi_words, text, flags=re.IGNORECASE) for s, text in out.items()}
        if hindi:
            out["_facts"] = {}
            for name, value in parsed.facts_hi.model_dump().items():
                source = getattr(facts, name)
                if (value and value.strip() and source and _same_digits(source, value)
                        and strip_citations(value, parties) == value.strip()):
                    out["_facts"][name] = value.strip()
        return out
