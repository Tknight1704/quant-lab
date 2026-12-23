"""Stable normalized bar schema."""

from __future__ import annotations

SCHEMA_NAME = "bars"
SCHEMA_VERSION = "bars.v1"

BAR_COLUMNS: tuple[str, ...] = (
    "symbol",
    "timestamp_utc",
    "session_date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "trade_count",
    "vwap",
    "timeframe",
    "feed",
    "adjustment",
    "source",
)

REQUIRED_NONEMPTY: tuple[str, ...] = (
    "symbol",
    "timestamp_utc",
    "session_date",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "timeframe",
    "feed",
    "adjustment",
    "source",
)
