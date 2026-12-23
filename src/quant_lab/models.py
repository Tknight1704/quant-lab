"""Typed records used by ingestion, storage, validation, and backtests."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Literal

Severity = Literal["error", "warning", "info"]


@dataclass(frozen=True, slots=True)
class BarsQuery:
    symbols: tuple[str, ...]
    timeframe: str
    start: date
    end: date
    feed: str
    adjustment: str
    asof: date | None = None


@dataclass(frozen=True, slots=True)
class RawBar:
    symbol: str
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    trade_count: float | None = None
    vwap: float | None = None


@dataclass(frozen=True, slots=True)
class ValidationIssue:
    check: str
    severity: Severity
    message: str
    symbol: str | None = None
    timestamp_utc: str | None = None
    details: dict[str, object] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ValidationReport:
    schema_version: str
    passed: bool
    error_count: int
    warning_count: int
    row_count: int
    symbols: tuple[str, ...]
    issues: tuple[ValidationIssue, ...]
    assumptions_path: str
    generated_at_utc: str


OrderSide = Literal["buy", "sell"]


@dataclass(frozen=True, slots=True)
class Bar:
    """One normalized bar from the Phase 1 store."""

    symbol: str
    timestamp_utc: datetime
    session_date: date
    open: float
    high: float
    low: float
    close: float
    volume: float
    timeframe: str
    feed: str
    adjustment: str
    source: str
    trade_count: float | None = None
    vwap: float | None = None


@dataclass(frozen=True, slots=True)
class TargetWeight:
    """Desired long-only portfolio weight for one symbol.

    Weight is a fraction of marked equity. Zero means flatten the symbol.
    """

    symbol: str
    weight: float


@dataclass(frozen=True, slots=True)
class Fill:
    timestamp_utc: datetime
    symbol: str
    side: OrderSide
    quantity: float
    price: float
    commission: float
    cash_after: float


@dataclass(frozen=True, slots=True)
class EquityPoint:
    timestamp_utc: datetime
    cash: float
    positions_value: float
    equity: float
    positions: tuple[tuple[str, float], ...]


@dataclass(frozen=True, slots=True)
class BacktestResult:
    run_id: str
    fixture_rule: str
    initial_cash: float
    final_cash: float
    final_equity: float
    bar_count: int
    fill_count: int
    equity_curve: tuple[EquityPoint, ...]
    fills: tuple[Fill, ...]
    symbols: tuple[str, ...]
    store: str
    config_fingerprint: str
    data_fingerprint: str
    generated_at_utc: str
    output_dir: str | None = None
