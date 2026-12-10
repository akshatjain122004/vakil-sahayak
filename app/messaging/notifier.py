"""Notifier: Telegram (automatic) with a WhatsApp share-link (wa.me) fallback."""
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote

import httpx

from app.messaging.messages import normalize_in_phone

TELEGRAM_API = "https://api.telegram.org"


class TelegramError(Exception):
    pass


@dataclass
class Recipient:
    name: str
    phone: str | None
    telegram_chat_id: int | None
    preferred_channel: str


@dataclass
class Delivery:
    channel: Literal["telegram", "whatsapp_link"]
    status: Literal["sent", "link", "failed"]
    url: str | None = None
    error: str | None = None


class WhatsAppLinkChannel:
    def link(self, phone: str | None, text: str) -> str:
        return f"https://wa.me/{phone or ''}?text={quote(text, safe='')}"


class TelegramChannel:
    def __init__(self, token: str, http: httpx.Client):
        self._base = f"{TELEGRAM_API}/bot{token}"
        self._http = http

    def call(self, method: str, timeout: float = 20, **kwargs) -> dict:
        """Any Bot API method. Raises TelegramError (never carrying the token) on failure."""
        try:
            resp = self._http.post(f"{self._base}/{method}", timeout=timeout, **kwargs)
        except httpx.HTTPError as e:
            raise TelegramError(f"{method}: network error ({type(e).__name__})") from None
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code != 200 or not body.get("ok"):
            # Never include the URL: it carries the bot token.
            raise TelegramError(f"{method}: HTTP {resp.status_code} {body.get('description', '')}".strip())
        return body

    def download(self, file_id: str, timeout: float = 30) -> bytes:
        """getFile, then fetch the bytes. Errors never carry the URL (it holds the token)."""
        path = (self.call("getFile", json={"file_id": file_id}).get("result") or {}).get("file_path")
        if not path:
            raise TelegramError("getFile: no file_path")
        url = self._base.replace(f"{TELEGRAM_API}/bot", f"{TELEGRAM_API}/file/bot", 1) + f"/{path}"
        try:
            resp = self._http.get(url, timeout=timeout)
        except httpx.HTTPError as e:
            raise TelegramError(f"file download: network error ({type(e).__name__})") from None
        if resp.status_code != 200:
            raise TelegramError(f"file download: HTTP {resp.status_code}")
        return resp.content

    def set_commands(self, commands: list[tuple[str, str]], language_code: str | None = None) -> None:
        """The menu Telegram shows when the user types "/". Without language_code it is the default menu."""
        body: dict = {"commands": [{"command": c, "description": d} for c, d in commands]}
        if language_code:
            body["language_code"] = language_code
        self.call("setMyCommands", json=body)

    def send(self, chat_id: int, text: str) -> None:
        self.call("sendMessage", json={"chat_id": chat_id, "text": text})

    def send_document(self, chat_id: int, filename: str, data: bytes, caption: str) -> None:
        self.call("sendDocument", data={"chat_id": str(chat_id), "caption": caption},
                   files={"document": (filename, data)})


class Notifier:
    def __init__(self, telegram: TelegramChannel | None, whatsapp: WhatsAppLinkChannel | None = None):
        self.telegram = telegram
        self.whatsapp = whatsapp or WhatsAppLinkChannel()

    def _link(self, r: Recipient, text: str, error: str | None = None) -> Delivery:
        url = self.whatsapp.link(normalize_in_phone(r.phone), text)
        return Delivery(channel="whatsapp_link", status="link", url=url, error=error)

    def send(self, r: Recipient, text: str) -> Delivery:
        if r.preferred_channel == "telegram" and r.telegram_chat_id is not None and self.telegram:
            try:
                self.telegram.send(r.telegram_chat_id, text)
            except TelegramError as e:
                return self._link(r, text, error=str(e))
            return Delivery(channel="telegram", status="sent")
        return self._link(r, text)
