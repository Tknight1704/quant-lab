from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pandas as pd

from quant_lab.normalize import normalize_bars
from quant_lab.validate import validate_bars
from tests.conftest import complete_daily_bars, make_daily_bar


def _frame(config, bars):
    return normalize_bars(
        bars,
        timeframe=config.timeframe,
        feed=config.feed,
        adjustment=config.adjustment,
        source=config.source,
        market_timezone=config.market_timezone,
    )


def test_valid_daily_sample_passes(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    report = validate_bars(_frame(lab_config, bars), lab_config)
    assert report.passed
    assert report.error_count == 0
    assert report.assumptions_path == "docs/data-assumptions.md"


def test_missing_bar_detected(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    dropped = make_daily_bar("SPY", date(2024, 1, 3)).timestamp
    bars = [bar for bar in bars if bar.timestamp != dropped]
    report = validate_bars(_frame(lab_config, bars), lab_config)
    assert not report.passed
    assert any(issue.check == "missing_bars" for issue in report.issues)


def test_duplicate_detected(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    bars.append(bars[0])
    report = validate_bars(_frame(lab_config, bars), lab_config)
    assert any(issue.check == "duplicates" for issue in report.issues)


def test_ohlc_inconsistency_detected(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    bad = make_daily_bar("SPY", lab_config.start, high_px=90.0, low_px=99.0)
    bars = [bad if bar.timestamp == bad.timestamp else bar for bar in bars]
    report = validate_bars(_frame(lab_config, bars), lab_config)
    assert any(issue.check == "ohlc_consistency" for issue in report.issues)


def test_negative_volume_detected(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    bad = make_daily_bar("SPY", lab_config.start, volume=-1)
    bars = [bad if bar.timestamp == bad.timestamp else bar for bar in bars]
    report = validate_bars(_frame(lab_config, bars), lab_config)
    assert any(issue.check == "non_negative_volume" for issue in report.issues)


def test_chronological_order_detected(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    frame = _frame(lab_config, bars)
    reversed_frame = frame.iloc[::-1].reset_index(drop=True)
    report = validate_bars(reversed_frame, lab_config)
    assert any(issue.check == "chronological_order" for issue in report.issues)


def test_timezone_naive_column_detected(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    frame = _frame(lab_config, bars)
    frame["timestamp_utc"] = frame["timestamp_utc"].dt.tz_localize(None)
    report = validate_bars(frame, lab_config)
    assert any(issue.check == "timezone" for issue in report.issues)


def test_session_misalignment_detected(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    frame = _frame(lab_config, bars)
    shifted = frame["timestamp_utc"] + pd.Timedelta(hours=1)
    frame["timestamp_utc"] = shifted
    report = validate_bars(frame, lab_config)
    assert any(issue.check == "session_alignment" for issue in report.issues)


def test_weekend_bar_is_session_misaligned(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    weekend = make_daily_bar("SPY", date(2024, 1, 6))
    # 2024-01-06 is a Saturday; fabricate a midnight-ET timestamp anyway.
    weekend = type(weekend)(
        symbol="SPY",
        timestamp=datetime(2024, 1, 6, 5, 0, tzinfo=timezone.utc),
        open=100,
        high=101,
        low=99,
        close=100,
        volume=1,
        trade_count=1,
        vwap=100,
    )
    bars.append(weekend)
    report = validate_bars(_frame(lab_config, bars), lab_config)
    assert any(issue.check == "session_alignment" for issue in report.issues)
    _ = timedelta
