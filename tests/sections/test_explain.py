"""Explain-fit step: one section's exact text + the story → ingredients met / unclear, questions. Fakes only, $0."""
from types import SimpleNamespace

import httpx
import openai
import pytest

from app.drafting.llm import LLMUnavailable
from app.sections.corpus import get
from app.sections.finder import FitExplainer, FitExplanation, Ingredient, clean_explanation
from tests.drafting.fakes import FakeExplainer
from tests.sections.test_finder import UsageOpenAI


def expl(n_ing=2, asks=("Was a receipt given?",), summary="Cheating may fit."):
    return FitExplanation(
        summary=summary,
        ingredients=[Ingredient(ingredient=f"element {i}", status="met", basis="he took 2 lakh") for i in range(n_ing)],
        ask_client=list(asks),
    )


def _call(client):
    (call,) = client.calls
    return call, call["messages"][0]["content"], call["messages"][1]["content"]


def test_clean_explanation_strips_citations_and_caps():
    e = expl(n_ing=10, asks=["Q1?", "", "Q2?", "Q3?", "Q4?", "Q5?"],
             summary="Deception is shown. As held in Ram vs State, cheating applies.")
    e.ingredients[0] = Ingredient(ingredient="Deception", status="met", basis="He lied. See AIR 1999 SC 123.")
    c = clean_explanation(e)
    assert c.summary == "Deception is shown."
    assert c.ingredients[0].basis == "He lied."
    assert len(c.ingredients) == 8
    assert c.ask_client == ["Q1?", "Q2?", "Q3?", "Q4?"]


def test_explainer_sends_exact_section_text():
    client = UsageOpenAI(parsed=expl())
    story = "He took 2 lakh for a railway job and vanished."
    out = FitExplainer(client, "m").explain(story, "BNS 318(4)", "en")
    call, system, user = _call(client)
    assert get("BNS 318").text in user and "Cheating" in user
    assert user.startswith("Section BNS 318(4): Cheating") and user.endswith(story)
    assert "Language: English" in user and story not in system
    assert call["reasoning_effort"] == "low" and call["max_completion_tokens"] == 2500
    assert call["response_format"] is FitExplanation and call["model"] == "m"
    assert out.summary == "Cheating may fit."


def test_explainer_hindi_language_line():
    client = UsageOpenAI(parsed=expl())
    FitExplainer(client, "m").explain("story", "NI 138", "hi")
    _, _, user = _call(client)
    assert "Language: Hindi" in user


def test_explainer_unknown_ref_raises():
    client = UsageOpenAI(parsed=expl())
    with pytest.raises(KeyError):
        FitExplainer(client, "m").explain("story", "BNS 999", "en")
    assert client.calls == []


def test_explainer_api_error_raises_llm_unavailable():
    exc = openai.APIConnectionError(request=httpx.Request("POST", "https://api.openai.com"))
    with pytest.raises(LLMUnavailable):
        FitExplainer(UsageOpenAI(exc=exc), "m").explain("story", "BNS 318", "en")


def test_explanation_json_round_trip():
    e = expl()
    assert FitExplanation.model_validate_json(e.model_dump_json()) == e


def test_fake_explainer():
    e = expl()
    fake = FakeExplainer(e)
    assert fake.explain("s", "BNS 318", "en") is e and fake.calls == [("s", "BNS 318", "en")]
    with pytest.raises(LLMUnavailable):
        FakeExplainer(error=LLMUnavailable("down")).explain("s", "BNS 318", "en")


def test_explainer_prompt_pins_language_and_ingredients():
    client = UsageOpenAI(parsed=expl())
    FitExplainer(client, "m").explain("Usne paise le liye", "BNS 318", "en")
    _, system, user = _call(client)
    assert "even when the account is in Hinglish or Hindi" in system
    assert "only elements the section text itself states" in system
    assert "the client may be the victim or the accused" in system
    assert "Write every field in English" in user
    assert system.rstrip().endswith("Answer only in English, whatever language the account is in.")


def test_explainer_hindi_system_language():
    client = UsageOpenAI(parsed=expl())
    FitExplainer(client, "m").explain("story", "BNS 318", "hi")
    _, system, _ = _call(client)
    assert system.rstrip().endswith("Answer only in Hindi (Devanagari), whatever language the account is in.")


@pytest.mark.parametrize("make", [lambda: openai.LengthFinishReasonError(completion=SimpleNamespace(usage=None)),
                                  lambda: openai.ContentFilterFinishReasonError()])
def test_finish_reason_errors_become_llm_unavailable(make):
    exc = make()
    """Hitting max_completion_tokens (or a content filter) must show the LLM-down message, not a 500."""
    with pytest.raises(LLMUnavailable):
        FitExplainer(UsageOpenAI(exc=exc), "m").explain("story", "BNS 318", "en")
