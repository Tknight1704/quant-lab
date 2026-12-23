from __future__ import annotations

from datetime import date

import pytest

from quant_lab.backtest import simulate
from quant_lab.errors import BacktestError, LookAheadError
from quant_lab.models import TargetWeight
from quant_lab.strategy import KEEP_POSITIONS, DecisionContext, HoldCashFixture
from tests.conftest import make_sim_bar


class _EnterWhenCloseAbove:
    name = "fixture_close_threshold"

    def __init__(self, threshold: float) -> None:
        self.threshold = threshold
        self.seen_closes: list[float] = []

    def decide(self, context: DecisionContext):
        last = context.history.last("SPY")
        assert last is not None
        self.seen_closes.append(last.close)
        if last.close > self.threshold:
            return (TargetWeight("SPY", 1.0),)
        return KEEP_POSITIONS


class _FuturePeek:
    name = "fixture_future_peek"

    def __init__(self, future_ts) -> None:
        self.future_ts = future_ts

    def decide(self, context: DecisionContext):
        context.history.bar_at("SPY", self.future_ts)
        return KEEP_POSITIONS


def _path() -> tuple:
    return (
        make_sim_bar("SPY", date(2024, 1, 2), open_px=100, high_px=100, low_px=100, close_px=100),
        make_sim_bar("SPY", date(2024, 1, 3), open_px=100, high_px=200, low_px=100, close_px=200),
        make_sim_bar("SPY", date(2024, 1, 4), open_px=200, high_px=200, low_px=200, close_px=200),
    )


def test_hold_cash_keeps_initial_equity() -> None:
    result = simulate(_path(), strategy=HoldCashFixture(), initial_cash=100_000.0)
    assert result.fill_count == 0
    assert result.final_cash == 100_000.0
    assert result.final_equity == 100_000.0
    assert len(result.equity_curve) == 3
    assert all(point.equity == 100_000.0 for point in result.equity_curve)


def test_decision_fills_at_next_open_not_same_close() -> None:
    bars = _path()
    rule = _EnterWhenCloseAbove(150.0)
    result = simulate(bars, strategy=rule, initial_cash=100_000.0, integer_shares=True)
    assert rule.seen_closes == [100.0, 200.0, 200.0]
    assert result.fill_count == 1
    fill = result.fills[0]
    assert fill.side == "buy"
    assert fill.timestamp_utc == bars[2].timestamp_utc
    assert fill.price == 200.0
    assert fill.quantity == 500.0
    # Filling at the signal bar open of 100 would have bought 1000 shares.
    assert fill.quantity != 1000.0
    assert result.final_equity == 100_000.0


def test_strategy_cannot_read_future_bar() -> None:
    bars = _path()
    rule = _FuturePeek(bars[1].timestamp_utc)
    with pytest.raises(LookAheadError):
        simulate(bars, strategy=rule, initial_cash=100_000.0)


def test_simulation_is_reproducible() -> None:
    bars = _path()
    first = simulate(
        bars,
        strategy=_EnterWhenCloseAbove(150.0),
        initial_cash=100_000.0,
        config_hash="abc",
    )
    second = simulate(
        bars,
        strategy=_EnterWhenCloseAbove(150.0),
        initial_cash=100_000.0,
        config_hash="abc",
    )
    assert first.run_id == second.run_id
    assert first.data_fingerprint == second.data_fingerprint
    assert [point.equity for point in first.equity_curve] == [
        point.equity for point in second.equity_curve
    ]
    assert first.fills == second.fills


def test_unsupported_fill_policy_rejected() -> None:
    with pytest.raises(BacktestError, match="next_open"):
        simulate(
            _path(),
            strategy=HoldCashFixture(),
            initial_cash=100_000.0,
            fill_policy="same_close",
        )


def test_buy_and_hold_uses_second_bar_open() -> None:
    from quant_lab.strategy import BuyAndHoldFixture

    bars = (
        make_sim_bar("SPY", date(2024, 1, 2), open_px=50, high_px=50, low_px=50, close_px=50),
        make_sim_bar("SPY", date(2024, 1, 3), open_px=100, high_px=110, low_px=100, close_px=110),
        make_sim_bar("SPY", date(2024, 1, 4), open_px=110, high_px=120, low_px=110, close_px=120),
    )
    result = simulate(
        bars,
        strategy=BuyAndHoldFixture("SPY"),
        initial_cash=10_000.0,
        integer_shares=True,
    )
    assert result.fill_count == 1
    assert result.fills[0].timestamp_utc == bars[1].timestamp_utc
    assert result.fills[0].price == 100.0
    assert result.fills[0].quantity == 100.0
    assert result.equity_curve[0].equity == 10_000.0
    assert result.final_equity == 12_000.0
