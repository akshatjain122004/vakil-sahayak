"""Case data source. MockCaseSource stands in for eCourts (no official API) in this build."""
import random
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Protocol

from app.models import Advocate, Case, Client


@dataclass
class CaseUpdate:
    hearing_date: date
    stage: str
    outcome: str
    next_date: date


class CaseSource(Protocol):
    def seed(self, advocate: Advocate, today: date) -> list[tuple[Client, Case]]: ...
    def fetch_update(self, case: Case, today: date) -> CaseUpdate | None: ...


# Fictional people only.
_SURNAMES = ["Sharma", "Verma", "Jain", "Mehta", "Rathore", "Chouhan", "Bhatt", "Paliwal", "Joshi",
             "Agarwal", "Meena", "Dave", "Sisodia", "Purohit", "Kothari", "Shekhawat", "Vyas", "Mali"]
_FIRST = ["Ramesh", "Sunita", "Mahesh", "Kailash", "Geeta", "Prakash", "Rekha", "Dinesh", "Kamla",
          "Bhagwati", "Mohan", "Lalit", "Pushpa", "Naresh", "Shanti"]
_TYPES = [
    ("Civil Suit", ["appearance", "framing of issues", "evidence", "arguments"]),
    ("NI Act 138 Complaint", ["appearance", "evidence", "statement of accused", "arguments"]),
    ("Bail Application", ["reply awaited", "arguments", "orders"]),
    ("Maintenance (BNSS 144)", ["appearance", "evidence", "arguments"]),
    ("MACT Claim", ["evidence", "arguments", "orders"]),
    ("Rent Dispute", ["appearance", "evidence", "arguments"]),
]
_OUTCOMES = ["Adjourned at request of opposite party", "Witness examined in part", "Arguments heard in part",
             "Reply filed, matter adjourned", "Presiding officer on leave", "Evidence closed"]


def _skip_sunday(d: date, step: int = 1) -> date:
    while d.weekday() == 6:
        d += timedelta(days=step)
    return d


class MockCaseSource:
    def __init__(self, rng_seed: int | None = None):
        self.rng = random.Random(rng_seed)

    def seed(self, advocate: Advocate, today: date) -> list[tuple[Client, Case]]:
        r = self.rng
        anchor = _skip_sunday(today)
        past = _skip_sunday(today - timedelta(days=1), step=-1)
        dates = [anchor] * 4 + [past] * 2
        while len(dates) < 15:
            dates.append(_skip_sunday(anchor + timedelta(days=r.randint(1, 14))))
        year = today.year
        pairs = []
        serials = r.sample(range(100, 999_999), 15)
        for i, next_date in enumerate(dates):
            plaintiff = f"{_FIRST[i]} {r.choice(_SURNAMES)}"
            other = r.choice([s for s in _SURNAMES if s not in plaintiff])
            case_type, stages = _TYPES[i % len(_TYPES)]
            client = Client(advocate_id=advocate.id, name=plaintiff)
            case = Case(
                advocate_id=advocate.id, cnr=f"RJUD01{serials[i]:06d}{year - r.randint(0, 3)}",
                court=f"Court {r.randint(1, 8)}", title=f"{plaintiff.split()[1]} vs {other}",
                case_type=case_type, stage=r.choice(stages), next_date=next_date, client_id=0,
            )
            pairs.append((client, case))
        return pairs

    def fetch_update(self, case: Case, today: date) -> CaseUpdate | None:
        if case.next_date is None or case.next_date >= today:
            return None
        stages = next((s for t, s in _TYPES if t == case.case_type), ["evidence", "arguments"])
        next_date = _skip_sunday(today + timedelta(days=self.rng.randint(7, 30)))
        return CaseUpdate(hearing_date=case.next_date, stage=self.rng.choice(stages),
                          outcome=self.rng.choice(_OUTCOMES), next_date=next_date)
