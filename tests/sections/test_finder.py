"""Shortlist step: ref cleaning, JSON round trip, and the prompt sent to OpenAI. All fakes, $0."""
from types import SimpleNamespace

import httpx
import openai
import pytest

from app.drafting.llm import LLMUnavailable, TokenUsage
from app.sections.finder import (
    Candidate, RawCandidate, RawShortlist, Shortlister, ShortlistResult, clean_shortlist,
)
from tests.drafting.fakes import FakeShortlister


def raw(*cands, no_match=False, points=("deception",)):
    return RawShortlist(legal_points=list(points), candidates=[RawCandidate(ref=r, reason=why) for r, why in cands],
                        no_match=no_match, civil_hint=False)


class UsageOpenAI:
    """Fake OpenAI client: returns `parsed` with token usage, records kwargs, or raises `exc`."""

    def __init__(self, parsed=None, exc=None, usage=(10_000, 8_000, 500)):
        self.calls, self.parsed, self.exc = [], parsed, exc
        p, c, o = usage
        self.usage = SimpleNamespace(prompt_tokens=p, completion_tokens=o,
                                     prompt_tokens_details=SimpleNamespace(cached_tokens=c))
        self.chat = SimpleNamespace(completions=SimpleNamespace(parse=self._parse))

    def _parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        msg = SimpleNamespace(parsed=self.parsed, refusal=None)
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=self.usage)


def test_clean_canonicalises_and_drops_unknown():
    r = clean_shortlist(raw(("bns 318 (4)", "took money on a false promise"), ("IPC 420", "x"), ("BNS 999", "x"),
                            ("318", "x")))
    assert [c.ref for c in r.candidates] == ["BNS 318(4)"] and r.dropped == 3
    assert r.candidates[0].heading == "Cheating"


def test_clean_accepts_section_word_and_act_suffix():
    r = clean_shortlist(raw(("Section 318(4) BNS", "a"), ("NI 138", "b")))
    assert [c.ref for c in r.candidates] == ["BNS 318(4)", "NI 138"]


def test_clean_dedupes_same_section():
    r = clean_shortlist(raw(("BNS 318(4)", "a"), ("BNS 318", "b"), ("BNS 316(2)", "c")))
    assert [c.ref for c in r.candidates] == ["BNS 318(4)", "BNS 316(2)"]


def test_clean_caps_at_five_and_six_points():
    refs = ["BNS 318", "BNS 316", "BNS 303", "BNS 115", "BNS 351", "BNS 61", "BNS 103"]
    r = clean_shortlist(raw(*[(x, "a") for x in refs], points=[f"p{i}" for i in range(8)]))
    assert [c.ref for c in r.candidates] == refs[:5]
    assert r.legal_points == [f"p{i}" for i in range(6)]


def test_no_match_clears_candidates():
    r = clean_shortlist(raw(("BNS 318", "a"), no_match=True))
    assert r.candidates == [] and r.no_match is True


def test_nothing_valid_left_means_no_match():
    assert clean_shortlist(raw(("IPC 420", "a"))).no_match is True


def test_reason_citations_stripped():
    r = clean_shortlist(raw(("BNS 318", "Deception is clear. As held in Ram vs State, this applies.")))
    assert r.candidates[0].reason == "Deception is clear."


def test_reason_that_is_only_a_citation_keeps_candidate():
    r = clean_shortlist(raw(("BNS 318", "See Ram vs State.")))
    assert [c.ref for c in r.candidates] == ["BNS 318"] and r.candidates[0].reason == ""


def test_json_round_trip():
    r = clean_shortlist(raw(("BNS 318(4)", "took money"), ("NI 138", "cheque bounced")))
    r.usage = TokenUsage(1, 0, 1)
    back = ShortlistResult.from_json(r.to_json())
    assert back.candidates == r.candidates and back.legal_points == r.legal_points
    assert (back.no_match, back.civil_hint, back.dropped, back.usage) == (r.no_match, r.civil_hint, r.dropped, None)


def test_shortlister_sends_index_first_story_last_with_cost_options():
    client = UsageOpenAI(parsed=raw(("BNS 318(4)", "took money on a false promise")))
    story = "He took 2 lakh promising my son a railway job and switched off his phone."
    result = Shortlister(client, "m").shortlist(story, "hi")
    (call,) = client.calls
    system, user = call["messages"][0]["content"], call["messages"][1]["content"]
    assert call["messages"][0]["role"] == "system" and "BNS 318 — Cheating" in system and "NI 138" in system
    assert story not in system
    assert user.endswith(story) and "Hindi" in user
    assert call["reasoning_effort"] == "low" and call["max_completion_tokens"] == 2000
    assert call["response_format"] is RawShortlist and call["model"] == "m"
    assert result.usage == TokenUsage(input=10_000, cached=8_000, output=500)
    assert [c.ref for c in result.candidates] == ["BNS 318(4)"]


def test_shortlister_prompt_is_identical_across_stories():
    client = UsageOpenAI(parsed=raw(("BNS 318", "a")))
    s = Shortlister(client, "m")
    s.shortlist("one", "en")
    s.shortlist("two", "en")
    assert client.calls[0]["messages"][0] == client.calls[1]["messages"][0]


def test_shortlister_api_error_raises_llm_unavailable():
    exc = openai.APIConnectionError(request=httpx.Request("POST", "https://api.openai.com"))
    with pytest.raises(LLMUnavailable):
        Shortlister(UsageOpenAI(exc=exc), "m").shortlist("story", "en")


def test_shortlister_never_logs_story(caplog):
    caplog.set_level("DEBUG")
    Shortlister(UsageOpenAI(parsed=raw(("BNS 318", "a"))), "m").shortlist("SECRET-STORY-TEXT", "en")
    assert "SECRET-STORY-TEXT" not in caplog.text


def test_fake_shortlister():
    canned = ShortlistResult([], [Candidate("BNS 318", "Cheating", "a")], False, False, 0, None)
    fake = FakeShortlister(canned)
    assert fake.shortlist("s", "en") is canned and fake.calls == [("s", "en")]
    with pytest.raises(LLMUnavailable):
        FakeShortlister(error=LLMUnavailable("down")).shortlist("s", "en")


def test_invented_subsection_falls_back_to_section():
    """BNS 318 has sub-sections (1)–(4): a made-up (9) keeps the section, not the guess."""
    r = clean_shortlist(raw(("BNS 318(9)", "took money on a false promise"), ("Section 316 (77) BNS", "kept it")))
    assert [c.ref for c in r.candidates] == ["BNS 318", "BNS 316"] and r.dropped == 0


def test_invented_subsection_of_unknown_section_still_dropped():
    r = clean_shortlist(raw(("BNS 999(1)", "x"), ("BNS 318(4)", "y")))
    assert [c.ref for c in r.candidates] == ["BNS 318(4)"] and r.dropped == 1
