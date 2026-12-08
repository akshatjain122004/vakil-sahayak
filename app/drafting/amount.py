"""Rupee amounts in figures and words (Indian lakh/crore system). Pure code, not LLM."""
from typing import Literal

_EN_ONES = ["", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten",
            "Eleven", "Twelve", "Thirteen", "Fourteen", "Fifteen", "Sixteen", "Seventeen",
            "Eighteen", "Nineteen"]
_EN_TENS = ["", "", "Twenty", "Thirty", "Forty", "Fifty", "Sixty", "Seventy", "Eighty", "Ninety"]

_HI_0_99 = (
    "शून्य एक दो तीन चार पाँच छह सात आठ नौ दस "
    "ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस "
    "इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस "
    "इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस "
    "इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास "
    "इक्यावन बावन तिरेपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ "
    "इकसठ बासठ तिरेसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर "
    "इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उन्यासी अस्सी "
    "इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे "
    "इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे"
).split()
assert len(_HI_0_99) == 100

_UNITS = {  # (divisor, en, hi)
    "crore": (10_000_000, "Crore", "करोड़"),
    "lakh": (100_000, "Lakh", "लाख"),
    "thousand": (1_000, "Thousand", "हज़ार"),
    "hundred": (100, "Hundred", "सौ"),
}


def format_inr(amount: int) -> str:
    s = str(amount)
    if len(s) <= 3:
        return f"₹{s}"
    head, tail = s[:-3], s[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "₹" + ",".join(groups + [tail])


def _below_100(n: int, lang: str) -> str:
    if lang == "hi":
        return _HI_0_99[n]
    if n < 20:
        return _EN_ONES[n]
    return (_EN_TENS[n // 10] + (" " + _EN_ONES[n % 10] if n % 10 else "")).strip()


def _words(n: int, lang: str) -> list[str]:
    parts: list[str] = []
    crores, n = divmod(n, 10_000_000)
    if crores:
        parts += _words(crores, lang) + [_UNITS["crore"][1 if lang == "en" else 2]]
    for key in ("lakh", "thousand", "hundred"):
        div, en, hi = _UNITS[key]
        q, n = divmod(n, div)
        if q:
            parts += [_below_100(q, lang), en if lang == "en" else hi]
    if n:
        parts.append(_below_100(n, lang))
    return parts


def amount_in_words(amount: int, lang: Literal["en", "hi"]) -> str:
    if amount <= 0:
        raise ValueError("amount must be positive")
    words = " ".join(_words(amount, lang))
    return f"{words} Rupees Only" if lang == "en" else f"{words} रुपये मात्र"
