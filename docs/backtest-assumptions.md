# Backtest assumptions and limitations (Phase 2)

These notes describe the historical simulation engine. They are research constraints, not evidence of a trading edge. No result from this engine is alpha.

## Data

- The engine reads normalized `bars.v1` rows from the Phase 1 DuckDB catalog or Parquet files.
- It does not download bars, call Alpaca, or submit orders.
- Bars are filtered to the configured symbols, timeframe, and session-date range.
- Duplicate `(symbol, timestamp_utc)` rows are rejected.
- Missing sessions are not filled or interpolated. A pending simulated rebalance waits until every symbol that must trade has a bar open.

## Chronology and look-ahead

- Bars are processed in timestamp order.
- Daily vendor timestamps are the stored bar labels (midnight America/New_York). The engine treats a bar as complete when that timestamp is processed.
- A decision at time `t` may use only bars with timestamps at or before `t`.
- History objects refuse later timestamps and raise `LookAheadError`.
- Simulated fills use the **next** bar's open (`fill: next_open`). A decision that has seen a bar's close cannot trade at that same close or at that bar's open.
- Unfilled decisions after the last bar are not executed.

## Account and fills

- The account is long-only cash. Target weights must be between 0 and 1, and their sum must not exceed 1.
- Short selling, leverage, options, and margin are rejected.
- Default sizing uses whole shares. Residual cash stays uninvested.
- Optional commission and slippage are basis-point costs on simulated notional. They are modeling assumptions, not a broker schedule.
- Marks after each timestamp use the latest available close for each held symbol.
- The engine records cash, position value, equity, simulated fills, and an equity curve. It does not compute a research performance report.

## Fixture rules

- `buy_and_hold_first_symbol` and `hold_cash` are mechanical fixtures used to exercise the engine.
- They are not researched strategies. Their historical paths are not evidence of alpha.
- Strategy research, hypothesis search, and walk-forward optimization are out of scope for this phase.

## What a completed simulation does not prove

- A finished equity curve means the configured bars were replayed under the documented fill and cash rules.
- It does not prove the vendor tape is complete, that costs are realistic, or that any rule has an economic edge.
- It does not authorize live trading, paper order submission, or promotion of any model.
