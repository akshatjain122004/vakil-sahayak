from datetime import date, timedelta
from itertools import groupby

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from app.cases.source import CaseSource
from app.db import get_session
from app.deps import get_case_source, get_today
from app.models import Advocate, Case, Deadline
from app.templating import page
from app.workspace import get_workspace, reset_workspace

router = APIRouter()
DEADLINE_DAYS = 7


def safe_next(next_url: str) -> str:
    """Only same-site paths: "/x" yes, "//evil.example" or "https://…" no."""
    return next_url if next_url.startswith("/") and not next_url.startswith("//") else "/"


@router.get("/", response_class=HTMLResponse)
def home(request: Request, advocate: Advocate = Depends(get_workspace), session: Session = Depends(get_session),
         today: date = Depends(get_today)):
    cases = session.exec(select(Case).where(Case.advocate_id == advocate.id)).all()
    todays = sorted((c for c in cases if c.next_date == today), key=lambda c: (c.court or "", c.title))
    by_court = [(court, list(group)) for court, group in groupby(todays, key=lambda c: c.court or "—")]
    past_due = sorted((c for c in cases if c.next_date and c.next_date < today), key=lambda c: c.next_date)
    upcoming = sorted((c for c in cases if c.next_date and c.next_date > today), key=lambda c: c.next_date)
    pre_lit = [c for c in cases if c.next_date is None]
    titles = {c.id: c.title for c in cases}
    deadlines = session.exec(
        select(Deadline).where(Deadline.advocate_id == advocate.id, Deadline.due >= today,
                               Deadline.due <= today + timedelta(days=DEADLINE_DAYS)).order_by(Deadline.due)
    ).all()
    return page(request, "home.html", advocate, today=today, by_court=by_court, n_today=len(todays),
                past_due=past_due, upcoming=upcoming, pre_lit=pre_lit, deadlines=deadlines, titles=titles)


@router.post("/settings/language")
def set_language(lang: str = Form(...), next: str = Form("/"), advocate: Advocate = Depends(get_workspace),
                 session: Session = Depends(get_session)):
    if lang not in ("hi", "en"):
        raise HTTPException(422, "Language must be hi or en")
    advocate.language = lang
    session.add(advocate)
    session.commit()
    return RedirectResponse(safe_next(next), status_code=303)


@router.post("/reset")
def reset(advocate: Advocate = Depends(get_workspace), session: Session = Depends(get_session),
          source: CaseSource = Depends(get_case_source), today: date = Depends(get_today)):
    reset_workspace(session, advocate, source, today)
    return RedirectResponse("/", status_code=303)
