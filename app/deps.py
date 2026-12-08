"""Overridable dependencies for external services (fakes are injected in tests)."""
from functools import lru_cache

from app.cases.source import CaseSource, MockCaseSource


@lru_cache
def _case_source() -> MockCaseSource:
    return MockCaseSource()


def get_case_source() -> CaseSource:
    return _case_source()
