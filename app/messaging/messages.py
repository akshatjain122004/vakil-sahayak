"""Message texts: the advocate's daily briefing and the client next-date update. Pure functions."""
import re
from datetime import date, timedelta

from app.drafting.render import REVIEW_LABEL_EN, REVIEW_LABEL_HI
from app.models import Case, Deadline

HINDI_MONTHS = ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर",
                "अक्टूबर", "नवंबर", "दिसंबर"]

STAGE_HI = {
    "appearance": "उपस्थिति", "framing of issues": "विवाद्यक निर्धारण", "evidence": "साक्ष्य",
    "arguments": "बहस", "statement of accused": "अभियुक्त बयान", "reply awaited": "जवाब प्रतीक्षित",
    "orders": "आदेश", "pre-litigation": "मुक़दमे से पूर्व",
}

DEADLINE_WINDOW_DAYS = 7


def normalize_in_phone(raw: str | None) -> str | None:
    """Indian mobile number → 91XXXXXXXXXX (wa.me form), or None if it isn't one."""
    digits = re.sub(r"\D", "", raw or "")
    if digits.startswith("0091"):        # international prefix: 0091 98290 12345
        digits = digits[2:]
    if len(digits) == 13 and digits.startswith("910"):   # +91 098290 12345: trunk 0 kept after the code
        digits = "91" + digits[3:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10 and digits[0] in "6789":
        return "91" + digits
    if len(digits) == 12 and digits.startswith("91") and digits[2] in "6789":
        return digits
    return None


def hindi_date(d: date) -> str:
    return f"{d.day} {HINDI_MONTHS[d.month - 1]} {d.year}"


def client_update_text(client_name: str, case_title: str, next_date: date, advocate_name: str) -> str:
    return (f"नमस्ते {client_name} जी, आपके केस {case_title} की अगली तारीख {hindi_date(next_date)} है। "
            f"— {advocate_name}")


def _court_label(court: str | None, lang: str) -> str:
    if not court:
        return "बिना कोर्ट" if lang == "hi" else "No court"
    return re.sub(r"^Court\b", "कोर्ट", court) if lang == "hi" else court


def _stage(stage: str, lang: str) -> str:
    return STAGE_HI.get(stage.strip().lower(), stage) if lang == "hi" else stage


def briefing_text(advocate_name: str, lang: str, today: date, cases: list[Case],
                  deadlines: list[Deadline]) -> str:
    hi = lang == "hi"
    day = today.strftime("%d.%m.%Y")
    lines = [f"सुप्रभात {advocate_name} जी 🙏" if hi else f"Good morning {advocate_name} 🙏"]
    if cases:
        n = len(cases)
        lines.append(f"आज ({day}) आपके {n} केस हैं।" if hi
                     else f"Today ({day}) you have {n} case{'s' if n != 1 else ''}.")
        by_court: dict[str | None, list[Case]] = {}
        for c in cases:
            by_court.setdefault(c.court, []).append(c)
        for court in sorted(by_court, key=lambda k: (k is None, _court_sort_key(k))):
            items = "; ".join(f"{c.title} ({_stage(c.stage, lang)})" for c in by_court[court])
            lines.append(f"{_court_label(court, lang)}: {items}")
    else:
        lines.append(f"({day}) आज कोई केस सूचीबद्ध नहीं है।" if hi else f"({day}) No cases listed today.")
    end = today + timedelta(days=DEADLINE_WINDOW_DAYS)
    upcoming = sorted((d for d in deadlines if today <= d.due <= end), key=lambda d: d.due)
    if upcoming:
        lines.append("")
        lines.append("आगामी समय-सीमा:" if hi else "Upcoming deadlines:")
        for d in upcoming:
            lines.append(f"• {d.due.strftime('%d.%m.%Y')} — {d.label_hi if hi else d.label_en}")
        lines.append("(भरोसा करने से पहले जाँच लें)" if hi else "(verify before relying)")
    lines.append("")
    lines.append(REVIEW_LABEL_HI if hi else REVIEW_LABEL_EN)
    return "\n".join(lines)


def _court_sort_key(court: str | None) -> tuple[int, str]:
    m = re.search(r"\d+", court or "")
    return (int(m.group()) if m else 10**6, court or "")
