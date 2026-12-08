# CLAUDE.md — Vakil Sahayak

Hindi-first, voice-first AI assistant for district-court advocates in India. An advocate dictates facts in Hinglish and gets a reviewed legal draft (.docx) with statutory deadlines. The app also tracks (mock) cases, sends a 7 am briefing and client next-date updates over Telegram and WhatsApp links, and maps IPC sections to BNS. This is a portfolio project, deployed publicly on free tiers.

## Start of every session

1. Read **`BUILD_PLAN.md`**. It has phases, task status, "Next task", completion requirements and the decision log.
2. For the task you're on, read its section in the **detailed plan**, `docs/superpowers/plans/2026-12-09-vakil-sahayak.md`, which has exact interfaces, test cases and commands. The **spec**, `docs/superpowers/specs/2026-12-09-advocate-assistant-design.md`, is the authority when the two disagree.
3. Work on branch `feat/mvp`. Run `git log --oneline | head` to see where things stand.

## End of every task (required)

1. Check the task against the **Definition of done** in `BUILD_PLAN.md`: TDD, named tests, full suite green, Expected lines checked, safety invariants intact.
2. **Update `BUILD_PLAN.md`**: the task's status and date, the phase status, "Next task", the test count, and the decision log for any deviation.
3. Commit (the plan's message, ending with the co-author line) and `git push origin feat/mvp`.
4. If you're using the superpowers executing-plans workflow, also append to the local ledger `.superpowers/sdd/2026-12-09-vakil-sahayak/progress.md`. It's git-ignored and local only; `BUILD_PLAN.md` is the shared record.

## Commands

```bash
uv sync                                   # install deps (Python 3.12, .venv)
uv run pytest -q                          # full test suite (must stay green)
uv run pytest tests/deadlines -v          # one area
uv run uvicorn app.main:app --reload      # dev server → http://localhost:8000
uv run python scripts/poll_telegram.py    # local Telegram bot (from Task 14)
```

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
  deadlines/   calendar.py s138.py ics.py         ← statutory dates (pure code)
  drafting/    amount.py doctypes.py llm.py render.py
  stt/         audio.py sarvam.py
  cases/       source.py                          ← CaseSource / MockCaseSource
  routes/      pages.py (+ drafts, cases, bns, jobs, telegram to come)
  templates/   *.html, drafts/<doc_type>/<lang>.txt.j2
  data/        court_holidays.json (+ ipc_bns.json to come)
tests/         mirrors app/
```

## Safety invariants: never break these

- Every draft, .docx and timeline carries **"Draft — for advocate review"** / "प्रारूप — अधिवक्ता द्वारा जाँच हेतु".
- **No LLM-computed dates.** Statutory dates come only from `app/deadlines/`, and the UI shows "verify before relying".
- **No case-law citations.** LLM narrative always passes through `strip_citations`. The LLM fills only the narrative slots declared in `DOC_TYPES`. Legal structure lives in the templates.
- **IPC→BNS** comes only from the hand-compiled official table (`app/data/ipc_bns.json`). Never ask an LLM, and answer "not in table" for unknown sections.
- Seed data is fictional. Seeded clients have no phone numbers.
- API keys never reach HTML or logs. Never commit `.env`.

## Conventions

- **TDD:** write the failing test, watch it fail, implement, watch it pass, then run the full suite.
- Use `app.clock.today_ist()` for "today" (Asia/Kolkata), never `date.today()`. Use `clock.utcnow()` for timestamps (tz-aware; SQLModel 0.0.50 rejects naive datetimes).
- Languages are `"hi"` and `"en"`. Doc types are `s138_notice`, `legal_notice`, `affidavit`, `bail_application`.
- Commit messages: `feat: …` / `fix: …` / `chore: …` / `docs: …`, ending with:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
- Don't merge to `main` or deploy without the owner's go-ahead.

## Gotchas learned so far

- **Sarvam** sync STT rejects audio over **30 s** (HTTP 400), so audio is split into 25 s chunks. Model `saarika:v2.5`, header `api-subscription-key`, response field `transcript`.
- **OpenAI** model is `gpt-5.4-mini` (env `OPENAI_MODEL`). Use `client.chat.completions.parse(..., response_format=PydanticModel)`. Don't pass `temperature`.
- **SQLite reuses ids** after a delete, so compare workspaces by `token` in tests.
- In tests, call `client.cookies.clear()` before setting a forged cookie, or the old cookie is still sent.
- MediaRecorder webm has no duration header; `audio_duration` falls back to decoding.
- The table for `Case` is named `cases`, because `case` is reserved in SQL.
