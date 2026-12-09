"""Telegram webhook: verify the secret header, reply 200 at once, handle the update in the background."""
import hmac
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, Header, HTTPException, Request
from sqlmodel import Session

from app import db
from app.config import Settings, get_settings
from app.deps import get_bot_deps
from app.messaging.telegram_bot import BotDeps, handle_update

router = APIRouter()
log = logging.getLogger(__name__)


def _run(update: dict, deps: BotDeps) -> None:
    try:
        with Session(db.get_engine()) as session:
            handle_update(update, session, deps)
    except Exception:  # a bad update must not take the worker down; Telegram is already answered
        log.exception("telegram update %s failed", update.get("update_id"))


@router.post("/telegram/webhook")
async def webhook(request: Request, background: BackgroundTasks,
                  secret: str = Header("", alias="X-Telegram-Bot-Api-Secret-Token"),
                  settings: Settings = Depends(get_settings), deps: BotDeps = Depends(get_bot_deps)):
    expected = settings.telegram_webhook_secret
    if not expected or not hmac.compare_digest(secret.encode(), expected.encode()):
        raise HTTPException(403, "Forbidden")
    try:
        update = await request.json()
    except ValueError:
        raise HTTPException(400, "Bad JSON") from None
    if isinstance(update, dict):
        background.add_task(_run, update, deps)
    return {"ok": True}
