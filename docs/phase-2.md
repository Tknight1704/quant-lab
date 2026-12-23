# Phase 2 deliverable notes

Educational historical backtesting only. Strategy research, walk-forward optimization, dashboards, and brokerage observation are out of scope.

## Windows Command Prompt install

```bat
cd path\to\quant-lab
py -3.13 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

The backtest reads bars already stored by Phase 1. Ingest still needs environment credentials. The backtest command itself does not.

```bat
set APCA_API_KEY_ID=your_key_id
set APCA_API_SECRET_KEY=your_secret_key
```

## Commands

```bat
python -m pytest
python -m quant_lab --config config\default.yaml ingest
python -m quant_lab --config config\default.yaml validate
python -m quant_lab --config config\default.yaml backtest
```

Automated tests use fixture bars, mock Alpaca where needed, and make no network calls.

## Expected outputs

- Tests: pytest reports all collected tests passed, with no live HTTP calls.
- Backtest: JSON summary with `run_id`, `fill_count`, `final_equity`, and a disclaimer that the result is not alpha.
- Artifacts under `data\backtests\<run_id>\`: `summary.json`, `equity_curve.csv`, and `fills.csv`.
- Failures: non-zero exit code. Secrets are not printed.

## Acceptance criteria

- Engine reads normalized bars from the Phase 1 Parquet/DuckDB store.
- Processing is chronological. A decision at time t may use only data available at or before t.
- Simulated fills are long-only, with cash accounting and an equity curve.
- Strategy interface is small and explicit. The shipped rules are mechanical fixtures, not researched strategies.
- Config is version-controlled. Logging is structured. Errors are explicit. Types are annotated.
- Unit and integration tests use fixture bars. Automated tests make no network calls and submit no orders.

## Known limitations

- Daily bars are treated as complete at the stored vendor timestamp; fills occur at the next bar open.
- Missing bars defer a pending rebalance; they are not interpolated.
- Default fixture rule buys and holds the first configured symbol after the first completed bar.
- Commission and slippage default to zero.
- No benchmark, risk-adjusted metrics, or later research phases.
- Passing a simulation does not establish alpha.
