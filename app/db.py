from collections.abc import Iterator

from sqlalchemy.engine import Engine
from sqlmodel import Session, SQLModel, create_engine

from app.config import get_settings

_engine: Engine | None = None


def normalize_db_url(url: str) -> str:
    """Neon and Render hand out postgres:// or postgresql:// URLs; SQLAlchemy needs the psycopg driver named."""
    url = url.strip()
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def make_engine(url: str) -> Engine:
    url = normalize_db_url(url)
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    # Timestamps are stored without a zone and read back as UTC: Neon sessions default to UTC (checked live;
    # the pooled endpoint rejects an `options=-c timezone=…` startup parameter).
    return create_engine(url, pool_pre_ping=True, pool_size=3, max_overflow=2)


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        _engine = make_engine(get_settings().database_url)
    return _engine


def set_engine(engine: Engine) -> None:
    global _engine
    _engine = engine


def init_db(engine: Engine | None = None) -> None:
    import app.models  # noqa: F401

    SQLModel.metadata.create_all(engine or get_engine())


def get_session() -> Iterator[Session]:
    with Session(get_engine()) as session:
        yield session
