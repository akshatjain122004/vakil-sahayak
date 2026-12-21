"""Anonymous demo workspaces. A workspace is an Advocate row, identified by a signed cookie."""
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, TimestampSigner
from sqlmodel import Session, delete, select

from app.cases.source import CaseSource
from app.clock import IST, utcnow
from app.config import Settings, get_settings
from app.db import get_session
from app.deps import get_case_source, get_today
from app.limits import TooManyWorkspaces, client_ip
from app.models import Advocate, BriefingLog, Case, Client, Deadline, Draft, FinderQuery, Hearing, Usage

COOKIE_NAME = "vs_ws"
COOKIE_MAX_AGE = 60 * 60 * 24 * 30


def _signer(settings: Settings) -> TimestampSigner:
    return TimestampSigner(settings.secret_key, salt="workspace")


def _seed(session: Session, advocate: Advocate, source: CaseSource, today: date) -> None:
    for client, case in source.seed(advocate, today):
        session.add(client)
        session.flush()
        case.client_id = client.id
        session.add(case)


def create_workspace(session: Session, source: CaseSource, today: date) -> Advocate:
    advocate = Advocate(name="Adv. Rajendra Rathore", enrollment_no="R/1234/2012", language="en")
    session.add(advocate)
    session.flush()
    _seed(session, advocate, source, today)
    session.commit()
    session.refresh(advocate)
    return advocate


def _delete_children(session: Session, advocate_id: int) -> None:
    for model in (Deadline, Draft, Hearing, Case, Client, BriefingLog, FinderQuery):
        session.exec(delete(model).where(model.advocate_id == advocate_id))
    session.exec(delete(Usage).where(Usage.scope == f"ws:{advocate_id}"))


def delete_workspace(session: Session, advocate: Advocate) -> None:
    _delete_children(session, advocate.id)
    session.delete(advocate)


IDLE_DAYS = 7
USAGE_KEEP_DAYS = 2


def cleanup_workspaces(session: Session, now: datetime) -> int:
    """Delete workspaces idle for 7+ days (with everything they own) and usage rows older than 2 days."""
    cutoff = now - timedelta(days=IDLE_DAYS)
    stale = session.exec(select(Advocate).where(Advocate.last_seen_at < cutoff)).all()
    for advocate in stale:
        delete_workspace(session, advocate)
    usage_cutoff = now.astimezone(IST).date() - timedelta(days=USAGE_KEEP_DAYS)
    session.exec(delete(Usage).where(Usage.day < usage_cutoff))
    session.commit()
    return len(stale)


def reset_workspace(session: Session, advocate: Advocate, source: CaseSource, today: date) -> None:
    _delete_children(session, advocate.id)
    session.flush()
    _seed(session, advocate, source, today)
    session.commit()


def _issue_cookie(request: Request, advocate: Advocate, settings: Settings) -> None:
    request.state.ws_cookie = _signer(settings).sign(advocate.token).decode()


def _check_new_workspace_allowed(request: Request, settings: Settings) -> None:
    limiter = getattr(request.app.state, "workspace_limiter", None)
    if limiter is not None and not limiter.allow(client_ip(request), limit=settings.ws_new_per_hour):
        raise TooManyWorkspaces()


def get_workspace(
    request: Request,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    source: CaseSource = Depends(get_case_source),
    today: date = Depends(get_today),
) -> Advocate:
    advocate = None
    raw = request.cookies.get(COOKIE_NAME)
    if raw:
        try:
            token = _signer(settings).unsign(raw).decode()
            advocate = session.exec(select(Advocate).where(Advocate.token == token)).first()
        except BadSignature:
            advocate = None
    if advocate is None:
        _check_new_workspace_allowed(request, settings)
        advocate = create_workspace(session, source, today)
        _issue_cookie(request, advocate, settings)
    advocate.last_seen_at = utcnow()
    session.add(advocate)
    session.commit()
    session.refresh(advocate)
    return advocate


def apply_cookie(request: Request, response, settings: Settings) -> None:
    value = getattr(request.state, "ws_cookie", None)
    if value:
        response.set_cookie(COOKIE_NAME, value, max_age=COOKIE_MAX_AGE, httponly=True,
                            samesite="lax", secure=settings.secure_cookies)


router = APIRouter()


@router.get("/w/{token}")
def magic_link(token: str, request: Request, next: str = "/", session: Session = Depends(get_session),
               settings: Settings = Depends(get_settings)):
    advocate = session.exec(select(Advocate).where(Advocate.token == token)).first()
    if advocate is None:
        raise HTTPException(404, "Workspace not found or expired")
    _issue_cookie(request, advocate, settings)
    return RedirectResponse(_local_path(next), status_code=303)


def _local_path(path: str) -> str:
    """Only a path on this site: "/x", never "//host", "/\\host" or a full URL."""
    if path.startswith("/") and not path.startswith(("//", "/\\")):
        return path
    return "/"
