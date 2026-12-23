"""Typed records used by ingestion, storage, and validation."""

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
