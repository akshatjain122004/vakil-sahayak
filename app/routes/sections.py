"""Section finder pages: describe a problem → up to 5 BNS / NI 138 sections with exact bare text, explain on demand.

Every answer is stored in FinderQuery, so reloading or a second "Explain fit" click never pays again. Only refs in
the query's own shortlist can be explained. The story is never logged.
"""
import json
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlmodel import Session, update

from app import clock
from app.config import Settings, get_settings
from app.db import get_session
from app.deps import get_explainer, get_shortlister, get_today
from app.drafting.llm import LLMUnavailable
from app.limits import LIMIT_MESSAGE, QuotaExceeded, consume_quota, refund_quota
from app.models import Advocate, FinderQuery
from app.routes.drafts import LLM_DOWN
from app.sections import corpus
from app.sections.evaluate import load_eval
from app.sections.finder import FitExplanation, ShortlistResult
from app.templating import page
from app.workspace import get_workspace

router = APIRouter(prefix="/sections")
MAX_STORY = 4000
EMPTY = ("Please describe the problem first.", "कृपया पहले समस्या लिखें या बोलें।")
TOO_LONG = ("Please shorten the description to 4,000 characters.", "कृपया विवरण 4,000 अक्षरों तक छोटा करें।")
IN_PROGRESS = ("This explanation is being prepared. Reload the page in a moment.",
               "यह व्याख्या तैयार हो रही है। थोड़ी देर में पेज फिर से खोलें।")
PENDING = "_pending"            # key in explanations_json: {ref: claimed-at ISO time} for calls still running
CLAIM_TTL = timedelta(minutes=2)  # a claim older than this was left by a crashed request


def _query_or_404(session: Session, advocate: Advocate, query_id: int) -> FinderQuery:
    q = session.get(FinderQuery, query_id)
    if q is None or q.advocate_id != advocate.id:
        raise HTTPException(404, "Not found")
    return q


def _new_page(request, advocate, *, transcript="", error=None, status_code=200):
    return page(request, "sections/new.html", advocate, status_code=status_code, transcript=transcript, error=error,
                accuracy=load_eval(), record_hint=False)   # these errors are not about the recording


def _rows(q: FinderQuery, result: ShortlistResult) -> list[dict]:
    done = json.loads(q.explanations_json)
    return [{"n": n, "c": c, "section": corpus.get(c.ref),
             "explanation": FitExplanation.model_validate_json(done[c.ref]) if c.ref in done else None}
            for n, c in enumerate(result.candidates)]


@router.get("", response_class=HTMLResponse)
def new(request: Request, advocate: Advocate = Depends(get_workspace)):
    return _new_page(request, advocate)


@router.post("")
def find(request: Request, transcript: str = Form(""), advocate: Advocate = Depends(get_workspace),
         session: Session = Depends(get_session), shortlister=Depends(get_shortlister),
         today: date = Depends(get_today), settings: Settings = Depends(get_settings)):
    story = transcript.strip()
    if not story:
        return _new_page(request, advocate, error=EMPTY, status_code=422)
    if len(story) > MAX_STORY:
        return _new_page(request, advocate, transcript=transcript, error=TOO_LONG, status_code=422)
    try:
        consume_quota(session, advocate.id, "llm", today, settings)
    except QuotaExceeded:
        return _new_page(request, advocate, transcript=transcript, error=LIMIT_MESSAGE, status_code=429)
    try:
        result = shortlister.shortlist(story, advocate.language)
    except LLMUnavailable:
        refund_quota(session, advocate.id, "llm", today)
        return _new_page(request, advocate, transcript=transcript, error=LLM_DOWN, status_code=503)
    q = FinderQuery(advocate_id=advocate.id, language=advocate.language, story=story,
                    shortlist_json=result.to_json())
    session.add(q)
    session.commit()
    return RedirectResponse(f"/sections/{q.id}", status_code=303)


@router.get("/{query_id}", response_class=HTMLResponse)
def show(request: Request, query_id: int, advocate: Advocate = Depends(get_workspace),
         session: Session = Depends(get_session)):
    q = _query_or_404(session, advocate, query_id)
    result = ShortlistResult.from_json(q.shortlist_json)
    return page(request, "sections/result.html", advocate, q=q, result=result, rows=_rows(q, result),
                accuracy=load_eval())


@router.post("/{query_id}/explain", response_class=HTMLResponse)
def explain(request: Request, query_id: int, ref: str = Form(""), advocate: Advocate = Depends(get_workspace),
            session: Session = Depends(get_session), explainer=Depends(get_explainer),
            today: date = Depends(get_today), settings: Settings = Depends(get_settings)):
    q = _query_or_404(session, advocate, query_id)
    refs = [c.ref for c in ShortlistResult.from_json(q.shortlist_json).candidates]
    if ref not in refs:
        raise HTTPException(404, "Not in this query's suggestions")
    n = refs.index(ref)
    htmx = request.headers.get("HX-Request") == "true"
    error, explanation = None, None
    state = _claim(session, q, ref)
    if isinstance(state, FitExplanation):
        explanation = state
    elif state is None:
        error = IN_PROGRESS   # the same row's call is still running (e.g. a no-JS double click): never charge twice
    else:
        try:
            consume_quota(session, advocate.id, "llm", today, settings)
            try:
                explanation = explainer.explain(q.story, ref, q.language)
            except LLMUnavailable:
                refund_quota(session, advocate.id, "llm", today)
                raise
        except QuotaExceeded:
            error = LIMIT_MESSAGE
        except LLMUnavailable:
            error = LLM_DOWN
        _settle(session, q, ref, explanation)
    if htmx:   # always 200: htmx 2 does not swap 4xx/5xx responses, so an error message would never show
        return page(request, "sections/_explain.html", advocate, explanation=explanation, error=error, n=n, q=q,
                    ref=ref)
    if error is not None:
        result = ShortlistResult.from_json(q.shortlist_json)
        status = {LIMIT_MESSAGE: 429, LLM_DOWN: 503}.get(error, 200)
        return page(request, "sections/result.html", advocate, status_code=status,
                    q=q, result=result, rows=_rows(q, result), error=error, accuracy=load_eval())
    return RedirectResponse(f"/sections/{q.id}#fit-{n}", status_code=303)


def _swap(session: Session, q: FinderQuery, old: str, new: dict) -> bool:
    """Write explanations_json only if nobody changed it since we read `old` (compare-and-set, atomic in SQL)."""
    res = session.exec(update(FinderQuery).where(FinderQuery.id == q.id, FinderQuery.explanations_json == old)
                       .values(explanations_json=json.dumps(new, ensure_ascii=False)))
    session.commit()
    return res.rowcount == 1


def _claim(session: Session, q: FinderQuery, ref: str):
    """The stored explanation if there is one; None if another request is explaining `ref` right now;
    otherwise mark `ref` as in flight and return True (the caller may now charge and call the LLM)."""
    while True:
        session.refresh(q)
        old = q.explanations_json
        done = json.loads(old)
        if ref in done:
            return FitExplanation.model_validate_json(done[ref])
        pending = done.get(PENDING, {})
        if ref in pending and clock.utcnow() - datetime.fromisoformat(pending[ref]) < CLAIM_TTL:
            return None
        done[PENDING] = pending | {ref: clock.utcnow().isoformat()}
        if _swap(session, q, old, done):
            return True


def _settle(session: Session, q: FinderQuery, ref: str, explanation: FitExplanation | None) -> None:
    """Drop the in-flight mark and store the explanation, merged into whatever other rows stored meanwhile."""
    while True:
        session.refresh(q)
        old = q.explanations_json
        done = json.loads(old)
        pending = done.pop(PENDING, {})
        pending.pop(ref, None)
        if pending:
            done[PENDING] = pending
        if explanation is not None:
            done[ref] = explanation.model_dump_json()
        if _swap(session, q, old, done):
            session.refresh(q)
            return
