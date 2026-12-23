"""Shared fixtures. Automated tests must not open network connections."""

from __future__ import annotations

import socket
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

from quant_lab.bars import frame_to_bars
from quant_lab.calendar import expected_daily_timestamp_utc, expected_sessions
from quant_lab.config import LabConfig, load_config
from quant_lab.models import Bar, BarsQuery, RawBar
from quant_lab.normalize import normalize_bars
from quant_lab.storage import write_duckdb_catalog, write_parquet


NY = ZoneInfo("America/New_York")


@pytest.fixture(autouse=True)
def block_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("Network access is disabled in automated tests.")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)


@pytest.fixture
def project_root() -> Path:
    return Path(__file__).resolve().parents[1]


def make_daily_bar(
    symbol: str,
    session: date,
    *,
    open_px: float = 100.0,
    high_px: float = 101.0,
    low_px: float = 99.0,
    close_px: float = 100.5,
    volume: float = 1_000_000.0,
) -> RawBar:
    timestamp = expected_daily_timestamp_utc(session, "America/New_York")
    return RawBar(
        symbol=symbol,
        timestamp=timestamp,
        open=open_px,
        high=high_px,
        low=low_px,
        close=close_px,
        volume=volume,
        trade_count=10_000.0,
        vwap=100.25,
    )


class FakeBarsClient:
    def __init__(self, bars: list[RawBar], *, error: Exception | None = None) -> None:
        self.bars = bars
        self.error = error
        self.calls: list[BarsQuery] = []

    def get_bars(self, query: BarsQuery) -> list[RawBar]:
        self.calls.append(query)
        if self.error is not None:
            raise self.error
        wanted = set(query.symbols)
        return [bar for bar in self.bars if bar.symbol in wanted]


def complete_daily_bars(symbols: tuple[str, ...], start: date, end: date) -> list[RawBar]:
    sessions = expected_sessions("XNYS", start, end)
    bars: list[RawBar] = []
    for symbol in symbols:
        for session in sessions:
            bars.append(make_daily_bar(symbol, session))
    return bars


def write_temp_config(tmp_path: Path, project_root: Path, **overrides: object) -> Path:
    text = (project_root / "config" / "default.yaml").read_text(encoding="utf-8")
    config_path = tmp_path / "config.yaml"
    # Keep the project's YAML, then rewrite storage paths into the temp directory.
    config_path.write_text(text, encoding="utf-8")
    loaded = load_config(config_path, project_root=project_root)
    _ = loaded
    storage_root = tmp_path / "data"
    replacements = {
        "root: data": f"root: {storage_root.as_posix()}",
        "parquet_dir: data/parquet": f"parquet_dir: {(storage_root / 'parquet').as_posix()}",
        "duckdb_path: data/catalog.duckdb": f"duckdb_path: {(storage_root / 'catalog.duckdb').as_posix()}",
        "reports_dir: data/reports": f"reports_dir: {(storage_root / 'reports').as_posix()}",
        "backtest_dir: data/backtests": f"backtest_dir: {(storage_root / 'backtests').as_posix()}",
        'start: "2024-01-02"': 'start: "2024-01-02"',
        'end: "2024-03-28"': 'end: "2024-01-12"',
        "    - SPY\n    - AAPL": "    - SPY",
    }
    updated = text
    for old, new in replacements.items():
        if old not in updated:
            raise AssertionError(f"Could not rewrite config fragment: {old}")
        updated = updated.replace(old, new)
    for key, value in overrides.items():
        updated += f"\n# override {key}={value}\n"
    config_path.write_text(updated, encoding="utf-8")
    return config_path


@pytest.fixture
def lab_config(tmp_path: Path, project_root: Path) -> LabConfig:
    config_path = write_temp_config(tmp_path, project_root)
    return load_config(config_path, project_root=project_root)


def make_sim_bar(
    symbol: str,
    session: date,
    *,
    open_px: float,
    high_px: float,
    low_px: float,
    close_px: float,
    volume: float = 1_000_000.0,
) -> Bar:
    timestamp = expected_daily_timestamp_utc(session, "America/New_York")
    return Bar(
        symbol=symbol,
        timestamp_utc=timestamp,
        session_date=session,
        open=open_px,
        high=high_px,
        low=low_px,
        close=close_px,
        volume=volume,
        timeframe="1Day",
        feed="iex",
        adjustment="raw",
        source="alpaca",
        trade_count=10_000.0,
        vwap=(open_px + close_px) / 2.0,
    )


def store_raw_bars(config: LabConfig, bars: list[RawBar]) -> None:
    frame = normalize_bars(
        bars,
        timeframe=config.timeframe,
        feed=config.feed,
        adjustment=config.adjustment,
        source=config.source,
        market_timezone=config.market_timezone,
    )
    write_parquet(frame, config.parquet_dir)
    write_duckdb_catalog(
        duckdb_path=config.duckdb_path,
        parquet_dir=config.parquet_dir,
        frame=frame,
        ingest_meta={
            "source": config.source,
            "feed": config.feed,
            "adjustment": config.adjustment,
            "timeframe": config.timeframe,
            "symbols": list(config.symbols),
            "start": config.start.isoformat(),
            "end": config.end.isoformat(),
            "notes": "fixture bars for backtest tests",
        },
    )


def normalized_fixture_bars(config: LabConfig, bars: list[RawBar]) -> tuple[Bar, ...]:
    frame = normalize_bars(
        bars,
        timeframe=config.timeframe,
        feed=config.feed,
        adjustment=config.adjustment,
        source=config.source,
        market_timezone=config.market_timezone,
    )
    return frame_to_bars(
        frame,
        symbols=config.symbols,
        timeframe=config.timeframe,
        start=config.start,
        end=config.end,
    )
