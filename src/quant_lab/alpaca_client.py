"""Alpaca historical market-data client wrapper.

This repository does not contain the user's local alpaca_client.py. This
module is a data-only wrapper around alpaca-py's StockHistoricalDataClient.
It does not import trading clients and cannot submit orders.
"""

from __future__ import annotations

from datetime import date, datetime, time, timezone
from typing import Protocol
from zoneinfo import ZoneInfo

from quant_lab.credentials import Credentials
from quant_lab.errors import IngestError
from quant_lab.logging_setup import get_logger, log_event
from quant_lab.models import BarsQuery, RawBar
from quant_lab.redact import redact_text

logger = get_logger(__name__)

# Intentionally data-only. Trading APIs are out of scope for Phase 1.


class HistoricalBarsClient(Protocol):
    def get_bars(self, query: BarsQuery) -> list[RawBar]:
        """Return historical bars for the query. Implementations must not trade."""


def _timeframe_from_label(label: str):
    try:
        from alpaca.data.timeframe import TimeFrame, TimeFrameUnit
    except ImportError as exc:
        raise IngestError(
            "alpaca-py is required for live historical ingestion. "
            "Install project dependencies first."
        ) from exc

    mapping = {
        "1Min": TimeFrame.Minute,
        "5Min": TimeFrame(5, TimeFrameUnit.Minute),
        "15Min": TimeFrame(15, TimeFrameUnit.Minute),
        "30Min": TimeFrame(30, TimeFrameUnit.Minute),
        "1Hour": TimeFrame.Hour,
        "1Day": TimeFrame.Day,
    }
    try:
        return mapping[label]
    except KeyError as exc:
        raise IngestError(f"Unsupported timeframe for Alpaca ingest: {label}") from exc


def _feed_from_label(label: str):
    from alpaca.data.enums import DataFeed

    mapping = {"iex": DataFeed.IEX, "sip": DataFeed.SIP}
    try:
        return mapping[label]
    except KeyError as exc:
        raise IngestError(f"Unsupported data feed: {label}") from exc


def _adjustment_from_label(label: str):
    from alpaca.data.enums import Adjustment

    mapping = {
        "raw": Adjustment.RAW,
        "split": Adjustment.SPLIT,
        "dividend": Adjustment.DIVIDEND,
        "all": Adjustment.ALL,
    }
    try:
        return mapping[label]
    except KeyError as exc:
        raise IngestError(f"Unsupported adjustment: {label}") from exc


def _as_utc(timestamp: datetime) -> datetime:
    if timestamp.tzinfo is None:
        # Alpaca SDK timestamps are documented as timezone-aware UTC.
        # If a naive value appears, treat it as UTC rather than local machine time.
        return timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc)


def _session_window_utc(query: BarsQuery, market_timezone: str) -> tuple[datetime, datetime]:
    zone = ZoneInfo(market_timezone)
    start = datetime.combine(query.start, time(0, 0), tzinfo=zone).astimezone(timezone.utc)
    # Inclusive end date: request through the last instant of that market day.
    end = datetime.combine(query.end, time(23, 59, 59), tzinfo=zone).astimezone(timezone.utc)
    return start, end


class AlpacaHistoricalBarsClient:
    """Read-only historical bars client for Alpaca's market data API."""

    def __init__(
        self,
        credentials: Credentials,
        *,
        market_timezone: str = "America/New_York",
        sdk_client: object | None = None,
    ) -> None:
        self._market_timezone = market_timezone
        if sdk_client is not None:
            self._client = sdk_client
            return
        try:
            from alpaca.data.historical import StockHistoricalDataClient
        except ImportError as exc:
            raise IngestError(
                "alpaca-py is required for live historical ingestion."
            ) from exc
        self._client = StockHistoricalDataClient(
            api_key=credentials.key_id,
            secret_key=credentials.secret_key,
        )

    def get_bars(self, query: BarsQuery) -> list[RawBar]:
        try:
            from alpaca.data.requests import StockBarsRequest
        except ImportError as exc:
            raise IngestError(
                "alpaca-py is required for live historical ingestion."
            ) from exc

        start, end = _session_window_utc(query, self._market_timezone)
        request_kwargs: dict[str, object] = {
            "symbol_or_symbols": list(query.symbols),
            "timeframe": _timeframe_from_label(query.timeframe),
            "start": start,
            "end": end,
            "feed": _feed_from_label(query.feed),
            "adjustment": _adjustment_from_label(query.adjustment),
        }
        if query.asof is not None:
            request_kwargs["asof"] = query.asof.isoformat()

        log_event(
            logger,
            20,
            "alpaca_bars_request",
            "Requesting historical bars from Alpaca market data API",
            symbols=list(query.symbols),
            timeframe=query.timeframe,
            start=query.start.isoformat(),
            end=query.end.isoformat(),
            feed=query.feed,
            adjustment=query.adjustment,
            asof=None if query.asof is None else query.asof.isoformat(),
        )

        try:
            request = StockBarsRequest(**request_kwargs)
            result = self._client.get_stock_bars(request)
        except Exception as exc:  # noqa: BLE001 - vendor SDK raises varied errors
            raise IngestError(
                "Alpaca historical bars request failed: " + redact_text(str(exc))
            ) from None

        return _bars_from_sdk_result(result)


def _bars_from_sdk_result(result: object) -> list[RawBar]:
    data = getattr(result, "data", None)
    bars: list[RawBar] = []
    if isinstance(data, dict):
        for symbol, symbol_bars in data.items():
            for bar in symbol_bars:
                bars.append(_raw_bar_from_sdk(str(symbol), bar))
        return bars

    frame = getattr(result, "df", None)
    if frame is not None:
        return _bars_from_dataframe(frame)

    raise IngestError("Alpaca bars response was not a recognized BarSet.")


def _raw_bar_from_sdk(symbol: str, bar: object) -> RawBar:
    timestamp = getattr(bar, "timestamp")
    if not isinstance(timestamp, datetime):
        raise IngestError(f"Alpaca bar for {symbol} is missing a timestamp.")
    return RawBar(
        symbol=str(getattr(bar, "symbol", symbol)),
        timestamp=_as_utc(timestamp),
        open=float(getattr(bar, "open")),
        high=float(getattr(bar, "high")),
        low=float(getattr(bar, "low")),
        close=float(getattr(bar, "close")),
        volume=float(getattr(bar, "volume")),
        trade_count=_optional_float(getattr(bar, "trade_count", None)),
        vwap=_optional_float(getattr(bar, "vwap", None)),
    )


def _optional_float(value: object) -> float | None:
    if value is None:
        return None
    return float(value)


def _bars_from_dataframe(frame: object) -> list[RawBar]:
    import pandas as pd

    if not isinstance(frame, pd.DataFrame):
        raise IngestError("Alpaca dataframe payload was not a pandas DataFrame.")
    if frame.empty:
        return []

    working = frame.reset_index()
    bars: list[RawBar] = []
    for record in working.to_dict(orient="records"):
        symbol = str(record.get("symbol", "")).upper()
        timestamp = record.get("timestamp")
        if not isinstance(timestamp, datetime):
            timestamp = pd.Timestamp(timestamp).to_pydatetime()
        bars.append(
            RawBar(
                symbol=symbol,
                timestamp=_as_utc(timestamp),
                open=float(record["open"]),
                high=float(record["high"]),
                low=float(record["low"]),
                close=float(record["close"]),
                volume=float(record["volume"]),
                trade_count=_optional_float(record.get("trade_count")),
                vwap=_optional_float(record.get("vwap")),
            )
        )
    return bars
