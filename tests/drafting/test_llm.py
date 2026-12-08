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


def test_writer_hindi_prompt():
    stub = StubOpenAI(parsed=lambda cls: cls(liability_paragraph="यह कि चेक ऋण हेतु था।"))
    out = NarrativeWriter(stub, "m").write("s138_notice", "hi", S138)
    assert out["liability_paragraph"] == "यह कि चेक ऋण हेतु था।"
    assert "Hindi" in _prompt_text(stub.calls[0])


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
