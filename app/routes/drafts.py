from typing import get_args

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlmodel import Session, select
from starlette.concurrency import run_in_threadpool

from app.clock import today_ist
from app.config import Settings, get_settings
from app.db import get_session
from app.deadlines.ics import timeline_to_ics
from app.deps import get_extractor, get_narrative_writer, get_transcriber
from app.drafting.doctypes import DOC_TYPES, FIELD_LABELS, validate_facts
from app.drafting.llm import LLMUnavailable
from app.drafting.render import REVIEW_LABEL_EN, REVIEW_LABEL_HI, _TEMPLATES
from app.models import Advocate, Case
from app.services import drafts as svc
from app.stt.audio import AudioTooLong
from app.stt.sarvam import TranscriptionFailed
from app.templating import templates
from app.workspace import get_workspace

router = APIRouter(prefix="/drafts")
MAX_UPLOAD_BYTES = 10 * 1024 * 1024
LLM_DOWN = ("The drafting service is unavailable right now. Please try again in a minute.",
            "ड्राफ्टिंग सेवा अभी उपलब्ध नहीं है। कृपया एक मिनट बाद पुनः प्रयास करें।")


def available_doc_types() -> list:
    """Doc types whose templates exist in both languages."""
    return [dt for dt in DOC_TYPES.values()
            if all((_TEMPLATES / dt.key / f"{lang}.txt.j2").exists() for lang in svc.LANGS)]


def _page(request: Request, name: str, advocate: Advocate, status_code: int = 200, **ctx) -> HTMLResponse:
    return templates.TemplateResponse(request, name, {"ui_lang": advocate.language, "advocate": advocate,
                                                      "label_en": REVIEW_LABEL_EN, "label_hi": REVIEW_LABEL_HI,
                                                      **ctx}, status_code=status_code)


def _draft_or_404(session: Session, advocate: Advocate, draft_id: int):
    try:
        return svc.load_draft(session, advocate, draft_id)
    except svc.DraftNotFound:
        raise HTTPException(404, "Draft not found") from None


def _new_page(request, session, advocate, *, error=None, transcript="", doc_type="s138_notice",
              language=None, case_id=None, status_code=200):
    cases = session.exec(select(Case).where(Case.advocate_id == advocate.id).order_by(Case.title)).all()
    return _page(request, "drafts/new.html", advocate, status_code=status_code, doc_types=available_doc_types(),
                 cases=cases, error=error, transcript=transcript, doc_type=doc_type,
                 language=language or advocate.language, case_id=case_id)


@router.get("/new", response_class=HTMLResponse)
def new_draft(request: Request, case_id: int | None = None, advocate: Advocate = Depends(get_workspace),
              session: Session = Depends(get_session)):
    if case_id is not None:
        try:
            svc.load_case(session, advocate, case_id)
        except svc.DraftNotFound:
            raise HTTPException(404, "Case not found") from None
    return _new_page(request, session, advocate, case_id=case_id)


@router.post("/transcribe", response_class=HTMLResponse)
def transcribe(request: Request, audio: UploadFile = File(...), typed: str = Form(""),
               advocate: Advocate = Depends(get_workspace), transcriber=Depends(get_transcriber),
               settings: Settings = Depends(get_settings)):
    error, text = None, typed
    data = audio.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        error = ("The recording is too large.", "रिकॉर्डिंग बहुत बड़ी है।")
    else:
        try:
            heard = transcriber.transcribe(data, max_seconds=settings.max_audio_seconds)
            text = f"{typed.strip()}\n{heard}".strip() if typed.strip() else heard
        except AudioTooLong as e:
            error = (f"The recording is {e.seconds:.0f} s; the limit is {e.limit} s. Please record a shorter clip.",
                     f"रिकॉर्डिंग {e.seconds:.0f} सेकंड की है; सीमा {e.limit} सेकंड है। कृपया छोटी रिकॉर्डिंग करें।")
        except TranscriptionFailed:
            error = ("Could not transcribe the recording.", "रिकॉर्डिंग को लिखित रूप में नहीं बदला जा सका।")
    return _page(request, "drafts/_transcript.html", advocate, transcript=text, error=error)


@router.post("")
def create(request: Request, doc_type: str = Form(...), language: str = Form(...), transcript: str = Form(""),
           case_id: str = Form(""), advocate: Advocate = Depends(get_workspace),
           session: Session = Depends(get_session), extractor=Depends(get_extractor)):
    if doc_type not in {dt.key for dt in available_doc_types()} or language not in svc.LANGS:
        raise HTTPException(422, "Unknown document type or language")
    cid = int(case_id) if case_id.strip().isdigit() else None
    if not transcript.strip():
        return _new_page(request, session, advocate, status_code=422, doc_type=doc_type, language=language,
                         case_id=cid, error=("Please record or type the facts first.",
                                             "कृपया पहले तथ्य बोलें या टाइप करें।"))
    try:
        draft = svc.create_draft(session, advocate, doc_type=doc_type, language=language, transcript=transcript,
                                 case_id=cid, extractor=extractor, today=today_ist())
    except svc.DraftNotFound:
        raise HTTPException(404, "Case not found") from None
    except LLMUnavailable:
        return _new_page(request, session, advocate, status_code=503, error=LLM_DOWN, transcript=transcript,
                         doc_type=doc_type, language=language, case_id=cid)
    return RedirectResponse(f"/drafts/{draft.id}/confirm", status_code=303)


def _field_rows(draft, values: dict[str, str], issues) -> list[dict]:
    model = DOC_TYPES[draft.doc_type].facts_model
    required = set(DOC_TYPES[draft.doc_type].required)
    by_field = {}
    for i in issues:
        by_field.setdefault(i.field, []).append(i)
    rows = []
    for name, info in model.model_fields.items():
        ann = str(info.annotation)
        kind = ("date" if "datetime.date" in ann else "choice" if "Literal" in ann
                else "number" if "int" in ann else "long" if name.endswith(("_raw", "_description", "_basis"))
                else "text")
        en, hi = FIELD_LABELS.get(name, (name, name))
        rows.append({"name": name, "en": en, "hi": hi, "kind": kind, "value": values.get(name, ""),
                     "required": name in required, "issues": by_field.get(name, []),
                     "choices": list(get_args(get_args(info.annotation)[0])) if kind == "choice" else []})
    return rows


def _confirm_page(request, advocate, draft, values, issues, status_code=200, error=None):
    dt = DOC_TYPES[draft.doc_type]
    return _page(request, "drafts/confirm.html", advocate, status_code=status_code, draft=draft, dt=dt,
                 rows=_field_rows(draft, values, issues), issues=issues, error=error)


@router.get("/{draft_id}/confirm", response_class=HTMLResponse)
def confirm_form(request: Request, draft_id: int, advocate: Advocate = Depends(get_workspace),
                 session: Session = Depends(get_session)):
    draft = _draft_or_404(session, advocate, draft_id)
    facts = svc.facts_of(draft)
    values = {k: "" if v is None else str(v) for k, v in facts.model_dump().items()}
    issues = [i for i in validate_facts(draft.doc_type, facts, today_ist()) if i.code == "missing"]
    return _confirm_page(request, advocate, draft, values, issues)


@router.post("/{draft_id}/confirm", response_class=HTMLResponse)
async def confirm_submit(request: Request, draft_id: int, advocate: Advocate = Depends(get_workspace),
                         session: Session = Depends(get_session), writer=Depends(get_narrative_writer)):
    draft = _draft_or_404(session, advocate, draft_id)
    form = {k: v for k, v in (await request.form()).items() if isinstance(v, str)}
    try:
        issues = await run_in_threadpool(svc.confirm_draft, session, advocate, draft, form, writer, today_ist())
    except LLMUnavailable:
        return _confirm_page(request, advocate, draft, form, [], status_code=503, error=LLM_DOWN)
    if issues:
        return _confirm_page(request, advocate, draft, form, issues)
    return RedirectResponse(f"/drafts/{draft.id}", status_code=303)


@router.get("/{draft_id}", response_class=HTMLResponse)
def result(request: Request, draft_id: int, advocate: Advocate = Depends(get_workspace),
           session: Session = Depends(get_session), writer=Depends(get_narrative_writer)):
    draft = _draft_or_404(session, advocate, draft_id)
    if draft.status != "confirmed":
        return RedirectResponse(f"/drafts/{draft.id}/confirm", status_code=303)
    try:
        text = svc.draft_text(session, draft, draft.language, writer)
    except LLMUnavailable:
        return _confirm_page(request, advocate, draft, {}, [], status_code=503, error=LLM_DOWN)
    case = session.get(Case, draft.case_id) if draft.case_id else None
    other = "en" if draft.language == "hi" else "hi"
    return _page(request, "drafts/result.html", advocate, draft=draft, dt=DOC_TYPES[draft.doc_type],
                 text=text, timeline=svc.draft_timeline(draft, today_ist()), case=case, other=other)


@router.get("/{draft_id}/docx")
def download_docx(draft_id: int, lang: str = Query(..., pattern="^(hi|en)$"),
                  advocate: Advocate = Depends(get_workspace), session: Session = Depends(get_session),
                  writer=Depends(get_narrative_writer)):
    draft = _draft_or_404(session, advocate, draft_id)
    if draft.status != "confirmed":
        return RedirectResponse(f"/drafts/{draft.id}/confirm", status_code=303)
    try:
        data = svc.draft_docx(session, draft, lang, writer)
    except LLMUnavailable:
        raise HTTPException(503, LLM_DOWN[0]) from None
    return Response(data, media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    headers={"Content-Disposition": f'attachment; filename="{draft.doc_type}_{draft.id}_{lang}.docx"'})


@router.get("/{draft_id}/ics")
def download_ics(draft_id: int, advocate: Advocate = Depends(get_workspace),
                 session: Session = Depends(get_session)):
    draft = _draft_or_404(session, advocate, draft_id)
    timeline = svc.draft_timeline(draft, today_ist())
    if timeline is None:
        raise HTTPException(404, "No timeline for this draft")
    case = session.get(Case, draft.case_id) if draft.case_id else None
    title = case.title if case else f"Draft {draft.id}"
    return Response(timeline_to_ics(title, timeline.items), media_type="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="s138_deadlines_{draft.id}.ics"'})
