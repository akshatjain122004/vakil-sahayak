"""Kinds of case. Each kind has one fixed colour on every screen (--kind-<key> in app.css), like the coloured
covers of court files."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Kind:
    key: str
    en: str
    hi: str


CIVIL = Kind("civil", "Civil", "दीवानी")
CHEQUE = Kind("cheque", "Cheque bounce", "चेक बाउंस")
BAIL = Kind("bail", "Bail", "ज़मानत")
FAMILY = Kind("family", "Family", "पारिवारिक")
ACCIDENT = Kind("accident", "Accident claim", "दुर्घटना दावा")
OTHER = Kind("other", "Other", "अन्य")

_WORDS = [("138", CHEQUE), ("cheque", CHEQUE), ("bail", BAIL), ("maintenance", FAMILY), ("mact", ACCIDENT),
          ("civil", CIVIL), ("rent", CIVIL)]


def kind_of(case_type: str) -> Kind:
    text = (case_type or "").lower()
    return next((kind for word, kind in _WORDS if word in text), OTHER)
