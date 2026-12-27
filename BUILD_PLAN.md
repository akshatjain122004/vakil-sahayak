# Vakil Sahayak — Build Plan

Hindi-first, voice-first AI assistant for district-court advocates.
Deployed free on Render + Neon + cron-job.org.

## Versions

| Version | Scope | Phases | Branch | Status |
|---|---|---|---|---|
| **1.0** | MVP: voice → draft, deadlines, cases, briefing, Telegram, IPC → BNS | 1–7 | merged into `main` | ✅ Released 2026-12-19 (demo video pending) |
| **2.0** | Section finder: describe a problem → suggested BNS / NI Act 138 sections with bare text and "explain fit" | 8–11 | merged into `main` | ✅ Released 2026-12-21 |

**v1.0 documents**
- Design spec: `docs/superpowers/specs/2026-12-09-advocate-assistant-design.md`
- Detailed task plan: `docs/superpowers/plans/2026-12-09-vakil-sahayak.md`

**v2.0 documents**
- Design spec (the authority for v2.0): `docs/superpowers/specs/2026-12-19-section-finder-design.md`
- Detailed task plan: `docs/superpowers/plans/2026-12-19-section-finder.md`

**Repo:** https://github.com/akshatjain122004/vakil-sahayak. `main` is the released, deployed branch. v2.0 work happens on `feat/v2-section-finder`.

This file tracks status. **Update it at the end of every task** (see "How to update" at the bottom).

---

## Status at a glance

| Phase | Name | Tasks | Status |
|---|---|---|---|
| 1 | Drafting core | 1–7 | ✅ Complete |
| 2 | Workspaces & web drafting | 8–10 | ✅ Complete |
| 3 | Practice management | 11–12 | ✅ Complete |
| 4 | Messaging & scheduled jobs | 13–15 | ✅ Complete |
| 5 | Hardening & deployment | 16–17 | ✅ Complete |
| 6 | Telegram voice & launch | 18–19 | ✅ Complete |
| 7 | Final review & release | — | 🟡 Demo video pending |
| **v2.0** | | | |
| 8 | Corpus & test set | 20–22 | ✅ Complete |
| 9 | Finder engine | 23–24 | ✅ Complete |
| 10 | Section finder web | 25–26 | ✅ Complete |
| 11 | v2.0 review & release | — | ✅ 2026-12-21 |

**Next task:** the owner reviews the redesign on `design/change` (branched from `fix/remaining-minors`, so it contains that branch); merge both into `main` only on the owner's word. Before that: merge `fix/remaining-minors` (the last deferred minors, 2026-12-21) into `main` once the owner says so. Still open from v1.0: record the demo video.
**Test suite:** 494 passing (`uv run pytest -q`) on `design/change` (2026-12-27); 472 on `fix/remaining-minors`.
**Live:** https://vakil-sahayak.onrender.com (`/healthz` → `{"ok":true}`, checked 2026-12-21 after the v2.0 deploy).

Legend: ✅ complete · 🟡 in progress · ⬜ not started · ⛔ blocked

---

## Definition of done (applies to every task)

A task is complete only when **all** of these are true:

1. Its tests were written first and **watched fail** before the code existed (TDD).
2. Every test the detailed plan names for the task exists and passes.
3. The **full suite** passes: `uv run pytest -q` shows 0 failures.
4. Every `Expected:` line in the detailed plan was checked against real output, including the manual checks against real APIs where listed.
5. Nothing breaks the **safety invariants** below.
6. Any deviation from the plan is recorded in the **Decision log** at the bottom.
7. The work is committed on the version's working branch (v1.0: `feat/mvp`, v2.0: `feat/v2-section-finder`) with the plan's commit message plus the co-author line, and pushed.
8. This file is updated: task status, completion date, test count and "Next task".

## Safety invariants (never break)

- Every draft, .docx and timeline shows **"Draft — for advocate review"** (Hindi: "प्रारूप — अधिवक्ता द्वारा जाँच हेतु").
- Statutory dates come **only** from `app/deadlines/`, never from the LLM. The UI shows "verify before relying" next to them.
- **No case-law citations** in drafts. All LLM narrative goes through `strip_citations`.
- Legal structure lives in templates (`app/templates/drafts/<doc_type>/<lang>.txt.j2`). The LLM fills only the declared narrative slots.
- IPC→BNS answers come only from `app/data/ipc_bns.json`, compiled by hand from the official table. Unknown sections answer "not in table".
- Every workspace query is scoped by `advocate_id`. One visitor never sees another visitor's data.
- No runtime writes to local disk except temp files deleted in the same call. No in-process scheduler (Render free tier).
- API keys stay in env vars and are never rendered to HTML. Seed data is fictional.

**Added in v2.0 (section finder):**
- A section is shown only if `app/sections/corpus.py` finds it in `app/data/sections.json`; any other number the LLM returns is dropped.
- Bare-act text comes only from `app/data/sections.json`, never from the LLM.
- Every finder reason and explanation goes through `strip_citations`; no case law.
- The finder page always shows "Suggestions — verify against the bare act" / "सुझाव — मूल अधिनियम से जाँच लें" and "not legal advice".
- Nothing from the finder flows into a draft automatically.
- The client's story is never logged. Test-set stories are fictionalised; labels come from judgments, and the page never claims advocate review.

---

## Phase 1 — Drafting core ✅

**Goal:** the non-web engine that turns facts into a correct draft and timeline.

**Phase exit criteria:** ✅ Section 138 timeline, amounts in words, fact validation, templates → .docx, LLM extraction and narrative, and Sarvam transcription all work and are tested. The real-API checks passed.

| # | Task | Completion requirements | Status |
|---|---|---|---|
| 1 | Scaffold, config, DB, `/healthz` | `GET /healthz` → `{"ok": true}`. `Settings` loads `.env`. `.env.example` has no secrets. | ✅ 2026-12-09 |
| 2 | Section 138 deadline calculator + .ics | Notice +30 days. Payment +15 days from delivery. Complaint = cause of action + 1 calendar month, clamped to month end. Sunday/holiday → next working day. Estimated-delivery path. `cheque_stale` / `notice_late` / `notice_deadline_passed` warnings. Valid CRLF .ics. | ✅ 2026-12-09 |
| 3 | Amount formatting & words | `₹2,50,000`. "Two Lakh Fifty Thousand Rupees Only". "दो लाख पचास हज़ार रुपये मात्र". Full Hindi 1–99 table. | ✅ 2026-12-09 |
| 4 | Doc-type registry & validation | 4 doc types (`s138_notice`, `legal_notice`, `affidavit`, `bail_application`). Required fields → `missing`. Future dates → `future_date`. Cheque or presentation after memo → `order`. | ✅ 2026-12-09 |
| 5 | Templates & .docx renderer | s138 en/hi templates. `[[center]]`/`[[right]]`/`[[bold]]` markup. A4. Review label first. Devanagari `w:cs` font. Missing narrative raises. | ✅ 2026-12-09 |
| 6 | LLM extraction & narrative | Structured outputs into the fact models, with today's date in the prompt. Narratives cover only the declared slots. `strip_citations`. API errors → `LLMUnavailable`. **Real check:** the Rathore dictation gives 250000 / 2026-11-01 / 2026-11-15. | ✅ 2026-12-09 |
| 7 | Audio + Sarvam STT | webm/mp4/ogg → 16 kHz mono WAV. 25 s chunks (Sarvam limit 30 s, verified). >90 s → `AudioTooLong`. HTTP or network errors → `TranscriptionFailed`. | ✅ 2026-12-09 |

## Phase 2 — Workspaces & web drafting ✅

**Goal:** a visitor opens the site, gets a private demo workspace, and goes from voice to a downloadable draft in the browser.

**Phase exit criteria:** ✅ on desktop Chrome, record the Rathore dictation → confirm facts → download Hindi and English .docx and .ics. All 4 doc types render in both languages. Another workspace's drafts return 404.

| # | Task | Completion requirements | Status |
|---|---|---|---|
| 8 | Data model, workspaces, mock eCourts | Signed `vs_ws` cookie. First visit seeds 15 fictional cases (4 today, 2 past-due, no Sundays, 16-character CNRs). Stale or tampered cookie → fresh workspace. Reset reseeds. `/w/{token}` magic link. | ✅ 2026-12-09 |
| 9 | Drafting web flow | `/drafts/new` → transcribe (HTMX) → `POST /drafts` → confirm (missing fields in red) → result. `/docx?lang=` rebuilt on demand, plus "other language". `/ics`. New matter auto-creates a pre-litigation Case + Client. s138 saves 5 Deadlines. Transcription failure offers typed input. Cross-workspace → 404. Advocate name prefilled from the workspace. **Manual:** a real recording on desktop Chrome, and the Hindi .docx renders in Word/LibreOffice. | ✅ 2026-12-09 (real OpenAI + Sarvam; Hindi .docx checked in LibreOffice; live mic recording in Chrome checked by the owner) |
| 10 | Legal notice, affidavit, bail templates | en + hi for all 3. Bail: "480 BNSS" for magistrate, "483 BNSS" for sessions, with a `# verify` note. All render with StrictUndefined, and the .docx opens. | ✅ 2026-12-09 |

## Phase 3 — Practice management ✅

**Goal:** the advocate's day: today's cases by court, hearings, the IPC→BNS lookup.

**Phase exit criteria:** ✅ the dashboard shows today's cases grouped by court, past-due cases, and deadlines for the next 7 days. A simulated hearing updates the next date. IPC 420 → BNS 318(4).

| # | Task | Completion requirements | Status |
|---|---|---|---|
| 11 | Dashboard, case detail, hearings | Home: privacy notice, today's cases by court, past-due with "Refresh (mock eCourts)", upcoming deadlines, new draft, reset, Hindi/English toggle. Case page: hearings, deadlines, simulate hearing, add CNR (16 alphanumeric, uppercased, else 400), edit client phone and channel. `record_hearing` returns `(Hearing, Delivery \| None)`. Cross-workspace → 404. | ✅ 2026-12-09 |
| 12 | IPC → BNS mapper | ≥50 sections compiled **by hand from the official MHA/BPR&D table**, with source and date in the JSON. Accepts "IPC 498-A", "498a", "धारा 420". 420→318(4), 302→103(1), 498A→85, 379→303(2). Unknown → "not in table". | ✅ 2026-12-09 (63 sections) |

## Phase 4 — Messaging & scheduled jobs ✅

**Goal:** the 7 am briefing and client next-date updates, over Telegram and WhatsApp links.

**Phase exit criteria:** ✅ a linked Telegram account gets `/today` and the scheduled briefing. A simulated hearing sends the Hindi client update (Telegram, or a `wa.me` link). Calling the briefing job twice sends once.

| # | Task | Completion requirements | Status |
|---|---|---|---|
| 13 | Messages & Notifier | `normalize_in_phone`: "+91 98290 12345" / "09829012345" / "9829012345" → `919829012345`, invalid → None. Exact Hindi client-update text with Hindi month names. Briefing grouped by court. Telegram failure falls back to a WhatsApp link. | ✅ 2026-12-09 |
| 14 | Telegram bot, linking, client updates | Webhook verifies the secret header (403 otherwise) and runs the handler in the background. `/start adv_…`, `/start cli_…`, bad token → "expired". `/today`. "Send briefing now". Deep links on home and the client card. `scripts/poll_telegram.py` for local dev. **Manual:** a real bot links and replies. | ✅ 2026-12-09 (real @vakil_sahayak_bot via poller: advocate link, /today, Send briefing now, client link, hearing → Telegram update, all checked by the owner) |
| 15 | Cron job endpoints | `POST /jobs/briefing` and `/jobs/cleanup` need `X-Jobs-Secret` (403 otherwise). Briefing is idempotent through the unique `BriefingLog`; a failed send can be retried. Cleanup deletes workspaces idle for 7+ days and old usage rows. | ✅ 2026-12-09 (dev server: briefing job sent 1 to the real linked chat, then 0; no header → 403) |

## Phase 5 — Hardening & deployment ✅

**Goal:** a public, free, abuse-resistant deployment.

**Phase exit criteria:** ✅ the live `https://vakil-sahayak.onrender.com` works on a phone (microphone included). The Telegram webhook is set. 3 cron-job.org jobs return 200. Spend caps are enforced.

| # | Task | Completion requirements | Status |
|---|---|---|---|
| 16 | Spend caps, rate limit, privacy | 10 STT and 20 LLM runs per workspace per day. Global daily cap (`GLOBAL_DAILY_CAP`). 30 POST/min per IP on `/drafts*` → 429. At the cap: "Demo limit reached for today", while cases, mapper and briefing keep working. Privacy notice on home and new-draft. Clips over 90 s get a clear message. | ✅ 2026-12-09 (dev server: 31st POST → 429) |
| 17 | Deploy: Render + Neon + cron-job.org | Dockerfile (python 3.12-slim + ffmpeg). `render.yaml` (free, docker, `/healthz`). Suite passes against Neon Postgres. Live site works on a phone. `set_webhook.py` → pending 0. Cron jobs: briefing 07:00 IST, cleanup 03:00, healthz every 10 min. README deploy section. | ✅ 2026-12-10 (live on Render; 58 DB tests on Neon + full suite on local Postgres 16; owner checked phone mic, Telegram /today, 3 cron jobs) |

## Phase 6 — Telegram voice & launch ✅

**Goal:** dictate to the bot and get a .docx back. Polish everything for the demo.

**Phase exit criteria:** ✅ (iPhone Safari not tested; see decision log) a real Hinglish voice note to the bot returns a .docx within about a minute. The real-phone checklist passes on Android Chrome and iPhone Safari. README and demo script are done.

| # | Task | Completion requirements | Status |
|---|---|---|---|
| 18 | Telegram voice → draft | `/draft <type>` (10-minute memory, default s138). Voice/audio → quota → transcribe → extract. If complete, sends the .docx with the review caption and the timeline. If incomplete, sends a `/w/{token}?next=/drafts/{id}/confirm` link. Unlinked chats are ignored. Quota and audio errors get friendly replies. | ✅ 2026-12-10 (live: owner sent real Hinglish voice notes from a phone; `/draft affidavit` and `/draft s138` both returned a .docx; `/draft` choice moved to the database after the first live test; `/` command menu added) |
| 19 | E2E on real phones, README, demo script | Full suite green. The real-phone checklist passes (4 doc types, WhatsApp link, Telegram briefing, mapper, reset). `docs/demo-script.md` (2-minute shot list). README: what it is, live URL, architecture, local setup, safety design, limitations. || ✅ 2026-12-10 (README, `docs/demo-script.md`, 4 screenshots. Owner's phone checklist on the live site: all 4 doc types in Hindi and English, WhatsApp client update, Telegram briefing, IPC → BNS, reset all pass. It found one bug (English amount words and spoken address numbers in Hindi drafts), fixed in 46fc786. Checked on Android only; iPhone Safari not tested) |

## Phase 7 — Final review & release 🟡

**Exit criteria:**
- [x] A whole-branch code review by a fresh reviewer, covering the detailed plan's "Review Focus" section (2026-12-10).
- [x] Critical and Important findings fixed, each with a test written first and the suite green (R1–R6, 2026-12-10).
- [x] Minor findings recorded below under "Deferred minors".
- [x] `feat/mvp` merged into `main` with the owner's approval and deployed; `render.yaml` now deploys `main` (2026-12-19).
- [ ] Demo video recorded.
- [ ] Stretch, only if time remains: CrPC→BNSS and Evidence Act→BSA tables.

### Whole-branch review (2026-12-10)

A fresh reviewer read `f56412c..0136fca` (123 files). Verdict: **merge after fixes**. No Critical findings; every safety invariant holds. Six Important findings, each fixed test-first:

| # | Finding | Fix | Status |
|---|---|---|---|
| R1 | An amount (or age, demand days, FIR year) of 0 or less gave a 500 after quota was charged (`amount_in_words` raises) | `validate_facts` returns an `invalid` issue for these fields when ≤ 0 | ✅ 2026-12-10 |
| R2 | `.ics` UIDs were the same for every s138 draft created on one day, so importing a second file replaced the first matter's events | UID is now `{key}-{due}-d{draft_id}@vakilsahayak`; `DTSTAMP` is the download time | ✅ 2026-12-10 |
| R3 | `strip_citations` kept "Arnesh Kumar's case", "2014 Cr.L.J. 123", "Hon'ble Supreme Court has held…" and Hindi equivalents | Also strips sentences naming the Supreme/High/Apex Court, "precedent", "laid down", "held that", "ruling", "<Name>'s case" (not Applicant/Accused/Prosecution…), more law reports (Cr.L.J., ILR, JT, DLT, RCR, MPLJ) and Hindi सर्वोच्च/उच्च/उच्चतम न्यायालय, न्याय दृष्टांत, विधि व्यवस्था, प्रतिपादित, अभिनिर्धारित, नज़ीर. Tests pin ordinary grounds that must stay ("held in custody", "this Hon'ble Court", "प्रार्थी के मामले में", "निर्णय तक") | ✅ 2026-12-10 |
| R4 | A workspace used only through Telegram was deleted after 7 days (`last_seen_at` never updated by the bot) | `handle_update` updates `last_seen_at` for any message from a linked chat (`_touch`) | ✅ 2026-12-10 |
| R5 | Every cookieless GET created a seeded workspace (31 rows) with no limit | At most `WS_NEW_PER_HOUR` (default 20) new workspaces per `client_ip` per hour; past that a cookieless visit gets a bilingual 429 page and creates nothing. Visitors with a cookie are never limited | ✅ 2026-12-10 |
| R6 | Audio with no duration header was decoded whole into memory before the 90 s check (a 10 MB webm is about 400 MB of WAV, which means OOM on Render), and a header could understate the length | New `decode_limited`: ffmpeg decodes at most `max_seconds + 1` s (`-t`), the length is measured from decoded samples (never the header), and that one WAV is chunked; ffmpeg/ffprobe run with a 60 s timeout. Messages now say "longer than 90 s". Checked: a 1 h, 3.3 MB headerless webm is refused after 91 s decoded, in 0.55 s with 52 MB peak RSS (reviewer measured 14 s and 128 MB before) | ✅ 2026-12-10 |

Minor findings go under **Deferred minors** below.

# Version 2.0 — Section finder

Spec: `docs/superpowers/specs/2026-12-19-section-finder-design.md`. Owner's decisions (2026-12-19): first client meeting, neutral side, BNS + NI Act 138, **no vector database** (whole BNS heading index in one prompt), test set from real judgments written by the builder, **testing under $1 of API spend**.

**v2.0 cost targets** (gpt-5.4-mini at $0.75 / 1M in, $0.075 cached, $4.50 out): shortlist ≈ $0.003, one explanation ≈ $0.005, typical query ≈ ₹1.1. Testing total ≈ $0.70: fakes for all unit and route tests, a response cache, a `--max-usd` cap on the scoring script, and tuning on a 10-case subset.

## Phase 8 — Corpus & test set ✅

**Phase exit criteria:** ✅ `app/data/sections.json` holds every BNS section and NI Act 138 with exact text (spot-checks match the PDF word for word). The test set has about 50 cases (about 40 criminal, about 10 civil) with sources. The scoring script runs on fakes, with its cache and spend cap tested.

| # | Task | Completion requirements | Status |
|---|---|---|---|
| 20 | Bare-act corpus: `scripts/build_sections.py`, `app/data/sections.json`, `app/sections/corpus.py` (`load`, `get`, `index_text`, `known`) | Section count matches the act; about 10 sections match the PDF word for word; `known("BNS 318(4)")` true, `known("BNS 999")` false; index under 8k tokens | ✅ 2026-12-19: 358 BNS + NI 138; all 358 BNS sections match a second extractor (pdftotext) word for word, s.318 checked against the page image; index 23,849 chars |
| 21 | Test set: `evals/section_finder/cases.jsonl` from Indian Kanoon judgments; IPC labels converted through `ipc_bns.json`, with missing IPC sections added from the official table | About 50 cases, each with source URL, court and year; stories rewritten with fictional names; labels are sections the court found made out; validator test: every expected ref is `known()` | ✅ 2026-12-20: 46 cases (36 criminal, 10 civil; 23 Hinglish, 13 English, 10 Hindi) from 46 judgments; IPC 170 → BNS 204 added to `ipc_bns.json` |
| 22 | Scoring script `scripts/eval_section_finder.py`: recall@5, main-section hit rate, no-match accuracy, section-level matching; response cache; `--max-usd`, `--subset` | Tested with a fake shortlister: metrics on a toy set, cache hit means no call, the cap stops the run | ✅ 2026-12-20: `app/sections/evaluate.py` (`score_case`, `run`, `Scores`), `TokenUsage` in `app/drafting/llm.py`, 9 tests on fakes ($0); script exits 2 until Task 23's finder exists |

## Phase 9 — Finder engine ✅

**Phase exit criteria:** on the full set, main-section hit rate ≥ 80%, recall@5 ≥ 70%, no-match accuracy ≥ 80% (or the owner accepts the measured figure). Measured cost per call recorded. 10 explanations hand-checked against the bare text.

| # | Task | Completion requirements | Status |
|---|---|---|---|
| 23 | Shortlist step `app/sections/finder.py` (`Shortlister`): cached index prompt, low reasoning effort, unknown refs dropped, no-match / civil hint | Fake-based tests for validation and no-match; real-API check records token usage; baseline + tuned scores logged in the decision log | ✅ 2026-12-20: prompt s1 on all 46 cases: main-section hit 86%, recall@5 78%, exact sub-section 27%, no-match 90% (all targets met, no tuning needed); ≈ $0.0017 per shortlist call with caching; recorded in `app/data/finder_eval.json` |
| 24 | Explain-fit step (`FitExplainer`): ingredients met / unclear / not met, 2–4 client questions, UI language, `strip_citations` | Fake-based tests incl. citation stripping and Hindi; 10 real explanations read against the bare text | ✅ 2026-12-20: `FitExplainer` + `clean_explanation`; 10 live explanations (5 English, 5 Hindi) read by hand: no citations, no invented facts, statuses defensible; prompt fixed twice (output language, invented ingredients), re-checked live; ≈ $0.0035 per explanation |

## Phase 10 — Section finder web ✅

**Phase exit criteria:** ✅ (local tunnel, not the live site) on the live site (phone), type or dictate a problem → candidates with bare text → "explain fit" works; reload doesn't charge again; quota and LLM-down paths show v1 messages; another workspace's query is 404.

| # | Task | Completion requirements | Status |
|---|---|---|---|
| 25 | `FinderQuery` table; `GET/POST /sections`, `GET /sections/{id}`, HTMX `POST /sections/{id}/explain` (htmx pinned with SRI or self-hosted); dictation via `/drafts/transcribe`; quotas and rate limit | Route tests: workspace scoping, quota refusal, cached explanation not re-charged, labels present, no unknown refs rendered | ✅ 2026-12-20: pages, `FinderQuery`, self-hosted htmx 2.0.4, shared `_recorder.html`; 19 route tests on fakes; local real-API check: shortlist → explain (4 s) → second click from cache (0.01 s) → reload shows it, 2 llm counted, story absent from the server log; `tests/routes` 75/75 on Postgres 18 (throwaway Neon branch, deleted after) |
| 26 | Accuracy figure on the page, home link, README section, docs; real-phone check | Figure matches the last full scoring run; checklist passes on Android Chrome | ✅ 2026-12-20: accuracy line ("Tested on 46 cases from published judgments: main section in the top 5 in 86%") on both finder pages via `load_eval()`, home link, README; owner's phone check passed on Android Chrome over a cloudflared quick tunnel (typed + dictated Hinglish, bare text, explain fit, Hindi toggle): 3 finder calls, 2 transcriptions |

## Phase 11 — v2.0 review & release 🟡

**Exit criteria:**
- [x] Whole-branch review by a fresh reviewer; Critical and Important findings fixed test-first. (2026-12-20: 0 Critical, 2 Important fixed, 6 Minor deferred)
- [ ] `feat/v2-section-finder` merged into `main` with the owner's approval, deployed, live check done.

---

## Decision log (rulings made during the build)

Each entry: what was decided, why, and the cost if wrong.

| Task | Decision | Why | Cost if wrong |
|---|---|---|---|
| Setup | Fresh repo, all work on `feat/mvp` | Keep `main` clean | None |
| 7 | `CHUNK_SECONDS = 25` | Sarvam's sync STT limit is 30 s (verified live: 35 s → HTTP 400) | None |
| 8 | Seeded demo clients have no phone number | A random number could belong to a real person | WhatsApp opens the contact picker until a phone is added |
| 8 | On Sundays, "today's" seeded cases are dated Monday | Courts don't sit on Sunday | Sunday visitors see no cases today |
| 8 | Timestamps are tz-aware UTC (`clock.utcnow`) | SQLModel 0.0.50 rejects naive datetimes | None |
| 8 | Cookie holds the signed advocate **token**, not the id | SQLite reuses ids, and tokens can't be guessed | None |
| 9 | `draft_docx(session, draft, lang, writer)` takes a session and writer | Writing the other language's narrative once and caching it needs both | None |
| 9 | `narratives_json` is keyed by language: `{"hi": {slot: text}}` | One shape for the original and the "other language" cache | None |
| 9 | Notice date and s138 dispatch date are the draft's creation day (IST) | The .docx is rebuilt on demand, so its date must not drift with the download day | A draft confirmed days after it was created gets the earlier date |
| 9 | New `FactIssue` code `invalid` for values that don't parse. Amounts accept "₹2,50,000" | Typing "dhai lakh" into a number field must not crash, and must keep what was typed | None |
| 9 | Client phone is stored as typed | `normalize_in_phone` arrives in Task 13 | Unnormalized phones until Task 13 |
| 9 | `get_notifier` added in Task 13, not Task 9 | The Notifier type doesn't exist yet | None |
| 9 | New Draft lists only doc types with both en and hi templates | Templates for the other 3 arrive in Task 10 | None |
| 10 | The bail "verify" note is a Jinja comment `{# verify … #}` | A note in the template must never print into a draft | None |
| 10 | Bold runs also get `w:bCs` (fix to the Task 5 renderer) | Word only bolds Devanagari through the complex-script flag, so Hindi headings were not bold | None |
| 10+ | Hindi drafts show free-text facts (names, addresses, bank, return reason) in Devanagari. The narrative writer returns them as `facts_hi` in the same call; stored facts, the confirm page and case titles stay as typed | Owner found English names inside the Hindi notice | A transliterated name can be misspelt: the advocate reviews the draft (review label) |
| 13 | Hindi briefing stages are translated through a small fixed map (`STAGE_HI`, e.g. evidence → साक्ष्य); unknown stages stay as stored | The spec's example reads "(साक्ष्य)", but stored stages are English | A stage outside the map shows in English |
| 13 | Several cases in one court go on one line, joined by "; ". A case with no court is listed under "बिना कोर्ट" / "No court" | The brief says one line per court; pre-litigation matters have no court | None |
| 13 | The briefing ends with "verify before relying" under deadlines, then the review label; the no-cases line carries the date: "(09.12.2026) आज कोई केस सूचीबद्ध नहीं है।" | Safety invariant on statutory dates; the date keeps the empty briefing tied to its day | None |
| 13 | `normalize_in_phone` also requires 6–9 after a 91 prefix | "91" + a non-mobile number is not a valid Indian mobile | None |
| 13 | Phone is normalized when a link is built, not on client edit; `record_hearing` still returns `(Hearing, None)` | Wiring client updates into hearings is Task 14 | Phones stay stored as typed |
| 13 | `get_notifier` gives a Notifier with no Telegram channel when `TELEGRAM_BOT_TOKEN` is empty | Local and test runs without a bot fall back to WhatsApp links | None |
| 14 | After a hearing the page redirects with `?sent=telegram\|link\|fallback`; the WhatsApp link is rebuilt from stored data on GET | No resubmit on reload, and the query string can never carry a URL | None |
| 14 | `refresh_case` returns `(Hearing, Delivery \| None) \| None`; the mock eCourts refresh also sends the client update | One path for every new next date | None |
| 14 | Linking a chat to a workspace unlinks it from any other workspace | `/today` must know which workspace a chat means | Linking a second workspace moves the briefing |
| 14 | Link tokens are not rotated after use; "expired" means the token is unknown (workspace reset or cleaned up) | The deep link on the home page stays valid | A forwarded link can re-link a chat |
| 14 | Webhook answers 403 when `TELEGRAM_WEBHOOK_SECRET` is empty; compare is constant-time | Never run an unauthenticated webhook | None |
| 14 | `BotDeps` fields for STT/LLM are optional (used from Task 18); updates without text are ignored for now | Task 18 adds voice | None |
| 14 | `TelegramChannel.call(method, timeout, ...)` is public; the poller silences httpx INFO logs | The poller needs `getUpdates`/`deleteWebhook`; httpx logs URLs, which carry the token | None |
| 15 | "Send fails" means the Delivery is not `sent` (a Telegram error falls back to a link); the claim is released then, and also if sending raises | `Notifier.send` doesn't raise on Telegram errors | None |
| 15 | Jobs answer 403 when `JOBS_SECRET` is empty; compare is constant-time | Never run open job endpoints | None |
| 15 | Usage rows are kept for today and the 2 days before (IST); older ones are deleted | "Older than 2 days" | None |
| 15 | Only web visits update `last_seen_at`; Telegram use does not (**superseded in Phase 7, R4**) | As planned | A workspace used only through Telegram is deleted after 7 days |
| 15 | Cleanup compares tz-aware `now - 7 days` with `last_seen_at` | Works on SQLite; Postgres is checked when the suite runs on Neon in Task 17 | Wrong cutoff on Postgres until then |
| 16 | Confirm uses quota only when the form is complete (just before the narrative LLM call), and before the draft is changed | Fixing a typo in an incomplete form must not burn quota; a refused confirm must not leave new facts with an old narrative | None |
| 16 | The "other language" narrative (written once per draft on first .docx/preview) is not counted | It is cached and bounded by the drafts already counted | One extra LLM call per draft per day at most |
| 16 | Quota rows are created first, then locked in a fixed order (workspace, global stt, global llm) | A commit while creating a row would release earlier locks; fixed order avoids deadlocks | None |
| 16 | Transcribe over quota answers 200 with the limit message in the transcript box (keeps typed text); extract and confirm answer 429 | The recorder swaps in the 200 partial; the full pages show the message | None |
| 16 | Rate-limit key is the **first** `X-Forwarded-For` entry, as planned | As planned | If Render appends to a client-sent header, the key can be spoofed; check headers on Render in Task 17. Spend caps still hold |
| 16 | The recorder shows "Too many requests" on 429 instead of "could not transcribe" | Clearer | None |
| 16 | Telegram voice quota is left to Task 18 | Voice drafting arrives there | None |
| 17 | `render.yaml` deploys branch `feat/mvp`; `main` stays untouched until the owner merges | No merge without the owner's go-ahead | None |
| 17 | `make_engine` rewrites `postgres://` URLs to `postgresql+psycopg://`; no `options` startup parameter | Neon hands out plain URLs; its pooled endpoint rejects `options`. Timestamps are read back as UTC, which Neon sessions default to (checked live) | Wrong times if Neon's default zone changes |
| 17 | `tests/conftest.py` honours `TEST_DATABASE_URL` (drops tables) | To run the suite on Postgres | Must only point at an empty database |
| 17 (post-deploy) | Rate limit keys on `True-Client-IP` / `CF-Connecting-IP` before `X-Forwarded-For` | Live check: forged `X-Forwarded-For` bypassed the limit on Render; forged edge headers are overwritten or blocked | None |
| 17 (post-deploy) | `telegram_chat_id` is `BigInteger`; Neon columns altered to `bigint` by the owner | Real chat ids are 10 digits: Postgres `integer` rejected `/start` ("integer out of range"). SQLite never showed it | None; full suite also passes on Postgres 16 |
| 17 (post-deploy) | The matter picker is a scrollable radio list, not a `<select>` | A 16-option select misbehaved on the owner's phone | None |
| Owner request | New workspaces default to **English**; this also defaults draft and briefing language. Client updates stay Hindi | Owner asked for English as the default display language | Existing workspaces keep their saved language |
| 18 | Quota is charged step by step, as on the web: stt just before the download, llm just before extraction, llm again just before the narrative (through `confirm_draft`'s `charge`), not all at once | Nothing is charged for a step that never runs; same counting as the web flow | One voice note to a complete draft uses 1 stt + 2 llm |
| 18 | An incomplete draft's reply lists every issue (missing, future date, order, invalid) in Hindi and English, then the `/w/{token}?next=/drafts/{id}/confirm` link | Validation can fail for more than missing fields | None |
| 18 | `/w/{token}` honours `next` only for a local path (`/x`); `//host`, `/\host` and full URLs go to `/` | Prevents an open redirect | None |
| 18 | The .docx is sent in the workspace language only; the other language stays on the web result page | One file per voice note keeps the chat readable | The advocate opens the web page for the other language |
| 18 | `/draft` needs a linked chat; an unknown type lists the 4 choices. The choice is stored per chat in the new `ChatDraftChoice` table for 10 minutes (the plan said "in memory") | Owner's live test: `/draft affidavit`, then a voice note, came back as an s138 form, because the in-memory choice was lost when Render restarted. The free-tier rule forbids in-process state | None; the new table is created by `create_all` at startup, so no migration |
| 18 | Voice notes over 10 MB (Telegram's `file_size`) are refused before download | Same cap as web uploads | None |
| 18 | Bot replies are bilingual (Hindi line, then English), like the existing bot messages | Consistency | None |
| Owner request | Telegram "/" command menu: `/draft`, `/today`, `/help` with English (default) and Hindi descriptions, registered through `setMyCommands` by `scripts/set_webhook.py` (run 2026-12-10, live) | Owner wanted suggestions on typing "/", like Claude Code | None |
| 19 | The demo dictation extends the spec's Rathore transcript (same names, amount, dates) so only the drawer's address is missing | The spec's version leaves 5 required fields empty, too many to type on camera | None |
| 19 | README screenshots are taken from a local server with fictional seed data (headless Chromium, 390 px wide); no draft-result screenshot, since that needs paid API calls | Cheap and reproducible | The README lacks a picture of the finished draft until the owner adds one |
| 19 (phone checklist) | Hindi drafts got the amount in **English** words ("₹2,50,000 (Two Lakh Fifty Thousand Rupees Only)") inside the Hindi narrative, in the s138 and legal notices. The writer now gets amount words in the draft's language, and any English amount words left in a Hindi narrative are replaced in code | `_display_facts` always used English words and the prompt says to copy amounts exactly | None; real OpenAI check gives "₹2,50,000 (दो लाख पचास हज़ार रुपये मात्र)" |
| 19 (phone checklist) | The extraction prompt now writes numbers inside addresses and identifiers as digits ("Forty Five, Sector Eleven" → "45, Sector 11") | Sarvam transcribed "45" as "forty five", and the extractor kept the words, so both languages showed "Forty Five" | Drafts made before this fix keep their stored facts and cached narrative; make a new draft |
| 19 | Phase 6 closed with the checklist run on Android only; iPhone Safari is untested | Owner's call to mark Task 19 done | Safari's microphone recording (MediaRecorder gives mp4 there) may fail; typed facts still work |
| Owner request | UI redesign ("cause list"): stamp-paper ground, court-ink text, one red-tape accent, manila court plaques; Tiro Devanagari Hindi + Mukta; ruled rows instead of cards; draft preview as legal paper with a red margin. New `tt()` for short inline words without the English gloss. Home heading reads "Today's cause list" | Owner asked for a more distinctive, better-looking frontend | None; all text strings the tests pin are unchanged except that heading |
| 10+ | Devanagari facts with different digits from the original are dropped. Identifiers (cheque no., FIR no., sections, phone) are never converted | An LLM must not change house numbers or identifiers | None |
| 10+ | The writer gets display-formatted facts (DD.MM.YYYY, ₹2,50,000) and a per-doc-type voice (notices: "you" / "my client", never complainant/accused) | The narrative used ISO dates and complaint terms inside a notice | None |
| 11 | New `get_today` dependency (`app/deps.py`), used by workspace seeding and all pages | Tests pin the date, so fixed dates like 2026-12-14 never go stale | None |
| 11 | `record_hearing` returns `(Hearing, None)` until the notifier is wired in Task 14 | The `Delivery` type arrives in Task 13 | None |
| 11 | A simulated hearing is dated today, and its next date must be after today (else 400) | A next date in the past would immediately be past-due again | None |
| 11 | Client phone: loose format check (digits, spaces, +, -), stored as typed | `normalize_in_phone` arrives in Task 13 | Unnormalized phones until Task 13 |
| 11 | "Send briefing now" is shown disabled ("coming soon") | Telegram is wired in Task 14 | None |
| 11 | Home also has a collapsed "All other cases" list (upcoming + pre-litigation) | Otherwise cases not listed today are unreachable from the dashboard | None |
| 12 | Source: the CAPT Bhopal (BPR&D) "Correspondence Table and Comparison Summary of BNS to IPC" (June 2024), read from a Kerala Prisons (govt) copy | No MHA-hosted table was found; CAPT Bhopal is BPR&D's police training academy | If MHA's own table differs anywhere, those rows need re-checking |
| 12 | The PDF is a scan with no text layer, so Claude transcribed each row by reading the page images. Every entry stores its PDF `page` | No OCR installed; values are read from the source, not recalled | A misread digit: the owner should spot-check against the cited page |
| 12 | Cross-checked against the Rajasthan State Judicial Academy reference material (May 2024): 13 overlapping sections: 12 match exactly, and for 363A it gives the finer sub-section 139(2) | No Rajasthan Police table found online; RSJA is the Rajasthan source | None |
| 12 | IPC 366 left out | The source's subject text for 366 → BNS 87 doesn't fit the section, so the row is suspect | One fewer section (63 remain) |
| 12 | `ipc_title` = `bns_title` = the table's Subject column | The table gives one subject per row | IPC headings that BNS reworded show the BNS wording |
| 10 | Affidavit says "S/o / D/o / W/o" (Hindi "पुत्र / पुत्री / पत्नी") | The facts have no gender field; the advocate strikes out what doesn't apply | One more edit for the advocate |
| P7 | `.ics` UID includes the draft id (the plan fixed `{key}-{due}@vakilsahayak`) and `DTSTAMP` is the download time | Two s138 drafts made on one day had the same UIDs, so a calendar import overwrote the other matter's deadlines | Calendars that imported an old file keep those events as separate entries |
| P7 | Any message from a linked Telegram chat updates the workspace's `last_seen_at` (Task 15 had ruled that only web visits count) | The spec says "untouched for 7 days", and the bot is the voice-first channel; Telegram-only advocates lost their workspace without warning | Receiving the 7 am briefing alone still doesn't count, so a linked advocate who never writes to the bot is cleaned up after 7 days |
| P7 | New workspaces limited to 20 per IP per hour (in-memory `RateLimiter` with a 1 h window, like the drafting limiter) | Crawlers and link-preview bots could fill Neon's free storage | Advocates sharing one office or court Wi-Fi IP: the 21st new visitor in an hour waits; existing visitors are unaffected |
| P7 | Too-long audio is detected by decoding at most 91 s, so the full length is unknown; messages say "longer than 90 s" instead of "is 120 s" | Decoding a whole upload to learn its length could run Render out of memory | None |
| Post-v1 | `feat/mvp` merged into `main` (fast-forward) and `render.yaml` switched to `main`, with the owner's go-ahead (2026-12-19) | v1.0 release | Render must be confirmed in the dashboard to deploy `main` (the live code is the same either way) |
| v2.0 spec | Section finder uses **no vector database**: the whole BNS heading index (~358 sections) + NI 138 goes into one cached prompt; the LLM shortlists, code supplies exact text from `sections.json` | Owner's pick (approach B). BNS fits in one prompt; no client-vs-statute word gap; testable on SQLite | Doesn't scale past about 1,500 sections; try approach A/C then, scored on the same test set |
| v2.0 spec | Test set built from Indian Kanoon judgments by the builder, labels = sections the court found made out (IPC converted through `ipc_bns.json`) | Owner has no advocate reviewer; owner suggested using online case files | Labels are unreviewed; the page says "tested on cases from judgments", never "verified by advocates" |
| v2.0 spec | Cost limits: low reasoning effort, explanations only on request, stored results, a response cache and a `--max-usd` cap for scoring; target under $1 of testing | Owner refused a $5–10 testing budget | If low reasoning hurts accuracy, raise it for the shortlist only and re-measure |
| v2.0 spec | Pin htmx with SRI (or self-host it) in Task 25, since "Explain fit" is the first real htmx use | Phase 7 deferred minor: htmx from unpkg with no SRI | None |
| 20 | Bare acts read from India Code's new site (indiacode.gov.in, DSpace REST API); `sources[].url` points at the PDF bitstreams there | indiacode.nic.in now redirects to a single-page app; the plan's URL pattern 404s | If India Code moves the bitstreams, the URLs in `sections.json` go stale (the text doesn't change) |
| 20 | NI 138: India Code prints "thecheque" in proviso (a); stored as "the cheque". Amendment footnote markers removed; "debt of other liability" and "two years’" kept as printed | A typesetting slip, not the enacted wording; everything else is copied as printed | One word differs from India Code's PDF |
| 20 | BNS `text` omits the heading and starts after the dash; the PDF's line wrapping is joined into one paragraph per clause/sub-section/explanation/illustration; s.1(2)'s footnote marker and note dropped | Readable on a phone; the word-for-word check compares words, not line breaks | None |
| 20 | `subsections` counts numbered paragraphs, so BNS 2's definition clauses count as (1)–(39) and `BNS 2(14)` is a valid ref | That is how BNS 2 is printed and cited | None |
| 20 | pypdf (dev group) reads the PDF; the watermark, page numbers and the chapter/group headings listed in the Arrangement of Sections are dropped | Plan left the library to the implementer | None |
| 21 | 46 cases, not 50: 36 criminal + 10 civil | Validator allows 45–60; each case needs a judgment whose upheld conviction can be read off the order | Fewer data points; the set can grow later |
| 21 | Liability provisions (IPC 34 / BNS 3(5), IPC 149) are never labels | They extend liability, they don't describe the grievance | A model that suggests 3(5) gets no credit for it |
| 21 | Only sections the last court upheld are labels; wholly acquitted cases are not used; where an order names only some convictions, only those are labels | Spec §5.5: what the court found made out | Some labels may be narrower than what an advocate would plead |
| 21 | IPC 506 with the part unstated → BNS 351(2); Part II → 351(3) | The table splits 506 by part | Mislabel if a judgment's part is ambiguous |
| 21 | Added IPC 170 → BNS 204 to `ipc_bns.json` from the CAPT table p.22 (checked against the page image), with a mapper test | Spec: a missing IPC section is added from the official table, not from memory | None |
| 21 | Case `year` is the judgment's date; Delhi District Court judgments on indiankanoon.org/doc are accepted | Validator only needs an Indian Kanoon doc URL | None |
| 21 | Language mix is 50/28/22 (Hinglish/English/Hindi), not the targeted 60/20/20 | Stories were written to fit each judgment; all three languages are present | Hinglish slightly under-tested |
| 21 | Cases needing an IPC section absent from the table (e.g. 294(b)) were skipped instead of extending the table further | Keep table additions to the minimum the set needs | None |
| 22 | The script builds the shortlister with Task 23's `get_shortlister(settings)` and reads `finder.PROMPT_VERSION` (the plan text said "the real `Shortlister`"); until Task 23 lands it prints a message and exits 2 | Task 23's interface is `Shortlister(client, model)` built by `get_shortlister` | None |
| 22 | Civil case counts as correct when `no_match` is true **or** nothing is in the top 5; `misses` lists criminal main-section misses and wrong civil cases; empty groups score 0.0 | An empty list shows the advocate no section, which is the right outcome | A civil answer with `no_match` false and no refs is scored correct |
| 23 | Live check (spec §1 railway-job story, Hinglish): BNS 318, civil_hint true; usage input 6,425 / cached 0 / output 207 = $0.0058. `reasoning_effort="low"` accepted | Plan step 5 | None |
| 23 | Baseline on 10 cases (all criminal): main hit 90%, recall@5 79%, $0.019. No tuning run: the baseline beat every target, so prompt stays `s1` | Saves tuning spend; the plan allowed up to ~6 subset runs | The 10-case subset has no civil cases, so tuning would not have seen no-match anyway |
| 23 | Full run (46 cases, prompt s1): main hit 86.1%, recall@5 78.2%, exact sub-section 27%, no-match 90%; misses c10, c11, c31, c35, c36, c45; $0.061 (46 calls ≈ $0.0017 each, prompt cache hitting). Task 23 total ≈ $0.086 of the $0.50 allowance | Plan step 7 | Exact sub-section is low (27%): the index lists headings only, so the model rarely knows sub-section numbers. Headline figures are section-level by design |
| 23 | `finder._canon` accepts "Section 318(4) BNS", "u/s 318 BNS", "NI Act 138" before `corpus.normalize_ref`; a bare "318" (no act) is dropped | Review focus 1: odd ref forms; corpus stays strict | None |
| 23 | Legal points also pass `strip_citations`, and empty ones are dropped | Same rule as reasons | None |
| 24 | 10 hand-read explanations (c01 c02 c03 c05 c06 in English; c04 c08 c12 c19 c23 in Hindi), top shortlist candidate each: no citations; statuses defensible against the bare text; $0.036 (avg $0.0036/call, input ≈ 600–1,900, output ≈ 350–900 tokens; prompt too short for OpenAI's cache) | Plan step 5 | Hand reading by the builder, not an advocate |
| 24 | Prompt fix 1: a Hinglish story with English requested came back in Hinglish (c01, c05, c06), or in Hindi after a first fix. Now the system prompt ends with "Answer only in English/Hindi, whatever language the account is in" (two fixed variants) and the user message repeats it. Re-checked live: English and Hindi both correct | Spec: explanations follow the UI language | None |
| 24 | Prompt fix 2: c02 listed "whether both men are connected" as an ingredient. Rule added: only elements the section text states; who-did-what and proof go to ask_client; exceptions only when the facts raise them. Re-checked live: fixed | Spec: no invented ingredients | None |
| 24 | Prompt fix 3: the client may be the victim or the accused; elements are tested against whoever the account says did the act. c01 (BNS 340, a forged policy the client himself presented) still weighs the client, but now says it "points toward the agent". Left there | The real fault is the shortlist ranking 340 over 318 for that story; more prompt work costs money for one case | An explanation may read the client as the offender when the shortlisted section fits the other party |
| 24 | `explain` canonicalises the ref with the shortlist's `_canon` and raises `KeyError` before any API call for an unknown ref | Callers validate first; a stray ref never costs money | None |
| 24 | Task 24 spend $0.062 (10 explanations + 7 re-checks). v2.0 testing so far ≈ $0.15 of the $1 target | Cost discipline | None |
| 25 | htmx 2.0.4 self-hosted at `app/static/htmx.min.js` (sha256 e209dda5…fb447, identical from unpkg and the npm tarball); unpkg removed from `base.html` | Spec: pin or self-host; self-hosting needs no SRI upkeep | Upgrades are manual |
| 25 | An htmx explain request that hits the quota or LLM-down returns the message partial with **status 200** (a plain POST gets the full page with 429/503) | htmx 2 does not swap 4xx/5xx responses, so the message would never appear | None |
| 25 | The finder reuses v1's `LLM_DOWN` text ("The drafting service is unavailable…"), imported from `app.routes.drafts` | Brief: reuse v1 messages | The word "drafting" on the finder page |
| 25 | Explain accepts only a ref exactly as stored in the query's shortlist (canonical `BNS 318(4)`); other spellings 404 | The page only ever posts stored refs; a forged ref costs nothing | None |
| 25 | The new page reuses `drafts/_transcript.html` (label "Facts (edit freely)") so the recorder's `/drafts/transcribe` swap works unchanged | `record.js` stays as is (brief) | The placeholder example is about a cheque |
| 25 | Postgres check run on a throwaway Neon branch copied from production (owner approved, 2026-12-20): `tests/routes` 75 passed in 16 min; branch deleted afterwards, only `production` remains. Docker was not running | The tests drop all tables, so never on the production branch; the branch endpoint was checked against `.env` first | None |
| 26 | The accuracy line is hidden if `finder_eval.json` is missing or unreadable (`load_eval` → None), and shown on the form page, the result page and the explain-error page | Plan: "nothing if missing" | None |
| 26 | Phone check run on the owner's Android Chrome through a cloudflared quick tunnel to the laptop (scratch SQLite, real API keys), not a Render preview; owner reported everything working. Tunnel and app stopped right after | Owner's choice; the mic needs HTTPS | Not tested on Render itself (same code and Dockerfile as v1); iPhone Safari not tested |
| P11 | Review fix: `parse_with_usage` also turns `openai.LengthFinishReasonError` / `ContentFilterFinishReasonError` into `LLMUnavailable` | They subclass `OpenAIError`, not `APIError`; hitting the new `max_completion_tokens` caps gave a 500 after the quota was spent | None |
| P11 | Review fix: explain re-reads the `FinderQuery` row after the LLM call and merges its ref into the fresh `explanations_json` | Explaining two rows at once overwrote the first, so a reload asked (and charged) again | A very small window remains between the re-read and the commit; the cost is one repeat charge |
| P11 | Deferred minors from the review: (1) no retry button after an htmx explain error (reload works); (2) finder page shows v1's "Record again, or type the facts" hint on errors; (3) an invented sub-section (e.g. `BNS 318(9)`) drops the whole section instead of falling back to `BNS 318`; (4) the eval cache key lacks a hash of the corpus index, so a rebuilt `sections.json` needs a `PROMPT_VERSION` bump; (5) a no-JS double submit can charge twice; (6) a failed LLM call still uses quota (same as v1) | Polish, not correctness or safety | All six fixed 2026-12-21 (owner's request), rows below |
| P11 | Minor 1 fixed: the explain error message (htmx partial) now carries a "Try again" button; the form lives in `sections/_explain_form.html`, shared with the result page | Owner's request | None |
| P11 | Minor 2 fixed: `drafts/_transcript.html` shows "Record again…" only when `record_hint` is not false; the finder's own errors pass `record_hint=False`. Errors from the mic (`/drafts/transcribe`) still show it | The hint is right for a failed recording, wrong for empty/too long/quota/LLM down | None |
| P11 | Minor 3 fixed: `finder._canon` falls back from an unknown sub-section of a known section to the section (`BNS 318(9)` → `BNS 318`); an unknown section is still dropped. `corpus.normalize_ref` stays strict | The section is real and the bare text is the corpus's; only the guessed sub-section was wrong | The advocate sees the section without a sub-section |
| P11 | Minor 4 fixed: the eval cache key includes a hash of `corpus.index_text()` | A rebuilt `sections.json` must not reuse old answers | Every cached answer from before this change misses once: the next full eval run re-pays ≈ $0.06 |
| P11 | Minor 5 fixed: explain claims the row first with a compare-and-set `UPDATE … WHERE explanations_json = <what was read>` that adds `_pending: {ref: time}`; a second request for the same ref while that claim is under 2 min old gets "being prepared, reload in a moment" and is not charged. The final write is the same compare-and-set loop, which also closes the small lost-update window noted above | No-JS double click charged twice; no schema change (no migrations) | A crashed request blocks that row for up to 2 minutes |
| P11 | Minor 6 fixed: `limits.refund_quota` gives back the workspace and global count when the paid call then raises `LLMUnavailable`: finder shortlist and explain, v1 fact extraction and narrative | Owner's request; v1 too, since the item said "same as v1" | The Telegram voice path (1 stt + 2 llm) still keeps the quota on failure; STT failures still count (separate v1 minor) |
| P11 | Owner tested the six fixes on the local dev server (SQLite, real API keys), 2026-12-21: everything works | Manual check before merge | The AI-failure paths (retry button, refund) are covered by tests; they need a broken key to see by hand |
| P11 | Released 2026-12-21 on the owner's go-ahead: `feat/v2-section-finder` merged into `main` (merge 6619a3a, suite 418 green on main), Render deployed. Live check: `/healthz` ok; `/sections` serves the form, self-hosted htmx and the 46-case / 86% line; one real query (railway-job story) → BNS 318 with the verify label; an empty story → 422 without the recording hint. No new env vars; `finder_queries` created by `create_all` on Neon | Phase 11 exit | The live check left one demo workspace on production; the 7-day cleanup removes it |
| v1 fix | `POST /drafts` takes `case_id` only if it is 1–9 ASCII digits (`re.fullmatch`); anything else is treated as no case, not a 500 | Phase 7 deferred minor; owner's request 2026-12-21 | A mistyped case id silently makes a draft without a case |
| v1 fix | Transcript (`POST /drafts`) and every confirm field are capped at 5,000 characters (`MAX_TEXT`); longer → 422 with a message, nothing charged | Bounds the tokens one quota unit buys (was up to 1 MB) | Very long dictations must be shortened |
| v1 fix | IPC→BNS `normalize` also reads Devanagari digits (४२०), "आईपीसी", "की", a bare "s"/"s." and the letters ए/बी (498-ए, 120-बी) | Phase 7 deferred minor | None |
| v1 fix | `normalize_in_phone` accepts the 0091 prefix and a trunk 0 after +91 ("+91 098290 12345") | The client form accepted them but WhatsApp links silently fell back to the contact picker | None |
| v1 fix | Merged `fix/v1-minors` into `main` on the owner's go-ahead (merge 565bd1e, 437 green on main), Render deployed 2026-12-21. Live check (no paid calls): `/healthz` ok; `/bns` answers BNS 318(4) for "धारा ४२०" and "420 आईपीसी"; `case_id=²` → 422 (empty facts), not a 500; a 5,001-char transcript → 422 "shorten the text to 5,000" | Release check | The phone fix is checked by tests only (no live client with a phone number) |
| v1 fix | `draft_timeline(draft, today, transit_days=None)` reads `ASSUMED_TRANSIT_DAYS` through `get_settings()` when not given | Task 9 deferred minor | None |
| v1 fix | `upload_limit_middleware` refuses `POST /drafts/transcribe` over 10 MB + 256 KB from `Content-Length` (413), or with no length (411), before the body is spooled; the route's own check covers the 256 KB gap | Starlette spooled 10 MB+ to disk first | A client that streams without Content-Length is refused; browsers' fetch with FormData always sends it |
| v1 fix | STT refunds: the web transcribe route refunds on `AudioTooLong` / `TranscriptionFailed`; the bot's voice path refunds the last charged step on a too-long clip, a failed transcription or decode, a failed download, or `LLMUnavailable` (earlier successful steps stay charged) | Closes the STT minor and the Telegram part of P11 minor 6 | None |
| v1 fix | Briefing and bot timeline lines share `messages.deadline_line`: case title (briefing), "(estimated)" / "(अनुमानित)", and "holiday: may be filed on …" when that differs from the due date | Phase 7 deferred minor | None |
| v1 fix | `strip_citations(text, parties)`: an "X vs Y" whose two words both belong to this draft's party names (`PARTY_FIELDS`, never bank/court/advocate) or "State" is kept; the rest of `_CITATION` still applies. An emptied slot renders "[To be completed by the advocate]" / "[अधिवक्ता द्वारा भरा जाए]"; a Devanagari fact the filter would change falls back to the English value | Phase 7 deferred minor. The safety invariant holds: no other case's name, law report, court or precedent word gets through | A Hindi "X बनाम Y" title is still dropped (party names are stored in English) |
| v1 fix | One redirect check, `workspace.local_path` (`safe_next` removed); it also refuses control characters. `safe_next` on the language switch let `/\host` through, an open redirect | Phase 7 deferred minor | None |
| v1 fix | Bot `/start` without a payload answers HELP; a failed `send_document` replies with a 24-hour link to the draft | Phase 7 deferred minor | None |
| v1 fix | Sign-in links are `/w/<code>` from `login_link`: the workspace id signed and dated, 24 hours; `/w/<master token>` now 404s; uvicorn access logs show `/w/…` | Master token reached access logs | Old `/w/<token>` links already sent in Telegram chats stop working (the bot sends a fresh one next time) |
| 22 | Cache file is rewritten after each paid call, and cached cases are still scored after the cap is hit | A crash or the cap never throws away an answer already paid for | None |
| Redesign (owner request, 2026-12-27, `design/change`) | New look for every page: red tape and Devanagari name kept, 14-day court diary on the home page, full-width layouts, colours per kind of case, self-hosted fonts, top navigation | Owner asked for a restyle; the old pages were one 560 px column on every screen | Revert the branch; routes, forms and stored data are unchanged |
| Redesign | "Separate frontend port" is a small local server (`scripts/dev_frontend.py`) in front of the backend, not a separate browser app | Pages are server-rendered (no SPA, see Architecture); a rewrite was not asked for | A real split would need a JSON API and a new client |
| Redesign | Two old faults fixed on the way: the deadline date on the home page fell apart, and an empty draft showed its error twice | Found while restyling | None |

## Deferred minors

- ~~Task 9: `draft_timeline` uses the default 7 transit days, not `settings.assumed_transit_days`.~~ Fixed 2026-12-21.
- Phase 7 review (2026-12-10), minors not fixed before merge:
  - ~~`case_id` on `POST /drafts`: `"²".isdigit()` is true, so `int()` gives a 500; very large ids overflow Postgres `integer`.~~ Fixed 2026-12-21.
  - ~~No length cap on the transcript and the confirm free-text fields.~~ Fixed 2026-12-21 (5,000 characters).
  - ~~The 10 MB upload check runs after Starlette has spooled the body.~~ Fixed 2026-12-21 (`upload_limit_middleware`).
  - ~~STT quota is charged for clips that turn out too long or undecodable, and for a failed Telegram download.~~ Fixed 2026-12-21 (refunded).
  - ~~Briefing deadline lines don't name the case or mark "estimated"; the bot timeline omits them too.~~ Fixed 2026-12-21.
  - ~~IPC→BNS: "420 आईपीसी", "धारा ४२०" (Devanagari digits) and "s. 420" answer "not in table".~~ Fixed 2026-12-21.
  - ~~`normalize_in_phone` rejects "0091 98290 12345" and "+91 098290 12345".~~ Fixed 2026-12-21.
  - ~~`strip_citations` drops any sentence with "X vs Y"; an emptied slot renders empty; Devanagari `_facts` values skip it.~~ Fixed 2026-12-21.
  - ~~htmx is loaded from unpkg with no SRI.~~ Fixed in Task 25 (self-hosted).
  - ~~Two redirect sanitisers; merge into one.~~ Fixed 2026-12-21 (`workspace.local_path`; `safe_next` also let `/\host` through).
  - ~~Bot: `/start` with no payload says "link expired"; a failed `send_document` is only logged.~~ Fixed 2026-12-21.
  - ~~`render.yaml` deploys `branch: feat/mvp`; switch to `main` at merge.~~ Done 2026-12-19.
  - ~~The `/w/{token}` master token appears in URL paths.~~ Fixed 2026-12-21 (24-hour signed codes, access log redacted).
- Phase 7 review, set aside by the reviewer and confirmed as already ruled: national-only holiday calendar (logged; dates say "verify"), the uncounted other-language narrative (Task 16), Telegram voice costing 1 stt + 2 llm (Task 18), link tokens never rotating (Task 14), the in-memory rate limiter, webhook answering 200 before processing (spec §218), login CSRF through `/w/{token}` (demo data only), per-workspace quotas bypassed with fresh cookies (the global cap bounds spend; R5 now bounds storage), notice date fixed to creation day (Task 9), legal accuracy of templates and the BNS table (advocate review).

---

## How to update this file (after every task)

1. In the phase table, set the task's status to `✅ YYYY-MM-DD`.
2. If it was the last task of a phase, mark the phase ✅ in "Status at a glance" and tick its exit criteria.
3. Update **Next task** and **Test suite** (the count from `uv run pytest -q`).
4. Add any deviation from the detailed plan to the **Decision log**.
5. Commit this file together with the task's code, or right after it, and push.
