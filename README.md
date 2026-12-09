# Vakil Sahayak

Hindi-first, voice-first assistant for district-court advocates in India: dictate the facts in Hinglish,
get a reviewed legal draft (.docx) with statutory deadlines, a 7 am case briefing on Telegram, and
client next-date updates over Telegram or WhatsApp links. Portfolio project; all demo data is fictional.

> The full README (architecture, safety design, limitations, demo) arrives with Task 19.

## Local setup

```bash
uv sync
cp .env.example .env        # fill in the keys
uv run uvicorn app.main:app --reload          # http://localhost:8000
uv run python scripts/poll_telegram.py        # Telegram bot without a webhook (local only)
uv run pytest -q
```

ffmpeg must be on PATH.

## Deploy (free tier: Render + Neon + cron-job.org)

### 1. Database: Neon

1. Create a Neon project in **AWS ap-southeast-1 (Singapore)**.
2. Copy the **pooled** connection string. `postgresql://…` is fine; the app adds the `+psycopg` driver.
3. Optional: check the suite against Postgres on an **empty** database (tables are dropped after each test):
   `TEST_DATABASE_URL=<neon url> uv run pytest tests/routes -q`

Tables are created on startup (`create_all`); there are no migrations.

### 2. App: Render

1. Render → **New → Blueprint** → this repository. `render.yaml` defines one free Docker web service
   (`/healthz` health check, Singapore, branch `feat/mvp`).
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
