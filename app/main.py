import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from sqlalchemy.engine import Engine

from app import db
from app.config import Settings, get_settings
from app.workspace import apply_cookie, router as workspace_router


class RedactLoginPaths(logging.Filter):
    """Access-log lines show '/w/…' instead of a sign-in code (codes expire, but logs needn't hold them)."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and args[2].startswith("/w/"):
            record.args = (*args[:2], "/w/…", *args[3:])
        return True


def _redact_access_log() -> None:
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RedactLoginPaths) for f in access.filters):
        access.addFilter(RedactLoginPaths())


def create_app(settings: Settings | None = None, engine: Engine | None = None) -> FastAPI:
    settings = settings or get_settings()
    if engine is not None:
        db.set_engine(engine)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        db.init_db()
        yield

    app = FastAPI(title="Vakil Sahayak", lifespan=lifespan)
    app.state.settings = settings

    _redact_access_log()
    from app.limits import RateLimiter, rate_limit_middleware, upload_limit_middleware
    app.state.rate_limiter = RateLimiter(per_minute=30)
    app.middleware("http")(rate_limit_middleware(app.state.rate_limiter))
    app.middleware("http")(upload_limit_middleware())
    app.state.workspace_limiter = RateLimiter(per_minute=settings.ws_new_per_hour, window=3600)

    from fastapi.responses import HTMLResponse
    from app.limits import TOO_MANY_WORKSPACES_HTML, TooManyWorkspaces

    @app.exception_handler(TooManyWorkspaces)
    async def too_many_workspaces(_request, _exc):
        return HTMLResponse(TOO_MANY_WORKSPACES_HTML, status_code=429)

    @app.middleware("http")
    async def workspace_cookie(request, call_next):
        response = await call_next(request)
        apply_cookie(request, response, settings)
        return response

    from app.routes import bns, cases, drafts, jobs, pages, sections, telegram
    app.mount("/static", StaticFiles(directory=Path(__file__).resolve().parent / "static"), name="static")
    app.include_router(workspace_router)
    app.include_router(pages.router)
    app.include_router(drafts.router)
    app.include_router(cases.router)
    app.include_router(bns.router)
    app.include_router(sections.router)
    app.include_router(telegram.router)
    app.include_router(jobs.router)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    return app


app = create_app()
