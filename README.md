# Vakil Sahayak · वकील सहायक

**A Hindi-first, voice-first assistant for district-court advocates in India.** The advocate speaks the facts of a
matter in Hinglish and gets back a legal draft (.docx, in Hindi or English) with its statutory deadlines worked out.
The app also keeps the day's cause list, sends a 7 am case briefing on Telegram, and sends clients their next hearing
date in Hindi.

**Live demo:** https://vakil-sahayak.onrender.com. Open it on a phone; each visitor gets a private demo workspace.
**Telegram bot:** [@vakil_sahayak_bot](https://t.me/vakil_sahayak_bot). Link it from the app's home page.

> Portfolio project. All demo data is fictional; do not enter real client data. Every draft is marked
> **"Draft — for advocate review"** and is not legal advice.

| Today's cause list | Voice to draft | Case and client | IPC → BNS |
|---|---|---|---|
| ![Home](docs/screenshots/home.png) | ![New draft](docs/screenshots/new-draft.png) | ![Case](docs/screenshots/case.png) | ![IPC to BNS](docs/screenshots/bns.png) |

## Why

District advocates in Rajasthan, UP and MP carry 100–150 cases, draft by copy-paste, work from a phone, and spend the
day answering "Vakil sahab, next date kab hai?". The existing legal-tech tools are English-first, desktop-first and
built for High Court and Supreme Court practice. This one starts from the district advocate: Hindi, voice and chat.

## What it does

- **Voice → draft.** Record (or type) the facts. Sarvam speech-to-text turns them into a transcript, OpenAI extracts
  the facts into a fixed schema, and the advocate checks every field before anything is drafted. Missing fields block
  the draft. Four documents: Section 138 cheque-bounce notice, legal notice for recovery of money, affidavit, and bail
  application, each in Hindi and English.
- **Statutory deadlines.** For a cheque bounce: the last day for the notice, the drawer's 15 days to pay, and the
  complaint window, rolled past Sundays and court holidays. Exported as a calendar file (.ics).
- **The day's cases.** A dashboard grouped by court, cases whose date has passed, deadlines for the next 7 days, and a
  mock eCourts refresh.
- **Briefing and client updates.** A 7 am Telegram briefing (also on demand with `/today`). After a hearing the client
  gets the next date in Hindi on Telegram or through a pre-filled WhatsApp link.
- **Telegram voice drafting.** Send `/draft s138|notice|affidavit|bail`, then a voice note; the .docx comes back in
  the chat. If facts are missing, the bot sends a link to the confirm screen. Typing `/` shows the command menu.
- **IPC → BNS.** "IPC 420", "498a" or "धारा 420" → the BNS section, from a hand-compiled table of 63 sections.
- **Section finder (v2.0).** Type or dictate a client's problem in Hinglish, Hindi or English and get up to 5 BNS / NI
  Act 138 sections that may apply, each with a one-line reason and the exact bare-act text. "Explain fit" marks each
  ingredient of the offence met / unclear / not met against the stated facts and lists 2–4 questions to ask the
  client. Tested on 46 cases from published judgments: the main section is in the top 5 in 86% (recall@5 78%,
  civil "no match" 90%). The whole BNS heading index goes into one cached prompt, so there is no vector database;
  a suggestion costs about $0.002 and an explanation about $0.0035.

## Safety design

The things an advocate cannot afford to get wrong are kept out of the language model's hands.

| Risk | How it is handled |
|---|---|
| A wrong limitation date | Every statutory date comes from plain, unit-tested code (`app/deadlines/`), never from the LLM, and is shown with "verify before relying". |
| Invented case law | Drafts carry no case-law citations. All LLM narrative passes through `strip_citations`. |
| Made-up legal structure | Statutory wording and paragraph structure live in templates (`app/templates/drafts/<doc_type>/<lang>.txt.j2`). The LLM fills only the declared narrative slots. |
| Wrong facts | The advocate confirms every extracted field. Amounts in words (lakh/crore, Hindi and English) are computed by code. Identifiers (cheque, FIR, section numbers) are never transliterated. |
| A wrong IPC → BNS answer | The table was compiled by hand from the official correspondence table and cross-checked; each entry cites its source page. Unknown sections answer "not in table", never a guess. |
| Treating output as final | Every draft, .docx and timeline carries "Draft — for advocate review" / "प्रारूप — अधिवक्ता द्वारा जाँच हेतु". |
| A made-up or misquoted section (finder) | A section is shown only if it exists in `app/data/sections.json`, built from India Code's BNS and NI Act PDFs; any other number the LLM returns is dropped. The bare text always comes from that file, never from the LLM. Reasons and explanations pass `strip_citations`. The page says "Suggestions — verify against the bare act" and "not legal advice", and nothing from the finder flows into a draft. |
| Abuse of a public demo | Per-workspace and global daily caps on paid API calls, plus a per-IP rate limit on drafting and the finder. Finder results are stored, so a reload or a second "Explain fit" never pays twice. |

## Architecture

```
 Phone browser (Jinja2 + HTMX)            Telegram app
        │  voice / typed facts                │  voice note, /draft, /today
        ▼                                     ▼
 ┌──────────────────────────── FastAPI (one process, Render free) ─────────────────────────────┐
 │                                                                                             │
 │  Record ─► Sarvam STT ─► transcript ─► OpenAI structured extraction (schema per doc type)   │
 │                                                     │                                       │
 │                                    Confirm screen: every field editable, missing = red      │
 │                                                     │                                       │
 │      templates (legal structure) + LLM narrative slots only ─► strip_citations ─► .docx     │
 │      app/deadlines (pure code) ─► Section 138 timeline + .ics                               │
 │                                                                                             │
 │  Cases (MockCaseSource for eCourts) ─► hearings ─► Notifier ─┬─► Telegram Bot API           │
 │                                                              └─► wa.me link (WhatsApp)      │
 │  IPC → BNS: app/data/ipc_bns.json (no LLM)                                                  │
 │  POST /jobs/briefing, /jobs/cleanup  ◄── cron-job.org (X-Jobs-Secret)                       │
 └─────────────────────────────────────────────┬───────────────────────────────────────────────┘
                                               ▼
                                   Neon Postgres (SQLModel)
```

- **No SPA:** server-rendered Jinja2 with HTMX, mobile-first.
- **Anonymous workspaces:** each visitor is an `Advocate` row behind a signed cookie, seeded with 15 fictional cases.
  Every query is scoped by `advocate_id`. Idle workspaces are deleted after 7 days.
- **Free-tier friendly:** the service sleeps and its disk is temporary, so nothing runs on an in-process timer and
  nothing is stored on disk. Scheduled work comes in through cron-job.org; documents are rebuilt on demand.
- **Swappable services:** speech-to-text, the LLM, eCourts and the notifier sit behind small classes that tests replace
  with fakes (`app/deps.py`).

Stack: Python 3.12, FastAPI, SQLModel, Jinja2 + HTMX, python-docx, ffmpeg, Sarvam `saarika:v2.5`, OpenAI
structured outputs, Telegram Bot API. 401 tests (`uv run pytest -q`).

## Limitations

- **eCourts is mocked.** Case data and next dates come from `MockCaseSource`; there is no real eCourts integration.
- **Verify the law.** Deadline rules, templates and the IPC → BNS table were written carefully but have not been
  reviewed by a practising advocate. Check every date and section before relying on it.
- **Court holidays** are Sundays plus 6 national holidays; there is no state or district court calendar yet.
- **No accounts.** Workspaces are anonymous and expire; the magic link is the only way back into one.
- **Demo limits:** 10 transcriptions and 20 drafting runs per workspace per day, 90 s per recording.
- **WhatsApp** is a pre-filled link the advocate taps, not the WhatsApp Business API.
- **Section finder covers only BNS and NI Act s.138.** No BNSS, BSA, CPC or special acts (Dowry, SC/ST, IT Act). Its
  suggestions are a first pass, not legal advice. The test labels were taken from judgments by the builder, not
  reviewed by an advocate, and only 27% of suggestions name the exact sub-section.
- **Free hosting:** the first request after 15 idle minutes takes ~30–60 s while Render wakes up.

## Roadmap

- **v1.0** (this README): released 2026-12-19.
- **v2.0 Section finder** (built on branch `feat/v2-section-finder`, release pending review): describe a client's problem, get up to 5
  suggested BNS / NI Act 138 sections with the exact bare-act text and an on-demand "explain fit" (which
  ingredients the facts meet, what to ask the client). Suggestions only, tested on cases taken from published
  judgments. Design: `docs/superpowers/specs/2026-12-19-section-finder-design.md`.

## Local setup

```bash
uv sync                                       # Python 3.12 + dependencies into .venv
cp .env.example .env                          # fill in the OpenAI, Sarvam and Telegram keys
uv run uvicorn app.main:app --reload          # http://localhost:8000 (SQLite by default)
# or on two ports (frontend = static files from disk, everything else passed to the backend):
uv run uvicorn app.main:app --reload --port 8001
uv run python scripts/dev_frontend.py --port 5173 --backend http://localhost:8001   # open http://localhost:5173
uv run python scripts/poll_telegram.py        # Telegram bot without a webhook (local only)
uv run pytest -q                              # the test suite
```

ffmpeg must be on PATH. Without API keys the app still runs: cases, the briefing, IPC → BNS and typed-fact drafting
screens work, and voice/LLM steps show a friendly error. The 2-minute demo is scripted in
[`docs/demo-script.md`](docs/demo-script.md).

## Deploy (free tier: Render + Neon + cron-job.org)

### 1. Database: Neon

1. Create a Neon project in **AWS ap-southeast-1 (Singapore)**.
2. Copy the **pooled** connection string. `postgresql://…` is fine; the app adds the `+psycopg` driver.
3. Optional: check the suite against Postgres on an **empty** database (tables are dropped after each test):
   `TEST_DATABASE_URL=<neon url> uv run pytest tests/routes -q`

Tables are created on startup (`create_all`); there are no migrations.

### 2. App: Render

1. Render → **New → Blueprint** → this repository. `render.yaml` defines one free Docker web service
   (`/healthz` health check, Singapore, branch `main`).
2. Fill in the environment variables:

| Variable | Value |
|---|---|
| `DATABASE_URL` | Neon pooled connection string |
| `OPENAI_API_KEY` | OpenAI key |
| `OPENAI_MODEL` | `gpt-5.4-mini` |
| `SARVAM_API_KEY` | Sarvam key |
| `TELEGRAM_BOT_TOKEN` | from @BotFather |
| `TELEGRAM_BOT_USERNAME` | bot username, without `@` |
| `TELEGRAM_WEBHOOK_SECRET` | random string (`A–Z a–z 0–9 _ -`), same as in your local `.env` |
| `JOBS_SECRET` | random string, also used by cron-job.org |
| `SECRET_KEY` | random string (signs the workspace cookie) |
| `PUBLIC_BASE_URL` | `https://<service>.onrender.com` (https turns on secure cookies) |

Generate random values with `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
Optional limits keep their defaults: `GLOBAL_DAILY_CAP=300`, `WS_DAILY_STT=10`, `WS_DAILY_LLM=20`.

3. Deploy, then open the URL on a phone: the home page shows the seeded cases, and `/drafts/new` asks for
   the microphone (https is required for that).

Build and run the same image locally:

```bash
docker build -t vakil .
docker run -p 8000:8000 -e PORT=8000 --env-file .env vakil
curl localhost:8000/healthz      # {"ok":true}
```

### 3. Telegram webhook

```bash
uv run python scripts/set_webhook.py https://<service>.onrender.com
```

It prints `getWebhookInfo`: the URL should be set and `pending_update_count` 0. Send `/today` to the bot.
Running `scripts/poll_telegram.py` later deletes the webhook; run `set_webhook.py` again afterwards.

### 4. Scheduled jobs: cron-job.org

Timezone **Asia/Kolkata**. The two `POST` jobs need the header `X-Jobs-Secret: <JOBS_SECRET>`.

| Job | Schedule | Request | Response |
|---|---|---|---|
| Daily briefing | 07:00 daily | `POST /jobs/briefing` | `{"sent": n}` (sends once per workspace per day) |
| Cleanup | 03:00 daily | `POST /jobs/cleanup` | `{"deleted": n}` (workspaces idle 7+ days) |
| Keep warm | every 10 minutes | `GET /healthz` | `{"ok": true}` |

The free Render service sleeps after 15 idle minutes; the keep-warm job and Telegram's webhook wake it.
Nothing runs in-process on a timer, and nothing is stored on the service's disk.
