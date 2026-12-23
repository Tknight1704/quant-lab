"""Phase 1 orchestration: ingest, normalize, store, and validate."""

from __future__ import annotations

import json
from pathlib import Path

from quant_lab.alpaca_client import AlpacaHistoricalBarsClient, HistoricalBarsClient
from quant_lab.config import LabConfig
from quant_lab.credentials import load_credentials
from quant_lab.errors import ValidationFailed
from quant_lab.logging_setup import get_logger, log_event
from quant_lab.models import BarsQuery, ValidationReport
from quant_lab.normalize import normalize_bars
from quant_lab.storage import (
    read_bars_from_duckdb,
    write_duckdb_catalog,
    write_parquet,
    write_validation_tables,
)
from quant_lab.validate import report_to_dict, validate_bars

logger = get_logger(__name__)


def build_query(config: LabConfig) -> BarsQuery:
    return BarsQuery(
        symbols=config.symbols,
        timeframe=config.timeframe,
        start=config.start,
        end=config.end,
        feed=config.feed,
        adjustment=config.adjustment,
        asof=config.asof,
    )


def default_client(config: LabConfig) -> AlpacaHistoricalBarsClient:
    credentials = load_credentials(dotenv_path=config.project_root / ".env")
    log_event(
        logger,
        20,
        "credentials_loaded",
        "Loaded Alpaca credentials from environment variables",
        key_env_name=credentials.key_env_name,
        secret_env_name=credentials.secret_env_name,
    )
    return AlpacaHistoricalBarsClient(
        credentials, market_timezone=config.market_timezone
    )


def ingest(config: LabConfig, client: HistoricalBarsClient | None = None) -> dict[str, object]:
    bars_client = client if client is not None else default_client(config)
    query = build_query(config)
    log_event(
        logger,
        20,
        "ingest_started",
        "Starting historical bar ingestion",
        symbols=list(config.symbols),
        timeframe=config.timeframe,
        start=config.start.isoformat(),
        end=config.end.isoformat(),
    )
    raw_bars = bars_client.get_bars(query)
    frame = normalize_bars(
        raw_bars,
        timeframe=config.timeframe,
        feed=config.feed,
        adjustment=config.adjustment,
        source=config.source,
        market_timezone=config.market_timezone,
    )
    parquet_files = write_parquet(frame, config.parquet_dir)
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
            "notes": (
                "Phase 1 ingest. Educational research only. "
                "See docs/data-assumptions.md."
            ),
        },
    )
    summary = {
        "row_count": int(len(frame)),
        "symbol_count": int(frame["symbol"].nunique()) if not frame.empty else 0,
        "parquet_files": [str(path) for path in parquet_files],
        "duckdb_path": str(config.duckdb_path),
        "parquet_dir": str(config.parquet_dir),
    }
    log_event(logger, 20, "ingest_finished", "Historical ingestion finished", **summary)
    return summary


def validate_stored(config: LabConfig) -> ValidationReport:
    frame = read_bars_from_duckdb(config.duckdb_path)
    report = validate_bars(frame, config)
    payload = report_to_dict(report)
    config.reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = config.reports_dir / "validation-report.json"
    report_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    write_validation_tables(config.duckdb_path, payload)
    log_event(
        logger,
        20 if report.passed else 40,
        "validation_finished",
        "Validation finished",
        passed=report.passed,
        error_count=report.error_count,
        warning_count=report.warning_count,
        report_path=str(report_path),
    )
    if config.fail_on_error and not report.passed:
        raise ValidationFailed(
            f"Validation failed with {report.error_count} error(s). "
            f"See {report_path}."
        )
    return report


def run_pipeline(
    config: LabConfig, client: HistoricalBarsClient | None = None
) -> tuple[dict[str, object], ValidationReport]:
    summary = ingest(config, client=client)
    report = validate_stored(config)
    return summary, report
