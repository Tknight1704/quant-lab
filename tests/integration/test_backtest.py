from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from quant_lab.backtest import load_backtest_bars, run_backtest
from quant_lab.cli import main
from quant_lab.errors import BacktestError
from quant_lab.strategy import HoldCashFixture
from tests.conftest import complete_daily_bars, store_raw_bars


def test_backtest_reads_duckdb_store(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    store_raw_bars(lab_config, bars)
    loaded = load_backtest_bars(lab_config)
    assert len(loaded) == len(bars)
    result = run_backtest(lab_config)
    assert result.fill_count == 1
    assert result.fills[0].side == "buy"
    assert result.fills[0].symbol == "SPY"
    assert result.output_dir is not None
    output = Path(result.output_dir)
    assert (output / "summary.json").is_file()
    assert (output / "equity_curve.csv").is_file()
    assert (output / "fills.csv").is_file()
    summary = (output / "summary.json").read_text(encoding="utf-8")
    assert "not alpha" in summary
    assert "Educational simulation only" in summary


def test_backtest_reads_parquet_store(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    store_raw_bars(lab_config, bars)
    parquet_config = replace(lab_config, backtest_store="parquet")
    loaded = load_backtest_bars(parquet_config)
    assert len(loaded) == len(bars)
    result = run_backtest(parquet_config, strategy=HoldCashFixture())
    assert result.store == "parquet"
    assert result.fill_count == 0
    assert result.final_equity == parquet_config.initial_cash


def test_cli_backtest_uses_stored_fixture_bars(lab_config, monkeypatch: pytest.MonkeyPatch) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    store_raw_bars(lab_config, bars)
    monkeypatch.setattr("quant_lab.cli.load_config", lambda _path: lab_config)
    exit_code = main(["backtest", "--config", str(lab_config.config_path)])
    assert exit_code == 0


def test_backtest_missing_store_exits_with_error(lab_config, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("quant_lab.cli.load_config", lambda _path: lab_config)
    exit_code = main(["backtest", "--config", str(lab_config.config_path)])
    assert exit_code == 1


def test_empty_match_raises(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    store_raw_bars(lab_config, bars)
    other = replace(lab_config, symbols=("MSFT",))
    with pytest.raises(BacktestError, match="No normalized bars matched"):
        load_backtest_bars(other)
