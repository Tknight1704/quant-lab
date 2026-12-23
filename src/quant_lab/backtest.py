"""Chronological historical backtest engine.

A decision at time t may use only bars with timestamps at or before t.
Simulated fills are long-only. This is educational research software, not
a brokerage, and it does not submit orders.
"""

from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from quant_lab.bars import frame_to_bars, load_normalized_frame
from quant_lab.config import LabConfig
from quant_lab.errors import BacktestError
from quant_lab.logging_setup import get_logger, log_event
from quant_lab.models import BacktestResult, Bar, EquityPoint, Fill, TargetWeight
from quant_lab.portfolio import Portfolio
from quant_lab.strategy import (
    KEEP_POSITIONS,
    BarHistory,
    Decision,
    DecisionContext,
    KeepPositions,
    Strategy,
    build_fixture_rule,
    validate_targets,
)

logger = get_logger(__name__)

DISCLAIMER = (
    "Educational simulation only. The configured rule is a mechanical fixture, "
    "not a researched strategy. Historical results are not alpha."
)


def _fingerprint(payload: object) -> str:
    encoded = json.dumps(payload, sort_keys=True, default=str, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()


def data_fingerprint(bars: Sequence[Bar]) -> str:
    rows = [
        {
            "symbol": bar.symbol,
            "timestamp_utc": bar.timestamp_utc.isoformat(),
            "open": bar.open,
            "high": bar.high,
            "low": bar.low,
            "close": bar.close,
            "volume": bar.volume,
            "timeframe": bar.timeframe,
        }
        for bar in bars
    ]
    return _fingerprint(rows)


def config_fingerprint(config: LabConfig, fixture_rule: str) -> str:
    return _fingerprint(
        {
            "symbols": list(config.symbols),
            "timeframe": config.timeframe,
            "start": config.start.isoformat(),
            "end": config.end.isoformat(),
            "feed": config.feed,
            "adjustment": config.adjustment,
            "store": config.backtest_store,
            "initial_cash": config.initial_cash,
            "fill": config.fill_policy,
            "commission_bps": config.commission_bps,
            "slippage_bps": config.slippage_bps,
            "integer_shares": config.integer_shares,
            "fixture_rule": fixture_rule,
        }
    )


def load_backtest_bars(config: LabConfig) -> tuple[Bar, ...]:
    frame = load_normalized_frame(
        store=config.backtest_store,
        duckdb_path=config.duckdb_path,
        parquet_dir=config.parquet_dir,
    )
    return frame_to_bars(
        frame,
        symbols=config.symbols,
        timeframe=config.timeframe,
        start=config.start,
        end=config.end,
    )


def run_backtest(
    config: LabConfig,
    *,
    strategy: Strategy | None = None,
    bars: Sequence[Bar] | None = None,
    persist: bool = True,
) -> BacktestResult:
    rule_name = strategy.name if strategy is not None else config.fixture_rule
    active = strategy if strategy is not None else build_fixture_rule(
        config.fixture_rule, symbols=config.symbols
    )
    loaded = tuple(bars) if bars is not None else load_backtest_bars(config)
    if not loaded:
        raise BacktestError("Backtest requires at least one normalized bar.")

    log_event(
        logger,
        20,
        "backtest_started",
        "Starting historical simulation",
        fixture_rule=rule_name,
        store=config.backtest_store,
        bars=len(loaded),
        symbols=list(config.symbols),
        fill=config.fill_policy,
    )

    result = simulate(
        loaded,
        strategy=active,
        initial_cash=config.initial_cash,
        fill_policy=config.fill_policy,
        commission_bps=config.commission_bps,
        slippage_bps=config.slippage_bps,
        integer_shares=config.integer_shares,
        fixture_rule=rule_name,
        store=config.backtest_store,
        config_hash=config_fingerprint(config, rule_name),
    )
    if persist:
        output_dir = write_backtest_outputs(config, result)
        result = BacktestResult(
            run_id=result.run_id,
            fixture_rule=result.fixture_rule,
            initial_cash=result.initial_cash,
            final_cash=result.final_cash,
            final_equity=result.final_equity,
            bar_count=result.bar_count,
            fill_count=result.fill_count,
            equity_curve=result.equity_curve,
            fills=result.fills,
            symbols=result.symbols,
            store=result.store,
            config_fingerprint=result.config_fingerprint,
            data_fingerprint=result.data_fingerprint,
            generated_at_utc=result.generated_at_utc,
            output_dir=str(output_dir),
        )
    log_event(
        logger,
        20,
        "backtest_finished",
        "Historical simulation finished",
        run_id=result.run_id,
        fill_count=result.fill_count,
        equity_points=len(result.equity_curve),
        output_dir=result.output_dir,
    )
    return result


def simulate(
    bars: Sequence[Bar],
    *,
    strategy: Strategy,
    initial_cash: float,
    fill_policy: str = "next_open",
    commission_bps: float = 0.0,
    slippage_bps: float = 0.0,
    integer_shares: bool = True,
    fixture_rule: str | None = None,
    store: str = "memory",
    config_hash: str = "",
) -> BacktestResult:
    if fill_policy != "next_open":
        raise BacktestError("Phase 2 supports fill policy next_open only.")
    ordered = tuple(sorted(bars, key=lambda bar: (bar.timestamp_utc, bar.symbol)))
    if not ordered:
        raise BacktestError("Backtest requires at least one normalized bar.")

    grouped: dict[datetime, list[Bar]] = defaultdict(list)
    for bar in ordered:
        grouped[bar.timestamp_utc].append(bar)
    timestamps = sorted(grouped)

    portfolio = Portfolio(initial_cash)
    last_close: dict[str, float] = {}
    visible: list[Bar] = []
    pending: tuple[TargetWeight, ...] | None = None
    fills: list[Fill] = []
    curve: list[EquityPoint] = []

    for timestamp in timestamps:
        slice_bars = grouped[timestamp]
        opens = {bar.symbol: bar.open for bar in slice_bars}
        closes = {bar.symbol: bar.close for bar in slice_bars}

        if pending is not None:
            marks = dict(last_close)
            marks.update(opens)
            needed = portfolio.symbols_needing_trade(
                pending, marks, integer_shares=integer_shares
            )
            missing_opens = needed - set(opens)
            if missing_opens:
                log_event(
                    logger,
                    20,
                    "fill_deferred",
                    "Deferred simulated rebalance until each traded symbol has a bar open",
                    timestamp_utc=timestamp.isoformat(),
                    missing_symbols=sorted(missing_opens),
                )
            else:
                new_fills = portfolio.rebalance(
                    pending,
                    marks=marks,
                    fill_prices=opens,
                    timestamp_utc=timestamp,
                    commission_bps=commission_bps,
                    slippage_bps=slippage_bps,
                    integer_shares=integer_shares,
                )
                fills.extend(new_fills)
                pending = None

        last_close.update(closes)
        visible.extend(slice_bars)
        marks = dict(last_close)
        equity = portfolio.equity(marks)
        curve.append(
            EquityPoint(
                timestamp_utc=timestamp,
                cash=portfolio.cash,
                positions_value=portfolio.market_value(marks),
                equity=equity,
                positions=portfolio.snapshot_positions(),
            )
        )

        history = BarHistory(tuple(visible), timestamp)
        context = DecisionContext(
            asof=timestamp,
            cash=portfolio.cash,
            equity=equity,
            positions=portfolio.positions,
            history=history,
        )
        decision = strategy.decide(context)
        pending = _normalize_decision(decision)

    data_hash = data_fingerprint(ordered)
    rule = fixture_rule or strategy.name
    run_id = _fingerprint(
        {
            "config": config_hash,
            "data": data_hash,
            "rule": rule,
            "initial_cash": initial_cash,
        }
    )[:16]
    symbols = tuple(sorted({bar.symbol for bar in ordered}))
    return BacktestResult(
        run_id=run_id,
        fixture_rule=rule,
        initial_cash=float(initial_cash),
        final_cash=portfolio.cash,
        final_equity=curve[-1].equity,
        bar_count=len(ordered),
        fill_count=len(fills),
        equity_curve=tuple(curve),
        fills=tuple(fills),
        symbols=symbols,
        store=store,
        config_fingerprint=config_hash,
        data_fingerprint=data_hash,
        generated_at_utc=datetime.now(timezone.utc).isoformat(),
    )


def _normalize_decision(decision: Decision) -> tuple[TargetWeight, ...] | None:
    if isinstance(decision, KeepPositions) or decision is KEEP_POSITIONS:
        return None
    if decision is None:
        raise BacktestError("Strategy decide() must return target weights or KEEP_POSITIONS.")
    return validate_targets(decision)


def result_to_dict(result: BacktestResult) -> dict[str, object]:
    return {
        "status": "completed",
        "disclaimer": DISCLAIMER,
        "run_id": result.run_id,
        "fixture_rule": result.fixture_rule,
        "store": result.store,
        "symbols": list(result.symbols),
        "initial_cash": result.initial_cash,
        "final_cash": result.final_cash,
        "final_equity": result.final_equity,
        "bar_count": result.bar_count,
        "fill_count": result.fill_count,
        "equity_points": len(result.equity_curve),
        "config_fingerprint": result.config_fingerprint,
        "data_fingerprint": result.data_fingerprint,
        "generated_at_utc": result.generated_at_utc,
        "output_dir": result.output_dir,
    }


def write_backtest_outputs(config: LabConfig, result: BacktestResult) -> Path:
    output_dir = config.backtest_dir / result.run_id
    output_dir.mkdir(parents=True, exist_ok=True)
    summary_path = output_dir / "summary.json"
    equity_path = output_dir / "equity_curve.csv"
    fills_path = output_dir / "fills.csv"

    payload = result_to_dict(result)
    payload["output_dir"] = str(output_dir)
    summary_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")

    equity_rows = [
        {
            "timestamp_utc": point.timestamp_utc.isoformat(),
            "cash": point.cash,
            "positions_value": point.positions_value,
            "equity": point.equity,
            "positions": json.dumps({symbol: qty for symbol, qty in point.positions}),
        }
        for point in result.equity_curve
    ]
    pd.DataFrame(equity_rows).to_csv(equity_path, index=False)

    fill_rows = [
        {
            "timestamp_utc": fill.timestamp_utc.isoformat(),
            "symbol": fill.symbol,
            "side": fill.side,
            "quantity": fill.quantity,
            "price": fill.price,
            "commission": fill.commission,
            "cash_after": fill.cash_after,
        }
        for fill in result.fills
    ]
    pd.DataFrame(
        fill_rows,
        columns=[
            "timestamp_utc",
            "symbol",
            "side",
            "quantity",
            "price",
            "commission",
            "cash_after",
        ],
    ).to_csv(fills_path, index=False)

    log_event(
        logger,
        20,
        "backtest_written",
        "Wrote simulated backtest artifacts",
        output_dir=str(output_dir),
        fills=result.fill_count,
        equity_points=len(result.equity_curve),
    )
    return output_dir
