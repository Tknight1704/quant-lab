# quant-lab

Educational research laboratory for historical market data and, in later phases, simulated quantitative experiments. This repository currently contains **Phase 1 only**: historical bar ingestion, normalization, Parquet/DuckDB storage, and validation.

Simulated research only. No live brokerage execution, no real capital, and no order submission.

The owner's earlier README text remains in git history. This file is the Phase 1 project README.

## Phase 1 scope

- Read-only Alpaca historical bars (paper/data API keys)
- Stable bar schema `bars.v1`
- Parquet files and a DuckDB catalog
- Validation for missing bars, duplicates, timezone/session alignment, OHLC consistency, non-negative volume, and chronological order
- Written assumptions: [docs/data-assumptions.md](docs/data-assumptions.md)

Strategies, backtests, dashboards, and paper-order observation are not included.

## Windows Command Prompt setup

Target runtime: Windows, Python 3.13.

```bat
cd path\to\quant-lab
py -3.13 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -e ".[dev]"
```

Credentials must come from environment variables. Do not commit `.env`.

```bat
set APCA_API_KEY_ID=your_key_id
set APCA_API_SECRET_KEY=your_secret_key
```

Aliases `ALPACA_API_KEY_ID` / `ALPACA_API_SECRET_KEY` and `ALPACA_API_KEY` / `ALPACA_SECRET_KEY` are also accepted. A local `.env` file may populate the environment; values are never logged.

The user's existing local `alpaca_client.py` is not in this repository. Phase 1 uses `src/quant_lab/alpaca_client.py`.

## Commands

```bat
python -m pytest
python -m quant_lab --config config\default.yaml run
```

See [docs/phase-1.md](docs/phase-1.md) for expected outputs, acceptance criteria, and limitations.

## Research caution

Passing data validation does not establish alpha. Treat later historical results as provisional research evidence only.
