from datetime import date, datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def now_ist() -> datetime:
    return datetime.now(IST)


def today_ist() -> date:
    return now_ist().date()


def utcnow() -> datetime:
    """Timezone-aware UTC timestamp (this SQLModel version requires tz-aware datetimes)."""
    from datetime import UTC

    return datetime.now(UTC)
