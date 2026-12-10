"""Document types: fact schemas, required fields, narrative slots and validation."""
from dataclasses import dataclass
from datetime import date
from typing import Literal

from pydantic import BaseModel


class S138Facts(BaseModel):
    complainant_name: str | None = None
    complainant_address: str | None = None
    drawer_name: str | None = None
    drawer_address: str | None = None
    cheque_number: str | None = None
    cheque_date: date | None = None
    amount: int | None = None
    bank_name: str | None = None
    bank_branch: str | None = None
    presentation_date: date | None = None
    memo_date: date | None = None
    return_reason: str | None = None
    debt_description: str | None = None
    advocate_name: str | None = None
    client_phone: str | None = None


class LegalNoticeFacts(BaseModel):
    sender_name: str | None = None
    sender_address: str | None = None
    recipient_name: str | None = None
    recipient_address: str | None = None
    amount: int | None = None
    transaction_date: date | None = None
    transaction_basis: str | None = None
    demand_days: int | None = 15
    advocate_name: str | None = None
    client_phone: str | None = None


class AffidavitFacts(BaseModel):
    deponent_name: str | None = None
    relation_name: str | None = None
    age: int | None = None
    address: str | None = None
    purpose: str | None = None
    statements_raw: str | None = None
    place: str | None = None
    advocate_name: str | None = None
    client_phone: str | None = None


class BailFacts(BaseModel):
    court_name: str | None = None
    accused_name: str | None = None
    relation_name: str | None = None
    age: int | None = None
    address: str | None = None
    fir_number: str | None = None
    fir_year: int | None = None
    police_station: str | None = None
    district: str | None = None
    sections: str | None = None
    arrest_date: date | None = None
    bail_kind: Literal["magistrate", "sessions"] | None = None
    grounds_raw: str | None = None
    advocate_name: str | None = None
    client_phone: str | None = None


FIELD_LABELS: dict[str, tuple[str, str]] = {
    "complainant_name": ("Complainant (payee) name", "परिवादी (आदाता) का नाम"),
    "complainant_address": ("Complainant address", "परिवादी का पता"),
    "drawer_name": ("Drawer (accused) name", "आहर्ता (अभियुक्त) का नाम"),
    "drawer_address": ("Drawer address", "आहर्ता का पता"),
    "cheque_number": ("Cheque number", "चेक संख्या"),
    "cheque_date": ("Cheque date", "चेक की तिथि"),
    "amount": ("Amount (₹)", "राशि (₹)"),
    "bank_name": ("Drawee bank", "बैंक का नाम"),
    "bank_branch": ("Bank branch", "बैंक शाखा"),
    "presentation_date": ("Date of presentation", "चेक प्रस्तुत करने की तिथि"),
    "memo_date": ("Date of return memo", "वापसी मेमो की तिथि"),
    "return_reason": ("Reason for return", "चेक लौटने का कारण"),
    "debt_description": ("Debt / liability", "ऋण / दायित्व का विवरण"),
    "advocate_name": ("Advocate name", "अधिवक्ता का नाम"),
    "client_phone": ("Client phone (optional)", "मुवक्किल का फ़ोन (वैकल्पिक)"),
    "sender_name": ("Sender (your client) name", "प्रेषक (मुवक्किल) का नाम"),
    "sender_address": ("Sender address", "प्रेषक का पता"),
    "recipient_name": ("Recipient name", "प्राप्तकर्ता का नाम"),
    "recipient_address": ("Recipient address", "प्राप्तकर्ता का पता"),
    "transaction_date": ("Transaction date", "लेन-देन की तिथि"),
    "transaction_basis": ("Basis of claim (loan, goods, services…)", "दावे का आधार (ऋण, माल, सेवाएँ…)"),
    "demand_days": ("Days to pay", "भुगतान हेतु दिन"),
    "deponent_name": ("Deponent name", "अभिसाक्षी का नाम"),
    "relation_name": ("Father's / husband's name", "पिता / पति का नाम"),
    "age": ("Age", "आयु"),
    "address": ("Address", "पता"),
    "purpose": ("Purpose of affidavit", "शपथ पत्र का उद्देश्य"),
    "statements_raw": ("Statements", "कथन"),
    "place": ("Place", "स्थान"),
    "court_name": ("Court", "न्यायालय"),
    "accused_name": ("Accused name", "अभियुक्त का नाम"),
    "fir_number": ("FIR number", "एफ.आई.आर. संख्या"),
    "fir_year": ("FIR year", "एफ.आई.आर. वर्ष"),
    "police_station": ("Police station", "थाना"),
    "district": ("District", "ज़िला"),
    "sections": ("Sections (BNS)", "धाराएँ (बी.एन.एस.)"),
    "arrest_date": ("Date of arrest", "गिरफ़्तारी की तिथि"),
    "bail_kind": ("Court type (magistrate / sessions)", "न्यायालय प्रकार (मजिस्ट्रेट / सत्र)"),
    "grounds_raw": ("Grounds for bail", "ज़मानत के आधार"),
}


@dataclass
class DocType:
    key: str
    label_en: str
    label_hi: str
    facts_model: type[BaseModel]
    required: list[str]
    narrative_slots: list[str]
    has_s138_timeline: bool
    client_name_field: str


def _all_except(model: type[BaseModel], *optional: str) -> list[str]:
    return [f for f in model.model_fields if f not in optional]


DOC_TYPES: dict[str, DocType] = {
    "s138_notice": DocType(
        "s138_notice", "Section 138 cheque-bounce notice", "धारा 138 चेक बाउंस सूचना", S138Facts,
        _all_except(S138Facts, "bank_branch", "presentation_date", "client_phone"),
        ["liability_paragraph"], True, "complainant_name"),
    "legal_notice": DocType(
        "legal_notice", "Legal notice (recovery of money)", "विधिक सूचना (धन वसूली)", LegalNoticeFacts,
        _all_except(LegalNoticeFacts, "transaction_date", "client_phone"),
        ["facts_paragraphs"], False, "sender_name"),
    "affidavit": DocType(
        "affidavit", "Affidavit", "शपथ पत्र", AffidavitFacts,
        _all_except(AffidavitFacts, "client_phone", "place"),
        ["statements"], False, "deponent_name"),
    "bail_application": DocType(
        "bail_application", "Bail application", "ज़मानत प्रार्थना पत्र", BailFacts,
        _all_except(BailFacts, "arrest_date", "client_phone", "fir_year"),
        ["grounds"], False, "accused_name"),
}


@dataclass
class FactIssue:
    field: str
    code: Literal["missing", "future_date", "order", "invalid"]
    message_en: str
    message_hi: str


def _empty(v: object) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


# Numbers that make no sense at zero or below (amount_in_words also refuses them).
_POSITIVE = {"amount", "age", "demand_days", "fir_year"}


def validate_facts(doc_type: str, facts: BaseModel, today: date) -> list[FactIssue]:
    dt = DOC_TYPES[doc_type]
    issues: list[FactIssue] = []
    for name in dt.required:
        if _empty(getattr(facts, name)):
            en, hi = FIELD_LABELS.get(name, (name, name))
            issues.append(FactIssue(name, "missing", f"{en} is required", f"{hi} आवश्यक है"))
    for name in facts.__class__.model_fields:
        v = getattr(facts, name)
        if isinstance(v, date) and v > today:
            issues.append(FactIssue(name, "future_date", "Date is in the future — please check",
                                    "तिथि भविष्य की है — कृपया जाँचें"))
        if name in _POSITIVE and v is not None and v <= 0:
            en, hi = FIELD_LABELS.get(name, (name, name))
            issues.append(FactIssue(name, "invalid", f"{en} must be more than zero",
                                    f"{hi} शून्य से अधिक होनी चाहिए"))
    if doc_type == "s138_notice":
        memo = getattr(facts, "memo_date")
        for name in ("cheque_date", "presentation_date"):
            v = getattr(facts, name)
            if memo and v and v > memo:
                issues.append(FactIssue(name, "order", "Must be on or before the return-memo date",
                                        "वापसी मेमो की तिथि से पहले की होनी चाहिए"))
    return issues
