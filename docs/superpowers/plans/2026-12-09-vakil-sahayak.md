# Vakil Sahayak Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A deployed, Hindi-first, voice-first assistant for district-court advocates. It turns Hinglish dictation into reviewed legal drafts (.docx) with statutory deadlines, tracks mock cases, sends daily briefings and client next-date updates over Telegram and WhatsApp links, and maps IPC sections to BNS.

**Architecture:** One FastAPI process renders server-side HTML (Jinja2 + HTMX). External services (Sarvam STT, OpenAI, Telegram, eCourts) sit behind small interfaces with fakes for tests. All state is in Postgres (Neon) in production and SQLite locally. Nothing relies on local disk or in-process timers. Scheduled work runs through secret-protected `/jobs/*` endpoints called by cron-job.org. Each visitor is an anonymous workspace, which is an `Advocate` row identified by a cookie.

**Tech Stack:** Python 3.12, FastAPI, Jinja2, HTMX, SQLModel (SQLite / Postgres via psycopg), pydantic-settings, httpx, openai SDK (structured outputs), python-docx, ffmpeg (subprocess), pytest, uv, Docker on Render free, Neon free, cron-job.org.

**Spec:** `docs/superpowers/specs/2026-12-09-advocate-assistant-design.md`

## Global Constraints

- Every generated draft, .docx and timeline carries the label **"Draft — for advocate review"**. In Hindi UI/docx it also shows "प्रारूप — अधिवक्ता द्वारा जाँच हेतु".
- The deadline UI shows **"verify before relying"** next to every statutory date.
- Drafts contain **no case-law citations**. LLM narrative output passes through `strip_citations` before use.
- No statutory date is ever computed by an LLM. Dates come only from `app/deadlines/`.
- The IPC→BNS mapping comes only from `app/data/ipc_bns.json`. Unknown sections answer "not in table" and the LLM is never asked.
- Legal structure and statutory wording live in templates under `app/templates/drafts/<doc_type>/<lang>.txt.j2`. The LLM fills only the narrative slots each doc type declares.
- Languages: `"hi"` and `"en"`. Doc types: `s138_notice`, `legal_notice`, `affidavit`, `bail_application`.
- Timezone for "today" and the briefing: `Asia/Kolkata`. Always use `app.clock.today_ist()`, never `date.today()`.
- Free tier: no reads/writes to local disk at runtime, except temp files that are deleted in the same request. No in-process scheduler.
- Spend caps: 10 transcriptions and 20 LLM runs per workspace per day, a global daily cap from env `GLOBAL_DAILY_CAP` (default 300), audio ≤ 90 s.
- API keys only in env vars, never rendered to HTML.
- All seed data is fictional. The landing page shows the privacy notice: "Demo only — do not enter real client data. Voice clips are deleted right after transcription."
- Workspaces idle for 7+ days are deleted.

## Review Focus

1. **Hinglish amounts and dates without a year** ("dhai lakh", "2.5 lakh", "1 November"). A person expects ₹2,50,000 and the most recent past 1 November, not a future date. → `validate_facts` flags dates after today and a cheque date after the return-memo date (Task 4). The extractor prompt passes today's date (Task 6).
2. **Different audio containers**: Chrome sends webm/opus, iOS Safari sends mp4/aac, Telegram sends ogg/opus. All of them must transcribe. → `normalize_audio` tests generate all three with ffmpeg (Task 7).
3. **Repeated or overlapping cron calls** after a Render cold start (cron-job.org retries). A person expects one briefing per day. → idempotency test calls the job twice (Task 15).
4. **Stale cookie** for a workspace that cleanup already deleted. A person expects a fresh demo, not a 500. → test in Task 8.
5. **Phone numbers in Indian formats** (`+91 98290 12345`, `09829012345`, `9829012345`, garbage). A person expects `wa.me/919829012345`, or a contact-picker link when the number is invalid. → test in Task 13.

---

## File Structure

```
pyproject.toml                 deps, pytest config
Dockerfile, render.yaml        deploy
.env.example
scripts/poll_telegram.py       local dev: getUpdates → same handler as webhook
scripts/set_webhook.py         prod: register webhook with secret
app/
  main.py                      create_app(): routers, static, middleware
  config.py                    Settings (env)
  clock.py                     today_ist(), now_ist()
  db.py                        engine, get_session, init_db
  models.py                    SQLModel tables
  workspace.py                 cookie middleware, create/seed/reset workspace
  cases/source.py              CaseSource protocol, MockCaseSource, seed generator
  deadlines/calendar.py        add_months, is_court_holiday, next_working_day
  deadlines/s138.py            compute_s138_timeline
  deadlines/ics.py             timeline_to_ics
  drafting/amount.py           format_inr, amount_in_words
  drafting/doctypes.py         fact models, DocType registry, validate_facts
  drafting/llm.py              FactExtractor, NarrativeWriter, strip_citations
  drafting/render.py           render_draft_text, render_docx
  stt/audio.py                 normalize_audio, audio_duration
  stt/sarvam.py                SarvamTranscriber
  bns/mapper.py                lookup_ipc
  messaging/messages.py        briefing_text, client_update_text
  messaging/notifier.py        Recipient, Delivery, WhatsAppLinkChannel, TelegramChannel, Notifier
  messaging/telegram_bot.py    handle_update(update, session, deps)
  services/drafts.py           create_draft_from_transcript, confirm_draft, save_deadlines
  services/briefing.py         build_briefing, send_briefing, run_daily_briefings
  services/hearings.py         record_hearing
  limits.py                    consume_quota, RateLimiter, QuotaExceeded
  routes/{pages,drafts,cases,bns,jobs,telegram}.py
  templates/*.html             Jinja pages + partials
  templates/drafts/<doc_type>/<lang>.txt.j2
  static/app.css, static/record.js
  data/ipc_bns.json, data/court_holidays.json
tests/                         mirrors app/
```

---

## DAY 1

### Task 1: Project scaffold, config, DB, health check

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `.env.example`, `app/__init__.py`, `app/main.py`, `app/config.py`, `app/clock.py`, `app/db.py`, `tests/conftest.py`, `tests/test_health.py`

**Interfaces:**
- Produces:
  - `Settings` (pydantic-settings) with fields: `database_url="sqlite:///./dev.db"`, `openai_api_key=""`, `openai_model=""` (required for LLM calls; no default model name), `sarvam_api_key=""`, `sarvam_model="saarika:v2.5"`, `telegram_bot_token=""`, `telegram_bot_username=""`, `telegram_webhook_secret=""`, `jobs_secret=""`, `secret_key="dev-only-change-me"` (signs workspace cookies), `public_base_url="http://localhost:8000"`, `global_daily_cap=300`, `ws_daily_stt=10`, `ws_daily_llm=20`, `max_audio_seconds=90`, `assumed_transit_days=7`, `cookie_secure=False`. `get_settings()` is `lru_cache`d.
  - `today_ist() -> date`, `now_ist() -> datetime` (zoneinfo `Asia/Kolkata`).
  - `get_engine()`, `get_session()` (FastAPI dependency yielding `Session`), `init_db()` (`SQLModel.metadata.create_all`; no migration tool in this build).
  - `create_app() -> FastAPI` in `app/main.py`; `app = create_app()`.
  - `tests/conftest.py` fixtures: `session` (in-memory SQLite, `StaticPool`), `client` (TestClient with `get_session` overridden), `settings` override.

- [ ] **Step 1:** `git init`, `uv init --python 3.12`, add deps: `fastapi uvicorn[standard] jinja2 python-multipart sqlmodel psycopg[binary] pydantic-settings httpx openai python-docx itsdangerous` and dev deps `pytest pytest-asyncio respx`. `.gitignore` includes `.env`, `dev.db`, `.venv`.
- [ ] **Step 2: Write the failing test** `tests/test_health.py::test_healthz` → `client.get("/healthz")` returns 200 and `{"ok": True}`.
- [ ] **Step 3:** Run `uv run pytest tests/test_health.py -v`. Expected: FAIL (import error).
- [ ] **Step 4:** Implement config, clock, db, `create_app` with `GET /healthz`. `init_db()` runs on startup through the lifespan.
- [ ] **Step 5:** Run `uv run pytest -v`. Expected: PASS.
- [ ] **Step 6:** Commit `chore: scaffold FastAPI app with config, db and healthz`.

### Task 2: Section 138 deadline calculator + .ics

**Files:**
- Create: `app/deadlines/calendar.py`, `app/deadlines/s138.py`, `app/deadlines/ics.py`, `app/data/court_holidays.json`
- Test: `tests/deadlines/test_calendar.py`, `tests/deadlines/test_s138.py`, `tests/deadlines/test_ics.py`

**Interfaces:**
- Produces:
  - `add_months(d: date, n: int) -> date` (same day number, clamped to month end)
  - `is_court_holiday(d: date) -> bool` (Sunday, or listed in `court_holidays.json`)
  - `next_working_day(d: date) -> date` (returns `d` itself if it isn't a holiday)
  - `@dataclass TimelineItem(key: str, label_en: str, label_hi: str, due: date, filing_allowed_on: date | None, estimated: bool)`
  - `@dataclass S138Timeline(items: list[TimelineItem], warnings: list[str])` (warning codes: `"cheque_stale"`, `"notice_late"`, `"notice_deadline_passed"`)
  - `compute_s138_timeline(*, cheque_date: date, presentation_date: date | None, memo_date: date, dispatch_date: date | None, delivery_date: date | None, transit_days: int = 7, today: date) -> S138Timeline`
  - `timeline_to_ics(title: str, items: list[TimelineItem]) -> str` (all-day VEVENTs, CRLF line endings, `UID` = `f"{key}-{due.isoformat()}@vakilsahayak"`)

Rules (spec 5.2). Item keys in order:
- `notice_last_day` = memo + 30 days
- `delivery` = delivery_date, or dispatch (or today if no dispatch) + transit_days, `estimated=True`
- `payment_last_day` = delivery + 15 days
- `cause_of_action` = payment_last_day + 1 day
- `complaint_last_day` = add_months(cause_of_action, 1), with `filing_allowed_on = next_working_day(due)`

`estimated` carries into every item after delivery. `filing_allowed_on` applies only to `complaint_last_day`.
- Warnings: `cheque_stale` if presentation_date > add_months(cheque_date, 3); `notice_late` if dispatch_date > notice_last_day; `notice_deadline_passed` if no dispatch and today > notice_last_day.
- `court_holidays.json`: `{"dates": ["2026-01-26","2026-08-15","2026-10-02","2027-01-26","2027-08-15","2027-10-02"]}`.

- [ ] **Step 1: Write failing tests**

```python
def test_add_months_clamps():
    assert add_months(date(2027,1,31),1) == date(2027,2,28)
    assert add_months(date(2028,1,31),1) == date(2028,2,29)
    assert add_months(date(2026,3,10),1) == date(2026,4,10)

def test_holidays():
    assert is_court_holiday(date(2027,1,24))      # Sunday
    assert is_court_holiday(date(2027,1,26))      # Republic Day
    assert not is_court_holiday(date(2027,1,25))
    assert next_working_day(date(2027,1,31)) == date(2027,2,1)

def _t(**kw):
    base = dict(cheque_date=date(2026,11,1), presentation_date=date(2026,11,10),
                memo_date=date(2026,11,15), dispatch_date=date(2026,11,20),
                delivery_date=None, transit_days=7, today=date(2026,11,20))
    base.update(kw); return {i.key: i for i in compute_s138_timeline(**base).items}

def test_estimated_delivery_path():
    t = _t()
    assert t["notice_last_day"].due == date(2026,12,15)
    assert t["delivery"].due == date(2026,11,27) and t["delivery"].estimated
    assert t["payment_last_day"].due == date(2026,12,12)
    assert t["cause_of_action"].due == date(2026,12,13)
    assert t["complaint_last_day"].due == date(2027,1,13)
    assert t["complaint_last_day"].filing_allowed_on == date(2027,1,13)
    assert t["complaint_last_day"].estimated

def test_actual_delivery_holiday_rollover():
    t = _t(delivery_date=date(2026,12,10))
    assert not t["complaint_last_day"].estimated
    assert t["complaint_last_day"].due == date(2027,1,26)
    assert t["complaint_last_day"].filing_allowed_on == date(2027,1,27)

def test_sunday_rollover():
    t = _t(delivery_date=date(2026,12,15))
    assert t["complaint_last_day"].due == date(2027,1,31)
    assert t["complaint_last_day"].filing_allowed_on == date(2027,2,1)

def test_warnings():
    r = compute_s138_timeline(cheque_date=date(2026,8,1), presentation_date=date(2026,11,2),
        memo_date=date(2026,11,15), dispatch_date=date(2026,12,16), delivery_date=None, today=date(2026,12,16))
    assert set(r.warnings) == {"cheque_stale", "notice_late"}
    ok = compute_s138_timeline(cheque_date=date(2026,8,1), presentation_date=date(2026,11,1),
        memo_date=date(2026,11,15), dispatch_date=None, delivery_date=None, today=date(2026,12,20))
    assert ok.warnings == ["notice_deadline_passed"]
```

`test_ics.py`: the output contains `BEGIN:VCALENDAR`, one `BEGIN:VEVENT` per item, `DTSTART;VALUE=DATE:20270113`, and `\r\n` line endings.

- [ ] **Step 2:** Run `uv run pytest tests/deadlines -v`. Expected: FAIL.
- [ ] **Step 3:** Implement the three modules.
- [ ] **Step 4:** Run `uv run pytest tests/deadlines -v`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: section 138 deadline calculator with holiday rollover and ics export`.

### Task 3: Amount formatting and words (English + Hindi)

**Files:**
- Create: `app/drafting/amount.py`
- Test: `tests/drafting/test_amount.py`

**Interfaces:**
- Produces: `format_inr(amount: int) -> str` (Indian grouping with ₹), `amount_in_words(amount: int, lang: Literal["en","hi"]) -> str`

Hindi words 1–99 are irregular, so the implementation needs a full lookup table of 100 entries.

- [ ] **Step 1: Write failing tests**

```python
def test_format_inr():
    assert format_inr(250000) == "₹2,50,000"
    assert format_inr(10000000) == "₹1,00,00,000"
    assert format_inr(999) == "₹999"

def test_words_en():
    assert amount_in_words(250000,"en") == "Two Lakh Fifty Thousand Rupees Only"
    assert amount_in_words(10000000,"en") == "One Crore Rupees Only"
    assert amount_in_words(1050,"en") == "One Thousand Fifty Rupees Only"

def test_words_hi():
    assert amount_in_words(250000,"hi") == "दो लाख पचास हज़ार रुपये मात्र"
    assert amount_in_words(99,"hi") == "निन्यानवे रुपये मात्र"
    assert amount_in_words(35,"hi") == "पैंतीस रुपये मात्र"
```

- [ ] **Step 2:** Run. Expected: FAIL. **Step 3:** Implement. **Step 4:** Run. Expected: PASS.
- [ ] **Step 5:** Commit `feat: indian rupee formatting and amount in words (en/hi)`.

### Task 4: Doc-type registry, fact schemas, validation

**Files:**
- Create: `app/drafting/doctypes.py`
- Test: `tests/drafting/test_doctypes.py`

**Interfaces:**
- Produces:
  - Pydantic fact models. Every field is `Optional`. Dates are `date | None`, amounts `int | None`.
    - `S138Facts`: `complainant_name, complainant_address, drawer_name, drawer_address, cheque_number, cheque_date, amount, bank_name, bank_branch, presentation_date, memo_date, return_reason, debt_description, advocate_name, client_phone`
    - `LegalNoticeFacts`: `sender_name, sender_address, recipient_name, recipient_address, amount, transaction_date, transaction_basis, demand_days (default 15), advocate_name, client_phone`
    - `AffidavitFacts`: `deponent_name, relation_name, age, address, purpose, statements_raw, place, advocate_name, client_phone`
    - `BailFacts`: `court_name, accused_name, relation_name, age, address, fir_number, fir_year, police_station, district, sections, arrest_date, bail_kind ("magistrate" | "sessions"), grounds_raw, advocate_name, client_phone`
  - `@dataclass DocType(key, label_en, label_hi, facts_model, required: list[str], narrative_slots: list[str], has_s138_timeline: bool, client_name_field: str)`
  - `DOC_TYPES: dict[str, DocType]`. Narrative slots: s138 `["liability_paragraph"]`, legal_notice `["facts_paragraphs"]`, affidavit `["statements"]`, bail `["grounds"]`. Client name field: s138 `complainant_name`, legal_notice `sender_name`, affidavit `deponent_name`, bail `accused_name`.
  - `@dataclass FactIssue(field: str, code: Literal["missing","future_date","order"], message_en: str, message_hi: str)`
  - `validate_facts(doc_type: str, facts: BaseModel, today: date) -> list[FactIssue]`: required fields that are empty → `missing`; any date field > today → `future_date`; s138 cheque_date > memo_date, or presentation_date > memo_date → `order`.

Required fields: s138 is every field except `bank_branch, presentation_date, client_phone`. legal_notice is every field except `transaction_date, client_phone`. affidavit is every field except `client_phone, place`. bail is every field except `arrest_date, client_phone, fir_year`.

- [ ] **Step 1: Write failing tests:** a complete `S138Facts` gives `[]`. One missing `drawer_name` gives exactly one `missing` issue on `drawer_name`. `cheque_date=2026-12-01` with `memo_date=2026-11-15` gives an `order` issue. `memo_date` after `today` gives `future_date`. Every `DOC_TYPES[k].required` field name exists on its model (parametrized).
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Commit `feat: doc type registry with fact schemas and validation`.

### Task 5: Draft templates (s138 en/hi) and .docx renderer

**Files:**
- Create: `app/drafting/render.py`, `app/templates/drafts/s138_notice/en.txt.j2`, `app/templates/drafts/s138_notice/hi.txt.j2`
- Test: `tests/drafting/test_render.py`

**Interfaces:**
- Consumes: `DOC_TYPES`, `format_inr`, `amount_in_words`
- Produces:
  - `render_draft_text(doc_type: str, lang: str, facts: BaseModel, narratives: dict[str,str], today: date) -> str` (Jinja2 with `StrictUndefined`. The context holds `f` = facts, `n` = narratives, `amount_inr`, `amount_words`, `today`, and the `fmt_date` filter: `dd.mm.yyyy`.)
  - `render_docx(text: str, lang: str) -> bytes`

**Template markup** (one paragraph per line, blank lines kept as spacing). Line prefixes: `[[center]]`, `[[right]]`, `[[bold]]`, combinable as `[[center,bold]]`. `render_docx` maps them to paragraph alignment and bold runs. A4 page, 1-inch margins, 12 pt. For `hi`, every run sets both `w:ascii`/`w:hAnsi` and `w:cs` fonts to `Noto Sans Devanagari`, plus `w:cs` size, through `rPr.rFonts`. The first paragraph is always the review label (Global Constraints), in italic grey.

Template content follows the standard published Section 138 demand notice format:
1. Header: "LEGAL NOTICE / विधिक सूचना", "By Regd. A.D. / Speed Post", the date, from the advocate on behalf of the complainant, to the drawer.
2. Paragraph on the cheque: number, date, amount in figures and words, bank and branch.
3. `{{ n.liability_paragraph }}`
4. Presentation and dishonour by memo dated …, reason …
5. Demand to pay within 15 days of receipt of this notice, failing which proceedings under Section 138 read with Section 142 of the Negotiable Instruments Act, 1881 will be initiated.
6. Signature block.

The Hindi version uses court Hindi (परिवादी / आहर्ता, "अतः आपको इस विधिक सूचना के माध्यम से सूचित किया जाता है कि…").

- [ ] **Step 1: Write failing tests:** with complete sample facts (Suresh Jain / Mahesh Kumar / ₹2,50,000 / cheque 2026-11-01 / memo 2026-11-15), `render_draft_text(..."en")` contains `"₹2,50,000"`, `"Two Lakh Fifty Thousand Rupees Only"`, `"01.11.2026"`, `"Section 138"` and the narrative text. The `"hi"` output contains `"दो लाख पचास हज़ार रुपये मात्र"` and `"धारा 138"`. `render_docx(text,"hi")` opens with `python-docx`: the first paragraph text equals the review label, a `[[center]]` line has `alignment == CENTER`, and some run's `rFonts` has `w:cs == "Noto Sans Devanagari"`. A missing narrative key raises `jinja2.UndefinedError`.
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Commit `feat: template markup, s138 notice templates and docx renderer`.

### Task 6: LLM fact extraction and narrative writing

**Files:**
- Create: `app/drafting/llm.py`
- Test: `tests/drafting/test_llm.py`

**Interfaces:**
- Produces:
  - `class FactExtractor: __init__(client: openai.OpenAI, model: str); extract(doc_type: str, transcript: str, today: date) -> BaseModel`. Uses structured outputs (`client.chat.completions.parse` or `client.responses.parse` with `text_format=DOC_TYPES[doc_type].facts_model`). System prompt rules:
    - The input is a Hinglish/Hindi/English dictation by an Indian advocate.
    - Return null for anything not stated, and never invent facts.
    - Convert spoken amounts ("dhai lakh", "2.5 lakh", "ढाई लाख") to integers.
    - Today is {today}. A date without a year is the most recent such date on or before today.
    - Keep names as spoken, in Latin script for English output.
  - `class NarrativeWriter: __init__(client, model); write(doc_type: str, lang: str, facts: BaseModel) -> dict[str,str]`. Returns exactly the doc type's `narrative_slots`. System prompt: formal court register in the target language. Use only the given facts. No case law, no citations, no section numbers beyond those in the facts. Plain paragraphs. For list slots (`statements`, `grounds`), use numbered lines "1. …". Every value passes through `strip_citations`.
  - `strip_citations(text: str) -> str`: removes sentences matching `r"\b(AIR|SCC|SCR|Cri\.?\s?L\.?J|All\s?LJ|RLW)\b|\b\w+\s+(v\.|vs\.?|versus)\s+\w+"` (case-insensitive) and collapses extra whitespace.
  - `class LLMUnavailable(Exception)`: raised on API errors or timeouts (20 s timeout).

- [ ] **Step 1: Write failing tests:**
  - `strip_citations("The debt is admitted. As held in Rangappa v. Sri Mohan, (2010) 11 SCC 441, presumption applies. Pay now.") == "The debt is admitted. Pay now."`
  - The extractor, with a fake OpenAI client (a stub object whose `.parse` returns a canned parsed model), returns that model, and the prompt passed to the stub includes `"Today is 2026-12-09"`.
  - The narrative writer with a stub returning `{"liability_paragraph": "... Rangappa v. Mohan ..."}` returns the slot with the citation sentence stripped. A stub raising `openai.APITimeoutError` → `LLMUnavailable`.
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Manual check (needs a real key): `uv run python -c` script that extracts from the spec's Rathore transcript ("Client ka naam Suresh Jain, cheque ₹2,50,000, drawer Mahesh Kumar, cheque dated 1 November, bank ne 15 November ko return kiya, reason funds insufficient. Notice banao.") and prints the facts. Expected: amount 250000, cheque_date 2026-11-01, memo_date 2026-11-15, drawer_address null.
- [ ] **Step 6:** Commit `feat: openai fact extraction and narrative writer with citation stripping`.

### Task 7: Audio normalization and Sarvam transcription

**Files:**
- Create: `app/stt/audio.py`, `app/stt/sarvam.py`
- Test: `tests/stt/test_audio.py`, `tests/stt/test_sarvam.py`

**Prerequisite:** ffmpeg installed locally (`sudo apt install ffmpeg`). Tests skip when ffmpeg is missing (`pytest.mark.skipif(shutil.which("ffmpeg") is None)`).

**Interfaces:**
- Produces:
  - `audio_duration(data: bytes) -> float` (ffprobe on a temp file, deleted afterwards)
  - `normalize_audio(data: bytes) -> bytes` → 16 kHz mono 16-bit WAV through `ffmpeg -i pipe -ar 16000 -ac 1 -f wav`
  - `split_wav(wav: bytes, max_seconds: int) -> list[bytes]` (chunks ≤ max_seconds)
  - `class AudioTooLong(Exception)`, `class TranscriptionFailed(Exception)`
  - `class SarvamTranscriber: __init__(api_key, model, http: httpx.Client); transcribe(data: bytes, max_seconds: int = 90) -> str`. Flow: check duration (raise `AudioTooLong` if over the limit) → normalize → split into chunks ≤ `CHUNK_SECONDS` → `POST https://api.sarvam.ai/speech-to-text` multipart with `file`, `model`, `language_code="unknown"`, header `api-subscription-key` → join the `transcript` fields with spaces.
  - `CHUNK_SECONDS = 25`. **Check first:** read Sarvam's current STT docs for the synchronous request's duration limit and the response field name, then adjust `CHUNK_SECONDS` and the parsing.

- [ ] **Step 1: Write failing tests:**
  - A test fixture generates a 3 s sine tone with ffmpeg in `webm` (libopus), `mp4` (aac) and `ogg` (libopus). For each, `normalize_audio` output starts with `b"RIFF"` and `audio_duration` is ≈ 3.0 (±0.3).
  - `split_wav` on a 60 s tone with max 25 gives 3 chunks.
  - Sarvam with `respx` mocking the endpoint to return `{"transcript": "namaste"}` → `"namaste"`. With a 60 s tone → 3 requests and the joined text. 95 s with max 90 → `AudioTooLong`. HTTP 500 → `TranscriptionFailed`.
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Commit `feat: audio normalization and chunked sarvam transcription`.

---

## DAY 2–3

### Task 8: Data model, workspaces, mock case source

**Files:**
- Create: `app/models.py`, `app/workspace.py`, `app/cases/source.py`
- Test: `tests/test_workspace.py`, `tests/cases/test_source.py`

**Interfaces:**
- Produces (SQLModel tables; every table except `Advocate` and `Usage` has `advocate_id` FK with cascade delete):
  - `Advocate(id, token: str unique (secrets.token_urlsafe(24)), name, enrollment_no, phone: str|None, language: "hi"|"en" = "hi", telegram_chat_id: int|None, telegram_link_token: str unique, created_at, last_seen_at)`
  - `Client(id, advocate_id, name, phone: str|None, preferred_channel: "whatsapp"|"telegram" = "whatsapp", telegram_chat_id: int|None, link_token: str unique)`
  - `Case(id, advocate_id, client_id, cnr: str|None, court: str|None, title, case_type, stage, next_date: date|None)`
  - `Hearing(id, advocate_id, case_id, date, stage, outcome, next_date: date|None)`
  - `Draft(id, advocate_id, case_id, doc_type, language, transcript, facts_json: str, narratives_json: str = "{}", status: "pending"|"confirmed", created_at)`
  - `Deadline(id, advocate_id, case_id, draft_id, key, label_en, label_hi, due, filing_allowed_on: date|None, estimated: bool)`
  - `BriefingLog(id, advocate_id, day: date)` with a unique constraint on (advocate_id, day)
  - `Usage(id, scope: str, day: date, kind: "stt"|"llm", count: int)` with a unique constraint on (scope, day, kind)
- `class CaseSource(Protocol): seed(advocate: Advocate, today: date) -> list[tuple[Client, Case]]; fetch_update(case: Case, today: date) -> CaseUpdate | None`
- `@dataclass CaseUpdate(hearing_date: date, stage: str, outcome: str, next_date: date)`
- `MockCaseSource(rng_seed: int | None = None)`:
  - `seed` creates 15 fictional Udaipur cases with fictional client phones. CNRs look like `RJUD01` + 6 digits + 4-digit year (16 chars). Courts are among "Court 1" … "Court 8". Case types: civil suit, NI Act 138 complaint, bail, maintenance, MACT claim, rent dispute. Stages: evidence, arguments, framing of issues, appearance, orders. `next_date` values: 4 cases = today, 2 = yesterday (past due, so `fetch_update` has something to do), the rest spread from today+1 to today+14, skipping Sundays.
  - `fetch_update` returns `None` if `next_date` ≥ today. Otherwise it returns a hearing on `next_date` with a plausible outcome and a new next date 7–30 days later, skipping Sundays.
- `workspace.py`:
  - `get_workspace(request, session) -> Advocate` (FastAPI dependency): reads the signed cookie `vs_ws` (itsdangerous `TimestampSigner` keyed by `secret_key`). If it's missing, invalid, or points to a deleted advocate, it calls `create_workspace` and sets the cookie (via `request.state.set_cookie`, applied by middleware). It updates `last_seen_at`.
  - `create_workspace(session, source: CaseSource, today) -> Advocate` (fictional advocate "Adv. Rajendra Rathore", language "hi")
  - `reset_workspace(session, advocate, source, today)` deletes all child rows and reseeds.
  - `GET /w/{token}` sets the cookie for that advocate and redirects to `/`.

- [ ] **Step 1: Write failing tests:**
  - A first `GET /` sets the `vs_ws` cookie, and the DB has 1 advocate and 15 cases.
  - A second request with the cookie creates nothing new.
  - **Review Focus 4:** a cookie for a deleted advocate → 200 and a new advocate.
  - A tampered cookie → new workspace.
  - Two workspaces don't see each other's cases (a query scoped by `advocate_id` returns 15 each).
  - `MockCaseSource(rng_seed=1).seed(...)` gives 15 cases, exactly 4 with `next_date == today`, no Sunday dates, and every CNR 16 characters long.
  - `fetch_update` on a past-due case returns `next_date > today` and not a Sunday. On a future case it returns `None`.
  - `reset_workspace` leaves 15 cases and no drafts.
- [ ] **Step 2–4:** Run (FAIL) → implement (`GET /` may return a placeholder page until Task 11) → run (PASS).
- [ ] **Step 5:** Commit `feat: data model, cookie workspaces and mock ecourts source`.

### Task 9: Drafting web flow (record → confirm → result → downloads)

**Files:**
- Create: `app/services/drafts.py`, `app/routes/drafts.py`, `app/templates/base.html`, `app/templates/drafts/new.html`, `app/templates/drafts/confirm.html`, `app/templates/drafts/result.html`, `app/static/app.css`, `app/static/record.js`, `app/deps.py`
- Test: `tests/routes/test_drafts.py`, `tests/services/test_drafts.py`

**Interfaces:**
- Consumes: Tasks 2–8.
- Produces:
  - `app/deps.py`: FastAPI dependencies `get_transcriber()`, `get_extractor()`, `get_narrative_writer()`, `get_case_source()`, `get_notifier()` (Task 13), all overridable in tests with fakes.
  - `services/drafts.py`:
    - `create_draft(session, advocate, *, doc_type, language, transcript, case_id: int|None, extractor, today) -> Draft` (status pending, facts_json from extraction)
    - `confirm_draft(session, advocate, draft, form: dict[str,str], writer, today) -> list[FactIssue]`: parses the form into the facts model and validates. If there are no issues, it writes narratives, creates a pre-litigation `Case` + `Client` when `case_id` is None (client name from `DOC_TYPES[dt].client_name_field`, phone from `client_phone`, title like `"Suresh Jain vs Mahesh Kumar (pre-litigation)"`, stage "pre-litigation"), and for s138 saves deadlines from `compute_s138_timeline` (dispatch_date = today). Sets status confirmed.
    - `draft_docx(draft, lang) -> bytes` (rebuilt from facts + narratives; if `lang` differs from `draft.language`, narratives are re-written once and cached into `narratives_json` under a `"<lang>"` key)
    - `draft_timeline(draft, today) -> S138Timeline | None`
  - Routes:
    - `GET /drafts/new?case_id=`
    - `POST /drafts/transcribe` (multipart `audio`) → HTMX partial with an editable `<textarea name=transcript>`. On error it returns the partial with a message and keeps the typed-text option.
    - `POST /drafts` (form: doc_type, language, transcript, case_id) → 303 to `/drafts/{id}/confirm`
    - `GET|POST /drafts/{id}/confirm`
    - `GET /drafts/{id}`
    - `GET /drafts/{id}/docx?lang=hi|en` (`Content-Disposition: attachment; filename="<doc_type>_<id>_<lang>.docx"`)
    - `GET /drafts/{id}/ics`

    Every route loads the draft scoped by `advocate_id`; another workspace's draft → 404.
  - UI:
    - Mobile-first, single column, max-width 480 px, large touch targets.
    - `record.js` uses MediaRecorder and picks the first supported of `audio/webm;codecs=opus`, `audio/mp4`, `audio/ogg`. It shows a 90 s countdown and stops automatically.
    - The confirm screen shows `missing` fields with a red border and the Hindi+English message. The result page shows the review label, the text preview, Download (.docx), "Generate in other language", and for s138 the timeline table with "verify before relying", estimated dates marked "(अनुमानित / estimated)", filing_allowed_on shown when it differs from due, warnings, and "Add to calendar (.ics)".
    - Language toggle text comes from `advocate.language`.

- [ ] **Step 1: Write failing tests** (fake extractor returns complete s138 facts minus `drawer_address`; fake writer returns fixed narratives):
  - POST `/drafts` → 303 → the confirm page shows the `drawer_address` input flagged missing.
  - POST confirm without it → 200 with an error.
  - POST confirm with it → 303 to `/drafts/{id}`. The DB has a new pre-litigation Case + Client named "Suresh Jain" and 5 Deadlines.
  - `/drafts/{id}/docx?lang=hi` returns a valid docx whose first paragraph is the review label.
  - `/drafts/{id}/ics` has `text/calendar`.
  - Another workspace's client → 404 on all draft routes.
  - Transcribe with a fake transcriber raising `TranscriptionFailed` → 200 partial containing "type the facts instead".
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Manual check: `uv run uvicorn app.main:app --reload`, open `http://localhost:8000/drafts/new` on desktop Chrome, record the Rathore dictation, then confirm and download. Open the .docx in LibreOffice or Word and check that the Hindi renders.
- [ ] **Step 6:** Commit `feat: voice-to-draft web flow with confirmation, docx and ics downloads`.

### Task 10: Legal notice, affidavit and bail application templates

**Files:**
- Create: `app/templates/drafts/{legal_notice,affidavit,bail_application}/{en,hi}.txt.j2`
- Test: `tests/drafting/test_templates.py`

Content (standard published formats, all using the Task 5 markup):
- **legal_notice:** recovery of money. Sender/recipient, transaction basis and date, `n.facts_paragraphs`, amount in figures and words, demand within `f.demand_days` days, warning of civil/criminal proceedings, signature.
- **affidavit:** "AFFIDAVIT / शपथ पत्र", deponent details (S/o, D/o or W/o is `relation_name`), "I, the deponent above named, do hereby solemnly affirm and declare as under:", `n.statements`, a verification paragraph with place and date, "DEPONENT / अभिसाक्षी". Also a note that it must be sworn before an Oath Commissioner or Notary.
- **bail_application:** heading "IN THE COURT OF {{ f.court_name }}". The title is "Application for regular bail under Section 480 BNSS" for `bail_kind == "magistrate"` and "under Section 483 BNSS" for `"sessions"`. FIR number, year and police station, sections, arrest date if any, `n.grounds`, prayer, an undertaking to abide by conditions, and the advocate block. Add a `# verify` comment in the template next to the section numbers.

- [ ] **Step 1: Write failing tests** parametrized over the 3 doc types × 2 languages. With complete sample facts and fixed narratives, rendering succeeds (StrictUndefined), the output contains the narrative text and the review label, the bail template contains "480" for magistrate and "483" for sessions, and `render_docx` opens.
- [ ] **Step 2–4:** Run (FAIL) → write the templates → run (PASS).
- [ ] **Step 5:** Commit `feat: legal notice, affidavit and bail application templates (en/hi)`.

### Task 11: Dashboard, case detail, hearings

**Files:**
- Create: `app/routes/pages.py`, `app/routes/cases.py`, `app/services/hearings.py`, `app/templates/home.html`, `app/templates/cases/detail.html`, `app/templates/clients/edit.html`
- Test: `tests/routes/test_cases.py`, `tests/services/test_hearings.py`

**Interfaces:**
- Consumes: models, `CaseSource`, `Notifier` (Task 13; until then `record_hearing` returns the message text and no delivery)
- Produces:
  - `record_hearing(session, advocate, case, *, hearing_date, stage, outcome, next_date, notifier: Notifier | None = None) -> tuple[Hearing, Delivery | None]`. Updates `case.next_date` and `case.stage`. Delivery stays `None` until Task 14 wires in the notifier.
  - `GET /`: privacy notice banner (Global Constraints text), "Today's cases" grouped by court (cases with `next_date == today`, sorted by court), "Past-due, needs update" (next_date < today, each with a "Refresh from eCourts (mock)" button), "Upcoming deadlines (7 days)", a big "New draft" button, "Send briefing now" (wired in Task 14), "Reset demo", and the Hindi/English toggle (`POST /settings/language`).
  - `GET /cases/{id}`: details, hearing history, deadlines, client card, a "Simulate hearing" form (next_date, stage, outcome), a "Refresh from eCourts (mock)" button, and an "Add CNR" form when `cnr` is None.
  - `POST /cases/{id}/hearing`, `POST /cases/{id}/refresh` (uses `fetch_update`; with no update it shows "no new update"), `POST /cases/{id}/cnr` (validates 16 alphanumeric characters, uppercases), `GET|POST /clients/{id}` (edit phone and preferred_channel, so visitors can put in their own number), `POST /reset`.

- [ ] **Step 1: Write failing tests:**
  - The home page lists the 4 cases for today under their courts, and the 2 past-due cases under "needs update".
  - `POST /cases/{id}/refresh` on a past-due case creates a Hearing and moves next_date past today.
  - `POST /cases/{id}/hearing` with next_date 2026-12-14 sets `case.next_date`.
  - CNR `"rjud01-123"` → 400. CNR `"rjud010012342026"` → saved as `"RJUD010012342026"`.
  - Another workspace's case → 404.
  - `POST /reset` → 15 cases again.
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Commit `feat: dashboard, case detail, simulated hearings and client editing`.

### Task 12: IPC → BNS mapper

**Files:**
- Create: `app/data/ipc_bns.json`, `app/bns/mapper.py`, `app/routes/bns.py`, `app/templates/bns.html`
- Test: `tests/bns/test_mapper.py`

**Interfaces:**
- Produces: `@dataclass Mapping(ipc: str, ipc_title: str, bns: str, bns_title: str, change_en: str, change_hi: str)`, `lookup_ipc(query: str) -> Mapping | None`. It normalizes input: strips "IPC", "section", "sec.", "धारा" and spaces, and is case-insensitive, so `"IPC 498-A"`, `"498a"` and `"धारा 420"` all work. `GET /bns?q=`.

**Data rule:** compile `ipc_bns.json` **by hand from the official IPC→BNS correspondence table** published by the Government of India (MHA / BPR&D). Don't generate it with an LLM. Store `"source"` and `"compiled_on"` at the top of the file. Cover about 50 sections, including at least 34, 120B, 302, 304, 304B, 307, 323, 324, 325, 326, 354, 363, 376, 379, 380, 392, 406, 409, 411, 420, 427, 447, 448, 467, 468, 471, 498A, 504, 506 and 509. Every entry has to be checked against the source. The page footer reads: "Source: official correspondence table — verify before relying".

- [ ] **Step 1: Write failing tests:**
  - `lookup_ipc("IPC 420").bns == "318(4)"`, `lookup_ipc("302").bns == "103(1)"`, `lookup_ipc("498-A").bns == "85"`, `lookup_ipc("धारा 379").bns == "303(2)"`. Confirm these four values against the official table while building the JSON.
  - `lookup_ipc("9999") is None`, and the page shows "not in table".
  - A JSON schema test: every entry has all fields non-empty, and there are ≥ 50 entries.
- [ ] **Step 2–4:** Run (FAIL) → compile the data and implement → run (PASS).
- [ ] **Step 5:** Commit `feat: ipc to bns section mapper`.

---

## DAY 4

### Task 13: Messages and Notifier

**Files:**
- Create: `app/messaging/messages.py`, `app/messaging/notifier.py`
- Test: `tests/messaging/test_messages.py`, `tests/messaging/test_notifier.py`

**Interfaces:**
- Produces:
  - `briefing_text(advocate_name: str, lang: str, today: date, cases: list[Case], deadlines: list[Deadline]) -> str`. In Hindi it opens with "सुप्रभात {name} जी 🙏\nआज ({dd.mm.yyyy}) आपके {n} केस हैं।", then one line per court: "कोर्ट 3: शर्मा बनाम वर्मा (साक्ष्य)". Then "आगामी समय-सीमा:" lists deadlines in the next 7 days, and the message ends with the review label line. English mirrors it. With no cases it says "आज कोई केस सूचीबद्ध नहीं है।"
  - `client_update_text(client_name: str, case_title: str, next_date: date, advocate_name: str) -> str` gives exactly `"नमस्ते {client_name} जी, आपके केस {case_title} की अगली तारीख {d MMMM yyyy in Hindi month names} है। — {advocate_name}"`. Hindi month names: जनवरी, फ़रवरी, मार्च, अप्रैल, मई, जून, जुलाई, अगस्त, सितंबर, अक्टूबर, नवंबर, दिसंबर.
  - `@dataclass Recipient(name: str, phone: str | None, telegram_chat_id: int | None, preferred_channel: str)`
  - `@dataclass Delivery(channel: Literal["telegram","whatsapp_link"], status: Literal["sent","link","failed"], url: str | None = None, error: str | None = None)`
  - `normalize_in_phone(raw: str | None) -> str | None`: digits only. If there are 10 digits starting 6–9, prefix 91. If there are 11 digits starting 0, drop the 0 and prefix 91. 12 digits starting 91 are kept. Anything else → None.
  - `WhatsAppLinkChannel.link(phone: str | None, text: str) -> str` gives `https://wa.me/<phone>?text=<quote(text)>`, or `https://wa.me/?text=...` when the phone is None.
  - `TelegramChannel(token: str, http: httpx.Client).send(chat_id: int, text: str) -> None`, plus `send_document(chat_id, filename, data: bytes, caption)`. Raises `TelegramError`.
  - `Notifier(telegram: TelegramChannel | None).send(r: Recipient, text: str) -> Delivery`. If preferred is telegram and a chat id exists, it sends; on `TelegramError` it falls back to a WhatsApp link with `status="link"` and `error` set. Otherwise it returns a WhatsApp link.

- [ ] **Step 1: Write failing tests:**
  - **Review Focus 5:** `normalize_in_phone` maps `"+91 98290 12345"`, `"09829012345"` and `"9829012345"` all to `"919829012345"`. `"12345"` → None. `None` → None.
  - `client_update_text("Suresh", "Jain vs Kumar", date(2026,12,14), "Adv. Rathore") == "नमस्ते Suresh जी, आपके केस Jain vs Kumar की अगली तारीख 14 दिसंबर 2026 है। — Adv. Rathore"`
  - `briefing_text` with 2 cases in Court 3 and 1 in Court 7 contains "आज (09.12.2026) आपके 3 केस हैं।" and a "कोर्ट 7" line.
  - The Notifier with a respx-mocked Telegram returning 200 → `status=="sent"`. A mocked 403 → `status=="link"` and the url starts with `https://wa.me/`.
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Commit `feat: briefing and client update messages with whatsapp link and telegram channels`.

### Task 14: Telegram bot, linking, briefing button, client updates on hearing

**Files:**
- Create: `app/messaging/telegram_bot.py`, `app/routes/telegram.py`, `app/services/briefing.py`, `scripts/poll_telegram.py`
- Modify: `app/services/hearings.py` (send client update), `app/routes/pages.py` ("Send briefing now" + "Get your briefing on Telegram" link), `app/templates/cases/detail.html` (client delivery result + WhatsApp button)
- Test: `tests/messaging/test_telegram_bot.py`, `tests/services/test_briefing.py`

**Interfaces:**
- Consumes: Notifier, messages, models.
- Produces:
  - `build_briefing(session, advocate, today) -> str` (cases with next_date == today, and deadlines due between today and today+7)
  - `send_briefing(session, advocate, notifier, today) -> Delivery` (Recipient from the advocate: preferred telegram if chat id exists, else WhatsApp link to their own phone)
  - `record_hearing(...)`: when `notifier` is given and `next_date` is set, sends `client_update_text` to the case's client and returns that `Delivery` as the second tuple element.
  - `handle_update(update: dict, session, deps: BotDeps) -> None` where `BotDeps(notifier, telegram: TelegramChannel, transcriber, extractor, writer, source, today: date)`. Commands:
    - `/start adv_<telegram_link_token>` sets `advocate.telegram_chat_id` and replies in Hindi that the 7 am briefing is linked.
    - `/start cli_<link_token>` sets the client's `telegram_chat_id` and `preferred_channel="telegram"`, and replies.
    - `/start` with an unknown token replies "link expired, open the link from the app again".
    - `/today` from a linked advocate replies with `build_briefing`. From someone unlinked it replies with how to link.
    - Any other text → a help message.
  - `POST /telegram/webhook`: verifies the header `X-Telegram-Bot-Api-Secret-Token == telegram_webhook_secret` (403 otherwise), schedules `handle_update` with FastAPI `BackgroundTasks` (opening its own DB session), and returns 200 immediately.
  - `POST /briefing/send` → shows the Delivery (sent / WhatsApp button).
  - Deep links: `https://t.me/{telegram_bot_username}?start=adv_<token>` on home, and `...?start=cli_<token>` on the client card.
  - `scripts/poll_telegram.py`: deletes the webhook, then loops `getUpdates` (timeout 30) and calls `handle_update` for each update. Local dev only.

- [ ] **Step 1: Write failing tests** (fake TelegramChannel records calls):
  - `/start adv_<token>` links the chat id. A later `/today` sends text containing "आपके 4 केस हैं".
  - `/start cli_<token>` switches the client to telegram.
  - A bad token gets the "expired" reply.
  - The webhook with the wrong secret → 403. With the right one → 200, and the handler ran (TestClient runs background tasks).
  - `record_hearing` for a telegram-linked client sends `client_update_text`. For a WhatsApp client it returns a `wa.me` url containing the URL-encoded Hindi text.
  - `send_briefing` for an unlinked advocate returns `status == "link"`.
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Manual check: create a bot with @BotFather, put the token and username in `.env`, run `uv run python scripts/poll_telegram.py` alongside uvicorn, tap "Get your briefing on Telegram", then `/today`. Simulate a hearing on a client you linked with your own Telegram.
- [ ] **Step 6:** Commit `feat: telegram bot linking, on-demand briefing and automatic client updates`.

### Task 15: Cron job endpoints (briefing, cleanup)

**Files:**
- Create: `app/routes/jobs.py`
- Modify: `app/services/briefing.py` (`run_daily_briefings`)
- Test: `tests/routes/test_jobs.py`

**Interfaces:**
- Produces:
  - `run_daily_briefings(session, notifier, today) -> int` (number sent). For each advocate with `telegram_chat_id`, it inserts the `BriefingLog(advocate_id, today)` row first. On `IntegrityError` it skips that advocate (already sent). Then it sends. If sending fails, it deletes the log row so a retry can send.
  - `cleanup_workspaces(session, now) -> int`: deletes advocates with `last_seen_at < now - 7 days`, cascading, plus `Usage` rows older than 2 days.
  - `POST /jobs/briefing`, `POST /jobs/cleanup` require the header `X-Jobs-Secret == jobs_secret` (and a non-empty secret), else 403. They return `{"sent": n}` and `{"deleted": n}`.

- [ ] **Step 1: Write failing tests:**
  - No header → 403.
  - **Review Focus 3:** two linked advocates. Calling `/jobs/briefing` twice gives `{"sent": 2}` then `{"sent": 0}`, and the fake Telegram got exactly 2 messages.
  - A Telegram failure for one advocate means a second call sends to that one only.
  - Cleanup with one advocate last seen 8 days ago and one 1 day ago → `{"deleted": 1}`, and the old advocate's cases are gone.
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Commit `feat: idempotent cron endpoints for daily briefing and workspace cleanup`.

---

## DAY 5

### Task 16: Spend caps, rate limiting, privacy notice

**Files:**
- Create: `app/limits.py`
- Modify: `app/routes/drafts.py` (consume quota before transcribe/extract/confirm), `app/main.py` (rate-limit middleware), `app/messaging/telegram_bot.py` (quota for voice drafts in Task 18)
- Test: `tests/test_limits.py`

**Interfaces:**
- Produces:
  - `class QuotaExceeded(Exception)` with `.scope: "workspace"|"global"`
  - `consume_quota(session, advocate_id: int, kind: Literal["stt","llm"], today: date, settings) -> None`. Increments `Usage(scope=f"ws:{id}", kind)` (per-kind limits `ws_daily_stt` / `ws_daily_llm`) and `Usage(scope="global", kind)` (the `global_daily_cap` applies to the sum of both global kinds). It checks before incrementing and raises `QuotaExceeded`. It uses `SELECT ... FOR UPDATE` on Postgres; that's a no-op on SQLite.
  - `RateLimiter(per_minute: int = 30)`: in-memory sliding window keyed by client IP from `X-Forwarded-For` (first entry) or `request.client.host`. Middleware applies it only to `POST /drafts*` and returns 429 with a friendly page.
  - The UI on `QuotaExceeded` says "Demo limit reached for today / आज की डेमो सीमा पूरी हुई". Cases, mapper and briefing still work.
  - The privacy notice (exact Global Constraints text) appears on home and on `/drafts/new`.
- [ ] **Step 1: Write failing tests:**
  - The 11th `stt` for one workspace raises `QuotaExceeded(scope="workspace")`, while another workspace can still transcribe.
  - With `global_daily_cap=3`, the 4th call across any workspaces raises `scope="global"`.
  - A new day resets the counts.
  - The 31st POST in a minute from the same IP → 429.
  - `/bns` still works after the global cap is hit.
  - The home HTML contains the privacy notice.
  - An `AudioTooLong` upload → a message saying the 90-second limit.
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Commit `feat: per-workspace and global spend caps, rate limiting, privacy notice`.

### Task 17: Deploy to Render + Neon + cron-job.org

**Files:**
- Create: `Dockerfile`, `render.yaml`, `scripts/set_webhook.py`, `README.md` (Deploy section)
- Modify: `app/config.py` (`cookie_secure=True` when `public_base_url` starts with https), `app/db.py` (Postgres: `pool_pre_ping=True`, `pool_size=3`)

**Interfaces:**
- Dockerfile: `python:3.12-slim`, `apt-get install -y --no-install-recommends ffmpeg`, `uv sync --frozen --no-dev`, `CMD uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips="*"`.
- render.yaml: one free `web` service, `runtime: docker`, `healthCheckPath: /healthz`. Env vars are listed as `sync: false`: OPENAI_API_KEY, OPENAI_MODEL, SARVAM_API_KEY, DATABASE_URL, TELEGRAM_BOT_TOKEN, TELEGRAM_BOT_USERNAME, TELEGRAM_WEBHOOK_SECRET, JOBS_SECRET, SECRET_KEY, PUBLIC_BASE_URL.
- `scripts/set_webhook.py`: calls `setWebhook` with `url=f"{PUBLIC_BASE_URL}/telegram/webhook"`, `secret_token`, `allowed_updates=["message"]`, `drop_pending_updates=true`, and prints `getWebhookInfo`.

- [ ] **Step 1:** Create the Neon project (region: AWS ap-southeast-1 Singapore, closest to India) and copy the pooled connection string as `postgresql+psycopg://...?sslmode=require`. Run the test suite once against it: `DATABASE_URL=<neon> uv run pytest tests/routes -q`. Expected: PASS. (This checks that the cascade and unique constraints behave the same on Postgres.)
- [ ] **Step 2:** Build locally: `docker build -t vakil . && docker run -p 8000:8000 -e PORT=8000 --env-file .env vakil`, then `curl localhost:8000/healthz`. Expected: `{"ok":true}`.
- [ ] **Step 3:** Push to GitHub (a new private repo; ask the user first), create the Render Blueprint from `render.yaml`, set the env vars, and deploy. Open `https://<app>.onrender.com/` on a phone. Expected: home page with seeded cases, and the microphone prompt works on `/drafts/new`.
- [ ] **Step 4:** Run `uv run python scripts/set_webhook.py`. Expected: `getWebhookInfo` shows the URL with `pending_update_count` 0. Send `/today` to the bot and get a reply.
- [ ] **Step 5:** Set up cron-job.org jobs (timezone Asia/Kolkata):
  - `POST /jobs/briefing` daily at 07:00, header `X-Jobs-Secret`
  - `POST /jobs/cleanup` daily at 03:00
  - `GET /healthz` every 10 minutes

  Trigger each once manually. Expected: 200 responses with JSON counts.
- [ ] **Step 6:** Write the README deploy section (the steps above, env var table, cron table). Commit `chore: docker, render blueprint, webhook script and deploy docs`.

---

## DAY 6

### Task 18: Telegram voice note → draft

**Files:**
- Modify: `app/messaging/telegram_bot.py`, `app/services/drafts.py` (reuse `create_draft`/`confirm_draft`)
- Test: extend `tests/messaging/test_telegram_bot.py`

**Interfaces:**
- Behaviour (linked advocate only):
  - `/draft <s138|notice|affidavit|bail>` sets the doc type for the next voice note, stored in memory per chat id with a 10-minute expiry. The default is `s138_notice`. The language is `advocate.language`.
  - On a `voice` or `audio` message:
    1. Reply "सुन रहा हूँ… / Processing…".
    2. `getFile` → download the bytes.
    3. `consume_quota` for stt and llm.
    4. Transcribe and extract.
    5. Validate:
       - **If anything is missing:** reply with the missing field labels (Hindi) and a link `{public_base_url}/w/{advocate.token}?next=/drafts/{id}/confirm` (extend `GET /w/{token}` to honour a `next` path starting with `/`).
       - **If complete:** `confirm_draft`, then `send_document` with the .docx and the caption "Draft — for advocate review", plus the timeline summary for s138 with the "verify before relying" line.
  - Errors map to friendly replies: `QuotaExceeded`, `AudioTooLong`, `TranscriptionFailed`, `LLMUnavailable`.
  - Voice messages from unlinked chats → "first link your workspace" reply. Nothing is processed.
- [ ] **Step 1: Write failing tests** (fake telegram returns OGG bytes, plus fake transcriber, extractor and writer):
  - Complete facts → `send_document` called with a filename ending `.docx`, and the caption contains the review label.
  - Missing drawer_address → a text reply containing `/w/` and `/drafts/`, and no document.
  - Unlinked chat → nothing transcribed.
  - Quota exceeded → a limit message.
- [ ] **Step 2–4:** Run (FAIL) → implement → run (PASS).
- [ ] **Step 5:** Deploy, then send a real Hinglish voice note to the bot from a phone. Expected: a .docx within about a minute.
- [ ] **Step 6:** Commit `feat: telegram voice note to draft`.

### Task 19: End-to-end on a real phone, README, demo script

**Files:**
- Modify: `README.md`
- Create: `docs/demo-script.md`

- [ ] **Step 1:** Run the full suite with `uv run pytest -q`. Expected: all pass.
- [ ] **Step 2:** Run this checklist on the deployed URL from an Android Chrome phone and an iPhone Safari (or BrowserStack), noting failures as issues to fix before Day 7:
  - Record a 30 s Hinglish dictation for each of the 4 doc types → confirm → open the .docx on the phone (Google Docs or Word app) and check the Hindi renders.
  - Add your own number as a client → simulate a hearing → the WhatsApp button opens WhatsApp with the Hindi text.
  - Link Telegram → `POST /jobs/briefing` from cron-job.org "run now" → the briefing arrives.
  - The IPC mapper works for 420 and 498A.
  - Reset demo.
- [ ] **Step 3:** Write `docs/demo-script.md`: a 2-minute shot list matching the spec's 4 success points (the Rathore cheque-bounce dictation, the 7 am briefing on Telegram, the client update, IPC 420 → BNS).
- [ ] **Step 4:** README: what it is, screenshots, the live URL, architecture diagram (from the spec), local setup (`uv sync`, `.env`, `uvicorn`, `poll_telegram.py`), the safety design (templates, deterministic dates, no citations, review label), limitations (mock eCourts, verify the rules).
- [ ] **Step 5:** Commit `docs: readme and demo script`.

### Day 7 — buffer

Fix what Task 19 found, record the demo video, and only then take on the spec's stretch item (CrPC→BNSS and Evidence Act→BSA tables in the same JSON shape, `lookup_*` functions mirroring `lookup_ipc`). The stretch work uses the same test pattern as Task 12.
