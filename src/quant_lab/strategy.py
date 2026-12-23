"""Small strategy interface for simulated historical decisions.

Rules shipped with the engine are mechanical test fixtures. They are not
researched strategies, and their historical paths are not alpha.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from quant_lab.errors import BacktestError, LookAheadError
from quant_lab.models import Bar, TargetWeight


class KeepPositions:
    """Sentinel: leave the current simulated book unchanged on this bar."""


KEEP_POSITIONS = KeepPositions()

Decision = Sequence[TargetWeight] | KeepPositions


@dataclass(frozen=True, slots=True)
class DecisionContext:
    """Portfolio snapshot and history visible at decision time ``asof``."""

    asof: datetime
    cash: float
    equity: float
    positions: Mapping[str, float]
    history: BarHistory


class BarHistory:
    """Read-only bars with timestamps at or before ``asof``.

    Any request for a later timestamp raises LookAheadError.
    """

    def __init__(self, bars: Sequence[Bar], asof: datetime) -> None:
        if asof.tzinfo is None:
            raise BacktestError("Decision time must be timezone-aware.")
        visible: list[Bar] = []
        for bar in bars:
            if bar.timestamp_utc > asof:
                raise LookAheadError(
                    "Bar history was constructed with a timestamp after the decision time."
                )
            visible.append(bar)
        self._asof = asof
        self._bars = tuple(visible)
        by_symbol: dict[str, list[Bar]] = {}
        for bar in self._bars:
            by_symbol.setdefault(bar.symbol, []).append(bar)
        self._by_symbol = {symbol: tuple(items) for symbol, items in by_symbol.items()}

    @property
    def asof(self) -> datetime:
        return self._asof

    @property
    def symbols(self) -> tuple[str, ...]:
        return tuple(sorted(self._by_symbol))

    def bars(self, symbol: str | None = None) -> tuple[Bar, ...]:
        if symbol is None:
            return self._bars
        return self._by_symbol.get(symbol.strip().upper(), ())

    def last(self, symbol: str) -> Bar | None:
        series = self.bars(symbol)
        if not series:
            return None
        return series[-1]

    def bar_at(self, symbol: str, timestamp_utc: datetime) -> Bar:
        if timestamp_utc.tzinfo is None:
            raise BacktestError("Bar lookup timestamps must be timezone-aware.")
        if timestamp_utc > self._asof:
            raise LookAheadError(
                "A decision at time t may use only data available at or before t."
            )
        wanted = symbol.strip().upper()
        for bar in self.bars(wanted):
            if bar.timestamp_utc == timestamp_utc:
                return bar
        raise BacktestError(
            f"No bar for {wanted} at {timestamp_utc.isoformat()} in the visible history."
        )


class Strategy(Protocol):
    """Explicit decision interface. Implementations must not read future bars."""

    name: str

    def decide(self, context: DecisionContext) -> Decision:
        """Return target weights, an empty book (all cash), or KEEP_POSITIONS."""


def validate_targets(targets: Sequence[TargetWeight]) -> tuple[TargetWeight, ...]:
    seen: set[str] = set()
    cleaned: list[TargetWeight] = []
    total = 0.0
    for target in targets:
        symbol = target.symbol.strip().upper()
        if not symbol:
            raise BacktestError("Target weights cannot use an empty symbol.")
        if symbol in seen:
            raise BacktestError(f"Duplicate target weight for {symbol}.")
        weight = float(target.weight)
        if weight < 0:
            raise BacktestError(
                f"Short selling is not allowed. Target weight for {symbol} is negative."
            )
        if weight > 1:
            raise BacktestError(
                f"Leverage is not allowed. Target weight for {symbol} exceeds 1."
            )
        seen.add(symbol)
        total += weight
        cleaned.append(TargetWeight(symbol=symbol, weight=weight))
    if total > 1.0 + 1e-12:
        raise BacktestError(
            "Leverage is not allowed. Target weights sum to more than 1."
        )
    return tuple(cleaned)


class HoldCashFixture:
    """Mechanical fixture: remain in cash. Not a researched strategy."""

    name = "hold_cash"

    def decide(self, context: DecisionContext) -> Decision:
        _ = context
        return KEEP_POSITIONS


class BuyAndHoldFixture:
    """Mechanical fixture: allocate once to one symbol, then hold.

    Not a researched strategy. Results are not evidence of alpha.
    """

    name = "buy_and_hold_first_symbol"

    def __init__(self, symbol: str | None = None) -> None:
        self._symbol = symbol.strip().upper() if symbol else None
        self._entered = False

    def decide(self, context: DecisionContext) -> Decision:
        if self._entered:
            return KEEP_POSITIONS
        symbol = self._symbol
        if symbol is None:
            visible = context.history.symbols
            if not visible:
                return KEEP_POSITIONS
            symbol = visible[0]
        if context.history.last(symbol) is None:
            return KEEP_POSITIONS
        self._entered = True
        return (TargetWeight(symbol=symbol, weight=1.0),)


FIXTURE_RULES: dict[str, type[HoldCashFixture] | type[BuyAndHoldFixture]] = {
    HoldCashFixture.name: HoldCashFixture,
    BuyAndHoldFixture.name: BuyAndHoldFixture,
}


def build_fixture_rule(name: str, *, symbols: tuple[str, ...]) -> Strategy:
    key = name.strip().lower()
    if key not in FIXTURE_RULES:
        allowed = ", ".join(sorted(FIXTURE_RULES))
        raise BacktestError(
            f"Unknown fixture rule {name!r}. Phase 2 ships mechanical fixtures only: {allowed}."
        )
    if key == BuyAndHoldFixture.name:
        symbol = symbols[0] if symbols else None
        return BuyAndHoldFixture(symbol)
    return HoldCashFixture()
