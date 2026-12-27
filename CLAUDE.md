# CLAUDE.md — Vakil Sahayak

Hindi-first, voice-first AI assistant for district-court advocates in India. An advocate dictates facts in Hinglish and gets a reviewed legal draft (.docx) with statutory deadlines. The app also tracks (mock) cases, sends a 7 am briefing and client next-date updates over Telegram and WhatsApp links, and maps IPC sections to BNS. This is a portfolio project, deployed publicly on free tiers.

**Versions:** **v1.0** (the MVP above) is released on `main` (2026-12-19). **v2.0, the Section finder**, is released on `main` (2026-12-21): the advocate describes a client's problem and gets up to 5 suggested BNS / NI Act 138 sections, each with exact bare-act text and an on-demand "explain fit" (ingredients met or unclear, questions to ask the client). No vector database: the whole BNS heading index goes into one cached prompt.

## Start of every session

1. Read **`BUILD_PLAN.md`**. It has phases, task status, "Next task", completion requirements and the decision log.
2. For the task you're on, read its section in the **detailed plan**, which has exact interfaces, test cases and commands. The **spec** is the authority when the two disagree.
   - v2.0 (released): spec `docs/superpowers/specs/2026-12-19-section-finder-design.md`, plan `docs/superpowers/plans/2026-12-19-section-finder.md` (spec approved 2026-12-19).
   - v1.0 (released): spec `docs/superpowers/specs/2026-12-09-advocate-assistant-design.md`, plan `docs/superpowers/plans/2026-12-09-vakil-sahayak.md`. Still governs whatever v2.0 doesn't change.
3. `main` is the released, deployed branch (Render auto-deploys it). v2.0 was merged from `feat/v2-section-finder`. Do new work on a feature branch and merge into `main` only with the owner's go-ahead. Run `git log --oneline | head` to see where things stand.

## End of every task (required)

1. Check the task against the **Definition of done** in `BUILD_PLAN.md`: TDD, named tests, full suite green, Expected lines checked, safety invariants intact.
2. **Update `BUILD_PLAN.md`**: the task's status and date, the phase status, "Next task", the test count, and the decision log for any deviation. This includes fixes and changes made **outside** a numbered task (post-deploy fixes, owner requests).
3. **Update this `CLAUDE.md`** when the task adds a module, route, command, env var or a new gotcha. Commit both docs with the code, not later.
4. Commit (the plan's message, ending with the co-author line) and push the working branch.
5. If you're using the superpowers executing-plans workflow, also append to the local ledger `.superpowers/sdd/2026-12-09-vakil-sahayak/progress.md`. It's git-ignored and local only; `BUILD_PLAN.md` is the shared record.

## Commands

```bash
uv sync                                   # install deps (Python 3.12, .venv)
uv run pytest -q                          # full test suite (must stay green)
uv run pytest tests/deadlines -v          # one area
uv run uvicorn app.main:app --reload      # dev server → http://localhost:8000
uv run python scripts/dev_frontend.py --port 5173 --backend http://localhost:8001   # frontend on its own port (start the backend with --port 8001)
uv run python scripts/poll_telegram.py    # local Telegram bot (deletes any webhook)
uv run python scripts/set_webhook.py https://vakil-sahayak.onrender.com   # point the bot back at Render
TEST_DATABASE_URL=<neon url> uv run pytest tests/routes -q   # suite on Postgres: DROPS ALL TABLES, never use a DB with real data; use a throwaway Neon branch (~16 min over the network), delete it after
# v2.0:
uv run python scripts/build_sections.py --bns <a2023-45.pdf>   # BNS PDF → app/data/sections.json (one-off, dev dep pypdf)
uv run python scripts/eval_section_finder.py --subset 10 --max-usd 0.25   # score the finder; PAID, cached (evals/section_finder/.cache.json), capped; --record on the full set writes app/data/finder_eval.json
```

**Deployed:** https://vakil-sahayak.onrender.com (Render free, Docker, `render.yaml`, deploys branch `main`), Neon Postgres, cron-job.org. Deploy steps are in `README.md`.

`.env` holds the real keys and is git-ignored. `.env.example` lists every variable. ffmpeg must be installed (`ffmpeg`/`ffprobe` on PATH).

## Architecture

- One FastAPI process with server-rendered Jinja2 + HTMX (no SPA). Mobile-first.
- **SQLModel**: SQLite locally, Neon Postgres in production. Tables are created with `create_all`; there are no migrations.
- External services sit behind small classes that tests replace with fakes through `app/deps.py` dependencies: `SarvamTranscriber` (STT), `FactExtractor` / `NarrativeWriter` (OpenAI structured outputs), `MockCaseSource` (stands in for eCourts), and the Notifier (Telegram + `wa.me` links).
- **Workspaces:** each visitor is an anonymous `Advocate` row, identified by the signed cookie `vs_ws`. Every query must filter by `advocate_id`.
- **Free tier (Render):** the service sleeps and the disk is temporary. Never rely on local files or in-process timers. Scheduled work runs through `POST /jobs/*` (header `X-Jobs-Secret`), called by cron-job.org. Generated files are rebuilt on demand, never stored.

```
app/
  main.py config.py clock.py db.py models.py workspace.py deps.py
  limits.py templating.py                         ← quotas, rate limit, client_ip; page() + t(en, hi) + tt(en, hi)
  deadlines/   calendar.py s138.py ics.py         ← statutory dates (pure code)
  drafting/    amount.py doctypes.py llm.py render.py
  stt/         audio.py sarvam.py
  cases/       source.py kinds.py                 ← CaseSource / MockCaseSource; kind_of(case_type) → colour key and name
  bns/         mapper.py                          ← IPC→BNS lookup over data/ipc_bns.json
  messaging/   messages.py notifier.py telegram_bot.py
  services/    drafts.py hearings.py briefing.py diary.py
  sections/    corpus.py finder.py evaluate.py      ← v2.0: bare-act corpus over data/sections.json; refs "BNS 318(4)" / "NI 138"; finder = Shortlister + clean_shortlist, FitExplainer + clean_explanation; evaluate = scoring + cache + cap + load_eval (accuracy line on the pages)
  routes/      pages.py drafts.py cases.py bns.py jobs.py telegram.py sections.py
  templates/   *.html, drafts/<doc_type>/<lang>.txt.j2, sections/ (new, result, _explain, _explain_form), _recorder.html (shared mic widget), _mark.html (the name as SVG)
  static/      app.css diary.js record.js htmx.min.js favicon.svg fonts/
  data/        court_holidays.json ipc_bns.json sections.json finder_eval.json (measured accuracy, written by eval --record)
evals/        section_finder/cases.jsonl README.md ← v2.0: 46-case test set from judgments (validated by tests/sections/test_cases_file.py)
scripts/       dev_frontend.py poll_telegram.py set_webhook.py build_sections.py eval_section_finder.py
Dockerfile render.yaml
tests/         mirrors app/
```

## Safety invariants: never break these

- Every draft, .docx and timeline carries **"Draft — for advocate review"** / "प्रारूप — अधिवक्ता द्वारा जाँच हेतु".
- **No LLM-computed dates.** Statutory dates come only from `app/deadlines/`, and the UI shows "verify before relying".
- **No case-law citations.** LLM narrative always passes through `strip_citations` (the writer passes the draft's own party names, from `PARTY_FIELDS`, so "Suresh Jain vs Mahesh Kumar" or "State vs <accused>" stays; law reports, courts and precedent words never do). A slot the filter empties renders `EMPTY_SLOT` ("[To be completed by the advocate]"), and a Devanagari `_facts` value the filter would change falls back to the English fact. The LLM fills only the narrative slots declared in `DOC_TYPES`. Legal structure lives in the templates.
- **IPC→BNS** comes only from the hand-compiled official table (`app/data/ipc_bns.json`). Never ask an LLM, and answer "not in table" for unknown sections.
- Seed data is fictional. Seeded clients have no phone numbers.
- API keys never reach HTML or logs. Never commit `.env`.
- **Section finder (v2.0):** a section is shown only if `corpus.known()` finds it in `app/data/sections.json`, and any other number the LLM returns is dropped. Bare text comes only from that file, never from the LLM. Reasons and explanations go through `strip_citations`. The page always says "Suggestions — verify against the bare act" and "not legal advice". Nothing from the finder flows into a draft. The client's story is never logged.

## Conventions

- **TDD:** write the failing test, watch it fail, implement, watch it pass, then run the full suite.
- Use `app.clock.today_ist()` for "today" (Asia/Kolkata), never `date.today()`. Use `clock.utcnow()` for timestamps (tz-aware; SQLModel 0.0.50 rejects naive datetimes).
- Languages are `"hi"` and `"en"`. Doc types are `s138_notice`, `legal_notice`, `affidavit`, `bail_application`.
- Commit messages: `feat: …` / `fix: …` / `chore: …` / `docs: …`, ending with:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
- Don't merge to `main` or deploy without the owner's go-ahead.

## Gotchas learned so far

- **Shortlister (v2.0):** `app/sections/finder.py`. System prompt = rules + `corpus.index_text()` (fixed, so OpenAI's prompt cache serves it; the first call shows cached 0); story goes last in the user message. Any prompt change must bump `PROMPT_VERSION`, or the eval cache serves old answers. All OpenAI calls go through `parse_with_usage` in `app/drafting/llm.py` (`opts` such as `reasoning_effort="low"`, `max_completion_tokens` pass straight through; gpt-5.4-mini accepts both). Tests use `FakeShortlister` / `FakeExplainer` (tests/drafting/fakes.py). Measured: ≈ $0.002 per shortlist, ≈ $0.0035 per explanation.
- **Explain fit language:** gpt-5.4-mini answers in the story's language (Hinglish) unless the **system** prompt ends with "Answer only in English/Hindi, whatever language the account is in"; a language line in the user message alone was ignored. Keep that last line when editing `_EXPLAIN_SYSTEM`.
- **Section finder pages (v2.0):** `GET/POST /sections`, `GET /sections/{id}`, `POST /sections/{id}/explain` (form `ref`). Each query is a `FinderQuery` row (table `finder_queries`; `explanations_json` keyed by canonical ref), deleted with the workspace. Explain only accepts refs in that query's stored shortlist, and a cached explanation is never charged again. Story max 4,000 chars. The rate-limit middleware covers POSTs under `/drafts` and `/sections`.
- **htmx is self-hosted** (`app/static/htmx.min.js`, 2.0.4); never link unpkg. htmx 2 ignores 4xx/5xx responses, so an htmx partial that carries an error message must return 200.
- **OpenAI finish-reason errors:** with `max_completion_tokens`, `chat.completions.parse` raises `LengthFinishReasonError` (and `ContentFilterFinishReasonError`), which are `OpenAIError`, not `APIError`. `parse_with_usage` maps them to `LLMUnavailable`; keep that when touching it.
- **Explain storage:** `explanations_json` is only written through `_swap` in `app/routes/sections.py`, a compare-and-set `UPDATE … WHERE explanations_json = <what was read>`, in a loop. `_claim` adds `"_pending": {ref: utc time}` before charging, so a second request for the same ref within 2 min (`CLAIM_TTL`) gets "being prepared" and pays nothing; `_settle` removes the mark and merges the result. Never write the column directly, or overlapping explains lose one or charge twice.
- **Quota refunds:** `limits.refund_quota(session, advocate_id, kind, today)` gives back a call counted by `consume_quota` whose API call then failed (`LLMUnavailable`, `AudioTooLong`, `TranscriptionFailed`, a failed Telegram download). Call it on every paid path's failure branch: finder, web drafting and transcription do; the bot's voice path refunds the last step charged (`refund_last`).
- **Text caps:** v1 transcript and confirm fields max 5,000 chars (`MAX_TEXT` in `app/routes/drafts.py`), finder story 4,000; checked before any quota is charged. `case_id` form values are parsed only with `re.fullmatch(r"\d{1,9}", …)` (`str.isdigit()` accepts "²").
- **Recording hint:** `drafts/_transcript.html` shows "Record again…" on errors unless `record_hint=False` (the finder's own errors pass it).
- **Eval cache key** = model | `PROMPT_VERSION` | hash of `corpus.index_text()` | story, so a rebuilt `sections.json` re-scores by itself; a prompt change still needs a `PROMPT_VERSION` bump.
- **Sub-section fallback:** `finder._canon` turns an unknown sub-section of a known section into the section (`BNS 318(9)` → `BNS 318`); `corpus.normalize_ref` itself stays strict.
- **Token cost:** `app/drafting/llm.py` holds `TokenUsage` (`input` includes `cached`) and the gpt-5.4-mini price constants; `cost_usd()` is the only place prices live.
- **v2.0 cost discipline (owner's order):** testing must stay under about $1 of API spend. Unit and route tests use fakes. The scoring script caches responses and stops at `--max-usd`. Tune on `--subset 10` and run the full set only at milestones. Use low reasoning effort, and generate explanations only on request.

- **Bare acts (v2.0):** India Code moved to indiacode.gov.in (a DSpace 7 app); old indiacode.nic.in links 404. Find PDFs with its REST API: `/server/api/discover/search/objects?query=dc.title:"…"&dsoType=ITEM`, then the item's `ORIGINAL` bundle → bitstreams → `content`. Pick the item whose state is CENTRAL. `sections.json` is generated: rebuild with `build_sections.py`, don't hand-edit (NI 138 lives as a constant in the script).
- **Test set (v2.0):** `evals/section_finder/cases.jsonl` labels are the sections a court upheld, converted IPC→BNS only through `ipc_bns.json`. A case that needs an IPC section missing from the table means adding that row from the CAPT PDF, with a `tests/bns/test_mapper.py` case. Indian Kanoon search only works with quoted phrases (long unquoted queries return junk) and returns occasional 502s.
- **Sarvam** sync STT rejects audio over **30 s** (HTTP 400), so audio is split into 25 s chunks. Model `saarika:v2.5`, header `api-subscription-key`, response field `transcript`.
- **OpenAI** model is `gpt-5.4-mini` (env `OPENAI_MODEL`). Use `client.chat.completions.parse(..., response_format=PydanticModel)`. Don't pass `temperature`.
- **SQLite reuses ids** after a delete, so compare workspaces by `token` in tests.
- In tests, call `client.cookies.clear()` before setting a forged cookie, or the old cookie is still sent.
- MediaRecorder webm has no duration header, and any header can lie. The transcriber uses `decode_limited` (decode at most limit + 1 s, measure decoded samples); never decode a whole upload, since 10 MB of 6 kbps opus is hours (OOM on Render). ffmpeg calls go through `_run` with a timeout.
- The table for `Case` is named `cases`, because `case` is reserved in SQL.
- **Postgres is stricter than SQLite.** Telegram chat ids need `BigInteger` (SQLite accepted them as int). Run the suite with `TEST_DATABASE_URL` before trusting a model change.
- `make_engine` rewrites `postgres://` URLs to `postgresql+psycopg://`. Neon sessions are UTC; its pooled endpoint rejects `options=-c timezone=…`.
- **Client IP on Render:** Cloudflare sets `True-Client-IP` / `CF-Connecting-IP` and overwrites client values. `X-Forwarded-For` is only appended to, so its first entry can be spoofed. `client_ip()` checks them in that order.
- New workspaces default to **English** (`Advocate.language = "en"`); the header toggle switches to Hindi. Tests that expect Hindi UI must set the language first.
- `scripts/poll_telegram.py` deletes the webhook; run `set_webhook.py` afterwards or the live bot goes quiet.
- **Telegram voice → draft** (`app/messaging/telegram_bot.py`): `/draft s138|notice|affidavit|bail` is stored per chat in the `ChatDraftChoice` table for 10 minutes. It first lived in process memory and was lost on the owner's first live test (the Render restart): **never keep state in process memory**, even when a plan says "in memory". Files come through `TelegramChannel.download()` (getFile + `/file/bot…`); never log that URL, it holds the token. Tests use `FakeTelegramFiles`.
- **Deadline lines** (briefing and bot timeline) come from `messages.deadline_line`: date, label, case title, "(estimated)" and the holiday filing date. `draft_timeline` takes `transit_days` (default `ASSUMED_TRANSIT_DAYS` via `get_settings()`).
- **Bot `/start`** with no payload answers `HELP`; a bad payload answers `EXPIRED`. If `send_document` fails, the bot replies with a 24-hour sign-in link to the draft (`NO_DOCUMENT`).
- **Telegram counts as use:** `handle_update` updates `last_seen_at` for a linked chat (`_touch`), so the 7-day cleanup never deletes a workspace that is used only through the bot.
- **Bot "/" menu** comes from `BOT_COMMANDS` in `telegram_bot.py` (en default + hi), registered by `scripts/set_webhook.py` via `setMyCommands`. Adding a command means: handle it in `handle_update`, add it to both languages, re-run `set_webhook.py`.
- **New-workspace limit:** `get_workspace` refuses to create more than `WS_NEW_PER_HOUR` (20) workspaces per `client_ip` per hour (`app.state.workspace_limiter`, raises `TooManyWorkspaces` → 429 page). Tests that make many cookieless visits from one IP must raise `settings.ws_new_per_hour`.
- **Sign-in links:** `GET /w/{code}?next=/path`. Build them only with `workspace.login_link(settings, advocate, next)`: the code is the workspace id signed and dated (`URLSafeTimedSerializer`, salt `login-link`), valid `LOGIN_LINK_MAX_AGE` (24 h). The master `Advocate.token` never goes in a URL, and `/w/<master token>` is a 404. `RedactLoginPaths` (in `app/main.py`) shows `/w/…` in uvicorn access logs.
- **Redirects:** `workspace.local_path` is the only redirect check (language switch and sign-in): it refuses `//host`, `/\host`, full URLs and any control character (browsers drop tabs and newlines, so `/<tab>/host` becomes `//host`).
- **Uploads:** `upload_limit_middleware` (`app/limits.py`) refuses `POST /drafts/transcribe` from its `Content-Length` (413 over 10 MB + 256 KB, 411 without one) before the body is spooled; the route's own 10 MB check stays for the gap.
- **Hindi drafts and English leaks:** the narrative writer copies whatever display values it is given, so every value passed to it (`_display_facts(facts, lang)`) must already be in the draft's language. Sarvam writes spoken numbers as words ("forty five"); the extraction prompt turns them into digits.
- **UI text:** `t(en, hi)` shows Hindi with a small English gloss underneath in Hindi mode, so it breaks inside a sentence; use `tt(en, hi)` (no gloss) for short words within a line.
- **Design system** (`app/static/app.css`, "everything hangs from the red tape", since 2026-12-27): green ledger-paper ground `--ground`, writing sheets `--sheet`, coat-black `--ink` for text **and all controls**, red `--tape` only for the tape itself, live recording, and overdue or missing things. The name (`templates/_mark.html`, an SVG outline) is fused to the tape: its size follows `--k`, the tape's thickness, so change `--k`, not the SVG. Kinds of case (`app/cases/kinds.py` → `.kind-<key>`, `--kind-*`) have one fixed colour each, always shown with their name and never used on a control. Estimated dates are dashed. One big figure per page. No cards with shadows, no all-caps labels, no "·"-joined meta strings.
- **Fonts are self-hosted** (`app/static/fonts/`, OFL): Anek Devanagari for all UI, Tiro only for the words of a draft or an Act (`.paper`, `.bare-text`). Both `@font-face` rules of Anek must declare the same `font-weight` and `font-stretch`, or one script silently falls back to a system font. Never link Google Fonts.
- **Home diary:** `app/services/diary.py` (`build_diary`: 14 days, matters by court number, deadlines) → 14 radio buttons `name="day"` and one `.daypanel` per day in `home.html`; `static/diary.js` shows the chosen one and keeps it in the address (`#day-YYYY-MM-DD`) so Back returns to it. Without JS all days are listed.
- **Two-port local run:** `scripts/dev_frontend.py` serves `app/static` itself and passes all other requests to the backend. Pages are still rendered by the backend; it is a local tool, production stays one process.
