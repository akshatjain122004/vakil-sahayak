"""Fakes for the LLM and STT services, shared by route and service tests."""
from app.stt.sarvam import TranscriptionFailed
from tests.drafting.sample_facts import FACTS, NARRATIVES


class FakeExtractor:
    def __init__(self, drop: tuple[str, ...] = ("drawer_address",)):
        self.drop, self.calls = drop, []

    def extract(self, doc_type, transcript, today):
        self.calls.append((doc_type, transcript, today))
        return FACTS[doc_type].model_copy(update={f: None for f in self.drop})


class FakeWriter:
    def __init__(self, facts_hi: dict | None = None):
        self.calls, self.facts_hi = [], facts_hi or {}

    def write(self, doc_type, lang, facts):
        self.calls.append((doc_type, lang))
        out = dict(NARRATIVES[doc_type])
        if lang == "hi":
            out["_facts"] = dict(self.facts_hi)
        return out


class FakeShortlister:
    def __init__(self, result=None, error: Exception | None = None):
        self.result, self.error, self.calls = result, error, []

    def shortlist(self, story, lang):
        self.calls.append((story, lang))
        if self.error:
            raise self.error
        return self.result


class FakeExplainer:
    def __init__(self, explanation=None, error: Exception | None = None):
        self.explanation, self.error, self.calls = explanation, error, []

    def explain(self, story, ref, lang):
        self.calls.append((story, ref, lang))
        if self.error:
            raise self.error
        return self.explanation


class FakeTranscriber:
    def __init__(self, text="cheque dhai lakh ka bounce hua", error: Exception | None = None):
        self.text, self.error = text, error

    def transcribe(self, data, max_seconds=90):
        if self.error:
            raise self.error
        return self.text


FAILING_TRANSCRIBER = FakeTranscriber(error=TranscriptionFailed("sarvam HTTP 500"))
