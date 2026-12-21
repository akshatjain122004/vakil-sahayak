"""Scoring the section finder against the test set: metrics, response cache, spend cap. All fakes, $0."""
import json
from types import SimpleNamespace

import pytest

from app.drafting.llm import TokenUsage
from app.sections.evaluate import Scores, run, score_case


class ToyShortlister:
    """Answers from a dict story → (refs, no_match); counts calls; each call 'costs' `cost` dollars."""

    def __init__(self, answers: dict, cost: float = 0.01):
        self.answers = answers
        self.cost = cost
        self.calls = 0

    def shortlist(self, story: str, lang: str):
        self.calls += 1
        refs, no_match = self.answers.get(story, ([], True))
        usage = SimpleNamespace(cost_usd=lambda: self.cost)
        return SimpleNamespace(candidates=[SimpleNamespace(ref=r) for r in refs], no_match=no_match, usage=usage)


TOY_CASES = [
    {"id": "c1", "kind": "criminal", "story": "s1", "expected": ["BNS 318(4)"]},
    {"id": "c2", "kind": "criminal", "story": "s2", "expected": ["BNS 103(1)", "BNS 61(2)"]},
    {"id": "v1", "kind": "civil", "story": "s3", "expected": []},
]
TOY_ANSWERS = {
    "s1": (["BNS 318(2)", "BNS 316(2)"], False),   # hit at section level, not exact
    "s2": (["BNS 61(2)", "BNS 115(2)"], False),    # main section 103 missed, 61(2) found exactly
    "s3": ([], True),
}


def _run(tmp_path, cases=TOY_CASES, fake=None, **kw):
    fake = fake or ToyShortlister(TOY_ANSWERS)
    args = {"cache_path": tmp_path / "cache.json", "model": "m", "prompt_version": "v1", "max_usd": 0.25} | kw
    return fake, run(cases, fake, **args)


def test_cost_usd():
    assert TokenUsage(input=10_000, cached=8_000, output=1_000).cost_usd() == pytest.approx(0.0066)


def test_score_section_level_and_exact():
    case = {"kind": "criminal", "expected": ["BNS 318(4)", "BNS 61(2)"]}
    s = score_case(case, ["BNS 318(2)", "BNS 316(2)"], False)
    assert s == {"main_hit": True, "found": 1, "exact": 0, "no_match_ok": None}


def test_score_counts_only_top_five():
    case = {"kind": "criminal", "expected": ["BNS 318(4)"]}
    refs = ["BNS 1", "BNS 2", "BNS 3", "BNS 4", "BNS 5", "BNS 318(4)"]
    assert score_case(case, refs, False)["main_hit"] is False


def test_score_civil():
    assert score_case({"kind": "civil", "expected": []}, [], True)["no_match_ok"] is True
    assert score_case({"kind": "civil", "expected": []}, ["BNS 318"], False)["no_match_ok"] is False


def test_run_metrics_on_toy_set(tmp_path):
    _, s = _run(tmp_path)
    assert isinstance(s, Scores)
    assert s.main_hit == 0.5
    assert s.recall5 == pytest.approx(2 / 3)
    assert s.exact_sub == pytest.approx(1 / 3)
    assert s.no_match_acc == 1.0
    assert (s.n_criminal, s.n_civil) == (2, 1)
    assert s.misses == ["c2"]
    assert s.spent_usd == pytest.approx(0.03)
    assert s.stopped_early is False


def test_cache_hit_makes_no_call(tmp_path):
    fake = ToyShortlister(TOY_ANSWERS)
    _run(tmp_path, fake=fake)
    assert fake.calls == 3
    _, second = _run(tmp_path, fake=fake)
    assert fake.calls == 3
    assert second.spent_usd == 0
    assert second.main_hit == 0.5
    cached = json.loads((tmp_path / "cache.json").read_text())
    assert len(cached) == 3 and all(set(v) == {"refs", "no_match", "cost"} for v in cached.values())


def test_cap_stops_before_overspending(tmp_path):
    cases = [{"id": f"c{i}", "kind": "criminal", "story": f"s{i}", "expected": ["BNS 318"]} for i in range(5)]
    fake, s = _run(tmp_path, cases=cases, max_usd=0.02)
    assert fake.calls == 2
    assert s.stopped_early is True
    assert s.n_criminal == 2
    assert s.spent_usd == pytest.approx(0.02)


def test_cap_still_scores_cached_cases(tmp_path):
    fake = ToyShortlister(TOY_ANSWERS)
    _run(tmp_path, fake=fake)
    _, s = _run(tmp_path, fake=fake, max_usd=0.0)
    assert fake.calls == 3 and s.stopped_early is False and s.n_criminal == 2


def test_prompt_version_change_misses_cache(tmp_path):
    fake = ToyShortlister(TOY_ANSWERS)
    _run(tmp_path, fake=fake)
    _run(tmp_path, fake=fake, prompt_version="v2")
    assert fake.calls == 6


def test_load_eval_reads_file_or_none(tmp_path, monkeypatch):
    import app.sections.evaluate as ev
    monkeypatch.setattr(ev, "EVAL_FILE", tmp_path / "missing.json")
    assert ev.load_eval() is None
    (tmp_path / "e.json").write_text('{"cases": 46, "main_hit": 0.861}')
    monkeypatch.setattr(ev, "EVAL_FILE", tmp_path / "e.json")
    assert ev.load_eval()["cases"] == 46


def test_corpus_index_change_misses_cache(tmp_path, monkeypatch):
    """A rebuilt sections.json changes the prompt's index, so old answers must not be reused."""
    import app.sections.evaluate as ev
    fake = ToyShortlister(TOY_ANSWERS)
    _run(tmp_path, fake=fake)
    monkeypatch.setattr(ev, "index_text", lambda: "BNS 1 — Changed heading")
    _run(tmp_path, fake=fake)
    assert fake.calls == 6
