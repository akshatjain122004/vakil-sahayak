from datetime import datetime, timedelta, timezone

from app.deadlines.s138 import TimelineItem


def _esc(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def timeline_to_ics(title: str, items: list[TimelineItem], *, draft_id: int, stamp: datetime) -> str:
    """The UID carries the draft id: two matters with the same dates must stay separate events in
    the advocate's calendar, while re-importing one draft's file updates its own events."""
    dtstamp = stamp.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Vakil Sahayak//EN", "CALSCALE:GREGORIAN"]
    for it in items:
        day = it.filing_allowed_on or it.due
        summary = f"{it.label_en}{' (estimated)' if it.estimated else ''} — {title}"
        desc = "Draft — for advocate review. Verify before relying."
        if it.filing_allowed_on and it.filing_allowed_on != it.due:
            desc += f" Statutory last day {it.due.isoformat()} is a holiday; filing allowed on {day.isoformat()}."
        lines += [
            "BEGIN:VEVENT",
            f"UID:{it.key}-{it.due.isoformat()}-d{draft_id}@vakilsahayak",
            f"DTSTAMP:{dtstamp}",
            f"DTSTART;VALUE=DATE:{day.strftime('%Y%m%d')}",
            f"DTEND;VALUE=DATE:{(day + timedelta(days=1)).strftime('%Y%m%d')}",
            f"SUMMARY:{_esc(summary)}",
            f"DESCRIPTION:{_esc(desc)}",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(lines) + "\r\n"
