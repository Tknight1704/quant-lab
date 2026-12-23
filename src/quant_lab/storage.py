"""Parquet and DuckDB persistence for normalized bars."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

from quant_lab.errors import StorageError
from quant_lab.logging_setup import get_logger, log_event
from quant_lab.schema import BAR_COLUMNS, SCHEMA_NAME, SCHEMA_VERSION

logger = get_logger(__name__)


def parquet_glob(parquet_dir: Path) -> str:
    return (parquet_dir / "**" / "*.parquet").as_posix()


def write_parquet(frame: pd.DataFrame, parquet_dir: Path) -> list[Path]:
    if list(frame.columns) != list(BAR_COLUMNS) and not frame.empty:
        missing = [column for column in BAR_COLUMNS if column not in frame.columns]
        if missing:
            raise StorageError(f"Cannot write Parquet; missing columns: {missing}")

    parquet_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    try:
        if frame.empty:
            empty_path = parquet_dir / "empty" / "bars.parquet"
            empty_path.parent.mkdir(parents=True, exist_ok=True)
            _write_frame(frame.reindex(columns=list(BAR_COLUMNS)), empty_path)
            written.append(empty_path)
            return written

        grouped = frame.groupby(["timeframe", "symbol"], sort=True)
        for (timeframe, symbol), group in grouped:
            target_dir = parquet_dir / f"schema={SCHEMA_VERSION}" / f"timeframe={timeframe}" / f"symbol={symbol}"
            target_dir.mkdir(parents=True, exist_ok=True)
            target = target_dir / "bars.parquet"
            ordered = group.loc[:, list(BAR_COLUMNS)].sort_values(
                ["timestamp_utc"], kind="mergesort"
            )
            _write_frame(ordered, target)
            written.append(target)
    except StorageError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise StorageError(f"Failed to write Parquet under {parquet_dir}") from exc

    log_event(
        logger,
        20,
        "parquet_written",
        "Wrote normalized bars to Parquet",
        files=len(written),
        parquet_dir=str(parquet_dir),
        rows=int(len(frame)),
    )
    return written


def _write_frame(frame: pd.DataFrame, path: Path) -> None:
    table = pa.Table.from_pandas(frame, preserve_index=False)
    metadata = dict(table.schema.metadata or {})
    metadata[b"schema_name"] = SCHEMA_NAME.encode("utf-8")
    metadata[b"schema_version"] = SCHEMA_VERSION.encode("utf-8")
    table = table.replace_schema_metadata(metadata)
    pq.write_table(table, path)


def write_duckdb_catalog(
    *,
    duckdb_path: Path,
    parquet_dir: Path,
    frame: pd.DataFrame,
    ingest_meta: dict[str, object],
) -> None:
    duckdb_path.parent.mkdir(parents=True, exist_ok=True)
    parquet_pattern = parquet_glob(parquet_dir).replace("'", "''")
    try:
        connection = duckdb.connect(str(duckdb_path))
        try:
            connection.execute("CREATE SCHEMA IF NOT EXISTS lab")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS lab.schema_meta (
                    schema_name VARCHAR,
                    schema_version VARCHAR,
                    updated_at_utc TIMESTAMP
                )
                """
            )
            connection.execute("DELETE FROM lab.schema_meta")
            connection.execute(
                "INSERT INTO lab.schema_meta VALUES (?, ?, ?)",
                [SCHEMA_NAME, SCHEMA_VERSION, datetime.now(timezone.utc).replace(tzinfo=None)],
            )
            connection.execute(
                f"""
                CREATE OR REPLACE TABLE lab.bars AS
                SELECT
                    symbol,
                    timestamp_utc,
                    session_date,
                    open,
                    high,
                    low,
                    close,
                    volume,
                    trade_count,
                    vwap,
                    timeframe,
                    feed,
                    adjustment,
                    source
                FROM read_parquet('{parquet_pattern}', hive_partitioning = true, union_by_name = true)
                """
            )
            connection.execute(
                """
                CREATE OR REPLACE VIEW lab.bars_by_symbol AS
                SELECT symbol, COUNT(*) AS bar_count,
                       MIN(timestamp_utc) AS first_ts,
                       MAX(timestamp_utc) AS last_ts
                FROM lab.bars
                GROUP BY symbol
                ORDER BY symbol
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS lab.ingest_runs (
                    run_at_utc TIMESTAMP,
                    source VARCHAR,
                    feed VARCHAR,
                    adjustment VARCHAR,
                    timeframe VARCHAR,
                    symbols VARCHAR,
                    start_date DATE,
                    end_date DATE,
                    row_count BIGINT,
                    parquet_dir VARCHAR,
                    notes VARCHAR
                )
                """
            )
            connection.execute(
                """
                INSERT INTO lab.ingest_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    datetime.now(timezone.utc).replace(tzinfo=None),
                    ingest_meta.get("source"),
                    ingest_meta.get("feed"),
                    ingest_meta.get("adjustment"),
                    ingest_meta.get("timeframe"),
                    json.dumps(ingest_meta.get("symbols")),
                    ingest_meta.get("start"),
                    ingest_meta.get("end"),
                    int(len(frame)),
                    str(parquet_dir),
                    ingest_meta.get("notes", "phase-1 historical ingest"),
                ],
            )
        finally:
            connection.close()
    except Exception as exc:  # noqa: BLE001
        raise StorageError(f"Failed to write DuckDB catalog at {duckdb_path}") from exc

    log_event(
        logger,
        20,
        "duckdb_written",
        "Updated DuckDB catalog",
        duckdb_path=str(duckdb_path),
        rows=int(len(frame)),
    )


def read_bars_from_duckdb(duckdb_path: Path) -> pd.DataFrame:
    if not duckdb_path.is_file():
        raise StorageError(f"DuckDB catalog not found: {duckdb_path}")
    try:
        connection = duckdb.connect(str(duckdb_path), read_only=True)
        try:
            frame = connection.execute(
                "SELECT * FROM lab.bars ORDER BY symbol, timestamp_utc"
            ).df()
        finally:
            connection.close()
    except Exception as exc:  # noqa: BLE001
        raise StorageError(f"Failed to read bars from {duckdb_path}") from exc
    if "timestamp_utc" in frame.columns:
        frame["timestamp_utc"] = pd.to_datetime(frame["timestamp_utc"], utc=True)
    return frame


def write_validation_tables(duckdb_path: Path, report_payload: dict[str, object]) -> None:
    try:
        connection = duckdb.connect(str(duckdb_path))
        try:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS lab.validation_runs (
                    generated_at_utc TIMESTAMP,
                    passed BOOLEAN,
                    error_count INTEGER,
                    warning_count INTEGER,
                    row_count BIGINT,
                    report_json VARCHAR
                )
                """
            )
            connection.execute(
                """
                INSERT INTO lab.validation_runs VALUES (?, ?, ?, ?, ?, ?)
                """,
                [
                    datetime.now(timezone.utc).replace(tzinfo=None),
                    bool(report_payload.get("passed")),
                    int(report_payload.get("error_count", 0)),
                    int(report_payload.get("warning_count", 0)),
                    int(report_payload.get("row_count", 0)),
                    json.dumps(report_payload),
                ],
            )
        finally:
            connection.close()
    except Exception as exc:  # noqa: BLE001
        raise StorageError("Failed to record validation results in DuckDB") from exc
