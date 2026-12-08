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
    import app.models  # noqa: F401  (register tables, once they exist)
    eng = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    SQLModel.metadata.create_all(eng)
    return eng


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
