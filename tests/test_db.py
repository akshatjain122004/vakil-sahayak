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
