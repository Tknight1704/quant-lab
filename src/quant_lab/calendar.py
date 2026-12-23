"""US equity session calendar helpers for validation."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import pandas as pd

from quant_lab.errors import ConfigError

MINUTE_STEPS: dict[str, int] = {
    "1Min": 1,
    "5Min": 5,
    "15Min": 15,
    "30Min": 30,
}


@lru_cache(maxsize=8)
def get_calendar(exchange: str):
    try:
        return xcals.get_calendar(exchange)
    except Exception as exc:  # noqa: BLE001 - library raises several types
        raise ConfigError(f"Unknown exchange calendar: {exchange}") from exc


def market_zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except Exception as exc:  # noqa: BLE001
        raise ConfigError(f"Unknown timezone: {name}") from exc


def expected_sessions(exchange: str, start: date, end: date) -> list[date]:
    calendar = get_calendar(exchange)
    sessions = calendar.sessions_in_range(pd.Timestamp(start), pd.Timestamp(end))
    return [stamp.date() for stamp in sessions]


def session_bounds_utc(
    exchange: str, session_date: date
) -> tuple[datetime, datetime]:
    calendar = get_calendar(exchange)
    session = pd.Timestamp(session_date)
    if not calendar.is_session(session):
        raise ConfigError(f"{session_date.isoformat()} is not a session on {exchange}.")
    open_ts = calendar.session_open(session).to_pydatetime()
    close_ts = calendar.session_close(session).to_pydatetime()
    if open_ts.tzinfo is None:
        open_ts = open_ts.replace(tzinfo=timezone.utc)
    if close_ts.tzinfo is None:
        close_ts = close_ts.replace(tzinfo=timezone.utc)
    return open_ts.astimezone(timezone.utc), close_ts.astimezone(timezone.utc)


def expected_daily_timestamp_utc(session_date: date, market_timezone: str) -> datetime:
    local = datetime.combine(session_date, time(0, 0), tzinfo=market_zone(market_timezone))
    return local.astimezone(timezone.utc)


def expected_intraday_starts_utc(
    exchange: str,
    session_date: date,
    timeframe: str,
) -> list[datetime]:
    open_utc, close_utc = session_bounds_utc(exchange, session_date)
    if timeframe in MINUTE_STEPS:
        step = timedelta(minutes=MINUTE_STEPS[timeframe])
    elif timeframe == "1Hour":
        step = timedelta(hours=1)
    else:
        raise ConfigError(f"Intraday expectations are not defined for {timeframe}.")

    starts: list[datetime] = []
    cursor = open_utc
    # Regular-session bars are labeled at the start of the interval and must
    # begin strictly before the official close, including early-close days.
    while cursor < close_utc:
        starts.append(cursor)
        cursor = cursor + step
    return starts


def is_daily_timestamp_aligned(
    timestamp_utc: datetime, session_date: date, market_timezone: str
) -> bool:
    expected = expected_daily_timestamp_utc(session_date, market_timezone)
    return timestamp_utc.astimezone(timezone.utc) == expected
