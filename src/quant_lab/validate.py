"""Validation checks for normalized historical bars."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timezone
from math import isfinite

import pandas as pd

from quant_lab.calendar import (
    expected_daily_timestamp_utc,
    expected_intraday_starts_utc,
    expected_sessions,
    session_bounds_utc,
)
from quant_lab.config import LabConfig
from quant_lab.models import ValidationIssue, ValidationReport
from quant_lab.schema import BAR_COLUMNS, SCHEMA_VERSION

ASSUMPTIONS_RELATIVE_PATH = "docs/data-assumptions.md"


def _issue(
    check: str,
    severity: str,
    message: str,
    *,
    symbol: str | None = None,
    timestamp_utc: str | None = None,
    **details: object,
) -> ValidationIssue:
    return ValidationIssue(
        check=check,
        severity=severity,  # type: ignore[arg-type]
        message=message,
        symbol=symbol,
        timestamp_utc=timestamp_utc,
        details=details,
    )


def _ts_iso(value: object) -> str:
    stamp = pd.Timestamp(value)
    if stamp.tzinfo is None:
        stamp = stamp.tz_localize("UTC")
    else:
        stamp = stamp.tz_convert("UTC")
    return stamp.isoformat()


def _as_utc_datetime(value: object) -> datetime:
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


def validate_schema(frame: pd.DataFrame) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    missing = [column for column in BAR_COLUMNS if column not in frame.columns]
    if missing:
        issues.append(
            _issue(
                "schema",
                "error",
                f"Normalized dataset is missing columns: {missing}",
            )
        )
    extra = [column for column in frame.columns if column not in BAR_COLUMNS]
    if extra:
        issues.append(
            _issue(
                "schema",
                "warning",
                f"Normalized dataset has unexpected columns: {extra}",
            )
        )
    return issues


def validate_timezone(frame: pd.DataFrame, *, require_utc: bool) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if "timestamp_utc" not in frame.columns:
        return issues
    series = frame["timestamp_utc"]
    if not pd.api.types.is_datetime64_any_dtype(series):
        issues.append(
            _issue("timezone", "error", "timestamp_utc is not a datetime column.")
        )
        return issues
    tz = getattr(series.dt, "tz", None)
    if tz is None:
        issues.append(
            _issue(
                "timezone",
                "error",
                "timestamp_utc is timezone-naive; stored bars must be timezone-aware.",
            )
        )
        return issues
    if require_utc and str(tz) not in {"UTC", "utc"}:
        issues.append(
            _issue(
                "timezone",
                "error",
                f"timestamp_utc must be stored in UTC, found timezone {tz}.",
            )
        )
    return issues


def validate_chronological_order(frame: pd.DataFrame) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if frame.empty or "symbol" not in frame.columns:
        return issues
    for symbol, group in frame.groupby("symbol", sort=False):
        timestamps = list(group["timestamp_utc"])
        for previous, current in zip(timestamps, timestamps[1:]):
            if pd.Timestamp(current) < pd.Timestamp(previous):
                issues.append(
                    _issue(
                        "chronological_order",
                        "error",
                        "Bars are not in chronological order.",
                        symbol=str(symbol),
                        timestamp_utc=_ts_iso(current),
                        previous=_ts_iso(previous),
                    )
                )
                break
    return issues


def validate_duplicates(frame: pd.DataFrame) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    keys = ["symbol", "timestamp_utc", "timeframe", "feed", "adjustment"]
    if any(column not in frame.columns for column in keys) or frame.empty:
        return issues
    duplicated = frame.duplicated(subset=keys, keep=False)
    if duplicated.any():
        dup_rows = frame.loc[duplicated, keys]
        grouped = dup_rows.groupby(keys, dropna=False).size()
        for key, count in grouped.items():
            symbol, timestamp, timeframe, feed, adjustment = key
            issues.append(
                _issue(
                    "duplicates",
                    "error",
                    "Duplicate bar identity found.",
                    symbol=str(symbol),
                    timestamp_utc=_ts_iso(timestamp),
                    count=int(count),
                    timeframe=timeframe,
                    feed=feed,
                    adjustment=adjustment,
                )
            )
    return issues


def validate_ohlc(frame: pd.DataFrame) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    required = ["symbol", "timestamp_utc", "open", "high", "low", "close"]
    if any(column not in frame.columns for column in required):
        return issues
    for record in frame.itertuples(index=False):
        values = {
            "open": float(record.open),
            "high": float(record.high),
            "low": float(record.low),
            "close": float(record.close),
        }
        symbol = str(record.symbol)
        ts = _ts_iso(record.timestamp_utc)
        if any(not isfinite(value) or value <= 0 for value in values.values()):
            issues.append(
                _issue(
                    "ohlc_consistency",
                    "error",
                    "OHLC prices must be finite and strictly positive.",
                    symbol=symbol,
                    timestamp_utc=ts,
                    **values,
                )
            )
            continue
        if values["high"] < values["low"]:
            issues.append(
                _issue(
                    "ohlc_consistency",
                    "error",
                    "High is below low.",
                    symbol=symbol,
                    timestamp_utc=ts,
                    **values,
                )
            )
        if values["high"] < max(values["open"], values["close"]):
            issues.append(
                _issue(
                    "ohlc_consistency",
                    "error",
                    "High is below open or close.",
                    symbol=symbol,
                    timestamp_utc=ts,
                    **values,
                )
            )
        if values["low"] > min(values["open"], values["close"]):
            issues.append(
                _issue(
                    "ohlc_consistency",
                    "error",
                    "Low is above open or close.",
                    symbol=symbol,
                    timestamp_utc=ts,
                    **values,
                )
            )
        vwap = getattr(record, "vwap", None)
        if vwap is not None and not pd.isna(vwap):
            vwap_value = float(vwap)
            if not isfinite(vwap_value) or vwap_value <= 0:
                issues.append(
                    _issue(
                        "ohlc_consistency",
                        "error",
                        "VWAP must be finite and strictly positive when present.",
                        symbol=symbol,
                        timestamp_utc=ts,
                        vwap=vwap_value,
                    )
                )
    return issues


def validate_volume(frame: pd.DataFrame) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if "volume" not in frame.columns:
        return issues
    for record in frame.itertuples(index=False):
        volume = float(record.volume)
        symbol = str(record.symbol)
        ts = _ts_iso(record.timestamp_utc)
        if not isfinite(volume) or volume < 0:
            issues.append(
                _issue(
                    "non_negative_volume",
                    "error",
                    "Volume must be finite and non-negative.",
                    symbol=symbol,
                    timestamp_utc=ts,
                    volume=volume,
                )
            )
        trade_count = getattr(record, "trade_count", None)
        if trade_count is not None and not pd.isna(trade_count):
            count = float(trade_count)
            if not isfinite(count) or count < 0:
                issues.append(
                    _issue(
                        "non_negative_volume",
                        "error",
                        "Trade count must be finite and non-negative when present.",
                        symbol=symbol,
                        timestamp_utc=ts,
                        trade_count=count,
                    )
                )
    return issues


def validate_session_alignment(frame: pd.DataFrame, config: LabConfig) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    if frame.empty:
        return issues
    sessions = set(expected_sessions(config.exchange, config.start, config.end))
    for record in frame.itertuples(index=False):
        symbol = str(record.symbol)
        timestamp = _as_utc_datetime(record.timestamp_utc)
        session_date = _as_date(record.session_date)
        ts = timestamp.isoformat()
        if session_date not in sessions:
            issues.append(
                _issue(
                    "session_alignment",
                    "error",
                    "Bar session_date is not a regular exchange session in the configured range.",
                    symbol=symbol,
                    timestamp_utc=ts,
                    session_date=session_date.isoformat(),
                )
            )
            continue
        if config.timeframe == "1Day":
            expected = expected_daily_timestamp_utc(session_date, config.market_timezone)
            if timestamp != expected:
                issues.append(
                    _issue(
                        "session_alignment",
                        "error",
                        "Daily bar timestamp is not midnight in the market timezone.",
                        symbol=symbol,
                        timestamp_utc=ts,
                        expected_utc=expected.isoformat(),
                    )
                )
            continue

        open_utc, close_utc = session_bounds_utc(config.exchange, session_date)
        if timestamp < open_utc or timestamp >= close_utc:
            issues.append(
                _issue(
                    "session_alignment",
                    "error",
                    "Intraday bar starts outside the regular session.",
                    symbol=symbol,
                    timestamp_utc=ts,
                    session_open_utc=open_utc.isoformat(),
                    session_close_utc=close_utc.isoformat(),
                )
            )
            continue
        expected_starts = set(expected_intraday_starts_utc(config.exchange, session_date, config.timeframe))
        if timestamp not in expected_starts:
            issues.append(
                _issue(
                    "session_alignment",
                    "error",
                    "Intraday bar timestamp is not aligned to the configured timeframe grid.",
                    symbol=symbol,
                    timestamp_utc=ts,
                    timeframe=config.timeframe,
                )
            )
    return issues


def validate_missing_bars(frame: pd.DataFrame, config: LabConfig) -> list[ValidationIssue]:
    issues: list[ValidationIssue] = []
    severity = "error" if config.missing_bars == "error" else "warning"
    sessions = expected_sessions(config.exchange, config.start, config.end)
    symbols = list(config.symbols)
    present: dict[str, set[datetime] | set[date]]
    if config.timeframe == "1Day":
        present_dates: dict[str, set[date]] = defaultdict(set)
        if not frame.empty:
            for record in frame.itertuples(index=False):
                present_dates[str(record.symbol)].add(_as_date(record.session_date))
        for symbol in symbols:
            missing = [session.isoformat() for session in sessions if session not in present_dates.get(symbol, set())]
            if missing:
                issues.append(
                    _issue(
                        "missing_bars",
                        severity,
                        f"Missing {len(missing)} daily session bar(s).",
                        symbol=symbol,
                        missing_count=len(missing),
                        missing_sessions=missing[:25],
                    )
                )
        return issues

    present_ts: dict[str, set[datetime]] = defaultdict(set)
    if not frame.empty:
        for record in frame.itertuples(index=False):
            present_ts[str(record.symbol)].add(_as_utc_datetime(record.timestamp_utc))
    for symbol in symbols:
        missing_total = 0
        sample: list[str] = []
        for session in sessions:
            expected = expected_intraday_starts_utc(config.exchange, session, config.timeframe)
            for stamp in expected:
                if stamp not in present_ts.get(symbol, set()):
                    missing_total += 1
                    if len(sample) < 25:
                        sample.append(stamp.isoformat())
        if missing_total:
            issues.append(
                _issue(
                    "missing_bars",
                    severity,
                    f"Missing {missing_total} {config.timeframe} regular-session bar(s).",
                    symbol=symbol,
                    missing_count=missing_total,
                    missing_sample=sample,
                )
            )
    return issues


def validate_bars(frame: pd.DataFrame, config: LabConfig) -> ValidationReport:
    issues: list[ValidationIssue] = []
    issues.extend(validate_schema(frame))
    issues.extend(validate_timezone(frame, require_utc=config.require_utc_timestamps))
    issues.extend(validate_chronological_order(frame))
    issues.extend(validate_duplicates(frame))
    issues.extend(validate_ohlc(frame))
    issues.extend(validate_volume(frame))
    issues.extend(validate_session_alignment(frame, config))
    issues.extend(validate_missing_bars(frame, config))

    if frame.empty:
        issues.append(
            _issue("empty_dataset", "error", "No normalized bars were available to validate.")
        )

    error_count = sum(1 for issue in issues if issue.severity == "error")
    warning_count = sum(1 for issue in issues if issue.severity == "warning")
    symbols = tuple(sorted({str(symbol) for symbol in frame["symbol"]})) if "symbol" in frame.columns and not frame.empty else tuple()
    return ValidationReport(
        schema_version=SCHEMA_VERSION,
        passed=error_count == 0,
        error_count=error_count,
        warning_count=warning_count,
        row_count=int(len(frame)),
        symbols=symbols,
        issues=tuple(issues),
        assumptions_path=ASSUMPTIONS_RELATIVE_PATH,
        generated_at_utc=datetime.now(timezone.utc).isoformat(),
    )


def report_to_dict(report: ValidationReport) -> dict[str, object]:
    return {
        "schema_version": report.schema_version,
        "passed": report.passed,
        "error_count": report.error_count,
        "warning_count": report.warning_count,
        "row_count": report.row_count,
        "symbols": list(report.symbols),
        "assumptions_path": report.assumptions_path,
        "generated_at_utc": report.generated_at_utc,
        "issues": [
            {
                "check": issue.check,
                "severity": issue.severity,
                "message": issue.message,
                "symbol": issue.symbol,
                "timestamp_utc": issue.timestamp_utc,
                "details": issue.details,
            }
            for issue in report.issues
        ],
    }
