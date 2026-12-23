"""Load normalized bars from the Phase 1 Parquet or DuckDB store."""

from __future__ import annotations

from datetime import date, datetime, timezone
from math import isfinite
from pathlib import Path

import duckdb
import pandas as pd

from quant_lab.errors import BacktestError, StorageError
from quant_lab.models import Bar
from quant_lab.schema import BAR_COLUMNS
from quant_lab.storage import parquet_glob, read_bars_from_duckdb


def _as_utc(value: object) -> datetime:
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    else:
        stamp = stamp.tz_convert("UTC")
    return stamp.to_pydatetime()


def _as_date(value: object) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    return pd.Timestamp(value).date()


def _optional_float(value: object) -> float | None:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    if pd.isna(number):
        return None
    return number


def _require_finite(name: str, value: object, symbol: str) -> float:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise BacktestError(f"Non-numeric {name} for {symbol}.") from exc
    if not isfinite(number):
        raise BacktestError(f"Non-finite {name} for {symbol}.")
    return number


def read_bars_from_parquet(parquet_dir: Path) -> pd.DataFrame:
    if not parquet_dir.is_dir():
        raise StorageError(f"Parquet directory not found: {parquet_dir}")
    files = list(parquet_dir.rglob("*.parquet"))
    if not files:
        raise StorageError(f"No Parquet bar files found under {parquet_dir}")
    pattern = parquet_glob(parquet_dir).replace("'", "''")
    columns = ", ".join(BAR_COLUMNS)
    try:
        connection = duckdb.connect()
        try:
            frame = connection.execute(
                f"""
                SELECT {columns}
                FROM read_parquet('{pattern}', hive_partitioning = true, union_by_name = true)
                ORDER BY symbol, timestamp_utc
                """
            ).df()
        finally:
            connection.close()
    except Exception as exc:  # noqa: BLE001
        raise StorageError(f"Failed to read bars from Parquet under {parquet_dir}") from exc
    if "timestamp_utc" in frame.columns:
        frame["timestamp_utc"] = pd.to_datetime(frame["timestamp_utc"], utc=True)
    return frame


def load_normalized_frame(
    *,
    store: str,
    duckdb_path: Path,
    parquet_dir: Path,
) -> pd.DataFrame:
    source = store.strip().lower()
    if source == "duckdb":
        return read_bars_from_duckdb(duckdb_path)
    if source == "parquet":
        return read_bars_from_parquet(parquet_dir)
    raise BacktestError("backtest.store must be 'duckdb' or 'parquet'.")


def frame_to_bars(
    frame: pd.DataFrame,
    *,
    symbols: tuple[str, ...] | None = None,
    timeframe: str | None = None,
    start: date | None = None,
    end: date | None = None,
) -> tuple[Bar, ...]:
    if frame.empty:
        raise BacktestError("The normalized bar store is empty.")

    missing = [column for column in ("symbol", "timestamp_utc", "open", "high", "low", "close") if column not in frame.columns]
    if missing:
        raise BacktestError(f"Normalized bars are missing columns: {missing}")

    wanted = {symbol.upper() for symbol in symbols} if symbols else None
    rows: list[Bar] = []
    for record in frame.itertuples(index=False):
        mapping = record._asdict() if hasattr(record, "_asdict") else None
        if mapping is None:
            mapping = {column: getattr(record, column) for column in frame.columns}

        symbol = str(mapping["symbol"]).strip().upper()
        if wanted is not None and symbol not in wanted:
            continue
        bar_timeframe = str(mapping.get("timeframe", timeframe or "")).strip()
        if timeframe is not None and bar_timeframe and bar_timeframe != timeframe:
            continue

        timestamp_utc = _as_utc(mapping["timestamp_utc"])
        session_date = _as_date(mapping.get("session_date", timestamp_utc))
        if start is not None and session_date < start:
            continue
        if end is not None and session_date > end:
            continue

        open_px = _require_finite("open", mapping["open"], symbol)
        high_px = _require_finite("high", mapping["high"], symbol)
        low_px = _require_finite("low", mapping["low"], symbol)
        close_px = _require_finite("close", mapping["close"], symbol)
        volume = _require_finite("volume", mapping.get("volume", 0.0), symbol)
        if min(open_px, high_px, low_px, close_px) <= 0:
            raise BacktestError(f"Non-positive OHLC for {symbol} at {timestamp_utc.isoformat()}.")
        if volume < 0:
            raise BacktestError(f"Negative volume for {symbol} at {timestamp_utc.isoformat()}.")
        if high_px < max(open_px, close_px) or low_px > min(open_px, close_px) or high_px < low_px:
            raise BacktestError(f"Inconsistent OHLC for {symbol} at {timestamp_utc.isoformat()}.")

        rows.append(
            Bar(
                symbol=symbol,
                timestamp_utc=timestamp_utc.astimezone(timezone.utc),
                session_date=session_date,
                open=open_px,
                high=high_px,
                low=low_px,
                close=close_px,
                volume=volume,
                timeframe=bar_timeframe or (timeframe or ""),
                feed=str(mapping.get("feed", "")),
                adjustment=str(mapping.get("adjustment", "")),
                source=str(mapping.get("source", "")),
                trade_count=_optional_float(mapping.get("trade_count")),
                vwap=_optional_float(mapping.get("vwap")),
            )
        )

    if not rows:
        raise BacktestError("No normalized bars matched the backtest symbols, timeframe, and dates.")

    rows.sort(key=lambda bar: (bar.timestamp_utc, bar.symbol))
    _reject_duplicate_bars(rows)
    return tuple(rows)


def _reject_duplicate_bars(bars: list[Bar]) -> None:
    seen: set[tuple[str, datetime]] = set()
    for bar in bars:
        key = (bar.symbol, bar.timestamp_utc)
        if key in seen:
            raise BacktestError(
                f"Duplicate bar for {bar.symbol} at {bar.timestamp_utc.isoformat()}."
            )
        seen.add(key)
