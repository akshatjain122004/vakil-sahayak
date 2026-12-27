"""Spend caps (per workspace and global, per IST day) and a per-IP rate limit for drafting and finder POSTs."""
import time
from collections import deque
from datetime import date
from threading import Lock
from typing import Literal

from fastapi.responses import HTMLResponse
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.config import Settings
from app.models import Usage

Kind = Literal["stt", "llm"]
KINDS: tuple[Kind, ...] = ("stt", "llm")
LIMIT_MESSAGE = ("Demo limit reached for today. Cases, the IPC → BNS lookup and the briefing still work.",
                 "आज की डेमो सीमा पूरी हुई। केस, आईपीसी → बीएनएस खोज और ब्रीफ़िंग चलते रहेंगे।")


class QuotaExceeded(Exception):
    def __init__(self, scope: Literal["workspace", "global"]):
        super().__init__(f"{scope} daily limit reached")
        self.scope = scope


def _ensure_row(session: Session, scope: str, day: date, kind: str) -> None:
    exists = session.exec(select(Usage.id).where(Usage.scope == scope, Usage.day == day,
                                                 Usage.kind == kind)).first()
    if exists is None:
        try:
            session.add(Usage(scope=scope, day=day, kind=kind, count=0))
            session.commit()
        except IntegrityError:  # created by a concurrent request
            session.rollback()


def _locked(session: Session, scope: str, day: date, kind: str) -> Usage:
    """The usage row, locked until commit/rollback (FOR UPDATE on Postgres; ignored by SQLite)."""
    return session.exec(select(Usage).where(Usage.scope == scope, Usage.day == day, Usage.kind == kind)
                        .with_for_update().execution_options(populate_existing=True)).one()


def consume_quota(session: Session, advocate_id: int, kind: Kind, today: date, settings: Settings) -> None:
    """Count one paid API call, or raise QuotaExceeded (nothing is counted then)."""
    ws_scope = f"ws:{advocate_id}"
    ws_limit = settings.ws_daily_stt if kind == "stt" else settings.ws_daily_llm
    for scope, k in [(ws_scope, kind)] + [("global", k) for k in KINDS]:
        _ensure_row(session, scope, today, k)
    # Lock in a fixed order (workspace, then global stt, llm) so concurrent requests can't deadlock.
    mine = _locked(session, ws_scope, today, kind)
    glob = {k: _locked(session, "global", today, k) for k in KINDS}
    if mine.count >= ws_limit:
        session.rollback()
        raise QuotaExceeded("workspace")
    if sum(r.count for r in glob.values()) >= settings.global_daily_cap:
        session.rollback()
        raise QuotaExceeded("global")
    mine.count += 1
    glob[kind].count += 1
    session.add_all([mine, glob[kind]])
    session.commit()


def refund_quota(session: Session, advocate_id: int, kind: Kind, today: date) -> None:
    """Give back one call counted by consume_quota whose API call then failed (never below zero)."""
    for scope in (f"ws:{advocate_id}", "global"):
        row = session.exec(select(Usage).where(Usage.scope == scope, Usage.day == today, Usage.kind == kind)
                           .with_for_update().execution_options(populate_existing=True)).first()
        if row is not None and row.count > 0:
            row.count -= 1
            session.add(row)
    session.commit()


def client_ip(request) -> str:
    """The visitor's IP. On Render, Cloudflare in front sets True-Client-IP / CF-Connecting-IP (overwriting any
    client-sent value, checked live); X-Forwarded-For is only appended to, so it is the last resort."""
    for header in ("true-client-ip", "cf-connecting-ip"):
        value = request.headers.get(header, "").strip()
        if value:
            return value
    first = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if first:
        return first
    return request.client.host if request.client else "unknown"


class RateLimiter:
    """In-memory sliding window per key. One process on the free tier, so memory is enough."""

    def __init__(self, per_minute: int = 30, window: float = 60.0):
        self.per_minute, self.window = per_minute, window
        self._hits: dict[str, deque[float]] = {}
        self._lock = Lock()

    def allow(self, key: str, now: float | None = None, limit: int | None = None) -> bool:
        now = time.monotonic() if now is None else now
        limit = self.per_minute if limit is None else limit
        with self._lock:
            hits = self._hits.setdefault(key, deque())
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= limit:
                return False
            hits.append(now)
            if len(self._hits) > 10_000:  # drop idle keys so memory stays bounded
                self._hits = {k: v for k, v in self._hits.items() if v and v[-1] > now - self.window}
            return True


TOO_MANY_HTML = """<!DOCTYPE html><html lang="hi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Too many requests</title>
<link rel="stylesheet" href="/static/app.css"></head><body><main>
<p class="alert" role="alert">बहुत अधिक अनुरोध — कृपया एक मिनट रुककर फिर प्रयास करें।<br>
Too many requests — please wait a minute and try again.</p>
<a class="link" href="/">← डैशबोर्ड / Dashboard</a></main></body></html>"""


class TooManyWorkspaces(Exception):
    """Too many new workspaces from one IP in the last hour."""


TOO_MANY_WORKSPACES_HTML = TOO_MANY_HTML.replace(
    "बहुत अधिक अनुरोध — कृपया एक मिनट रुककर फिर प्रयास करें।<br>\nToo many requests — please wait a minute and try again.",
    "आपके नेटवर्क से बहुत अधिक नए डेमो बने — कृपया थोड़ी देर बाद फिर प्रयास करें।<br>\n"
    "Too many new demo workspaces from your network — please try again later.")


def rate_limit_middleware(limiter: RateLimiter):
    async def middleware(request, call_next):
        if request.method == "POST" and request.url.path.startswith(("/drafts", "/sections")):
            if not limiter.allow(client_ip(request)):
                return HTMLResponse(TOO_MANY_HTML, status_code=429)
        return await call_next(request)
    return middleware


UPLOAD_PATHS = ("/drafts/transcribe",)
MAX_UPLOAD_REQUEST = 10 * 1024 * 1024 + 256 * 1024   # the 10 MB clip plus room for the form's other fields
TOO_LARGE_HTML = """<p class="alert" role="alert">रिकॉर्डिंग बहुत बड़ी है। / The recording is too large.</p>"""


def upload_limit_middleware():
    """Refuse an oversized upload from its Content-Length, before Starlette spools the body to disk."""
    async def middleware(request, call_next):
        if request.method == "POST" and request.url.path in UPLOAD_PATHS:
            length = request.headers.get("content-length", "")
            if not length.isascii() or not length.isdigit():
                return HTMLResponse(TOO_LARGE_HTML.replace("बहुत बड़ी है", "का आकार नहीं बताया गया")
                                    .replace("too large", "missing its size"), status_code=411)
            if int(length) > MAX_UPLOAD_REQUEST:
                return HTMLResponse(TOO_LARGE_HTML, status_code=413)
        return await call_next(request)
    return middleware
