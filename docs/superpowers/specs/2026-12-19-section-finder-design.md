# Vakil Sahayak v2.0 — Section finder (design)

Status: **draft for owner approval** (2026-12-19). Builds on v1.0 (released on `main`, 2026-12-19). The v1 spec,
`2026-12-09-advocate-assistant-design.md`, still governs everything this document does not change.

## 1. Intent and why

At a first meeting the client tells their story in their own words: "he took ₹2 lakh promising my son a railway
job and switched off his phone." Before the advocate can advise, they have to work out which sections the facts
could fall under, and what they still need to ask to be sure. The section finder does that first pass.

The advocate types or dictates the problem (Hinglish, Hindi or English). The app suggests up to 5 sections that may
apply, quotes each one's exact bare-act text, and on request explains the fit: which ingredients of the offence the
facts appear to meet, which are unclear, and which questions to ask the client next.

Why: it saves the advocate the first round of thinking on every new matter and helps make sure an applicable section
isn't missed. For the portfolio, it shows retrieval-plus-LLM work with honest grounding and a measured accuracy figure.

Decided by the owner (2026-12-19):
- **Moment of use:** first meeting with the client. The output centres on "ingredients met / unclear" and "ask the
  client next".
- **Side:** neutral. It shows which sections the facts fit, without arguing for complainant or accused.
- **Laws in v2.0:** BNS (all sections) + NI Act section 138. When nothing fits, it says so and that the matter may
  be civil.
- **Approach:** no vector database for now (approach B below).
- **Test set:** built from real judgments online (Indian Kanoon), written by the builder, since no advocate is
  available to review. Owner's suggestion.
- **Cost:** testing must stay well under the earlier $5–10 estimate. Target: **under $1 of API spend for all v2.0
  testing**, and about ₹1 or less per typical live query.

## 2. Goals, non-goals, anti-goals

**Goals**
1. A "Section finder" page: type or dictate a problem → up to 5 candidate sections (BNS or NI Act 138), each with
   the official heading, a one-line reason, and the exact bare text from our own file.
2. "Explain fit" per section, on demand: each ingredient of the section marked met / unclear / not met with the
   fact it rests on, plus 2–4 questions to ask the client.
3. An honest "no confident match" answer, which says the matter may be civil, when nothing fits.
4. A test set of about 50 cases from real judgments, a scoring script, and the accuracy figure shown on the page.
5. Stays on the free tier, within the existing spend caps, and cheap to test.

**Non-goals (v2.0)**
- BNSS, BSA, CPC or other special acts (Dowry Prohibition, SC/ST, IT Act…). Later versions, tested on the same set.
- Vector database / embeddings. Revisit only when the corpus outgrows one prompt (§4).
- Telegram `/sections` command. Web only in v2.0.
- Filling a chosen section into a draft automatically. Even an explicit "use in bail application" button is left for later.
- Hindi bare text. The bare text is shown in the authoritative English; explanations follow the UI language.
- Bailability, punishment tables, or case law of any kind.

**Anti-goals (a failure even if it "works")**
- A section number the model made up, or bare text the model wrote or paraphrased, presented as the law.
- Forcing a criminal section onto a civil dispute instead of saying "no confident match".
- Anything that reads as legal advice or a decision, rather than a suggestion to verify.
- Case-law citations anywhere in the output.
- A test bill that surprises the owner.

## 3. Constraints

- Everything in v1's constraints still holds: Render free (sleeps, temporary disk), Neon free, SQLite locally,
  no in-process state, `today_ist()` / `utcnow()`, every query scoped by `advocate_id`.
- OpenAI `gpt-5.4-mini` via `client.chat.completions.parse(..., response_format=...)`, no `temperature`.
  Price (OpenAI model page, checked 2026-12-19): $0.75 / 1M input, $0.075 / 1M cached input, $4.50 / 1M output.
- Each paid call goes through `consume_quota` (kind `llm`, or `stt` for dictation) and the global daily cap.
- No new paid services and no new runtime infrastructure.

## 4. Approaches considered

| | Approach | Trade-off | Verdict |
|---|---|---|---|
| A | **Vector database** (owner's first idea): store each section with a plain summary and typical fact patterns in Neon pgvector; turn the story into legal points, embed, search top-k, LLM explains | Standard retrieval setup, good on a portfolio. Most moving parts (summaries for ~358 sections, embeddings, pgvector, which SQLite can't run locally). Client words vs statute words ("took money for a job" vs "dishonestly induces… to deliver property") still cause misses | Later, if the corpus grows |
| B | **Whole index in one prompt:** BNS official headings (~358) + NI Act 138 fit in about 6–8k tokens. The LLM shortlists from the full list; code pulls exact text from our file; the LLM explains only from that text | Simplest, no vocabulary gap since the model sees every option, testable on SQLite. Slightly more input per query (mostly cached). Doesn't scale to ~1,500 sections across many acts | **Chosen** |
| C | **Hybrid:** LLM legal points → vector + keyword search → LLM verifies and explains | Most robust, most work. Pays off only with many acts | Later |

The shortlist step sits behind a small interface (`Shortlister`), so A or C can be tried later and scored on the
same test set.

## 5. The design

### 5.1 Corpus (pure data, no LLM)

`app/data/sections.json`: one entry per section, compiled once from the official bare acts on India Code:
```json
{"act": "BNS", "section": "318", "heading": "Cheating", "text": "(1) Whoever, by deceiving any person, ...",
 "subsections": ["318(1)", "318(2)", "318(3)", "318(4)"]}
```
- BNS (Act 45 of 2023), all sections; NI Act 1881 section 138 only. A `source` block records each act's India Code
  URL and the date it was read.
- **References** are written `BNS 318`, `BNS 318(4)` or `NI 138` everywhere: prompts, storage, the test set and the page.
- If India Code's PDF can't be fetched, the Gazette of India copy (egazette.gov.in) or the Legislative Department's PDF is used instead. The `source` block records which one.
- Built by a one-off script `scripts/build_sections.py` (PDF → JSON). The JSON is committed and the app reads only
  the JSON. The PDF library is a dev dependency only.
- Checked by tests: the section count matches the act, headings are non-empty, sub-section ids exist, and about 10
  spot-checked sections match the PDF word for word (318, 303, 115, 85, 351, 64, 74, 316, 329 and NI 138; the builder may swap in others).
- `app/sections/corpus.py`: `load()`, `get(act, section)`, `index_text()` (the compact "act section heading" list
  used in the prompt), and `known(ref)`, which accepts "318(4)" or "318" and rejects anything not in the file.

### 5.2 Engine (`app/sections/finder.py`)

Two LLM steps, each its own class like `FactExtractor`, with fakes in tests.

**Step 1: shortlist (always, 1 llm quota).**
- Prompt = fixed instructions + `index_text()` (the same every time, so OpenAI caches it) + the story.
- Output schema: `legal_points: list[str]` (≤6 short phrases), `candidates: list[{ref, reason}]` (≤5),
  `no_match: bool`, `civil_hint: bool`.
- Code drops any `ref` that `corpus.known()` rejects and logs the count (never the story). If nothing valid is left,
  the answer becomes "no confident match".
- The page shows each candidate: act + section, official heading (from the file), the one-line reason
  (through `strip_citations`), and the full bare text, collapsed (from the file).

**Step 2: explain fit (on demand per section, 1 llm quota each).**
- Prompt = instructions + the story + only that section's bare text from the file.
- Output schema: `ingredients: list[{ingredient, status: met|unclear|not_met, basis}]`, `ask_client: list[str]`
  (2–4), `summary: str`. All text goes through `strip_citations`, in the UI language.
- The model is told to use only the given text and facts, and never to cite cases or other sections.

**Cost controls (owner's requirement):**
- Low reasoning effort on both calls (`reasoning_effort="low"`, to be confirmed against the live API in the task;
  if refused, fall back to the default and record it in the decision log). Thinking tokens bill as output, so this
  is the main saving.
- Short structured outputs with capped list lengths. `max_completion_tokens` caps each call.
- Fixed prompt prefix first, story last, so the index is served from cache.
- Explanations only when the advocate asks, never for all 5 at once.
- Results are stored (§5.3), so reloading never pays twice.

Expected per query (estimates, to be replaced by measured token counts in the plan's real-API check):

| Call | In / out tokens | Cost |
|---|---|---|
| Shortlist (cached index) | ~8k (mostly cached) / ~400 | ~$0.003 |
| One explanation | ~2k / ~800 | ~$0.005 |
| Typical query: shortlist + 2 explanations | | **~$0.013 ≈ ₹1.1** |

### 5.3 Storage

New table `FinderQuery` (`finder_queries`): `id, advocate_id, created_at, language, story (≤4,000 chars),
shortlist_json, explanations_json` (keyed by ref, like `narratives_json`). It is deleted with its workspace by the
existing 7-day cleanup. Every read filters by `advocate_id`; another workspace's id gives 404.

### 5.4 Screens

New page `/sections` ("Section finder" / "धारा खोजक"), linked from the home page next to IPC → BNS:

```
← Dashboard
Section finder                        Suggestions — verify against the bare act
[ textarea: describe the client's problem ]   [🎤 Dictate]
[ Find sections ]

Legal points: deception · money handed over · false promise of a job        (rendered as a list, not "·")
───────────────────────────────────────────────
BNS 318(4)  Cheating                         [Explain fit]
  Took money on a false promise of a job.
  ▸ Bare text
───────────────────────────────────────────────
BNS 316(2)  Criminal breach of trust          [Explain fit]
  ...
Tested on 50 cases from judgments: main section in the top 5 in N%.  Suggestion — not legal advice.
```
- Dictation reuses the existing recorder and `POST /drafts/transcribe` (stt quota, 90 s limit, 25 s chunks).
- POST `/sections` creates a `FinderQuery` and redirects to GET `/sections/{id}` (no resubmit on reload).
- "Explain fit" is an HTMX POST to `/sections/{id}/explain?ref=318(4)` that returns the explanation partial,
  cached in `explanations_json`.
- This is the app's first real htmx use: pin htmx with an SRI hash or self-host it (a v1 review minor).
- The quota-reached, LLM-down and rate-limit paths reuse v1's messages and the 429 page. The rate-limit middleware
  also covers POSTs under `/sections`.
- The design system is v1's ("cause list": rows with rules, not cards; no all-caps; no "·"-joined meta strings).
  Every label is bilingual via `t()` / `tt()`.

### 5.5 Test set and scoring (owner's suggestion: real judgments)

`evals/section_finder/cases.jsonl`, about 50 entries:
- **~40 criminal** cases from judgments on Indian Kanoon, chosen across common district-court matters (cheating,
  breach of trust, theft, hurt, criminal intimidation, cruelty/dowry, house trespass, forgery, cheque bounce, sexual
  offences in moderation, defamation).
- **~10 civil** cases (property, tenancy, contract, recovery) whose right answer is "no confident match".
- Each entry: `id`, `story` (rewritten as a client would tell it, in Hinglish, Hindi or English, with fictional
  names, never copying the judgment's legal wording), `expected` (BNS/NI refs), `kind` (criminal/civil), `source`
  (URL, court, year), `notes`.
- **Labels** are the sections the **court found made out**, not the FIR's list. Most judgments are under IPC: those
  are converted with `app/data/ipc_bns.json`. A needed IPC section not yet in the table is added to the table from the
  official correspondence table (hand-checked), which also improves `/bns`.
- Honest limit: the builder writes the labels from the judgment; no advocate reviews them. The page says
  "tested on cases from judgments", never "verified by advocates".

`scripts/eval_section_finder.py`:
- **Matching** is at section level: a candidate `BNS 318(4)` matches an expected `BNS 318(2)` for the headline
  figures, since the facts often can't settle the sub-section at a first meeting. An exact sub-section match is
  reported as a secondary figure.
- Runs the shortlist step over the set and reports **recall@5** (share of expected refs found, criminal cases),
  **main-section hit rate** (the first expected ref in the top 5), and **no-match accuracy** (civil cases).
- **Response cache** in a git-ignored file keyed by hash(model + prompt version + story), so re-scoring an
  unchanged prompt costs nothing.
- **Spend cap:** `--max-usd` (default 0.25) adds up the cost of the token usage actually returned and stops before
  going over. `--subset N` runs the first N cases while tuning.
- Explanations are not auto-scored. 10 are read by hand against the bare text (≈ $0.05).

Testing budget (estimates):

| Item | Cost |
|---|---|
| Unit and route tests (fakes) | $0 |
| Prompt tuning on a 10-case subset, ~6 runs | ~$0.20 |
| Full 50-case runs, ~3 | ~$0.45 |
| 10 hand-checked explanations | ~$0.05 |
| **Total v2.0 testing** | **≈ $0.70** |

**Targets** (on this set): main-section hit rate ≥ 80%, recall@5 ≥ 70%, no-match accuracy ≥ 80%. Below target after
tuning, the owner decides whether to ship with the honest figure shown or to try approach C.

### 5.6 Safety rules added in v2.0

- Section numbers shown only if `corpus.known()` accepts them. Bare text only from `app/data/sections.json`, never
  from the LLM.
- Every reason and explanation goes through `strip_citations`.
- The page always shows "Suggestions — verify against the bare act" / "सुझाव — मूल अधिनियम से जाँच लें" and
  "not legal advice".
- Nothing from the finder flows into a draft.
- The story is never logged. Test-set stories are fictionalised.

## 6. Build order (v2.0 phases)

- **Phase 8, corpus and test set:** sections.json + corpus module; the 50-case test set; the scoring script
  (cache + spend cap), tested with fakes.
- **Phase 9, engine:** shortlist step + baseline score + prompt tuning; explain-fit step.
- **Phase 10, web:** `/sections` pages, storage, HTMX explain, dictation, accuracy figure, home link, README.
- **Phase 11, release:** whole-branch review, fixes, merge `feat/v2-section-finder` → `main` with the owner's
  go-ahead, deploy.

## 7. Left to the builder

- PDF parsing approach and library (dev-only), as long as the spot-checks pass word for word.
- Exact prompts, the `max_completion_tokens` values and the prompt-version scheme.
- Which judgments to use, within the mix in §5.5.
- Page copy (bilingual) and the partials' structure, within the design system.
- Whether shortlist reasons are shown in Hindi when the UI is Hindi (default: yes, in the UI language).
