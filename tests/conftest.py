import os

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, SQLModel, create_engine
from sqlmodel.pool import StaticPool

from app.config import Settings, get_settings
from app.db import get_session


def _test_settings() -> Settings:
    return Settings(
        _env_file=None,
        database_url="sqlite://",
        secret_key="test-secret",
        jobs_secret="jobs-secret",
        telegram_webhook_secret="tg-secret",
        telegram_bot_username="test_bot",
        public_base_url="http://testserver",
    )


@pytest.fixture
def settings() -> Settings:
    return _test_settings()


@pytest.fixture
def engine():
    """In-memory SQLite, or a real Postgres when TEST_DATABASE_URL is set (its tables are dropped after
    each test, so never point it at a database with data you want to keep)."""
    import app.models  # noqa: F401  (register tables)
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        from app.db import make_engine
        eng = make_engine(url)
        SQLModel.metadata.drop_all(eng)
        SQLModel.metadata.create_all(eng)
        yield eng
        SQLModel.metadata.drop_all(eng)
        eng.dispose()
        return
    eng = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(eng)
    yield eng


@pytest.fixture
def session(engine):
    with Session(engine) as s:
        yield s


@pytest.fixture
def client(engine, settings):
    from app.main import create_app

    app = create_app(settings=settings, engine=engine)

    def _session():
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = _session
    app.dependency_overrides[get_settings] = lambda: settings
    with TestClient(app) as c:
        yield c
