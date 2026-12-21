"""Section finder. Shortlist: the client's story → up to 5 BNS / NI 138 sections that may apply.
Explain fit: one section's exact bare text + the story → ingredients met / unclear / not met, questions to ask.

The whole BNS heading index goes into a fixed system prompt (served from OpenAI's prompt cache); the story goes last.
Whatever the model returns is cleaned here: a ref is kept only if the corpus knows it, headings come from the corpus,
reasons pass strip_citations. The story is never logged.
"""
import json
import logging
import re
from dataclasses import asdict, dataclass
from typing import Literal

from pydantic import BaseModel

from app.drafting.llm import TokenUsage, parse_with_usage, strip_citations
from app.sections import corpus

log = logging.getLogger(__name__)

PROMPT_VERSION = "s1"   # bump on every prompt change: the eval cache keys on it
MAX_CANDIDATES = 5
MAX_POINTS = 6


class RawCandidate(BaseModel):
    ref: str
    reason: str


class RawShortlist(BaseModel):
    legal_points: list[str]
    candidates: list[RawCandidate]
    no_match: bool
    civil_hint: bool


@dataclass(frozen=True)
class Candidate:
    ref: str
    heading: str
    reason: str


@dataclass
class ShortlistResult:
    legal_points: list[str]
    candidates: list[Candidate]
    no_match: bool
    civil_hint: bool
    dropped: int
    usage: TokenUsage | None = None

    def to_json(self) -> str:
        d = asdict(self)
        d.pop("usage")
        return json.dumps(d, ensure_ascii=False)

    @classmethod
    def from_json(cls, s: str) -> "ShortlistResult":
        d = json.loads(s)
        return cls(legal_points=d["legal_points"], candidates=[Candidate(**c) for c in d["candidates"]],
                   no_match=d["no_match"], civil_hint=d["civil_hint"], dropped=d["dropped"], usage=None)


_SECTION_WORD = re.compile(r"\b(?:section|sec\.?|u/s\.?|s\.)\s*", re.IGNORECASE)
_ACT_LAST = re.compile(r"^\s*(\d{1,3}[A-Z]?\s*(?:\(\s*\d{1,2}\s*\))?)\s*,?\s*(?:of\s+(?:the\s+)?)?(BNS|NI)\b",
                       re.IGNORECASE)
_NI_ACT = re.compile(r"\bNI\s+Act\b", re.IGNORECASE)


def _canon(ref: str) -> str | None:
    """'Section 318(4) BNS' / 'NI Act 138' / 'bns 318 (4)' → canonical ref the corpus knows, else None.
    An unknown sub-section of a known section falls back to the section ('BNS 318(9)' → 'BNS 318')."""
    s = _NI_ACT.sub("NI", _SECTION_WORD.sub("", ref or "")).strip()
    m = _ACT_LAST.match(s)
    if m:
        s = f"{m.group(2)} {m.group(1)}"
    canon = corpus.normalize_ref(s)
    if canon is None and "(" in s:   # a made-up sub-section ("BNS 318(9)"): keep the real section, drop the guess
        canon = corpus.normalize_ref(s.split("(", 1)[0])
    return canon


def clean_shortlist(raw: RawShortlist) -> ShortlistResult:
    candidates: list[Candidate] = []
    seen: set[str] = set()
    dropped = 0
    for rc in raw.candidates:
        ref = _canon(rc.ref)
        if ref is None:
            dropped += 1
            continue
        key = corpus.section_key(ref)
        if key in seen:
            continue
        seen.add(key)
        if len(candidates) < MAX_CANDIDATES:
            candidates.append(Candidate(ref=ref, heading=corpus.get(ref).heading, reason=strip_citations(rc.reason)))
    points = [p for p in (strip_citations(x) for x in raw.legal_points) if p][:MAX_POINTS]
    no_match = raw.no_match or not candidates
    return ShortlistResult(legal_points=points, candidates=[] if no_match else candidates, no_match=no_match,
                           civil_hint=raw.civil_hint, dropped=dropped)


_SYSTEM = """You help an Indian district-court advocate at a first meeting with a client. From the client's account,
pick the sections of the list below that the facts may fall under.
Rules:
- Pick ONLY from the list below (Bharatiya Nyaya Sanhita, 2023 and Negotiable Instruments Act s.138). Never name a
  section that is not in the list, and never IPC sections.
- Write each ref exactly like the list: "BNS 318" or "NI 138". Add a sub-section, e.g. "BNS 318(4)", only when the
  facts clearly settle it.
- Up to 5 candidates, the most specific and most likely first. Pick the offences the facts describe, not general
  provisions such as definitions, punishment scales or common intention.
- reason: one plain line tying a fact in the account to the section. No case law, no judgments, no citations.
- legal_points: up to 6 short legal issues the account raises.
- no_match: true when the facts disclose no offence in the list; then give no candidates.
- civil_hint: true when it reads as a civil dispute (money owed, contract, property, family) rather than a crime.
- The account may be in Hinglish, Hindi or English. Write reasons and legal_points in the language asked for.

List of sections:
"""


class Shortlister:
    def __init__(self, client, model: str):
        self.client, self.model = client, model
        self._system = _SYSTEM + corpus.index_text()

    def shortlist(self, story: str, lang: str) -> ShortlistResult:
        language = "Hindi" if lang == "hi" else "English"
        user = f"Language for reasons: {language}\nClient's account:\n{story}"
        raw, usage = parse_with_usage(self.client, self.model, self._system, user, RawShortlist,
                                      reasoning_effort="low", max_completion_tokens=2000)
        result = clean_shortlist(raw)
        result.usage = usage
        log.info("shortlist: %d candidates, %d dropped, no_match=%s", len(result.candidates), result.dropped,
                 result.no_match)
        return result


MAX_INGREDIENTS = 8
MAX_QUESTIONS = 4


class Ingredient(BaseModel):
    ingredient: str
    status: Literal["met", "unclear", "not_met"]
    basis: str


class FitExplanation(BaseModel):
    summary: str
    ingredients: list[Ingredient]
    ask_client: list[str]


def clean_explanation(e: FitExplanation) -> FitExplanation:
    ingredients = [Ingredient(ingredient=strip_citations(i.ingredient), status=i.status, basis=strip_citations(i.basis))
                   for i in e.ingredients][:MAX_INGREDIENTS]
    asks = [q for q in (strip_citations(x) for x in e.ask_client) if q][:MAX_QUESTIONS]
    return FitExplanation(summary=strip_citations(e.summary), ingredients=ingredients, ask_client=asks)


_EXPLAIN_SYSTEM = """You help an Indian district-court advocate at a first meeting with a client. You are given one
section's exact bare-act text and the client's account. Explain, neutrally, how far the facts fit that section.
Rules:
- The account is the client's own; the client may be the victim or the accused. Test each element against the person
  the account says did the act, not automatically against the client.
- Use ONLY the given section text and the facts in the account. Do not add facts or assume anything not stated.
- ingredients: one entry per element of the offence as the section text defines it,
  and only elements the section text itself states. Who did what, proof and evidence are not ingredients: put those in ask_client. List an
  exception or explanation only when the facts raise it.
  - status "met" only when a stated fact supports it; quote or closely paraphrase that fact in basis.
  - status "unclear" when the account is silent or vague on it; say in basis what is missing.
  - status "not_met" when a stated fact goes against it; give that fact in basis.
- ask_client: 2 to 4 short questions that would settle the unclear elements.
- summary: one or two plain sentences on how well the section fits.
- No case law, no judgments, no citations, no other sections or acts.
- Plain language. Write every field (summary, ingredients, basis, questions) in the language asked for,
  even when the account is in Hinglish or Hindi. In Hindi use Devanagari and common Hindi words, not English legal terms."""


_ANSWER_IN = {False: "Answer only in English, whatever language the account is in.",
              True: "Answer only in Hindi (Devanagari), whatever language the account is in."}


class FitExplainer:
    def __init__(self, client, model: str):
        self.client, self.model = client, model

    def explain(self, story: str, ref: str, lang: str) -> FitExplanation:
        canon = _canon(ref)
        if canon is None:
            raise KeyError(ref)
        section = corpus.get(canon)
        language = "Hindi" if lang == "hi" else "English"
        system = _EXPLAIN_SYSTEM + "\n" + _ANSWER_IN[lang == "hi"]
        user = (f"Section {canon}: {section.heading}\n{section.text}\n\n"
                f"Language: {language}. Write every field in {language}.\nClient's account:\n{story}")
        raw, usage = parse_with_usage(self.client, self.model, system, user, FitExplanation,
                                      reasoning_effort="low", max_completion_tokens=2500)
        out = clean_explanation(raw)
        log.info("explain %s: %d ingredients, %d questions, $%.5f", canon, len(out.ingredients), len(out.ask_client),
                 usage.cost_usd())
        return out
