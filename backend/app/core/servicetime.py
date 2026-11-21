"""Service-day and service-week boundaries. The only place this date math lives.

A service day is the local (America/New_York) date of ts - 3 h, so it runs 03:00 to 03:00
local. A service week starts Monday 03:00 local. The 3 h offset is applied to local wall
time, so DST nights still flip at 03:00 local.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("America/New_York")
SERVICE_DAY_OFFSET = timedelta(hours=3)


def _require_aware(ts: datetime) -> None:
    if ts.tzinfo is None or ts.tzinfo.utcoffset(ts) is None:
        raise ValueError("naive datetime: service time needs a tz-aware timestamp")


def service_date(ts: datetime) -> date:
    """Local date of ts - 3 h in America/New_York."""
    _require_aware(ts)
    local_wall = ts.astimezone(TZ).replace(tzinfo=None)
    return (local_wall - SERVICE_DAY_OFFSET).date()


def service_day_start(ts: datetime) -> datetime:
    """03:00 local on service_date(ts), tz-aware."""
    return datetime.combine(service_date(ts), time(3), tzinfo=TZ)


def week_start(ts: datetime) -> datetime:
    """Monday 03:00 local that starts the service week containing ts, tz-aware."""
    d = service_date(ts)
    monday = d - timedelta(days=d.weekday())
    return datetime.combine(monday, time(3), tzinfo=TZ)
