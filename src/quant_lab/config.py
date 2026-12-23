"""Load and validate version-controlled YAML configuration."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from quant_lab.errors import ConfigError

SUPPORTED_TIMEFRAMES = frozenset(
    {"1Min", "5Min", "15Min", "30Min", "1Hour", "1Day"}
)
SUPPORTED_FEEDS = frozenset({"iex", "sip"})
SUPPORTED_ADJUSTMENTS = frozenset({"raw", "split", "dividend", "all"})
SUPPORTED_SESSIONS = frozenset({"regular"})
SUPPORTED_MISSING_POLICIES = frozenset({"error", "warning"})
SUPPORTED_SCHEMA_VERSIONS = frozenset({1, 2})
SUPPORTED_BACKTEST_STORES = frozenset({"duckdb", "parquet"})
SUPPORTED_FILL_POLICIES = frozenset({"next_open"})
SUPPORTED_FIXTURE_RULES = frozenset({"hold_cash", "buy_and_hold_first_symbol"})


@dataclass(frozen=True, slots=True)
class LabConfig:
    schema_version: int
    source: str
    feed: str
    adjustment: str
    timeframe: str
    symbols: tuple[str, ...]
    start: date
    end: date
    market_timezone: str
    exchange: str
    session: str
    asof: date | None
    storage_root: Path
    parquet_dir: Path
    duckdb_path: Path
    reports_dir: Path
    log_level: str
    log_json: bool
    fail_on_error: bool
    missing_bars: str
    require_utc_timestamps: bool
    lab_phase: int
    backtest_store: str
    initial_cash: float
    fill_policy: str
    commission_bps: float
    slippage_bps: float
    integer_shares: bool
    fixture_rule: str
    backtest_dir: Path
    config_path: Path
    project_root: Path


def _require_mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"Config section '{name}' must be a mapping.")
    return value


def _parse_date(value: Any, field_name: str) -> date:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, str):
        try:
            return date.fromisoformat(value)
        except ValueError as exc:
            raise ConfigError(f"{field_name} must be YYYY-MM-DD, got {value!r}.") from exc
    raise ConfigError(f"{field_name} must be a YYYY-MM-DD date.")


def _as_path(project_root: Path, value: Any, field_name: str) -> Path:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{field_name} must be a non-empty path string.")
    path = Path(value)
    if not path.is_absolute():
        path = project_root / path
    return path


def find_project_root(start: Path | None = None) -> Path:
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / "pyproject.toml").is_file() and (candidate / "config").is_dir():
            return candidate
    return current


def load_config(path: Path | str | None = None, *, project_root: Path | None = None) -> LabConfig:
    root = project_root.resolve() if project_root is not None else find_project_root()
    config_path = Path(path) if path is not None else root / "config" / "default.yaml"
    if not config_path.is_absolute():
        config_path = (root / config_path).resolve()
    if not config_path.is_file():
        raise ConfigError(f"Configuration file not found: {config_path}")

    try:
        raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Configuration file is not valid YAML: {config_path}") from exc

    data = _require_mapping(raw, "root")
    lab = _require_mapping(data.get("lab", {}), "lab")
    market = _require_mapping(data.get("data"), "data")
    storage = _require_mapping(data.get("storage"), "storage")
    logging_cfg = _require_mapping(data.get("logging", {}), "logging")
    validation = _require_mapping(data.get("validation", {}), "validation")

    schema_version = data.get("schema_version")
    if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
        raise ConfigError("config schema_version must be 1 or 2.")

    source = str(market.get("source", "")).strip().lower()
    if source != "alpaca":
        raise ConfigError("Phase 1 supports data.source = alpaca only.")

    feed = str(market.get("feed", "")).strip().lower()
    if feed not in SUPPORTED_FEEDS:
        raise ConfigError(f"data.feed must be one of {sorted(SUPPORTED_FEEDS)}.")

    adjustment = str(market.get("adjustment", "")).strip().lower()
    if adjustment not in SUPPORTED_ADJUSTMENTS:
        raise ConfigError(
            f"data.adjustment must be one of {sorted(SUPPORTED_ADJUSTMENTS)}."
        )

    timeframe = str(market.get("timeframe", "")).strip()
    if timeframe not in SUPPORTED_TIMEFRAMES:
        raise ConfigError(
            f"data.timeframe must be one of {sorted(SUPPORTED_TIMEFRAMES)}."
        )

    symbols_raw = market.get("symbols")
    if not isinstance(symbols_raw, list) or not symbols_raw:
        raise ConfigError("data.symbols must be a non-empty list.")
    symbols = tuple(str(symbol).strip().upper() for symbol in symbols_raw)
    if any(not symbol for symbol in symbols):
        raise ConfigError("data.symbols cannot contain empty values.")

    start = _parse_date(market.get("start"), "data.start")
    end = _parse_date(market.get("end"), "data.end")
    if end < start:
        raise ConfigError("data.end must be on or after data.start.")

    market_timezone = str(market.get("market_timezone", "America/New_York"))
    exchange = str(market.get("exchange", "XNYS")).strip().upper()
    session = str(market.get("session", "regular")).strip().lower()
    if session not in SUPPORTED_SESSIONS:
        raise ConfigError("Phase 1 supports data.session = regular only.")

    asof_raw = market.get("asof")
    asof = None if asof_raw in (None, "", "null") else _parse_date(asof_raw, "data.asof")

    missing_bars = str(validation.get("missing_bars", "error")).strip().lower()
    if missing_bars not in SUPPORTED_MISSING_POLICIES:
        raise ConfigError("validation.missing_bars must be 'error' or 'warning'.")

    lab_phase_raw = lab.get("phase", 1 if schema_version == 1 else 2)
    try:
        lab_phase = int(lab_phase_raw)
    except (TypeError, ValueError) as exc:
        raise ConfigError("lab.phase must be an integer.") from exc

    backtest = _require_mapping(data.get("backtest", {}), "backtest")
    backtest_store = str(backtest.get("store", "duckdb")).strip().lower()
    if backtest_store not in SUPPORTED_BACKTEST_STORES:
        raise ConfigError("backtest.store must be 'duckdb' or 'parquet'.")

    try:
        initial_cash = float(backtest.get("initial_cash", 100_000.0))
    except (TypeError, ValueError) as exc:
        raise ConfigError("backtest.initial_cash must be a number.") from exc
    if initial_cash <= 0:
        raise ConfigError("backtest.initial_cash must be positive.")

    fill_policy = str(backtest.get("fill", "next_open")).strip().lower()
    if fill_policy not in SUPPORTED_FILL_POLICIES:
        raise ConfigError("backtest.fill must be next_open.")

    try:
        commission_bps = float(backtest.get("commission_bps", 0.0))
        slippage_bps = float(backtest.get("slippage_bps", 0.0))
    except (TypeError, ValueError) as exc:
        raise ConfigError("backtest commission_bps and slippage_bps must be numbers.") from exc
    if commission_bps < 0 or slippage_bps < 0:
        raise ConfigError("backtest commission_bps and slippage_bps must be non-negative.")

    integer_shares = bool(backtest.get("integer_shares", True))
    fixture_rule = str(backtest.get("fixture_rule", "buy_and_hold_first_symbol")).strip().lower()
    if fixture_rule not in SUPPORTED_FIXTURE_RULES:
        raise ConfigError(
            "backtest.fixture_rule must be a mechanical fixture: "
            + ", ".join(sorted(SUPPORTED_FIXTURE_RULES))
            + "."
        )

    backtest_dir_raw = storage.get("backtest_dir", "data/backtests")

    return LabConfig(
        schema_version=int(schema_version),
        source=source,
        feed=feed,
        adjustment=adjustment,
        timeframe=timeframe,
        symbols=symbols,
        start=start,
        end=end,
        market_timezone=market_timezone,
        exchange=exchange,
        session=session,
        asof=asof,
        storage_root=_as_path(root, storage.get("root", "data"), "storage.root"),
        parquet_dir=_as_path(root, storage.get("parquet_dir", "data/parquet"), "storage.parquet_dir"),
        duckdb_path=_as_path(root, storage.get("duckdb_path", "data/catalog.duckdb"), "storage.duckdb_path"),
        reports_dir=_as_path(root, storage.get("reports_dir", "data/reports"), "storage.reports_dir"),
        log_level=str(logging_cfg.get("level", "INFO")),
        log_json=bool(logging_cfg.get("json", True)),
        fail_on_error=bool(validation.get("fail_on_error", True)),
        missing_bars=missing_bars,
        require_utc_timestamps=bool(validation.get("require_utc_timestamps", True)),
        lab_phase=lab_phase,
        backtest_store=backtest_store,
        initial_cash=initial_cash,
        fill_policy=fill_policy,
        commission_bps=commission_bps,
        slippage_bps=slippage_bps,
        integer_shares=integer_shares,
        fixture_rule=fixture_rule,
        backtest_dir=_as_path(root, backtest_dir_raw, "storage.backtest_dir"),
        config_path=config_path,
        project_root=root,
    )
