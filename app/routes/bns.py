from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse

from app.bns.mapper import lookup_ipc, source
from app.models import Advocate
from app.templating import page
from app.workspace import get_workspace

router = APIRouter()


@router.get("/bns", response_class=HTMLResponse)
def bns(request: Request, q: str = "", advocate: Advocate = Depends(get_workspace)):
    q = q.strip()[:40]
    return page(request, "bns.html", advocate, q=q, result=lookup_ipc(q) if q else None, source=source())
