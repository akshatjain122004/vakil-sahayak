from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.engine import Engine

from app import db
from app.config import Settings, get_settings
from app.workspace import apply_cookie, router as workspace_router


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

    @app.middleware("http")
    async def workspace_cookie(request, call_next):
        response = await call_next(request)
        apply_cookie(request, response, settings)
        return response

    from app.routes import pages
    app.include_router(workspace_router)
    app.include_router(pages.router)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    return app


app = create_app()
