# Section Finder (v2.0) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An advocate describes a client's problem and gets up to 5 suggested BNS / NI Act 138 sections, each with
exact bare-act text and an on-demand "explain fit", tested on about 50 cases from real judgments, for under $1 of
testing spend.

**Architecture:** The bare acts become a committed JSON file read by `app/sections/corpus.py`. A `Shortlister` sends
the whole BNS heading index (cached prompt prefix) plus the story to gpt-5.4-mini and keeps only refs the corpus knows.
A `FitExplainer` explains one section from its exact text. `/sections` pages store each query in `FinderQuery` so
nothing is paid for twice. `app/sections/evaluate.py` scores the shortlister against the test set, with a response
cache and a dollar cap.

**Tech Stack:** Python 3.12, FastAPI, SQLModel, Jinja2 + htmx (self-hosted), OpenAI structured outputs
(`gpt-5.4-mini`), pytest. Dev-only: a PDF text library (implementer's choice, e.g. `pypdf`).

**Spec:** `docs/superpowers/specs/2026-12-19-section-finder-design.md` (v2.0, the authority). v1 spec and plan
still govern everything v2.0 doesn't change.

## Global Constraints

- Branch `feat/v2-section-finder`. Each task ends per `BUILD_PLAN.md` "Definition of done": TDD, full suite green
  (`uv run pytest -q`), `BUILD_PLAN.md` + `CLAUDE.md` updated in the same commit, commit message ending with
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`, push.
- Refs are written `BNS 318`, `BNS 318(4)` or `NI 138` everywhere (prompts, storage, test set, page).
- Laws in v2.0: all BNS sections + NI Act 1881 section 138 only.
- A section is shown only if `corpus.known()` accepts it; bare text only from `app/data/sections.json`.
- Every LLM reason/explanation passes `strip_citations` (`app/drafting/llm.py`). No case law.
- Page always shows "Suggestions — verify against the bare act" / "सुझाव — मूल अधिनियम से जाँच लें" and
  "Suggestion — not legal advice" / "सुझाव — विधिक सलाह नहीं".
- Nothing from the finder flows into a draft. The story is never logged.
- Each paid call goes through `consume_quota` (`llm`; dictation `stt`). Story max **4,000** characters.
- Cost: `reasoning_effort="low"` on both calls; `max_completion_tokens` caps (shortlist 2,000, explain 2,500);
  fixed prompt text first, story last; explanations only on request. Price constants: input $0.75 / 1M,
  cached input $0.075 / 1M, output $4.50 / 1M.
- **All unit and route tests use fakes ($0).** Real API only in the steps marked PAID, always with `--max-usd`.
  Total v2.0 testing target: under $1.
- UI: v1 design system (rows with rules, no cards for lists, no all-caps, no "·"-joined meta strings); bilingual via
  `t()` / `tt()`; new workspaces default to English, so Hindi tests set the language first.

## Review Focus

1. **The LLM returns refs in odd forms** ("Section 318(4) BNS", "318", "IPC 420", "BNS 999"): canonicalise what the
   corpus knows, drop the rest, never render an unknown number. Pinned in Task 23 (`test_clean_*`).
2. **The same section twice** (`BNS 318` and `BNS 318(4)`): keep the first, one row per section. Task 23.
3. **`no_match` true but candidates returned:** treat as no match, show no candidates. Task 23.
4. **A forged explain request** for a ref not in that query's shortlist, or another workspace's query: 404, nothing
   charged. Task 25.
5. **Clicking "Explain fit" again, or the LLM failing mid-explain:** the second click is served from cache with no
   charge; a failure shows the LLM-down message and caches nothing. Task 25.

---

### Task 20: Bare-act corpus

**Files:**
- Create: `scripts/build_sections.py`, `app/data/sections.json`, `app/sections/__init__.py`, `app/sections/corpus.py`
- Modify: `pyproject.toml` (dev group: PDF library)
- Test: `tests/sections/__init__.py`, `tests/sections/test_corpus.py`

**Interfaces:**
- Produces:
  - `Section` (frozen dataclass): `act: str`, `section: str`, `heading: str`, `text: str`, `subsections: tuple[str, ...]`
    (numeric strings, e.g. `("1","2","3","4")`); property `ref -> str` (`"BNS 318"`).
  - `load() -> dict[str, Section]` keyed by section-level ref (`lru_cache`).
  - `normalize_ref(ref: str) -> str | None`: canonical `"BNS 318(4)"` / `"NI 138"` if the act, section and (if
    given) sub-section exist; else `None`. Accepts case/space variants (`"bns 318 (4)"`, `"BNS  318"`); rejects
    anything else (`"IPC 420"`, `"318"`, `"BNS 318(9)"`, `"BNS 2(1)(a)"`).
  - `known(ref: str) -> bool` (= `normalize_ref(ref) is not None`).
  - `section_key(ref: str) -> str`: `"BNS 318(4)"` → `"BNS 318"` (input assumed canonical).
  - `get(ref: str) -> Section | None`: section-level entry for any known ref.
  - `index_text() -> str`: one line per section, `"BNS 318 — Cheating"`, BNS in order then `NI 138`.
  - `sources() -> list[dict]`: `[{act, title, url, read_on}]` from the JSON's `source` block.
- JSON shape: `{"source": [...], "sections": [{"act","section","heading","text","subsections"}]}`.

- [ ] **Step 1: Get the bare acts.** Download the BNS 2023 (Act 45 of 2023) PDF from India Code
  (https://www.indiacode.nic.in); if it can't be fetched, use the Gazette (egazette.gov.in) or Legislative
  Department copy. Keep the PDF outside the repo (scratchpad). Copy NI Act s.138 text and heading from India Code by hand.

- [ ] **Step 2: Write the failing tests** in `tests/sections/test_corpus.py`:

```python
def test_all_bns_sections_and_ni_138():
    s = load()
    assert sum(1 for k in s if k.startswith("BNS ")) == 358
    assert "NI 138" in s and len(s) == 359
    assert all(sec.heading.strip() and sec.text.strip() for sec in s.values())

@pytest.mark.parametrize("ref,heading", [
    ("BNS 318", "Cheating"), ("BNS 303", "Theft"), ("BNS 115", "Voluntarily causing hurt"),
    ("BNS 351", "Criminal intimidation"), ("BNS 316", "Criminal breach of trust"),
    ("BNS 64", "Punishment for rape"), ("BNS 329", "Criminal trespass and house-trespass"),
    ("BNS 85", "Husband or relative of husband of a woman subjecting her to cruelty"),
    ("BNS 74", "Assault or use of criminal force to woman with intent to outrage her modesty"),
    ("NI 138", "Dishonour of cheque for insufficiency, etc., of funds in the account"),
])
def test_spot_check_headings(ref, heading):
    assert get(ref).heading == heading

def test_spot_check_text_word_for_word():
    assert ("by deceiving any person, fraudulently or dishonestly induces the person so deceived to deliver "
            "any property") in get("BNS 318").text
    assert get("BNS 318").subsections == ("1", "2", "3", "4")

@pytest.mark.parametrize("raw,canon", [("BNS 318(4)", "BNS 318(4)"), ("bns 318 (4)", "BNS 318(4)"),
                                       ("BNS  318", "BNS 318"), ("NI 138", "NI 138"), ("ni 138", "NI 138")])
def test_normalize_ref_accepts(raw, canon):
    assert normalize_ref(raw) == canon

@pytest.mark.parametrize("raw", ["IPC 420", "318", "BNS 999", "BNS 318(9)", "BNS 2(1)(a)", "NI 139", "", "BNS"])
def test_normalize_ref_rejects(raw):
    assert normalize_ref(raw) is None and not known(raw)

def test_section_key_and_get_subsection():
    assert section_key("BNS 318(4)") == "BNS 318"
    assert get("BNS 318(4)") is get("BNS 318")

def test_index_text_compact():
    idx = index_text()
    assert "BNS 318 — Cheating" in idx and idx.strip().endswith("NI 138 — " + get("NI 138").heading)
    assert len(idx.splitlines()) == 359 and len(idx) < 32_000   # ≈ under 8k tokens

def test_sources_recorded():
    assert {s["act"] for s in sources()} == {"BNS", "NI"} and all(s["url"].startswith("https://") for s in sources())
```

The headings and the 318 fragment are this plan's best reading of the act. **The PDF is the authority:** if a value
differs from the PDF, fix the test to the PDF's exact words and note it in the decision log.

- [ ] **Step 3: Run tests, expect FAIL** — `uv run pytest tests/sections/test_corpus.py -q` → `ModuleNotFoundError: app.sections`.

- [ ] **Step 4: Write `scripts/build_sections.py`** — `uv run python scripts/build_sections.py --bns <pdf>` writes
  `app/data/sections.json` (UTF-8, `ensure_ascii=False`, indent 1). Parsing approach is the implementer's call; strip
  page headers/footers and footnote markers, keep sub-section numbering, illustrations and explanations in `text`.
  NI 138 is a constant in the script. Add the PDF library to the `dev` dependency group (`uv add --dev …`).

- [ ] **Step 5: Implement `app/sections/corpus.py`** with the interfaces above. Ref pattern:
  `^(BNS|NI)\s*(\d{1,3}[A-Z]?)\s*(?:\((\d{1,2})\))?$` after `strip()` and upper-casing the act; whitespace collapsed.

- [ ] **Step 6: Run tests, expect PASS**; then compare 10 sections (the parametrized ones) with the PDF by eye,
  word for word, including 318's full text. Then `uv run pytest -q` → all green.

- [ ] **Step 7: Commit** — update `BUILD_PLAN.md` (Task 20 ✅ date, test count, Next task → 21) and `CLAUDE.md`
  (module now exists, drop "planned" for `build_sections.py`).

```bash
git add scripts/build_sections.py app/data/sections.json app/sections tests/sections pyproject.toml uv.lock BUILD_PLAN.md CLAUDE.md
git commit -m "feat: bns and ni act 138 bare-act corpus with ref validation"
```

---

### Task 21: Test set from judgments

**Files:**
- Create: `evals/section_finder/cases.jsonl`, `evals/section_finder/README.md`
- Modify: `app/data/ipc_bns.json` (only if a needed IPC section is missing), `tests/bns/test_mapper.py`
- Test: `tests/sections/test_cases_file.py`

**Interfaces:**
- Consumes: `corpus.known`, `corpus.normalize_ref` (Task 20); `app.bns.mapper.lookup_ipc`.
- Produces: `cases.jsonl`, one JSON object per line:
  `{"id": "c01", "kind": "criminal"|"civil", "lang": "hinglish"|"hi"|"en", "story": str, "expected": [ref, ...],
  "source": {"url": str, "court": str, "year": int}, "notes": str}`. `expected[0]` is the main section; civil → `[]`.

- [ ] **Step 1: Write the failing validator** `tests/sections/test_cases_file.py`:

```python
CASES = [json.loads(l) for l in Path("evals/section_finder/cases.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]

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
```

- [ ] **Step 2: Run, expect FAIL** (`FileNotFoundError`).

- [ ] **Step 3: Write the cases.** Read judgments on Indian Kanoon (in-session reading, no API spend). Mix per spec
  §5.5: ~40 criminal across cheating, breach of trust, theft, hurt, intimidation, cruelty/dowry, house trespass,
  forgery, cheque bounce (`NI 138`), defamation, a few sexual offences handled soberly; ~10 civil (property, tenancy,
  contract, recovery). Labels = sections the **court found made out** (not the FIR list); convert IPC with
  `lookup_ipc`; for a needed IPC section not in `ipc_bns.json`, add it from the official correspondence table (same
  fields, hand-checked) with a mapper test per addition. Rewrite each story as the client would say it, fictional
  names, roughly 60% Hinglish, 20% Hindi, 20% English. `evals/section_finder/README.md` states the method and the
  honest limit (labels written by the builder from judgments, not advocate-reviewed).

- [ ] **Step 4: Run validator + mapper tests, expect PASS**; full suite green.

- [ ] **Step 5: Commit** — BUILD_PLAN (Task 21 ✅, count, any IPC additions in the decision log), CLAUDE.md (evals dir exists).

```bash
git add evals/section_finder tests/sections/test_cases_file.py app/data/ipc_bns.json tests/bns/test_mapper.py BUILD_PLAN.md CLAUDE.md
git commit -m "feat: section finder test set from published judgments"
```

---

### Task 22: Scoring with cache and spend cap

**Files:**
- Create: `app/sections/evaluate.py`, `scripts/eval_section_finder.py`
- Modify: `app/drafting/llm.py` (add `TokenUsage`), `.gitignore` (`evals/section_finder/.cache.json`)
- Test: `tests/sections/test_evaluate.py`

**Interfaces:**
- Produces (in `app/drafting/llm.py`): `TokenUsage` frozen dataclass `input: int, cached: int, output: int`, method
  `cost_usd() -> float` = `(input-cached)*0.75e-6 + cached*0.075e-6 + output*4.50e-6`.
- Produces (in `app/sections/evaluate.py`):
  - `Scores` dataclass: `main_hit: float, recall5: float, exact_sub: float, no_match_acc: float, n_criminal: int,
    n_civil: int, spent_usd: float, stopped_early: bool, misses: list[str]` (case ids).
  - `score_case(case: dict, refs: list[str], no_match: bool) -> dict` → `{"main_hit": bool, "found": int,
    "exact": int, "no_match_ok": bool | None}`; matching at section level via `corpus.section_key`.
  - `run(cases, shortlister, *, cache_path: Path, model: str, prompt_version: str, max_usd: float) -> Scores`.
    Calls `shortlister.shortlist(story, "en")` (Task 23's interface; any object with that method), reads
    `[c.ref for c in result.candidates]`, `result.no_match` and `result.usage.cost_usd()`; cache key `sha256(f"{model}|{prompt_version}|{story}")` storing
    `{"refs": [...], "no_match": bool, "cost": float}`; before each **uncached** call, stop if `spent >= max_usd`
    (`stopped_early=True`, remaining cases unscored).
- Script: `--subset N` (first N cases), `--max-usd` (default 0.25), `--record` (full set only: writes
  `app/data/finder_eval.json` = `{"cases", "main_hit", "recall5", "no_match_acc", "model", "prompt_version", "date"}`).
  Prints the four figures, spend, misses.

- [ ] **Step 1: Failing tests** with a test-local `ToyShortlister(answers: dict[story, (refs, no_match)], cost=0.01)`
  that counts calls and returns objects with `.candidates` (each `.ref`), `.no_match`, `.usage` (named so it doesn't clash
  with Task 23's shared `FakeShortlister`):

```python
def test_cost_usd():
    assert TokenUsage(input=10_000, cached=8_000, output=1_000).cost_usd() == pytest.approx(0.0066)

def test_score_section_level_and_exact():
    case = {"kind": "criminal", "expected": ["BNS 318(4)", "BNS 61(2)"]}
    s = score_case(case, ["BNS 318(2)", "BNS 316(2)"], False)
    assert s == {"main_hit": True, "found": 1, "exact": 0, "no_match_ok": None}

def test_score_civil():
    assert score_case({"kind": "civil", "expected": []}, [], True)["no_match_ok"] is True
    assert score_case({"kind": "civil", "expected": []}, ["BNS 318"], False)["no_match_ok"] is False

def test_run_metrics_on_toy_set(tmp_path): ...      # 2 criminal (1 hit, 1 miss) + 1 civil ok → main_hit 0.5, no_match_acc 1.0, misses == ["c2"]
def test_cache_hit_makes_no_call(tmp_path): ...     # run twice → fake.calls == 3 then still 3; second spent_usd == 0
def test_cap_stops_before_overspending(tmp_path): ...  # cost 0.01, max_usd 0.02, 5 cases → 2 calls, stopped_early True
def test_prompt_version_change_misses_cache(tmp_path): ...
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** `TokenUsage`, `evaluate.py`, the thin script (wires the real `Shortlister` from Task 23
  when it exists; until then the script is only exercised through `run` in tests).
- [ ] **Step 4: Run, expect PASS**; full suite green.
- [ ] **Step 5: Commit** — BUILD_PLAN (Task 22 ✅, Phase 8 ✅ with exit criteria ticked), CLAUDE.md command no longer "planned".

```bash
git add app/sections/evaluate.py scripts/eval_section_finder.py app/drafting/llm.py .gitignore tests/sections/test_evaluate.py BUILD_PLAN.md CLAUDE.md
git commit -m "feat: section finder scoring with response cache and spend cap"
```

---

### Task 23: Shortlist step

**Files:**
- Create: `app/sections/finder.py`
- Modify: `app/drafting/llm.py` (`parse_with_usage`), `app/deps.py` (`get_shortlister`), `tests/drafting/fakes.py` (`FakeShortlister`)
- Test: `tests/sections/test_finder.py`

**Interfaces:**
- Consumes: `corpus.index_text`, `corpus.normalize_ref`, `corpus.section_key` (Task 20); `TokenUsage` (Task 22);
  `strip_citations`, `LLMUnavailable`.
- Produces:
  - `parse_with_usage(client, model, system, user, response_format, **opts) -> tuple[BaseModel, TokenUsage]` in
    `app/drafting/llm.py`; existing `_parse` becomes `parse_with_usage(...)[0]` (no behaviour change; v1 tests stay green).
    `opts` pass straight to `chat.completions.parse` (`reasoning_effort`, `max_completion_tokens`).
  - LLM schema (pydantic): `RawCandidate(ref: str, reason: str)`, `RawShortlist(legal_points: list[str],
    candidates: list[RawCandidate], no_match: bool, civil_hint: bool)`.
  - `Candidate` frozen dataclass `ref: str, heading: str, reason: str`; `ShortlistResult` dataclass
    `legal_points: list[str], candidates: list[Candidate], no_match: bool, civil_hint: bool, dropped: int,
    usage: TokenUsage | None`; `to_json() -> str` / `ShortlistResult.from_json(s) -> ShortlistResult` (usage not stored).
  - `clean_shortlist(raw: RawShortlist) -> ShortlistResult`: canonicalise refs with `normalize_ref`, drop unknown
    (count in `dropped`), dedupe by `section_key` keeping the first, cap 5 candidates and 6 legal points, reasons and
    points through `strip_citations` (a candidate whose reason strips to empty is kept with reason `""`),
    heading from the corpus; if `no_match` → `candidates = []`; if no valid candidate is left → `no_match = True`.
  - `PROMPT_VERSION = "s1"` (bump on every prompt change; the eval cache keys on it).
  - `Shortlister(client, model)`, `.shortlist(story: str, lang: str) -> ShortlistResult`;
    `reasoning_effort="low"`, `max_completion_tokens=2000`. System prompt = rules + `index_text()` (fixed, first);
    user message = `Language for reasons: {Hindi|English}\nClient's account:\n{story}`.
    Rules to state: pick only from the list; up to 5, most specific first; a sub-section only when the facts settle
    it; the reason is one plain line tying a fact to the section; `no_match` when the facts disclose no offence;
    `civil_hint` when it reads as a civil dispute; no case law; no sections outside the list; the account may be
    Hinglish, Hindi or English.
  - Logs only counts (`dropped`, candidate count), never the story.
  - `get_shortlister(settings) -> Shortlister` in `app/deps.py`.
  - `FakeShortlister(result: ShortlistResult | None = None, error: Exception | None = None)` with `.calls`.

- [ ] **Step 1: Failing tests** (fakes only):

```python
def raw(*cands, no_match=False, points=("deception",)):
    return RawShortlist(legal_points=list(points), candidates=[RawCandidate(ref=r, reason=why) for r, why in cands],
                        no_match=no_match, civil_hint=False)

def test_clean_canonicalises_and_drops_unknown():
    r = clean_shortlist(raw(("bns 318 (4)", "took money on a false promise"), ("IPC 420", "x"), ("BNS 999", "x"), ("318", "x")))
    assert [c.ref for c in r.candidates] == ["BNS 318(4)"] and r.dropped == 3 and r.candidates[0].heading == "Cheating"

def test_clean_dedupes_same_section():
    r = clean_shortlist(raw(("BNS 318(4)", "a"), ("BNS 318", "b"), ("BNS 316(2)", "c")))
    assert [c.ref for c in r.candidates] == ["BNS 318(4)", "BNS 316(2)"]

def test_clean_caps_at_five(): ...                     # 7 valid distinct sections → 5, in order
def test_no_match_clears_candidates():
    assert clean_shortlist(raw(("BNS 318", "a"), no_match=True)).candidates == []
def test_nothing_valid_left_means_no_match():
    assert clean_shortlist(raw(("IPC 420", "a"))).no_match is True
def test_reason_citations_stripped():
    r = clean_shortlist(raw(("BNS 318", "Deception is clear. As held in Ram vs State, this applies.")))
    assert r.candidates[0].reason == "Deception is clear."
def test_json_round_trip(): ...
def test_shortlister_sends_index_first_story_last_with_cost_options():   # fake OpenAI client capturing kwargs
    # system message contains "BNS 318 — Cheating"; user message ends with the story;
    # kwargs reasoning_effort == "low", max_completion_tokens == 2000; usage mapped from completion.usage
def test_shortlister_api_error_raises_llm_unavailable(): ...
def test_v1_parse_unchanged(): ...   # existing FactExtractor tests still pass (run tests/drafting)
```

  The fake OpenAI client returns an object with `choices[0].message.parsed`, `.refusal=None`, and
  `usage.prompt_tokens`, `usage.prompt_tokens_details.cached_tokens`, `usage.completion_tokens`.

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** as specified. Wire `Shortlister` into `scripts/eval_section_finder.py`.
- [ ] **Step 4: Run, expect PASS**; `uv run pytest -q` green.
- [ ] **Step 5 (PAID, ≈ $0.01): live check.** `uv run python -c` one shortlist call on the cheating story from
  spec §1. Expected: `BNS 318(…)` among candidates, no error. If the API refuses `reasoning_effort`, drop it, log
  the decision. Record `usage` (input / cached / output) in the decision log.
- [ ] **Step 6 (PAID, ≈ $0.03 per run): baseline + tuning on 10 cases.**
  `uv run python scripts/eval_section_finder.py --subset 10 --max-usd 0.10`. Expected: figures and spend printed,
  spend ≤ $0.10. Tune the prompt (bump `PROMPT_VERSION` each time), at most ~6 subset runs.
- [ ] **Step 7 (PAID, ≈ $0.15): full run.** `uv run python scripts/eval_section_finder.py --max-usd 0.30 --record`.
  Expected: targets main_hit ≥ 0.80, recall5 ≥ 0.70, no_match_acc ≥ 0.80. Below target: record the figures and stop
  for the owner's decision (ship with honest figure, or try approach C). Total Task 23 spend must stay ≤ $0.50.
- [ ] **Step 8: Commit** — BUILD_PLAN (Task 23 ✅, baseline/tuned/final figures and measured cost per call in the
  decision log), CLAUDE.md (finder module, any API gotcha).

```bash
git add app/sections/finder.py app/drafting/llm.py app/deps.py tests/drafting/fakes.py tests/sections/test_finder.py scripts/eval_section_finder.py app/data/finder_eval.json BUILD_PLAN.md CLAUDE.md
git commit -m "feat: section shortlist from the whole bns index with ref validation"
```

---

### Task 24: Explain-fit step

**Files:**
- Modify: `app/sections/finder.py`, `app/deps.py` (`get_explainer`), `tests/drafting/fakes.py` (`FakeExplainer`)
- Test: `tests/sections/test_explain.py`

**Interfaces:**
- Consumes: `corpus.get`, `parse_with_usage`, `strip_citations`.
- Produces:
  - Schema: `Ingredient(ingredient: str, status: Literal["met","unclear","not_met"], basis: str)`,
    `FitExplanation(summary: str, ingredients: list[Ingredient], ask_client: list[str])`; `.model_dump_json()` for storage.
  - `clean_explanation(e: FitExplanation) -> FitExplanation`: every text through `strip_citations`, ingredients
    capped at 8, `ask_client` capped at 4 (empty strings removed).
  - `FitExplainer(client, model)`, `.explain(story: str, ref: str, lang: str) -> FitExplanation`;
    `reasoning_effort="low"`, `max_completion_tokens=2500`. System = rules; user = `Section {ref}: {heading}\n
    {exact text}\n\nLanguage: …\nClient's account:\n{story}`. Rules: use only the given text and facts; one
    ingredient per element of the offence; `met` only when a stated fact supports it, quoting that fact in `basis`;
    `unclear` when the account is silent; 2–4 questions that would settle the unclear ones; no case law, no other
    sections; plain language in the requested language. Raises `KeyError` for an unknown ref (callers validate first).
  - `get_explainer(settings) -> FitExplainer`; `FakeExplainer(explanation=None, error=None)` with `.calls`.

- [ ] **Step 1: Failing tests:** `test_clean_explanation_strips_citations_and_caps`,
  `test_explainer_sends_exact_section_text` (user message contains `get("BNS 318").text` verbatim; kwargs as above),
  `test_explainer_hindi_language_line` (lang "hi" → "Language: Hindi"), `test_explainer_unknown_ref_raises`,
  `test_explainer_api_error_raises_llm_unavailable`.
- [ ] **Step 2: Run, expect FAIL.**  **Step 3: Implement.**  **Step 4: Run, expect PASS**; full suite green.
- [ ] **Step 5 (PAID, ≈ $0.05): 10 explanations by hand** for the top candidate of 10 test-set cases (5 English or
  Hinglish, 5 with lang "hi"). Read each against the bare text: no invented ingredient, no citation, statuses
  defensible. Note the findings and the measured cost per call in the decision log; fix the prompt if needed.
- [ ] **Step 6: Commit** — BUILD_PLAN (Task 24 ✅, Phase 9 ✅), CLAUDE.md.

```bash
git add app/sections/finder.py app/deps.py tests/drafting/fakes.py tests/sections/test_explain.py BUILD_PLAN.md CLAUDE.md
git commit -m "feat: explain how a suggested section fits the client's facts"
```

---

### Task 25: Section finder pages

**Files:**
- Create: `app/routes/sections.py`, `app/templates/sections/new.html`, `app/templates/sections/result.html`,
  `app/templates/sections/_explain.html`, `app/templates/_recorder.html`, `app/static/htmx.min.js`
- Modify: `app/models.py` (`FinderQuery`), `app/workspace.py` (`_delete_children` includes `FinderQuery`),
  `app/main.py` (router), `app/limits.py` (rate-limit `/sections` POSTs), `app/templates/base.html` (self-hosted
  htmx), `app/templates/drafts/new.html` (include `_recorder.html`), `app/static/app.css` (finder rows)
- Test: `tests/routes/test_sections.py`

**Interfaces:**
- Consumes: `get_shortlister`, `get_explainer`, `ShortlistResult.to_json/from_json`, `clean_*` (Tasks 23–24);
  `consume_quota`, `LIMIT_MESSAGE`, `LLM_DOWN` (move `LLM_DOWN` to a shared spot or import from `app.routes.drafts`);
  `POST /drafts/transcribe` unchanged.
- Produces:
  - `FinderQuery` (table `finder_queries`): `id`, `advocate_id` (FK, index), `created_at` (`utcnow`), `language`,
    `story`, `shortlist_json`, `explanations_json` (default `"{}"`, keyed by canonical ref).
  - `GET /sections` → form. `POST /sections` (form field `transcript`, so the reused recorder partial works) →
    empty: 422 page with "Please describe the problem first." / "कृपया पहले समस्या लिखें या बोलें।"; > 4,000 chars:
    422 "Please shorten the description to 4,000 characters." / "कृपया विवरण 4,000 अक्षरों तक छोटा करें।";
    quota refused: 429 with `LIMIT_MESSAGE`, no row; `LLMUnavailable`: 503 with `LLM_DOWN`, no row; else create
    `FinderQuery` in `advocate.language` and 303 → `/sections/{id}`.
  - `GET /sections/{id}` → result page (404 if not this workspace's). Shows legal points as a list, each candidate
    row (ref, heading, reason, collapsed `<details>` bare text from the corpus, "Explain fit" button), cached
    explanations already expanded, both safety labels, the no-match message ("No confident match. This may be a
    civil matter, or more facts are needed." / "कोई स्पष्ट धारा नहीं मिली। यह दीवानी मामला हो सकता है, या और तथ्य चाहिए।").
  - `POST /sections/{id}/explain` form `ref` → 404 if query not this workspace's or `ref` not among its candidates
    (nothing charged); cached → no charge; else charge `llm`, call explainer with `query.language`, store, return.
    HTMX request (`HX-Request` header) → `_explain.html` partial; plain POST → 303 to `/sections/{id}#fit-<n>`.
    Quota refused / LLM down → partial (or page) with the message, nothing cached.
  - `base.html` loads `/static/htmx.min.js` (htmx 2.0.4 downloaded once and committed); no `unpkg.com` anywhere.
  - Rate-limit middleware covers POST paths starting `/drafts` **or** `/sections`.

- [ ] **Step 1: Failing tests** in `tests/routes/test_sections.py` (fixtures `client`, `session`; override
  `get_shortlister` / `get_explainer` with fakes):

```python
def test_find_creates_query_and_redirects(...): ...      # 303 → /sections/1; row has story, language "en"
def test_result_page_shows_candidates_bare_text_and_labels(...):
    # "BNS 318(4)", "Cheating", a fragment of get("BNS 318").text, "verify against the bare act", "not legal advice"
def test_result_never_renders_unknown_ref(...):          # fake result built via clean_shortlist(raw(("BNS 999","x"),("BNS 318","y")))
def test_no_match_message(...): ...
def test_empty_and_too_long_story_rejected(...): ...     # 422 each, fake.calls == []
def test_hindi_story_and_hindi_ui(...): ...              # language "hi" set first → Hindi labels; Devanagari story accepted
def test_quota_refused_creates_nothing(...): ...         # settings.ws_daily_llm = 0 → 429, no FinderQuery
def test_llm_down_on_find(...): ...                      # FakeShortlister(error=LLMUnavailable("x")) → 503, no row
def test_explain_charges_once_and_caches(...):           # two POSTs → explainer.calls == 1, Usage llm count +1 only
def test_explain_htmx_returns_partial(...): ...          # HX-Request: true → no <html>, has ingredient text
def test_explain_ref_not_in_shortlist_is_404_no_charge(...): ...
def test_other_workspace_query_is_404(...): ...          # GET and explain; compare by token, cookies cleared
def test_explain_llm_down_caches_nothing(...): ...
def test_cleanup_deletes_finder_queries(...): ...        # delete_workspace with a FinderQuery present succeeds
def test_htmx_self_hosted(...):                          # GET / → "/static/htmx.min.js" in html, "unpkg" not in html
def test_sections_post_rate_limited(...): ...            # limiter at limit → POST /sections 429
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** model, cleanup, routes, templates, htmx file, middleware path, CSS. Extract the recorder
  markup from `drafts/new.html` into `_recorder.html` and include it on both pages; `record.js` stays as is.
- [ ] **Step 4: Run, expect PASS**; `uv run pytest -q` green; then
  `TEST_DATABASE_URL=<empty neon branch> uv run pytest tests/routes -q` green (new table on Postgres).
- [ ] **Step 5: Manual check (local, fakes not needed, real API ≈ $0.02):** `uv run uvicorn app.main:app --reload`,
  type the spec §1 story → candidates → "Explain fit" twice (second instant) → reload (no new charge).
- [ ] **Step 6: Commit** — BUILD_PLAN (Task 25 ✅), CLAUDE.md (route, table, htmx self-hosted, `_recorder.html`).

```bash
git add app tests/routes/test_sections.py BUILD_PLAN.md CLAUDE.md
git commit -m "feat: section finder pages with stored results and on-demand explanations"
```

---

### Task 26: Accuracy figure, links, docs, phone check

**Files:**
- Modify: `app/routes/sections.py`, `app/templates/sections/new.html`, `app/templates/sections/result.html`,
  `app/templates/home.html`, `README.md`, `BUILD_PLAN.md`, `CLAUDE.md`
- Test: `tests/routes/test_sections.py`

**Interfaces:**
- Consumes: `app/data/finder_eval.json` (Task 23 `--record`).
- Produces: `load_eval() -> dict | None` in `app/sections/evaluate.py` (None if the file is missing). Pages show
  "Tested on {cases} cases from published judgments: main section in the top 5 in {main_hit:.0%}." /
  "प्रकाशित निर्णयों के {cases} मामलों पर जाँचा गया: {main_hit:.0%} में मुख्य धारा पहले 5 में।"; nothing if missing.
  Home links "Section finder" / "धारा खोजक" next to the IPC → BNS link.

- [ ] **Step 1: Failing tests:** `test_accuracy_figure_shown` (monkeypatched `load_eval` → `{"cases": 50,
  "main_hit": 0.84, ...}` → "84%" and "50 cases"), `test_accuracy_hidden_without_file`, `test_home_links_finder`.
- [ ] **Step 2: Run, expect FAIL.**  **Step 3: Implement.**  **Step 4: Run, expect PASS**; full suite green.
- [ ] **Step 5: Docs.** README: feature under "What it does", safety rules under "Safety design", limits under
  "Limitations" (BNS + NI 138 only; labels not advocate-reviewed; suggestions only), Roadmap marks v2.0 done
  pending release; test count updated.
- [ ] **Step 6: Phone check** on a local tunnel or after a preview deploy (owner present): Android Chrome — type and
  dictate a Hinglish problem, open bare text, explain fit, Hindi UI toggle. Record the result in BUILD_PLAN.
- [ ] **Step 7: Commit** — BUILD_PLAN (Task 26 ✅, Phase 10 ✅, Next task → Phase 11 review), CLAUDE.md.

```bash
git add app README.md BUILD_PLAN.md CLAUDE.md tests/routes/test_sections.py
git commit -m "feat: section finder accuracy figure, home link and docs"
```

---

### Phase 11 (not a coding task)

Whole-branch review by a fresh reviewer (`git diff main...feat/v2-section-finder`), covering the Review Focus above
and the v2.0 safety rules; fix Critical/Important findings test-first; then merge into `main` and deploy **only with
the owner's go-ahead**, followed by a live check (`/healthz`, `/sections` with one real query ≈ ₹1).

## Spend ledger (keep in BUILD_PLAN's decision log)

| Step | Budget |
|---|---|
| Task 23 live check + ≤6 subset runs + 1–2 full runs | ≤ $0.50 |
| Task 24 hand-checked explanations | ≤ $0.05 |
| Task 25/26 manual and phone checks | ≤ $0.10 |
| **Total** | **≤ $0.65** (target under $1) |
