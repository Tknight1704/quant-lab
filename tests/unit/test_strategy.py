from __future__ import annotations

from datetime import date, timedelta

import pytest

from quant_lab.errors import BacktestError, LookAheadError
from quant_lab.models import TargetWeight
from quant_lab.strategy import (
    KEEP_POSITIONS,
    BarHistory,
    BuyAndHoldFixture,
    DecisionContext,
    HoldCashFixture,
    validate_targets,
)
from tests.conftest import make_sim_bar


def _history(asof_session: date, sessions: list[date]) -> BarHistory:
    bars = [
        make_sim_bar("SPY", session, open_px=100, high_px=101, low_px=99, close_px=100.5)
        for session in sessions
        if session <= asof_session
    ]
    asof = bars[-1].timestamp_utc
    return BarHistory(bars, asof)


def test_history_hides_future_bars() -> None:
    first = date(2024, 1, 2)
    second = date(2024, 1, 3)
    history = _history(first, [first, second])
    assert history.last("SPY") is not None
    assert history.last("SPY").session_date == first
    with pytest.raises(LookAheadError, match="at or before t"):
        history.bar_at(
            "SPY",
            make_sim_bar("SPY", second, open_px=1, high_px=1, low_px=1, close_px=1).timestamp_utc,
        )


def test_history_rejects_constructed_future_bar() -> None:
    first = date(2024, 1, 2)
    second = date(2024, 1, 3)
    visible = make_sim_bar("SPY", first, open_px=100, high_px=101, low_px=99, close_px=100)
    future = make_sim_bar("SPY", second, open_px=100, high_px=101, low_px=99, close_px=100)
    with pytest.raises(LookAheadError):
        BarHistory([visible, future], visible.timestamp_utc)


def test_negative_weight_rejected() -> None:
    with pytest.raises(BacktestError, match="Short selling"):
        validate_targets((TargetWeight("SPY", -0.1),))


def test_weight_sum_above_one_rejected() -> None:
    with pytest.raises(BacktestError, match="Leverage"):
        validate_targets((TargetWeight("SPY", 0.6), TargetWeight("AAPL", 0.6)))


def test_buy_and_hold_fixture_enters_once() -> None:
    first = date(2024, 1, 2)
    second = first + timedelta(days=1)
    rule = BuyAndHoldFixture("SPY")
    history = _history(first, [first, second])
    context = DecisionContext(
        asof=history.asof,
        cash=100_000.0,
        equity=100_000.0,
        positions={},
        history=history,
    )
    first_decision = rule.decide(context)
    assert first_decision == (TargetWeight("SPY", 1.0),)
    assert rule.decide(context) is KEEP_POSITIONS


def test_hold_cash_fixture_never_trades() -> None:
    first = date(2024, 1, 2)
    history = _history(first, [first])
    context = DecisionContext(
        asof=history.asof,
        cash=100_000.0,
        equity=100_000.0,
        positions={},
        history=history,
    )
    assert HoldCashFixture().decide(context) is KEEP_POSITIONS
