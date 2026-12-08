from datetime import date

from app.drafting.doctypes import AffidavitFacts, BailFacts, LegalNoticeFacts, S138Facts

S138 = S138Facts(
    complainant_name="Suresh Jain", complainant_address="12, Hiran Magri, Udaipur",
    drawer_name="Mahesh Kumar", drawer_address="45, Sector 4, Udaipur",
    cheque_number="004512", cheque_date=date(2026, 11, 1), amount=250000,
    bank_name="State Bank of India", bank_branch="Town Hall, Udaipur",
    presentation_date=date(2026, 11, 10), memo_date=date(2026, 11, 15),
    return_reason="Funds Insufficient", debt_description="friendly loan given in June 2026",
    advocate_name="Adv. Rajendra Rathore",
)
LEGAL_NOTICE = LegalNoticeFacts(
    sender_name="Ramesh Agarwal", sender_address="7, Bapu Bazaar, Udaipur",
    recipient_name="Kailash Traders", recipient_address="22, Madri Industrial Area, Udaipur",
    amount=180000, transaction_date=date(2026, 6, 10), transaction_basis="goods supplied on credit",
    demand_days=15, advocate_name="Adv. Rajendra Rathore",
)
AFFIDAVIT = AffidavitFacts(
    deponent_name="Sunita Sharma", relation_name="Ramesh Sharma", age=42,
    address="3, Shastri Circle, Udaipur", purpose="name correction in school records",
    statements_raw="my name is written as Sunita Sharmaa in records; correct name is Sunita Sharma",
    place="Udaipur", advocate_name="Adv. Rajendra Rathore",
)
BAIL = BailFacts(
    court_name="Sessions Judge, Udaipur", accused_name="Vikram Singh", relation_name="Bhanwar Singh",
    age=29, address="Village Bhuwana, Udaipur", fir_number="214", fir_year=2026,
    police_station="Hiran Magri", district="Udaipur", sections="BNS 115(2), 351(2)",
    arrest_date=date(2026, 11, 28), bail_kind="sessions",
    grounds_raw="false implication, no recovery, permanent resident",
    advocate_name="Adv. Rajendra Rathore",
)
NARRATIVES = {
    "s138_notice": {"liability_paragraph": "NARRATIVE-LIABILITY: the cheque was issued towards repayment of a friendly loan."},
    "legal_notice": {"facts_paragraphs": "NARRATIVE-FACTS: goods were supplied on credit."},
    "affidavit": {"statements": "1. NARRATIVE-STATEMENT one.\n2. Statement two."},
    "bail_application": {"grounds": "1. NARRATIVE-GROUND one.\n2. Ground two."},
}
FACTS = {"s138_notice": S138, "legal_notice": LEGAL_NOTICE, "affidavit": AFFIDAVIT, "bail_application": BAIL}
