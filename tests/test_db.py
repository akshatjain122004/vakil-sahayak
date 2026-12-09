import pytest

from app.db import normalize_db_url


@pytest.mark.parametrize("raw,expected", [
    ("postgresql://u:p@h/db?sslmode=require", "postgresql+psycopg://u:p@h/db?sslmode=require"),
    ("postgres://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
    ("postgresql+psycopg://u:p@h/db", "postgresql+psycopg://u:p@h/db"),
    ("sqlite:///./dev.db", "sqlite:///./dev.db"),
    ("  postgresql://u:p@h/db\n", "postgresql+psycopg://u:p@h/db"),
])
def test_normalize_db_url(raw, expected):
    assert normalize_db_url(raw) == expected


def test_telegram_chat_ids_are_64_bit():
    """Telegram ids exceed 32 bits; Postgres `integer` rejects them (SQLite doesn't, so check the type)."""
    from sqlalchemy import BigInteger

    from app.models import Advocate, Client
    for model in (Advocate, Client):
        assert isinstance(model.__table__.c.telegram_chat_id.type, BigInteger)
