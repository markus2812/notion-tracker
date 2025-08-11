from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo


KYIV_TZ = ZoneInfo("Europe/Kyiv")


def now_kyiv() -> datetime:
    return datetime.now(timezone.utc).astimezone(KYIV_TZ)


def same_day_kyiv(a: datetime, b: datetime) -> bool:
    return a.astimezone(KYIV_TZ).date() == b.astimezone(KYIV_TZ).date()


def iso_date(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).date().isoformat()
