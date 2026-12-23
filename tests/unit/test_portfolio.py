from __future__ import annotations

from datetime import datetime, timezone

import pytest

from quant_lab.errors import BacktestError
from quant_lab.models import TargetWeight
from quant_lab.portfolio import Portfolio

TS = datetime(2024, 1, 3, 5, 0, tzinfo=timezone.utc)


def test_buy_reduces_cash_and_records_long_shares() -> None:
    book = Portfolio(10_000.0)
    fills = book.rebalance(
        (TargetWeight("SPY", 1.0),),
        marks={"SPY": 100.0},
        fill_prices={"SPY": 100.0},
        timestamp_utc=TS,
        commission_bps=0.0,
        slippage_bps=0.0,
        integer_shares=True,
    )
    assert len(fills) == 1
    assert fills[0].side == "buy"
    assert fills[0].quantity == 100.0
    assert book.cash == 0.0
    assert book.shares("SPY") == 100.0
    assert book.equity({"SPY": 110.0}) == 11_000.0


def test_cannot_spend_more_cash_than_available() -> None:
    book = Portfolio(150.0)
    fills = book.rebalance(
        (TargetWeight("SPY", 1.0),),
        marks={"SPY": 100.0},
        fill_prices={"SPY": 100.0},
        timestamp_utc=TS,
        commission_bps=0.0,
        slippage_bps=0.0,
        integer_shares=True,
    )
    assert fills[0].quantity == 1.0
    assert book.cash == 50.0
    assert book.shares("SPY") == 1.0


def test_short_sale_is_rejected() -> None:
    book = Portfolio(10_000.0)
    with pytest.raises(BacktestError, match="Short selling"):
        book.rebalance(
            (TargetWeight("SPY", -1.0),),
            marks={"SPY": 100.0},
            fill_prices={"SPY": 100.0},
            timestamp_utc=TS,
            commission_bps=0.0,
            slippage_bps=0.0,
            integer_shares=True,
        )


def test_sell_returns_cash_and_cannot_oversell() -> None:
    book = Portfolio(10_000.0)
    book.rebalance(
        (TargetWeight("SPY", 1.0),),
        marks={"SPY": 100.0},
        fill_prices={"SPY": 100.0},
        timestamp_utc=TS,
        commission_bps=0.0,
        slippage_bps=0.0,
        integer_shares=True,
    )
    fills = book.rebalance(
        (),
        marks={"SPY": 110.0},
        fill_prices={"SPY": 110.0},
        timestamp_utc=TS,
        commission_bps=0.0,
        slippage_bps=0.0,
        integer_shares=True,
    )
    assert fills[0].side == "sell"
    assert fills[0].quantity == 100.0
    assert book.shares("SPY") == 0.0
    assert book.cash == 11_000.0


def test_commission_is_debited_from_cash() -> None:
    book = Portfolio(10_000.0)
    fills = book.rebalance(
        (TargetWeight("SPY", 0.5),),
        marks={"SPY": 100.0},
        fill_prices={"SPY": 100.0},
        timestamp_utc=TS,
        commission_bps=10.0,
        slippage_bps=0.0,
        integer_shares=True,
    )
    assert fills[0].quantity == 50.0
    assert fills[0].commission == pytest.approx(5.0)
    assert book.cash == pytest.approx(10_000.0 - 5_000.0 - 5.0)
