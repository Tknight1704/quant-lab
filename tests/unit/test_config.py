from __future__ import annotations

from pathlib import Path

import pytest

from quant_lab.config import load_config
from quant_lab.errors import ConfigError


def test_default_config_loads(project_root: Path) -> None:
    config = load_config(project_root / "config" / "default.yaml", project_root=project_root)
    assert config.schema_version == 2
    assert config.source == "alpaca"
    assert config.timeframe == "1Day"
    assert "SPY" in config.symbols
    assert config.adjustment == "raw"
    assert config.feed == "iex"
    assert config.lab_phase == 2
    assert config.backtest_store == "duckdb"
    assert config.fill_policy == "next_open"
    assert config.fixture_rule == "buy_and_hold_first_symbol"
    assert config.initial_cash == 100000.0


def test_invalid_timeframe_rejected(tmp_path: Path, project_root: Path) -> None:
    original = (project_root / "config" / "default.yaml").read_text(encoding="utf-8")
    broken = original.replace("timeframe: 1Day", "timeframe: 2Day")
    path = tmp_path / "bad.yaml"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(ConfigError, match="timeframe"):
        load_config(path, project_root=project_root)


def test_schema_version_1_still_loads_with_backtest_defaults(
    tmp_path: Path, project_root: Path
) -> None:
    original = (project_root / "config" / "default.yaml").read_text(encoding="utf-8")
    legacy = original.replace("schema_version: 2", "schema_version: 1").replace(
        "phase: 2", "phase: 1"
    )
    path = tmp_path / "legacy.yaml"
    path.write_text(legacy, encoding="utf-8")
    config = load_config(path, project_root=project_root)
    assert config.schema_version == 1
    assert config.fill_policy == "next_open"


def test_short_fixture_rule_rejected(tmp_path: Path, project_root: Path) -> None:
    original = (project_root / "config" / "default.yaml").read_text(encoding="utf-8")
    broken = original.replace(
        "fixture_rule: buy_and_hold_first_symbol",
        "fixture_rule: researched_momentum",
    )
    path = tmp_path / "bad-rule.yaml"
    path.write_text(broken, encoding="utf-8")
    with pytest.raises(ConfigError, match="fixture_rule"):
        load_config(path, project_root=project_root)
