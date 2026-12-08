from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlmodel import Session, select

from app.db import get_session
from app.models import Advocate, Case
from app.workspace import get_workspace

router = APIRouter()


@router.get("/", response_class=HTMLResponse)
def home(advocate: Advocate = Depends(get_workspace), session: Session = Depends(get_session)):
    n = len(session.exec(select(Case).where(Case.advocate_id == advocate.id)).all())
    return f"<h1>Vakil Sahayak</h1><p>{n} cases</p>"  # replaced in Task 11
