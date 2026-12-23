from __future__ import annotations

from datetime import date
from pathlib import Path

import duckdb
import pytest

from quant_lab.cli import main
from quant_lab.errors import ValidationFailed
from quant_lab.pipeline import ingest, run_pipeline, validate_stored
from quant_lab.storage import read_bars_from_duckdb
from tests.conftest import FakeBarsClient, complete_daily_bars, make_daily_bar


def test_pipeline_writes_parquet_and_duckdb(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    client = FakeBarsClient(bars)
    summary, report = run_pipeline(lab_config, client=client)
    assert summary["row_count"] == len(bars)
    assert report.passed
    parquet_files = list(Path(lab_config.parquet_dir).rglob("*.parquet"))
    assert parquet_files
    stored = read_bars_from_duckdb(lab_config.duckdb_path)
    assert len(stored) == len(bars)
    connection = duckdb.connect(str(lab_config.duckdb_path), read_only=True)
    try:
        tables = {
            row[0]
            for row in connection.execute(
                "SELECT table_name FROM information_schema.tables WHERE table_schema = 'lab'"
            ).fetchall()
        }
    finally:
        connection.close()
    assert "bars" in tables
    assert "ingest_runs" in tables
    assert client.calls


def test_pipeline_validation_fails_on_missing_bar(lab_config) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    dropped = make_daily_bar("SPY", date(2024, 1, 3)).timestamp
    client = FakeBarsClient([bar for bar in bars if bar.timestamp != dropped])
    ingest(lab_config, client=client)
    with pytest.raises(ValidationFailed):
        validate_stored(lab_config)


def test_cli_run_uses_injected_pipeline(lab_config, monkeypatch: pytest.MonkeyPatch) -> None:
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    fake = FakeBarsClient(bars)

    def fake_default_client(_config):
        return fake

    monkeypatch.setattr("quant_lab.pipeline.default_client", fake_default_client)
    monkeypatch.setattr("quant_lab.cli.load_config", lambda _path: lab_config)
    exit_code = main(["run", "--config", str(lab_config.config_path)])
    assert exit_code == 0
    assert fake.calls


def test_alpaca_wrapper_not_constructed_when_client_injected(lab_config, monkeypatch) -> None:
    def boom(*_args, **_kwargs):
        raise AssertionError("Live Alpaca client must not be constructed in tests.")

    monkeypatch.setattr("quant_lab.pipeline.AlpacaHistoricalBarsClient", boom)
    bars = complete_daily_bars(lab_config.symbols, lab_config.start, lab_config.end)
    summary = ingest(lab_config, client=FakeBarsClient(bars))
    assert summary["row_count"] == len(bars)
