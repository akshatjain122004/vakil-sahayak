"""SQLModel tables. Every workspace-owned row carries advocate_id; queries are always scoped by it."""
import secrets
from datetime import date, datetime

from sqlalchemy import BigInteger, Column, UniqueConstraint
from sqlmodel import Field, SQLModel

from app.clock import utcnow


def new_token() -> str:
    return secrets.token_urlsafe(24)


class Advocate(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    token: str = Field(default_factory=new_token, unique=True, index=True)
    name: str
    enrollment_no: str = ""
    phone: str | None = None
    language: str = "en"
    telegram_chat_id: int | None = Field(default=None, sa_column=Column(BigInteger, index=True))
    telegram_link_token: str = Field(default_factory=new_token, unique=True, index=True)
    created_at: datetime = Field(default_factory=utcnow)
    last_seen_at: datetime = Field(default_factory=utcnow, index=True)


class Client(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    advocate_id: int = Field(foreign_key="advocate.id", index=True)
    name: str
    phone: str | None = None
    preferred_channel: str = "whatsapp"
    telegram_chat_id: int | None = Field(default=None, sa_column=Column(BigInteger))
    link_token: str = Field(default_factory=new_token, unique=True, index=True)


class Case(SQLModel, table=True):
    __tablename__ = "cases"
    id: int | None = Field(default=None, primary_key=True)
    advocate_id: int = Field(foreign_key="advocate.id", index=True)
    client_id: int = Field(foreign_key="client.id")
    cnr: str | None = None
    court: str | None = None
    title: str
    case_type: str
    stage: str
    next_date: date | None = Field(default=None, index=True)


class Hearing(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    advocate_id: int = Field(foreign_key="advocate.id", index=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    date: date
    stage: str
    outcome: str
    next_date: date | None = None


class Draft(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    advocate_id: int = Field(foreign_key="advocate.id", index=True)
    case_id: int | None = Field(default=None, foreign_key="cases.id")
    doc_type: str
    language: str
    transcript: str = ""
    facts_json: str = "{}"
    narratives_json: str = "{}"
    status: str = "pending"
    created_at: datetime = Field(default_factory=utcnow)


class Deadline(SQLModel, table=True):
    id: int | None = Field(default=None, primary_key=True)
    advocate_id: int = Field(foreign_key="advocate.id", index=True)
    case_id: int = Field(foreign_key="cases.id", index=True)
    draft_id: int | None = Field(default=None, foreign_key="draft.id")
    key: str
    label_en: str
    label_hi: str
    due: date
    filing_allowed_on: date | None = None
    estimated: bool = False


class BriefingLog(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("advocate_id", "day"),)
    id: int | None = Field(default=None, primary_key=True)
    advocate_id: int = Field(foreign_key="advocate.id", index=True)
    day: date


class Usage(SQLModel, table=True):
    __table_args__ = (UniqueConstraint("scope", "day", "kind"),)
    id: int | None = Field(default=None, primary_key=True)
    scope: str
    day: date
    kind: str
    count: int = 0


class ChatDraftChoice(SQLModel, table=True):
    """The doc type picked with /draft in a Telegram chat, for the next voice note (10 minutes).
    Stored, not kept in memory: the free Render service restarts and sleeps."""
    chat_id: int = Field(sa_column=Column(BigInteger, primary_key=True, autoincrement=False))
    doc_type: str
    chosen_at: datetime = Field(default_factory=utcnow)


class FinderQuery(SQLModel, table=True):
    """One section-finder question and its stored answers, so a reload never pays twice."""
    __tablename__ = "finder_queries"
    id: int | None = Field(default=None, primary_key=True)
    advocate_id: int = Field(foreign_key="advocate.id", index=True)
    created_at: datetime = Field(default_factory=utcnow)
    language: str
    story: str
    shortlist_json: str
    explanations_json: str = "{}"   # canonical ref → FitExplanation JSON
