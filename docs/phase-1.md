# Phase 1 deliverable notes

Educational historical-data pipeline only. Later phases (strategies, backtests, hypothesis generation, dashboards) are out of scope.

## Windows Command Prompt install

```bat
cd path\to\quant-lab
py -3.13 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

Set credentials in the same Command Prompt session, or place them in a local `.env` file that is not committed:

```bat
set APCA_API_KEY_ID=your_key_id
set APCA_API_SECRET_KEY=your_secret_key
```

## Commands

```bat
python -m pytest
python -m quant_lab --config config\default.yaml ingest
python -m quant_lab --config config\default.yaml validate
python -m quant_lab --config config\default.yaml run
```

`ingest` and `run` call Alpaca's historical data API and need credentials. Automated tests mock the client and do not use the network.

## Expected outputs

- Tests: pytest reports all collected tests passed, with no live HTTP calls.
- Ingest: JSON summary with `row_count`, Parquet paths under `data\parquet`, and DuckDB path `data\catalog.duckdb`.
- Validate: JSON report with `"passed": true` when the stored sample matches the configured sessions and schema checks. A written copy is saved to `data\reports\validation-report.json`.
- Failures: non-zero exit code. Exit code 2 means validation errors. Secrets are not printed.

## Acceptance criteria

- Modular Python package with type annotations, structured logging, explicit errors, and version-controlled config.
- Historical bars ingested from Alpaca market data using environment credentials only.
- Bars normalized to schema `bars.v1` and stored as Parquet plus a DuckDB catalog.
- Validation covers missing bars, duplicates, timezone/session alignment, OHLC consistency, non-negative volume, and chronological order.
- Assumptions for adjustment, survivorship, and point-in-time coverage are written in `docs/data-assumptions.md`.
- Unit and integration tests mock Alpaca. Automated tests make no network calls and submit no orders.

## Known limitations

- The user's original local `alpaca_client.py` is not in this repository; Phase 1 uses the wrapper in `src/quant_lab/alpaca_client.py`.
- Default feed is IEX. IEX history can miss prints that consolidated SIP data would include.
- Default adjustment is raw/unadjusted.
- The configured symbol list is not a survivorship-free universe.
- Point-in-time identifier mapping is off unless `data.asof` is set.
- 1Hour alignment assumes a regular-session grid starting at the official open; vendor hourly labeling can differ and should be reviewed before using hourly research samples.
- This phase does not implement strategies, backtests, or performance claims.
