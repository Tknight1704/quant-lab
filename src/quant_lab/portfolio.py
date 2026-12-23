"""Long-only cash accounting for simulated fills.

No leverage, no short selling, no options, and no brokerage orders.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import datetime
from math import floor, isfinite

from quant_lab.errors import BacktestError
from quant_lab.models import Fill, TargetWeight
from quant_lab.strategy import validate_targets

_CASH_EPS = 1e-9
_QTY_EPS = 1e-12


def _finite_positive(name: str, value: float) -> float:
    number = float(value)
    if not isfinite(number) or number <= 0:
        raise BacktestError(f"{name} must be a positive finite number.")
    return number


def _bps_factor(bps: float, *, side: str) -> float:
    if bps < 0 or not isfinite(bps):
        raise BacktestError("commission_bps and slippage_bps must be finite and non-negative.")
    fraction = bps / 10_000.0
    if side == "buy":
        return 1.0 + fraction
    return 1.0 - fraction


def _round_quantity(quantity: float, integer_shares: bool) -> float:
    if quantity <= 0:
        return 0.0
    if integer_shares:
        return float(floor(quantity + 1e-12))
    return float(quantity)


class Portfolio:
    """Cash and long share inventory for one simulated account."""

    def __init__(self, cash: float) -> None:
        self.cash = _finite_positive("initial cash", cash)
        self._positions: dict[str, float] = {}

    @property
    def positions(self) -> dict[str, float]:
        return dict(self._positions)

    def shares(self, symbol: str) -> float:
        return float(self._positions.get(symbol.strip().upper(), 0.0))

    def market_value(self, marks: Mapping[str, float]) -> float:
        total = 0.0
        for symbol, quantity in self._positions.items():
            if quantity <= _QTY_EPS:
                continue
            if symbol not in marks:
                raise BacktestError(f"No mark price available for held symbol {symbol}.")
            price = float(marks[symbol])
            if not isfinite(price) or price <= 0:
                raise BacktestError(f"Invalid mark price for {symbol}.")
            total += quantity * price
        return total

    def equity(self, marks: Mapping[str, float]) -> float:
        return self.cash + self.market_value(marks)

    def snapshot_positions(self) -> tuple[tuple[str, float], ...]:
        return tuple(
            sorted((symbol, qty) for symbol, qty in self._positions.items() if qty > _QTY_EPS)
        )

    def intended_shares(
        self,
        targets: Sequence[TargetWeight],
        marks: Mapping[str, float],
        *,
        integer_shares: bool,
    ) -> dict[str, float]:
        desired = validate_targets(targets)
        equity = self.equity(marks) if self._positions else self.cash
        wanted: dict[str, float] = {symbol: 0.0 for symbol in self._positions}
        for target in desired:
            if target.weight == 0:
                wanted[target.symbol] = 0.0
                continue
            if target.symbol not in marks:
                raise BacktestError(f"No mark price available to size {target.symbol}.")
            raw_qty = (target.weight * equity) / float(marks[target.symbol])
            wanted[target.symbol] = _round_quantity(raw_qty, integer_shares)
        return wanted

    def symbols_needing_trade(
        self,
        targets: Sequence[TargetWeight],
        marks: Mapping[str, float],
        *,
        integer_shares: bool,
    ) -> set[str]:
        wanted = self.intended_shares(targets, marks, integer_shares=integer_shares)
        needed: set[str] = set()
        symbols = set(wanted) | set(self._positions)
        for symbol in symbols:
            held = self.shares(symbol)
            target_qty = wanted.get(symbol, 0.0)
            if abs(target_qty - held) > _QTY_EPS:
                needed.add(symbol)
        return needed

    def rebalance(
        self,
        targets: Sequence[TargetWeight],
        *,
        marks: Mapping[str, float],
        fill_prices: Mapping[str, float],
        timestamp_utc: datetime,
        commission_bps: float,
        slippage_bps: float,
        integer_shares: bool,
    ) -> list[Fill]:
        desired = validate_targets(targets)
        valuation = {
            symbol: _finite_positive(f"mark price for {symbol}", price)
            for symbol, price in marks.items()
        }
        tradable = {
            symbol: _finite_positive(f"fill price for {symbol}", price)
            for symbol, price in fill_prices.items()
        }
        wanted = self.intended_shares(desired, valuation, integer_shares=integer_shares)

        fills: list[Fill] = []
        # Sell first so proceeds can fund later buys. Long-only: never sell more than held.
        for symbol, target_qty in sorted(wanted.items()):
            held = self.shares(symbol)
            if target_qty + _QTY_EPS >= held:
                continue
            if symbol not in tradable:
                raise BacktestError(
                    f"Cannot sell {symbol}: no bar open is available at {timestamp_utc.isoformat()}."
                )
            fills.append(
                self._sell(
                    symbol,
                    held - target_qty,
                    tradable[symbol],
                    timestamp_utc=timestamp_utc,
                    commission_bps=commission_bps,
                    slippage_bps=slippage_bps,
                    integer_shares=integer_shares,
                )
            )

        for target in desired:
            target_qty = wanted.get(target.symbol, 0.0)
            held = self.shares(target.symbol)
            if target_qty <= held + _QTY_EPS:
                continue
            if target.symbol not in tradable:
                raise BacktestError(
                    f"Cannot buy {target.symbol}: no bar open is available at {timestamp_utc.isoformat()}."
                )
            fills.append(
                self._buy(
                    target.symbol,
                    target_qty - held,
                    tradable[target.symbol],
                    timestamp_utc=timestamp_utc,
                    commission_bps=commission_bps,
                    slippage_bps=slippage_bps,
                    integer_shares=integer_shares,
                )
            )

        if self.cash < -_CASH_EPS:
            raise BacktestError("Cash accounting produced a negative balance; leverage is not allowed.")
        if self.cash < 0:
            self.cash = 0.0
        for symbol, quantity in self._positions.items():
            if quantity < -_QTY_EPS:
                raise BacktestError(f"Short position in {symbol} is not allowed.")
        return fills

    def _buy(
        self,
        symbol: str,
        quantity: float,
        raw_price: float,
        *,
        timestamp_utc: datetime,
        commission_bps: float,
        slippage_bps: float,
        integer_shares: bool,
    ) -> Fill:
        price = raw_price * _bps_factor(slippage_bps, side="buy")
        commission_rate = commission_bps / 10_000.0
        unit_cost = price * (1.0 + commission_rate)
        affordable = self.cash / unit_cost if unit_cost > 0 else 0.0
        qty = min(quantity, affordable)
        qty = _round_quantity(qty, integer_shares)
        if qty <= _QTY_EPS:
            raise BacktestError(f"Insufficient cash to buy {symbol} without leverage.")
        notional = qty * price
        commission = notional * commission_rate
        cost = notional + commission
        if cost - self.cash > _CASH_EPS:
            raise BacktestError(f"Buy of {symbol} would require cash that is not available.")
        self.cash -= cost
        self._positions[symbol] = self.shares(symbol) + qty
        return Fill(
            timestamp_utc=timestamp_utc,
            symbol=symbol,
            side="buy",
            quantity=qty,
            price=price,
            commission=commission,
            cash_after=self.cash,
        )

    def _sell(
        self,
        symbol: str,
        quantity: float,
        raw_price: float,
        *,
        timestamp_utc: datetime,
        commission_bps: float,
        slippage_bps: float,
        integer_shares: bool,
    ) -> Fill:
        held = self.shares(symbol)
        qty = min(quantity, held)
        qty = _round_quantity(qty, integer_shares) if integer_shares else qty
        if qty <= _QTY_EPS:
            raise BacktestError(f"Cannot sell {symbol}: no long shares are held.")
        if qty - held > _QTY_EPS:
            raise BacktestError(f"Short selling is not allowed for {symbol}.")
        price = raw_price * _bps_factor(slippage_bps, side="sell")
        if price <= 0:
            raise BacktestError(f"Sell price for {symbol} is not positive after slippage.")
        notional = qty * price
        commission = notional * (commission_bps / 10_000.0)
        proceeds = notional - commission
        if proceeds < 0:
            raise BacktestError(f"Sell commission exceeds proceeds for {symbol}.")
        self.cash += proceeds
        remaining = held - qty
        if remaining <= _QTY_EPS:
            self._positions.pop(symbol, None)
        else:
            self._positions[symbol] = remaining
        return Fill(
            timestamp_utc=timestamp_utc,
            symbol=symbol,
            side="sell",
            quantity=qty,
            price=price,
            commission=commission,
            cash_after=self.cash,
        )
