# Vakil Sahayak — AI Assistant for District-Court Advocates (1-week build, deployed)

Working name: **Vakil Sahayak**. Date: 2026-12-09. Status: draft for approval.

## 1. Intent and why

District-court advocates in Rajasthan / UP / MP run ~100–150 cases, draft mostly by copy-paste,
work from a phone, and spend the day answering "Vakil sahab, next date kab hai?" Existing tools
(Lexshastra, Bharat.Law, SCC, Lucio) are English-first, desktop-first, aimed at HC/SC/firms.

The angle: **Hindi-first, voice-first, chat-first** for the district advocate.

This build is a **portfolio project first**, possibly a startup later. Built solo in **1 week**, **deployed publicly**
so anyone with the link can try it, with no access to real advocates yet. So the priority is a **convincing, reliable end-to-end demo**,
built with seams that let real integrations replace mocks later.

**Success =** a live public URL plus a 2-minute demo video, showing:
1. Advocate speaks Hinglish facts of a cheque-bounce case → within ~1 minute gets a correct,
   formatted Section 138 demand notice (.docx, in Hindi or English as chosen) plus a statutory deadline timeline.
2. A 7 am briefing arrives automatically on Telegram listing today's cases by court.
3. After a hearing, the client receives a Hindi next-date update (via WhatsApp link or Telegram).
4. Paste "IPC 420" → get the BNS equivalent.

## 2. Goals, non-goals, anti-goals

**Goals (MVP)**
- Voice-to-draft for 3 document types: Section 138 NI Act demand notice, general legal notice
  (recovery of money), general affidavit. Output in Hindi or English, .docx.
- Fact confirmation step before drafting.
- Deterministic Section 138 deadline calculator + downloadable .ics.
- Case dashboard (mock eCourts data), daily briefing, post-hearing client updates.
- Two messaging channels: WhatsApp share links (`wa.me`) and a Telegram bot.
- IPC → BNS section mapper (~50 most common sections).

- Public deployment with per-visitor demo workspaces and spend caps (see 5.7).
- Telegram voice note → .docx draft back in chat.
- Bail application template (4th document type).

**Stretch (only if time remains at the end of the week)**
- CrPC→BNSS and Evidence Act→BSA tables in the mapper.

**Non-goals (this build)**
- Real eCourts integration, judgment search / RAG, OCR case-file summaries.
- Real accounts / login / payments. Visitors get anonymous demo workspaces instead.
- WhatsApp Business API automation.

**Anti-goals (failure even if it "works")**
- Any legal citation or case law invented by the LLM. MVP drafts contain **no case-law citations**.
- Any statutory date computed by the LLM. All dates come from tested code.
- Legal boilerplate written freely by the LLM. Required paragraphs, structure and statutory
  language live in templates; the LLM fills facts and limited narrative slots only.
- IPC→BNS mappings taken from LLM memory. The table is compiled from the official
  government correspondence table and verified entry by entry.
- A demo that dies because one external API is down: every external step has a fallback
  (typed text instead of voice; mock data instead of eCourts).

## 3. Constraints

- Solo, 1 week. Python + FastAPI. Deployed on **free tiers only** (user's decision).
- Public URL without login: visitors spend the author's OpenAI/Sarvam credit, so usage is capped.
- APIs available: **OpenAI** (extraction + drafting), **Sarvam** (Hinglish speech-to-text),
  **Telegram Bot API** (free). No Twilio, no WhatsApp Business API.
- Every output carries the label **"Draft — for advocate review"**.
- Client data is personal data (DPDP Act); demo uses fictional seed data only.

## 4. Approaches considered

**Messaging (decided by user: A + C)**
- A. WhatsApp share links (`wa.me/<number>?text=...`): message pre-filled, advocate taps Send.
  Zero setup, sent from the advocate's own number (clients trust it). Not automatic.
- B. Meta WhatsApp Cloud API test number: automatic but needs Meta setup, approved templates,
  5-recipient limit. Rejected for this build; the notifier interface keeps it possible later.
- C. Telegram bot: free, instant, fully automatic, but not WhatsApp.
- **Chosen: A + C** behind one `Notifier` interface.

**Stack (builder's calls, stated to user, not objected to)**
- SQLModel with **Postgres (Neon free) in production, SQLite locally**. No pgvector: no vector search in MVP.
- Server-rendered HTML (Jinja2) + HTMX, mobile-first. No React/SPA build step.
- python-docx for Word output.
- Mock eCourts source behind a `CaseSource` interface.

## 5. The design

### 5.1 Voice-to-draft pipeline

```
Record (browser MediaRecorder) ─┐
Typed text (fallback) ──────────┼─► Sarvam STT ─► transcript (editable)
                                 │
                                 ▼
          OpenAI structured extraction (JSON schema per doc type)
                                 ▼
        Confirmation screen: every extracted field editable, missing fields flagged
                                 ▼
   Template render (Jinja2 text blocks → python-docx), LLM fills narrative slots only
                                 ▼
     .docx download (Hindi / English) + deadline timeline + .ics (Section 138)
```

- **One language per draft** (builder's call): the user picks Hindi or English before recording;
  the result screen offers "Generate in other language" which re-runs only the render step on the
  same confirmed facts.
- User picks doc type and output language before recording (auto-detecting doc type from speech
  is a nice-to-have, not required).
- Extraction schema for Section 138: complainant (payee) name & address, drawer (accused) name &
  address, cheque number, cheque date, amount, drawee bank & branch, date of presentation,
  date of return memo, return reason, debt/liability description, advocate name.
  Missing required fields block drafting and are shown as empty inputs on the confirm screen.
- Amount is rendered both in figures and in words (Indian system: lakh/crore), in both
  languages, by code, not by the LLM.
- Hindi templates use standard court Hindi (वादी/प्रतिवादी, परिवादी/अभियुक्त, निवेदन है कि…) and
  a Unicode Devanagari font (e.g. Noto Sans Devanagari / Mangal) set in the .docx.
- Templates are files in `templates/drafts/<doc_type>/<lang>.*` so new document types are
  added without code changes beyond a schema.

### 5.2 Section 138 deadline calculator (pure code, unit-tested)

Inputs: cheque date, presentation date, return-memo date (proxy for date of information of
dishonour), notice dispatch date, notice delivery date (optional).

Rules:
- Validity check: presentation within 3 months of cheque date; warn if not.
- Notice must be sent within **30 days** of receiving information of dishonour.
- Drawer has **15 days** from **receipt** of notice to pay.
- Cause of action arises on the day after those 15 days end; complaint must be filed within
  **1 month** of that date.
- If delivery date is unknown, estimate it (dispatch + configurable assumed transit days, default 7)
  and clearly label estimated dates; recompute when the real delivery date is entered.

Counting rules (builder's call, from the statute; flagged in the UI as "verify before relying"):
- Day counts exclude the starting day (General Clauses Act s.9).
- "Month" means a calendar month (General Clauses Act s.3(35)). Excluding the day the cause of
  action arises, the last day is the same date in the next month: cause of action 10 March →
  file by 10 April. Clamp to month end (31 Jan → 28/29 Feb).
- If the last day falls on a Sunday or a date in a configurable holiday list
  (`data/court_holidays.json`, starts with Sundays + national holidays only), show the next
  working day as "filing allowed on" (Limitation Act s.4), while also showing the raw date.
  No full Rajasthan court-holiday calendar in this build.
- Unit tests cover each rule, month-end edge cases, and the estimated-delivery path.

Output: timeline shown on screen, saved as deadlines on the matter, and exported as `.ics`.

### 5.3 Cases, briefing and client updates

- **Drafts and cases** (builder's call): every draft is attached to a matter. The New Draft screen
  offers "New matter" (default) or one of the existing cases. A new matter is a pre-litigation case
  with no CNR or court yet; its client is created from the confirmed facts (complainant name and
  a phone field on the confirm screen). Pre-litigation matters show on the dashboard under
  "Upcoming deadlines", and the daily briefing includes deadlines due in the next 7 days, so the
  Section 138 notice from the demo shows up in the next morning's briefing. CNR and court are
  nullable; entering a CNR later turns the matter into a tracked case.
- Data model: `Advocate` (one seeded), `Client` (name, phone, preferred channel, telegram chat id),
  `Case` (CNR, title, court no., case type, stage, next date, client), `Hearing` (date, stage,
  outcome, next date), `Draft`, `Deadline`.
- `CaseSource` interface with `MockCaseSource`: ~15 realistic fictional Udaipur district-court
  cases spread across courts, stages and dates around "today".
- **Simulate hearing** action on a case: enter the new next-date (or pull a mocked update).
  This creates a `Hearing` and triggers the client update.
- Daily briefing: triggered at **07:00 Asia/Kolkata** by an external cron (see 5.7), plus a
  "Send briefing now" button.
  Groups today's cases by court, Hindi or English per advocate preference, e.g.
  "आज आपके 6 केस हैं। कोर्ट 3: शर्मा बनाम वर्मा (साक्ष्य)…"
- Client update text (Hindi): "नमस्ते {name} जी, आपके केस {title} की अगली तारीख {date} है। — {advocate}".

### 5.4 Notifier

```
Notifier.send(recipient, message) -> Delivery
  ├─ WhatsAppLinkChannel  → returns a wa.me URL; UI shows a "Send on WhatsApp" button
  └─ TelegramChannel      → sends via Bot API immediately
```

- Advocate's briefing: Telegram (automatic) + WhatsApp link in the app.
- Clients: per-client preferred channel. A client links Telegram by opening a bot deep link
  (`t.me/<bot>?start=<client_token>`); otherwise WhatsApp link.
- Telegram bot (webhook inside the FastAPI app, see 5.7) handles `/start <token>`,
  `/today` (briefing on demand), and voice note → draft.

### 5.5 IPC → BNS mapper

- Static JSON table of ~50 most-used IPC sections (e.g. 302, 307, 323, 354, 376, 379, 406, 420,
  498A, 506) → BNS section, title, and a short "what changed" note, compiled from the official
  correspondence table. Same structure leaves room for CrPC→BNSS and Evidence Act→BSA later.
- Lookup is deterministic. If a section isn't in the table, the app says so; no LLM guess.

### 5.6 Screens (mobile-first)

```
[Home]            Today's cases by court · "Send briefing" · Record button (big)
[New Draft]       Doc type · Language · ● Record / ⌨ Type facts
[Confirm Facts]   Editable fields · missing fields in red · "Generate draft"
[Draft Result]    Preview · Download .docx · Timeline · Add to calendar (.ics)
[Case Detail]     Hearings · Deadlines · "Simulate hearing" · Client update (WA / Telegram)
[IPC→BNS]         Input section → result card
```

### 5.7 Public deployment (builder's calls, unless noted)

**Hosting (user's decision): Render free + Neon free Postgres + cron-job.org.** Approaches
considered:
- A. Render + Neon + cron-job.org: git-push deploys, no server to run, $0. Chosen.
- B. Oracle Cloud Always Free VM: never sleeps, but card signup, unreliable capacity, and a day of
  Docker/HTTPS/domain work. Rejected.
- C. Hugging Face Spaces: sleeps after 48h, no free persistent disk, built for ML demos. Rejected.

Consequences of the free tier:
- **Render free web service sleeps** after ~15 minutes idle and has an **ephemeral disk**.
  Nothing may depend on the local disk or on an in-process timer.
- **All state in Neon Postgres.** Generated `.docx` and `.ics` files are not stored; they are rebuilt
  from the saved draft/facts on each download. Uploaded audio is processed in memory and discarded.
- **No in-process scheduler.** cron-job.org calls protected endpoints (secret in a header):
  - `POST /jobs/briefing` at 07:00 IST: sends briefings to every Telegram-linked workspace.
  - `POST /jobs/cleanup` daily: deletes workspaces idle for 7+ days.
  - `GET /healthz` every 10 minutes: keeps the service warm (750 free hours/month covers one service).
  Jobs are idempotent (a briefing is recorded per workspace per date and not sent twice).
- **Telegram webhook** points at the Render URL; an incoming message wakes a sleeping service.
  The handler replies fast and does slow work (STT + drafting) in a background task, so
  Telegram's webhook timeout doesn't cause duplicate deliveries.
- Render provides HTTPS on `*.onrender.com`, needed for microphone access.

- **Demo workspaces instead of accounts:** a first-time visitor gets their own workspace, stored
  in a cookie, with a seeded fictional advocate, clients and ~15 cases whose dates are generated
  around the creation day. Visitors never see each other's data. Workspaces untouched for 7 days
  are deleted. A "Reset demo" button reseeds the workspace.
  In code, a workspace is simply the `Advocate` row; every query is scoped by `advocate_id`.
- **Telegram linking per workspace:** the dashboard shows "Get your briefing on Telegram"
  → `t.me/<bot>?start=adv_<token>`. Client deep links use `cli_<token>`. Visitors can enter their
  own phone number as a demo client to receive the WhatsApp link or Telegram message themselves.
- **Telegram bot in webhook mode** inside the FastAPI app (one process, one deploy). Long
  polling only for local development.
- **Spend protection:**
  - per workspace per day: 10 transcriptions, 20 extraction/draft runs
  - audio clips limited to 90 seconds
  - per-IP request rate limit
  - global daily cap on OpenAI + Sarvam calls (env var); when reached, the app says
    "demo limit reached for today" and the rest of the app (cases, mapper, briefings) keeps working
  - API keys only in host env vars, never sent to the browser
- **Privacy notice** on the landing page: demo only, don't enter real client data; voice clips are
  not stored after transcription.

## 6. Build order (1 week)

- **Day 1:** project skeleton, Sarvam STT, OpenAI extraction, confirm screen, Section 138 template
  (Hindi + English), deadline calculator with tests, .docx + .ics output.
- **Day 2:** legal notice, affidavit and bail application templates; mobile UI.
- **Day 3:** data model with workspaces, mock case seeding, dashboard, drafts linked to matters,
  IPC→BNS mapper.
- **Day 4:** Notifier (WhatsApp link + Telegram), deep-link linking, scheduled briefing,
  simulate hearing → client update.
- **Day 5:** first deployment early in the day; spend caps, rate limits, workspace cleanup,
  privacy notice.
- **Day 6:** Telegram voice note → draft; end-to-end testing on a real phone; fixes.
- **Day 7:** buffer, README, demo video, stretch items.

## 7. Left to the builder

- Exact OpenAI and Sarvam model names (configurable via env).
- Folder layout, test framework (pytest), migrations tool, exact cap numbers.
- Exact wording of templates, as long as it follows standard published formats.
- Seed data contents.
