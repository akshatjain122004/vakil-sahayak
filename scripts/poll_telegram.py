"""Local development only: run the Telegram bot by long polling instead of the webhook.

Deletes the webhook (Telegram allows one or the other), then loops getUpdates and hands each update
to the same handler the webhook uses. Run next to `uv run uvicorn app.main:app --reload`.
In production the webhook is used instead (Task 17).
"""
import logging
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlmodel import Session  # noqa: E402

from app import db  # noqa: E402
from app.config import get_settings  # noqa: E402
from app.deps import get_bot_deps, get_today  # noqa: E402
from app.messaging.notifier import TelegramError  # noqa: E402
from app.messaging.telegram_bot import handle_update  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
# httpx logs full request URLs at INFO, and the URL carries the bot token.
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("poll_telegram")


def main() -> None:
    settings = get_settings()
    if not settings.telegram_bot_token:
        sys.exit("TELEGRAM_BOT_TOKEN is not set in .env")
    db.init_db()
    tg = get_bot_deps(settings, get_today()).telegram
    tg.call("deleteWebhook", json={"drop_pending_updates": False})
    log.info("webhook deleted; polling @%s (Ctrl-C to stop)", settings.telegram_bot_username or "bot")
    offset = None
    while True:
        try:
            body = tg.call("getUpdates", timeout=40, json={"timeout": 30, "offset": offset,
                                                            "allowed_updates": ["message"]})
        except TelegramError as e:
            log.warning("getUpdates failed: %s; retrying in 5 s", e)
            time.sleep(5)
            continue
        for update in body.get("result", []):
            offset = update["update_id"] + 1
            deps = get_bot_deps(settings, get_today())  # fresh "today" for each update
            try:
                with Session(db.get_engine()) as session:
                    handle_update(update, session, deps)
            except Exception:
                log.exception("update %s failed", update.get("update_id"))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
