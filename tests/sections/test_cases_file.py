import json
import re
from collections import Counter
from pathlib import Path

from app.sections.corpus import normalize_ref

CASES_FILE = Path(__file__).resolve().parents[2] / "evals" / "section_finder" / "cases.jsonl"
CASES = [json.loads(line) for line in CASES_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]


def test_size_and_mix():
    kinds = Counter(c["kind"] for c in CASES)
    assert 45 <= len(CASES) <= 60 and kinds["criminal"] >= 36 and kinds["civil"] >= 8
    assert len({c["id"] for c in CASES}) == len(CASES)
    assert {c["lang"] for c in CASES} == {"hinglish", "hi", "en"}


def test_labels_are_known_canonical_refs():
    for c in CASES:
        if c["kind"] == "civil":
            assert c["expected"] == []
        else:
            assert c["expected"] and all(normalize_ref(r) == r for r in c["expected"]), c["id"]


def test_sources_are_judgments():
    for c in CASES:
        assert c["source"]["url"].startswith("https://indiankanoon.org/doc/") and 1950 <= c["source"]["year"] <= 2026


def test_stories_read_like_a_client_not_a_judgment():
    leak = re.compile(r"\b(IPC|BNS|BNSS|CrPC|section|u/s|sec\.)\b|धारा|अधिनियम", re.I)
    for c in CASES:
        assert 80 <= len(c["story"]) <= 1500 and not leak.search(c["story"]), c["id"]
