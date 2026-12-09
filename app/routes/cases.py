import re
from datetime import date

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, select

from app.cases.source import CaseSource
from app.config import Settings, get_settings
from app.db import get_session
from app.deps import get_case_source, get_notifier, get_today
from app.messaging.notifier import Delivery, Notifier
from app.models import Advocate, Case, Client, Deadline, Draft, Hearing
from app.routes.pages import telegram_deep_link
from app.services.hearings import client_recipient, client_update_for, record_hearing, refresh_case
from app.templating import page
from app.workspace import get_workspace

router = APIRouter()
CNR_RE = re.compile(r"^[A-Z0-9]{16}$")
PHONE_RE = re.compile(r"^\+?[0-9][0-9 \-]{8,16}[0-9]$")
CHANNELS = ("whatsapp", "telegram")
MESSAGES = {
    "updated": ("Updated from eCourts (mock).", "eCourts (मॉक) से अपडेट किया गया।"),
    "no_update": ("There is no new update: the next date has not passed yet.", "कोई नया अपडेट नहीं — अगली तारीख अभी आई नहीं है।"),
    "hearing": ("Hearing recorded. The next date is updated.", "सुनवाई दर्ज हुई। अगली तारीख अपडेट हो गई।"),
    "cnr": ("CNR saved.", "सीएनआर सहेजा गया।"),
}


def _owned(session: Session, model, obj_id: int, advocate: Advocate):
    obj = session.exec(select(model).where(model.id == obj_id, model.advocate_id == advocate.id)).first()
    if obj is None:
        raise HTTPException(404, "Not found")
    return obj


def _case_page(request, session, advocate, case, today, *, status_code=200, error=None, message=None, form=None,
               delivery: Delivery | None = None, settings: Settings | None = None):
    client = session.get(Client, case.client_id)
    tg_link = telegram_deep_link(settings, f"cli_{client.link_token}") if settings else None
    hearings = session.exec(select(Hearing).where(Hearing.case_id == case.id, Hearing.advocate_id == advocate.id)
                            .order_by(Hearing.date.desc(), Hearing.id.desc())).all()
    deadlines = session.exec(select(Deadline).where(Deadline.case_id == case.id, Deadline.advocate_id == advocate.id)
                             .order_by(Deadline.due)).all()
    drafts = session.exec(select(Draft).where(Draft.case_id == case.id, Draft.advocate_id == advocate.id)
                          .order_by(Draft.id.desc())).all()
    return page(request, "cases/detail.html", advocate, status_code=status_code, case=case, client=client,
                hearings=hearings, deadlines=deadlines, drafts=drafts, today=today, error=error,
                message=message, form=form or {}, delivery=delivery, client_tg_link=tg_link)


def _delivery_from_query(session, advocate, case, sent: str) -> Delivery | None:
    """Rebuild the hearing's client Delivery after the redirect. The wa.me link is recomputed from stored
    data, so the query string can never inject a URL."""
    if sent == "telegram":
        return Delivery(channel="telegram", status="sent")
    if sent not in ("link", "fallback"):
        return None
    update = client_update_for(session, advocate, case)
    if update is None:
        return None
    client, text = update
    delivery = Notifier(None).send(client_recipient(client), text)
    if sent == "fallback":
        delivery.error = "telegram failed"
    return delivery


def _sent_param(delivery: Delivery | None) -> str:
    if delivery is None:
        return ""
    if delivery.status == "sent":
        return "&sent=telegram"
    return "&sent=fallback" if delivery.error else "&sent=link"


@router.get("/cases/{case_id}", response_class=HTMLResponse)
def case_detail(request: Request, case_id: int, msg: str = "", sent: str = "",
                advocate: Advocate = Depends(get_workspace), session: Session = Depends(get_session),
                today: date = Depends(get_today), settings: Settings = Depends(get_settings)):
    case = _owned(session, Case, case_id, advocate)
    return _case_page(request, session, advocate, case, today, message=MESSAGES.get(msg), settings=settings,
                      delivery=_delivery_from_query(session, advocate, case, sent))


@router.post("/cases/{case_id}/hearing")
def simulate_hearing(request: Request, case_id: int, next_date: str = Form(""), stage: str = Form(""),
                     outcome: str = Form(""), advocate: Advocate = Depends(get_workspace),
                     session: Session = Depends(get_session), today: date = Depends(get_today),
                     notifier: Notifier = Depends(get_notifier), settings: Settings = Depends(get_settings)):
    case = _owned(session, Case, case_id, advocate)
    form = {"next_date": next_date, "stage": stage, "outcome": outcome}
    try:
        nd = date.fromisoformat(next_date)
    except ValueError:
        nd = None
    if nd is None or nd <= today or not stage.strip() or not outcome.strip():
        return _case_page(request, session, advocate, case, today, status_code=400, form=form, settings=settings,
                          error=("Enter a next date after today, the stage and the outcome.",
                                 "आज के बाद की अगली तारीख, चरण और परिणाम भरें।"))
    _, delivery = record_hearing(session, advocate, case, hearing_date=today, stage=stage.strip(),
                                 outcome=outcome.strip(), next_date=nd, notifier=notifier)
    return RedirectResponse(f"/cases/{case.id}?msg=hearing{_sent_param(delivery)}", status_code=303)


@router.post("/cases/{case_id}/refresh")
def refresh(request: Request, case_id: int, advocate: Advocate = Depends(get_workspace),
            session: Session = Depends(get_session), source: CaseSource = Depends(get_case_source),
            today: date = Depends(get_today), notifier: Notifier = Depends(get_notifier),
            settings: Settings = Depends(get_settings)):
    case = _owned(session, Case, case_id, advocate)
    result = refresh_case(session, advocate, case, source, today, notifier=notifier)
    if result is None:
        return _case_page(request, session, advocate, case, today, message=MESSAGES["no_update"], settings=settings)
    return RedirectResponse(f"/cases/{case.id}?msg=updated{_sent_param(result[1])}", status_code=303)


@router.post("/cases/{case_id}/cnr")
def add_cnr(request: Request, case_id: int, cnr: str = Form(""), advocate: Advocate = Depends(get_workspace),
            session: Session = Depends(get_session), today: date = Depends(get_today),
            settings: Settings = Depends(get_settings)):
    case = _owned(session, Case, case_id, advocate)
    value = cnr.strip().upper()
    if not CNR_RE.match(value):
        return _case_page(request, session, advocate, case, today, status_code=400, form={"cnr": cnr}, settings=settings,
                          error=("A CNR is 16 letters and digits, e.g. RJUD010012342026.",
                                 "सीएनआर 16 अक्षर व अंक का होता है, जैसे RJUD010012342026।"))
    case.cnr = value
    session.add(case)
    session.commit()
    return RedirectResponse(f"/cases/{case.id}?msg=cnr", status_code=303)


def _client_page(request, advocate, client, cases, *, status_code=200, error=None, form=None):
    return page(request, "clients/edit.html", advocate, status_code=status_code, client=client, cases=cases,
                channels=CHANNELS, error=error,
                form=form or {"phone": client.phone or "", "preferred_channel": client.preferred_channel})


@router.get("/clients/{client_id}", response_class=HTMLResponse)
def client_form(request: Request, client_id: int, advocate: Advocate = Depends(get_workspace),
                session: Session = Depends(get_session)):
    client = _owned(session, Client, client_id, advocate)
    cases = session.exec(select(Case).where(Case.client_id == client.id, Case.advocate_id == advocate.id)).all()
    return _client_page(request, advocate, client, cases)


@router.post("/clients/{client_id}")
def client_save(request: Request, client_id: int, phone: str = Form(""), preferred_channel: str = Form(""),
                advocate: Advocate = Depends(get_workspace), session: Session = Depends(get_session)):
    client = _owned(session, Client, client_id, advocate)
    cases = session.exec(select(Case).where(Case.client_id == client.id, Case.advocate_id == advocate.id)).all()
    phone = phone.strip()
    if (phone and not PHONE_RE.match(phone)) or preferred_channel not in CHANNELS:
        return _client_page(request, advocate, client, cases, status_code=400,
                            form={"phone": phone, "preferred_channel": preferred_channel},
                            error=("Enter a valid mobile number (e.g. +91 98290 12345) and a channel.",
                                   "सही मोबाइल नंबर (जैसे +91 98290 12345) और माध्यम चुनें।"))
    client.phone, client.preferred_channel = phone or None, preferred_channel
    session.add(client)
    session.commit()
    return RedirectResponse(f"/cases/{cases[0].id}" if cases else "/", status_code=303)
