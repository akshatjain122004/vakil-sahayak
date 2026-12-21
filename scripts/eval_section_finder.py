"""Score the section finder on evals/section_finder/cases.jsonl. PAID: real OpenAI calls, cached and capped.

    uv run python scripts/eval_section_finder.py --subset 10 --max-usd 0.25    # tuning
    uv run python scripts/eval_section_finder.py --record                      # full set, writes app/data/finder_eval.json

Answers are cached in evals/section_finder/.cache.json (git-ignored) by model + prompt version + story, so re-running
an unchanged prompt costs nothing. The run stops before any uncached call once --max-usd has been spent.
Stories are never printed; only case ids, figures and spend.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app.clock import today_ist  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.sections.evaluate import run  # noqa: E402

CASES_FILE = ROOT / "evals" / "section_finder" / "cases.jsonl"
CACHE_FILE = ROOT / "evals" / "section_finder" / ".cache.json"
RECORD_FILE = ROOT / "app" / "data" / "finder_eval.json"


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--subset", type=int, help="score only the first N cases")
    p.add_argument("--max-usd", type=float, default=0.25, help="stop before spending more than this (default 0.25)")
    p.add_argument("--record", action="store_true", help="full set only: write app/data/finder_eval.json")
    args = p.parse_args()
    if args.record and args.subset:
        p.error("--record needs the full set; drop --subset")

    try:
        from app.deps import get_shortlister
        from app.sections.finder import PROMPT_VERSION
    except ImportError:
        print("app/sections/finder.py (Task 23) doesn't exist yet: nothing to score.", file=sys.stderr)
        return 2

    cases = [json.loads(line) for line in CASES_FILE.read_text(encoding="utf-8").splitlines() if line.strip()]
    if args.subset:
        cases = cases[: args.subset]
    settings = get_settings()
    model = settings.openai_model
    s = run(cases, get_shortlister(settings), cache_path=CACHE_FILE, model=model, prompt_version=PROMPT_VERSION,
            max_usd=args.max_usd)

    print(f"model {model}, prompt {PROMPT_VERSION}, {s.n_criminal} criminal + {s.n_civil} civil cases scored")
    print(f"main-section hit rate  {s.main_hit:.0%}   (target 80%)")
    print(f"recall@5               {s.recall5:.0%}   (target 70%)")
    print(f"exact sub-section      {s.exact_sub:.0%}")
    print(f"no-match accuracy      {s.no_match_acc:.0%}   (target 80%)")
    print(f"spent ${s.spent_usd:.4f} this run (cap ${args.max_usd:.2f})")
    print("misses: " + (", ".join(s.misses) or "none"))
    if s.stopped_early:
        print("STOPPED EARLY at the spend cap: the figures cover only the cases above.", file=sys.stderr)

    if args.record:
        if s.stopped_early:
            print("not recording: the run did not cover the full set", file=sys.stderr)
            return 1
        RECORD_FILE.write_text(json.dumps({
            "cases": s.n_criminal + s.n_civil, "main_hit": round(s.main_hit, 3), "recall5": round(s.recall5, 3),
            "no_match_acc": round(s.no_match_acc, 3), "model": model, "prompt_version": PROMPT_VERSION,
            "date": today_ist().isoformat(),
        }, indent=2) + "\n", encoding="utf-8")
        print(f"recorded {RECORD_FILE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
