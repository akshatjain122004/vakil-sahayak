"""Scheduled work, called by cron-job.org (no in-process scheduler on the free tier)."""
import hmac
from datetime import date

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlmodel import Session

from app.clock import utcnow
from app.config import Settings, get_settings
from app.db import get_session
from app.deps import get_notifier, get_today
from app.messaging.notifier import Notifier
from app.services.briefing import run_daily_briefings
from app.workspace import cleanup_workspaces

router = APIRouter(prefix="/jobs")


def require_jobs_secret(secret: str = Header("", alias="X-Jobs-Secret"),
                        settings: Settings = Depends(get_settings)) -> None:
    expected = settings.jobs_secret
    if not expected or not hmac.compare_digest(secret.encode(), expected.encode()):
        raise HTTPException(403, "Forbidden")


@router.post("/briefing", dependencies=[Depends(require_jobs_secret)])
def briefing_job(session: Session = Depends(get_session), notifier: Notifier = Depends(get_notifier),
                 today: date = Depends(get_today)) -> dict:
    return {"sent": run_daily_briefings(session, notifier, today)}


@router.post("/cleanup", dependencies=[Depends(require_jobs_secret)])
def cleanup_job(session: Session = Depends(get_session)) -> dict:
    return {"deleted": cleanup_workspaces(session, utcnow())}
