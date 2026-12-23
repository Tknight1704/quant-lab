"""Normalize raw vendor bars onto the stable laboratory schema."""

from __future__ import annotations

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pandas as pd

from quant_lab.errors import NormalizeError
from quant_lab.models import RawBar
from quant_lab.schema import BAR_COLUMNS, SCHEMA_VERSION


def _require_aware_utc(timestamp: datetime, symbol: str) -> datetime:
    if timestamp.tzinfo is None or timestamp.tzinfo.utcoffset(timestamp) is None:
        raise NormalizeError(
            f"Bar timestamp for {symbol} is timezone-naive; refusing to guess a zone."
        )
    return timestamp.astimezone(timezone.utc)


def normalize_bars(
    bars: list[RawBar],
    *,
    timeframe: str,
    feed: str,
    adjustment: str,
    source: str,
    market_timezone: str,
) -> pd.DataFrame:
    if not bars:
        frame = pd.DataFrame(columns=list(BAR_COLUMNS))
        frame.attrs["schema_version"] = SCHEMA_VERSION
        return frame

    zone = ZoneInfo(market_timezone)
    rows: list[dict[str, object]] = []
    for bar in bars:
        symbol = bar.symbol.strip().upper()
        if not symbol:
            raise NormalizeError("Encountered a bar with an empty symbol.")
        timestamp_utc = _require_aware_utc(bar.timestamp, symbol)
        session_date = timestamp_utc.astimezone(zone).date()
        try:
            open_px = float(bar.open)
            high_px = float(bar.high)
            low_px = float(bar.low)
            close_px = float(bar.close)
            volume = float(bar.volume)
        except (TypeError, ValueError) as exc:
            raise NormalizeError(f"Non-numeric OHLCV values for {symbol}.") from exc

        trade_count = None if bar.trade_count is None else float(bar.trade_count)
        vwap = None if bar.vwap is None else float(bar.vwap)
        rows.append(
            {
                "symbol": symbol,
                "timestamp_utc": timestamp_utc,
                "session_date": session_date,
                "open": open_px,
                "high": high_px,
                "low": low_px,
                "close": close_px,
                "volume": volume,
                "trade_count": trade_count,
                "vwap": vwap,
                "timeframe": timeframe,
                "feed": feed,
                "adjustment": adjustment,
                "source": source,
            }
        )

    frame = pd.DataFrame(rows, columns=list(BAR_COLUMNS))
    frame["timestamp_utc"] = pd.to_datetime(frame["timestamp_utc"], utc=True)
    frame["session_date"] = pd.to_datetime(frame["session_date"]).dt.date
    frame = frame.sort_values(["symbol", "timestamp_utc"], kind="mergesort").reset_index(
        drop=True
    )
    frame.attrs["schema_version"] = SCHEMA_VERSION
    return frame
