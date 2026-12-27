import pytest

from app.cases.kinds import kind_of


@pytest.mark.parametrize("case_type, key", [
    ("Civil Suit", "civil"), ("Rent Dispute", "civil"), ("NI Act 138 Complaint", "cheque"),
    ("Section 138 cheque-bounce notice", "cheque"), ("Bail Application", "bail"),
    ("Maintenance (BNSS 144)", "family"), ("MACT Claim", "accident"), ("Affidavit", "other"), ("", "other"),
])
def test_kind_of(case_type, key):
    assert kind_of(case_type).key == key


def test_every_seeded_case_type_has_a_colour():
    from app.cases.source import _TYPES
    assert all(kind_of(t).key != "other" for t, _ in _TYPES)
