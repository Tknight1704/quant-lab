from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from quant_lab.alpaca_client import AlpacaHistoricalBarsClient
from quant_lab.credentials import Credentials
from quant_lab.models import BarsQuery


class _Bar:
    def __init__(self) -> None:
        self.symbol = "SPY"
        self.timestamp = datetime(2024, 1, 2, 5, 0, tzinfo=timezone.utc)
        self.open = 100.0
        self.high = 101.0
        self.low = 99.0
        self.close = 100.5
        self.volume = 1000.0
        self.trade_count = 10.0
        self.vwap = 100.2


class _BarSet:
    def __init__(self) -> None:
        self.data = {"SPY": [_Bar()]}


class _Sdk:
    def __init__(self) -> None:
        self.requests: list[object] = []

    def get_stock_bars(self, request: object) -> _BarSet:
        self.requests.append(request)
        return _BarSet()


def test_wrapper_maps_sdk_bars_without_trading_imports() -> None:
    source = Path(__file__).resolve().parents[2] / "src" / "quant_lab" / "alpaca_client.py"
    text = source.read_text(encoding="utf-8")
    assert "TradingClient" not in text
    assert "submit_order" not in text
    assert "alpaca.trading" not in text

    sdk = _Sdk()
    client = AlpacaHistoricalBarsClient(
        Credentials("k", "s", "APCA_API_KEY_ID", "APCA_API_SECRET_KEY"),
        sdk_client=sdk,
    )
    bars = client.get_bars(
        BarsQuery(
            symbols=("SPY",),
            timeframe="1Day",
            start=datetime(2024, 1, 2).date(),
            end=datetime(2024, 1, 2).date(),
            feed="iex",
            adjustment="raw",
        )
    )
    assert len(bars) == 1
    assert bars[0].symbol == "SPY"
    assert bars[0].timestamp.tzinfo is not None
    assert sdk.requests
