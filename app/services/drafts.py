"""Draft lifecycle: extract → confirm (validate, narrate, attach to a matter, save deadlines) → render.

Statutory dates come only from app.deadlines; the LLM writes only the declared narrative slots.
"""
import json
import re
from datetime import UTC, date

from pydantic import BaseModel, ValidationError
from sqlmodel import Session, delete, select

from app.clock import IST
from app.deadlines.s138 import S138Timeline, compute_s138_timeline
from app.config import get_settings
from app.drafting.doctypes import DOC_TYPES, FIELD_LABELS, FactIssue, validate_facts
from app.drafting.render import render_docx, render_draft_text
from app.models import Advocate, Case, Client, Deadline, Draft

LANGS = ("hi", "en")

# Who the matter is "against", for the pre-litigation case title.
_OPPONENT_FIELD = {"s138_notice": "drawer_name", "legal_notice": "recipient_name"}


class DraftNotFound(Exception):
    pass


def facts_of(draft: Draft) -> BaseModel:
    return DOC_TYPES[draft.doc_type].facts_model.model_validate_json(draft.facts_json)


def narratives_of(draft: Draft) -> dict[str, dict[str, str]]:
    return json.loads(draft.narratives_json or "{}")


def draft_day(draft: Draft) -> date:
    """The draft's date in IST: the notice date in the document and the dispatch date of the timeline."""
    created = draft.created_at
    if created.tzinfo is None:  # SQLite hands timestamps back naive; they were stored as UTC
        created = created.replace(tzinfo=UTC)
    return created.astimezone(IST).date()


def load_case(session: Session, advocate: Advocate, case_id: int) -> Case:
    case = session.exec(select(Case).where(Case.id == case_id, Case.advocate_id == advocate.id)).first()
    if case is None:
        raise DraftNotFound(f"case {case_id}")
    return case


def load_draft(session: Session, advocate: Advocate, draft_id: int) -> Draft:
    draft = session.exec(select(Draft).where(Draft.id == draft_id, Draft.advocate_id == advocate.id)).first()
    if draft is None:
        raise DraftNotFound(f"draft {draft_id}")
    return draft


def create_draft(session: Session, advocate: Advocate, *, doc_type: str, language: str, transcript: str,
                 case_id: int | None, extractor, today: date) -> Draft:
    if case_id is not None:
        load_case(session, advocate, case_id)
    facts = extractor.extract(doc_type, transcript, today)
    if not getattr(facts, "advocate_name", None):
        facts.advocate_name = advocate.name
    draft = Draft(advocate_id=advocate.id, case_id=case_id, doc_type=doc_type, language=language,
                  transcript=transcript, facts_json=facts.model_dump_json(), status="pending")
    session.add(draft)
    session.commit()
    session.refresh(draft)
    return draft


def _clean(model: type[BaseModel], name: str, raw: str) -> str | None:
    value = (raw or "").strip()
    if not value:
        return None
    annotation = str(model.model_fields[name].annotation)
    if "int" in annotation:
        value = re.sub(r"[₹,\s]|/-$|rs\.?", "", value, flags=re.IGNORECASE)
    return value


def parse_form(doc_type: str, form: dict[str, str]) -> tuple[BaseModel, list[FactIssue]]:
    """Form strings → facts model. Values that don't parse become None plus an "invalid" issue."""
    model = DOC_TYPES[doc_type].facts_model
    data = {name: _clean(model, name, form.get(name, "")) for name in model.model_fields}
    issues: list[FactIssue] = []
    try:
        return model.model_validate(data), issues
    except ValidationError as e:
        bad = {str(err["loc"][0]) for err in e.errors() if err["loc"]}
    for name in sorted(bad):
        data[name] = None
        en, hi = FIELD_LABELS.get(name, (name, name))
        issues.append(FactIssue(name, "invalid", f"{en}: please enter a valid value",
                                f"{hi}: कृपया सही मान भरें"))
    return model.model_validate(data), issues


def _pre_litigation_case(session: Session, advocate: Advocate, draft: Draft, facts: BaseModel) -> Case:
    dt = DOC_TYPES[draft.doc_type]
    client_name = getattr(facts, dt.client_name_field)
    phone = (getattr(facts, "client_phone", None) or "").strip() or None
    client = Client(advocate_id=advocate.id, name=client_name, phone=phone)
    session.add(client)
    session.flush()
    if draft.doc_type in _OPPONENT_FIELD:
        title = f"{client_name} vs {getattr(facts, _OPPONENT_FIELD[draft.doc_type])} (pre-litigation)"
    elif draft.doc_type == "bail_application":
        title = f"State vs {client_name} (bail)"
    else:
        title = f"{client_name} — {dt.label_en} (pre-litigation)"
    case = Case(advocate_id=advocate.id, client_id=client.id, title=title, case_type=dt.label_en,
                stage="pre-litigation")
    session.add(case)
    session.flush()
    return case


def confirm_draft(session: Session, advocate: Advocate, draft: Draft, form: dict[str, str], writer,
                  today: date, charge=None) -> list[FactIssue]:
    """Validate the form; if complete, write the narrative and save. `charge()` runs just before the LLM call
    (the spend-cap check) and may raise to stop it."""
    facts, issues = parse_form(draft.doc_type, form)
    issues += [i for i in validate_facts(draft.doc_type, facts, today) if i.field not in {x.field for x in issues}]
    if not issues and charge is not None:
        charge()  # before touching the draft: if it raises, the draft keeps its facts and narratives together
    draft.facts_json = facts.model_dump_json()
    if issues:
        session.add(draft)
        session.commit()
        return issues

    # Facts changed (or first confirm): narratives for every language are stale.
    draft.narratives_json = json.dumps({draft.language: writer.write(draft.doc_type, draft.language, facts)},
                                       ensure_ascii=False)
    if draft.case_id is None:
        draft.case_id = _pre_litigation_case(session, advocate, draft, facts).id
    else:
        case = load_case(session, advocate, draft.case_id)
        client = session.get(Client, case.client_id)
        phone = (getattr(facts, "client_phone", None) or "").strip()
        if client and phone and not client.phone:
            client.phone = phone
            session.add(client)

    session.exec(delete(Deadline).where(Deadline.draft_id == draft.id, Deadline.advocate_id == advocate.id))
    draft.status = "confirmed"
    timeline = draft_timeline(draft, today)
    for it in timeline.items if timeline else []:
        session.add(Deadline(advocate_id=advocate.id, case_id=draft.case_id, draft_id=draft.id, key=it.key,
                             label_en=it.label_en, label_hi=it.label_hi, due=it.due,
                             filing_allowed_on=it.filing_allowed_on, estimated=it.estimated))
    session.add(draft)
    session.commit()
    session.refresh(draft)
    return []


def narratives_for(session: Session, draft: Draft, lang: str, writer) -> dict[str, str]:
    """Narratives in `lang`, written once by the LLM and cached on the draft."""
    cached = narratives_of(draft)
    stale = lang == "hi" and "_facts" not in cached.get("hi", {})  # cached before Devanagari facts existed
    if lang not in cached or stale:
        cached[lang] = writer.write(draft.doc_type, lang, facts_of(draft))
        draft.narratives_json = json.dumps(cached, ensure_ascii=False)
        session.add(draft)
        session.commit()
        session.refresh(draft)
    return cached[lang]


def draft_text(session: Session, draft: Draft, lang: str, writer) -> str:
    written = narratives_for(session, draft, lang, writer)
    # Hindi drafts show names and addresses in Devanagari; stored facts (and case titles) stay as typed.
    facts = facts_of(draft).model_copy(update={k: v for k, v in written.get("_facts", {}).items() if v})
    narratives = {k: v for k, v in written.items() if not k.startswith("_")}
    return render_draft_text(draft.doc_type, lang, facts, narratives, draft_day(draft))


def draft_docx(session: Session, draft: Draft, lang: str, writer) -> bytes:
    return render_docx(draft_text(session, draft, lang, writer), lang)


def draft_timeline(draft: Draft, today: date, transit_days: int | None = None) -> S138Timeline | None:
    """The s138 timeline; delivery is estimated as dispatch + transit_days (default: ASSUMED_TRANSIT_DAYS)."""
    if not DOC_TYPES[draft.doc_type].has_s138_timeline or draft.status != "confirmed":
        return None
    if transit_days is None:
        transit_days = get_settings().assumed_transit_days
    f = facts_of(draft)
    return compute_s138_timeline(cheque_date=f.cheque_date, presentation_date=f.presentation_date,
                                 memo_date=f.memo_date, dispatch_date=draft_day(draft), delivery_date=None,
                                 transit_days=transit_days, today=today)
