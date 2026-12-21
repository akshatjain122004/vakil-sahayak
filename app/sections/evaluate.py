"""Score the section finder's shortlist step against evals/section_finder/cases.jsonl.

Matching is at section level (BNS 318(4) matches an expected BNS 318(2)); an exact sub-section match is a secondary
figure. Every answer is cached by hash(model | prompt version | corpus index | story), so re-scoring an unchanged prompt is free, and
the run stops before an uncached call once the money actually spent reaches max_usd.
"""
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path

from app.sections.corpus import index_text, section_key

TOP_K = 5
EVAL_FILE = Path(__file__).resolve().parent.parent / "data" / "finder_eval.json"


def load_eval() -> dict | None:
    """The recorded full-set figures (scripts/eval_section_finder.py --record), or None if never recorded."""
    try:
        return json.loads(EVAL_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


@dataclass
class Scores:
    main_hit: float
    recall5: float
    exact_sub: float
    no_match_acc: float
    n_criminal: int
    n_civil: int
    spent_usd: float
    stopped_early: bool
    misses: list[str] = field(default_factory=list)


def score_case(case: dict, refs: list[str], no_match: bool) -> dict:
    top = refs[:TOP_K]
    if case["kind"] == "civil":
        return {"main_hit": None, "found": 0, "exact": 0, "no_match_ok": bool(no_match or not top)}
    keys = {section_key(r) for r in top}
    expected = case["expected"]
    return {
        "main_hit": section_key(expected[0]) in keys,
        "found": sum(section_key(e) in keys for e in expected),
        "exact": sum(e in top for e in expected),
        "no_match_ok": None,
    }


def _key(model: str, prompt_version: str, story: str) -> str:
    corpus = hashlib.sha256(index_text().encode("utf-8")).hexdigest()[:16]   # a rebuilt sections.json misses
    return hashlib.sha256(f"{model}|{prompt_version}|{corpus}|{story}".encode("utf-8")).hexdigest()


def _ratio(num: float, den: float) -> float:
    return num / den if den else 0.0


def run(cases, shortlister, *, cache_path: Path, model: str, prompt_version: str, max_usd: float) -> Scores:
    cache = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.exists() else {}
    spent = 0.0
    stopped = False
    crim, civil, misses = [], [], []
    for case in cases:
        key = _key(model, prompt_version, case["story"])
        if key not in cache:
            if spent >= max_usd:
                stopped = True
                break
            result = shortlister.shortlist(case["story"], "en")
            cost = result.usage.cost_usd()
            spent += cost
            cache[key] = {"refs": [c.ref for c in result.candidates], "no_match": bool(result.no_match), "cost": cost}
            cache_path.write_text(json.dumps(cache, indent=1), encoding="utf-8")   # keep what was paid for
        answer = cache[key]
        s = score_case(case, answer["refs"], answer["no_match"])
        if case["kind"] == "civil":
            civil.append(s)
            ok = s["no_match_ok"]
        else:
            crim.append((s, len(case["expected"])))
            ok = s["main_hit"]
        if not ok:
            misses.append(case["id"])
    n_expected = sum(n for _, n in crim)
    return Scores(
        main_hit=_ratio(sum(s["main_hit"] for s, _ in crim), len(crim)),
        recall5=_ratio(sum(s["found"] for s, _ in crim), n_expected),
        exact_sub=_ratio(sum(s["exact"] for s, _ in crim), n_expected),
        no_match_acc=_ratio(sum(s["no_match_ok"] for s in civil), len(civil)),
        n_criminal=len(crim),
        n_civil=len(civil),
        spent_usd=spent,
        stopped_early=stopped,
        misses=misses,
    )
