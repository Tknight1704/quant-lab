from __future__ import annotations

from datetime import date, datetime

import pytest

from quant_lab.errors import NormalizeError
from quant_lab.models import RawBar
from quant_lab.normalize import normalize_bars
from quant_lab.schema import BAR_COLUMNS
from tests.conftest import make_daily_bar


def test_normalize_produces_stable_schema() -> None:
    bars = [make_daily_bar("spy", date(2024, 1, 2))]
    frame = normalize_bars(
        bars,
        timeframe="1Day",
        feed="iex",
        adjustment="raw",
        source="alpaca",
        market_timezone="America/New_York",
    )
    assert list(frame.columns) == list(BAR_COLUMNS)
    assert frame.loc[0, "symbol"] == "SPY"
    assert str(frame["timestamp_utc"].dt.tz) == "UTC"
    assert frame.loc[0, "session_date"] == date(2024, 1, 2)


def test_naive_timestamp_rejected() -> None:
    bar = RawBar(
        symbol="SPY",
        timestamp=datetime(2024, 1, 2, 5, 0, 0),
        open=1,
        high=1,
        low=1,
        close=1,
        volume=1,
    )
    with pytest.raises(NormalizeError, match="timezone-naive"):
        normalize_bars(
            [bar],
            timeframe="1Day",
            feed="iex",
            adjustment="raw",
            source="alpaca",
            market_timezone="America/New_York",
        )
