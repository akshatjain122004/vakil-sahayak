from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.engine import Engine

from app import db
from app.config import Settings, get_settings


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

    @app.get("/healthz")
    def healthz() -> dict:
        return {"ok": True}

    return app


app = create_app()
