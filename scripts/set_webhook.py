"""Point the Telegram bot at the deployed app's webhook, register the "/" command menu, then print
getWebhookInfo.

    uv run python scripts/set_webhook.py                 # uses PUBLIC_BASE_URL from .env
    uv run python scripts/set_webhook.py https://<app>.onrender.com

Needs TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET (the same values as on Render).
Running scripts/poll_telegram.py afterwards deletes the webhook again; re-run this script then.
"""
import json
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx  # noqa: E402

from app.config import get_settings  # noqa: E402
from app.messaging.notifier import TelegramChannel  # noqa: E402
from app.messaging.telegram_bot import BOT_COMMANDS  # noqa: E402

logging.getLogger("httpx").setLevel(logging.WARNING)  # request URLs carry the bot token


def main() -> None:
    settings = get_settings()
    base = (sys.argv[1] if len(sys.argv) > 1 else settings.public_base_url).rstrip("/")
    if not settings.telegram_bot_token or not settings.telegram_webhook_secret:
        sys.exit("TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET must be set")
    if not base.startswith("https://"):
        sys.exit(f"Telegram needs an https URL; got {base!r}. Pass the Render URL as an argument.")
    tg = TelegramChannel(settings.telegram_bot_token, httpx.Client())
    tg.call("setWebhook", json={"url": f"{base}/telegram/webhook",
                                "secret_token": settings.telegram_webhook_secret,
                                "allowed_updates": ["message"], "drop_pending_updates": True})
    tg.set_commands(BOT_COMMANDS["en"])
    tg.set_commands(BOT_COMMANDS["hi"], language_code="hi")
    print("command menu:", ", ".join(f"/{c}" for c, _ in BOT_COMMANDS["en"]))
    info = tg.call("getWebhookInfo")["result"]
    print(json.dumps({k: info.get(k) for k in ("url", "pending_update_count", "last_error_message",
                                               "last_error_date", "allowed_updates")}, indent=2))


if __name__ == "__main__":
    main()
