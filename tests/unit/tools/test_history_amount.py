"""A-share daily bars carry the traded value when a caller asks for it.

``fetch_historical`` mapped the price columns of the East Money frame and
its volume, which is in 手 (100-share lots), and dropped 成交额, the traded
value. A ``MarketPanel`` built from that payload has no exact amount, so
``dollar_volume()`` multiplied close by volume and came to about one
hundredth of the traded value (measured on the Tencent bars of 600519 for
2026-12-04: 成交额 was 8,658,151,400 yuan). The average daily dollar
volume that the backtest engine and the paper trader cap their order sizes
by was a hundred times too small.

The payload now carries ``amount`` for callers that ask for it
(``include_amount=True``). The default call keeps its shape, so the payload
that the analysis agents receive as a tool result stays the size it was.
Fake akshare modules only; no network.
"""

from __future__ import annotations

import sys
import types
from datetime import date
from typing import Any

import pandas as pd
import pytest

import app.tools.data.fetcher as fetcher_mod
from app.config import get_settings
from app.quant.data.panel import MarketPanel
from app.tools.data.fetcher import fetch_historical

_DATES = ("2026-09-22", "2026-09-23", "2026-09-24")
_CLOSES = (1620.0, 1640.0, 1660.0)
# East Money contract: 成交量 in 手 (100-share lots); 成交额 in yuan. The
# traded value here is close times shares, so the ratio to close times lots
# is exactly one hundred.
_VOLUME_LOTS = (24_000, 26_500, 25_000)
_AMOUNTS_YUAN = tuple(close * lots * 100 for close, lots in zip(_CLOSES, _VOLUME_LOTS))

_DEFAULT_KEYS = {"symbol", "period", "dates", "open", "high", "low", "close", "volume"}


def _em_frame(*, with_amount: bool = True) -> pd.DataFrame:
    """The frame ``stock_zh_a_hist`` returns: Chinese columns, volume in lots."""
    rows = []
    for i, day in enumerate(_DATES):
        row: dict[str, Any] = {
            "日期": day,
            "开盘": 1600.0 + i * 20.0,
            "收盘": _CLOSES[i],
            "最高": 1625.0 + i * 20.0,
            "最低": 1595.0 + i * 20.0,
            "成交量": _VOLUME_LOTS[i],
        }
        if with_amount:
            row["成交额"] = _AMOUNTS_YUAN[i]
        rows.append(row)
    return pd.DataFrame(rows)


def _tx_frame() -> pd.DataFrame:
    """The frame ``stock_zh_a_hist_tx`` returns: volume in shares, amount in yuan."""
    return pd.DataFrame(
        [
            {
                "date": date.fromisoformat(day),
                "open": 1600.0 + i * 20.0,
                "close": _CLOSES[i],
                "high": 1625.0 + i * 20.0,
                "low": 1595.0 + i * 20.0,
                "volume": _VOLUME_LOTS[i] * 100,
                "amount": _AMOUNTS_YUAN[i],
            }
            for i, day in enumerate(_DATES)
        ]
    )


class _FakeAk:
    """Stands in for the akshare module: East Money fails or answers, Tencent answers."""

    def __init__(self, *, em_frame: pd.DataFrame | None, tx_frame: pd.DataFrame) -> None:
        self.em_calls = 0
        self._em_frame = em_frame
        self._tx_frame = tx_frame

    def stock_zh_a_hist(self, **kwargs: Any) -> pd.DataFrame:
        self.em_calls += 1
        if self._em_frame is None:
            raise ConnectionError("East Money dropped the connection")
        return self._em_frame

    def stock_zh_a_hist_tx(self, **kwargs: Any) -> pd.DataFrame:
        return self._tx_frame


class _DeadYf:
    @staticmethod
    def Ticker(symbol: str):  # noqa: N802 - yfinance API shape
        raise RuntimeError("Too Many Requests")


@pytest.fixture(autouse=True)
def _offline(monkeypatch: pytest.MonkeyPatch):
    """Only the fake akshare module answers; the in-memory cache starts empty."""
    fetcher_mod._cache.clear()
    settings = get_settings()
    monkeypatch.setattr(settings, "finnhub_api_key", None)
    monkeypatch.setattr(settings, "alpha_vantage_key", None)
    yield
    fetcher_mod._cache.clear()


def _install(monkeypatch: pytest.MonkeyPatch, fake: _FakeAk) -> None:
    module = types.ModuleType("akshare")
    module.stock_zh_a_hist = fake.stock_zh_a_hist  # type: ignore[attr-defined]
    module.stock_zh_a_hist_tx = fake.stock_zh_a_hist_tx  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "akshare", module)
    monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=_DeadYf.Ticker))


class TestIncludeAmount:
    @pytest.mark.asyncio
    async def test_east_money_bars_carry_the_traded_value(self, monkeypatch) -> None:
        fake = _FakeAk(em_frame=_em_frame(), tx_frame=_tx_frame())
        _install(monkeypatch, fake)

        result = await fetch_historical("600519", "3y", include_amount=True)

        assert result["amount"] == list(_AMOUNTS_YUAN)
        # The other series are what they were.
        assert result["volume"] == list(_VOLUME_LOTS)
        assert result["close"] == list(_CLOSES)

    @pytest.mark.asyncio
    async def test_tencent_bars_carry_the_same_traded_value(self, monkeypatch) -> None:
        """The production path (East Money blocked): yuan on both sides, no conversion."""
        fake = _FakeAk(em_frame=None, tx_frame=_tx_frame())
        _install(monkeypatch, fake)

        result = await fetch_historical("600519", "3y", include_amount=True)

        assert result["amount"] == list(_AMOUNTS_YUAN)

    @pytest.mark.asyncio
    async def test_the_default_call_keeps_its_shape(self, monkeypatch) -> None:
        """The analysis agents receive this payload as a tool result: no new series."""
        fake = _FakeAk(em_frame=_em_frame(), tx_frame=_tx_frame())
        _install(monkeypatch, fake)

        result = await fetch_historical("600519", "3y")

        assert "amount" not in result
        assert set(result) == _DEFAULT_KEYS

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("em_frame", "expected_provider"),
        [(True, "akshare-eastmoney-cn"), (False, "akshare-tencent-cn")],
    )
    async def test_history_metadata_is_opt_in_and_names_the_selected_leg(
        self, monkeypatch, em_frame, expected_provider
    ) -> None:
        fake = _FakeAk(em_frame=_em_frame() if em_frame else None, tx_frame=_tx_frame())
        _install(monkeypatch, fake)
        plain = await fetch_historical("600519", "3y")
        enriched = await fetch_historical("600519", "3y", include_metadata=True)
        assert set(plain) == _DEFAULT_KEYS
        assert enriched["close"] == plain["close"]
        assert enriched["history_metadata"] == {
            "provider": expected_provider,
            "adjustment_request": "forward_adjusted",
            "adjustment": "unknown",
            "exchange": "unknown",
            "timezone": "unknown",
        }
        assert "history_metadata" not in await fetch_historical("600519", "3y")

    @pytest.mark.asyncio
    async def test_yfinance_default_adjustment_is_unknown_and_cache_is_isolated(self, monkeypatch):
        frame = pd.DataFrame(
            {"Open": [9.0], "High": [11.0], "Low": [8.0], "Close": [10.0], "Volume": [100]},
            index=pd.to_datetime(["2026-09-22"]),
        )
        class Ticker:
            def __init__(self, symbol):
                self.symbol = symbol

            def history(self, **kwargs):
                assert kwargs == {"period": "3y"}
                return frame

        monkeypatch.setitem(sys.modules, "yfinance", types.SimpleNamespace(Ticker=Ticker))
        monkeypatch.setattr(get_settings(), "yfinance_enabled", True)
        enriched = await fetch_historical("AAPL", "3y", include_metadata=True)
        plain = await fetch_historical("AAPL", "3y")
        assert enriched["history_metadata"] == {
            "provider": "yfinance", "adjustment_request": "unknown", "adjustment": "unknown",
            "exchange": "unknown", "timezone": "unknown",
        }
        assert "history_metadata" not in plain
        assert plain["close"] == enriched["close"] == [10.0]

    @pytest.mark.asyncio
    async def test_a_frame_without_the_column_adds_no_key(self, monkeypatch) -> None:
        fake = _FakeAk(em_frame=_em_frame(with_amount=False), tx_frame=_tx_frame())
        _install(monkeypatch, fake)

        result = await fetch_historical("600519", "3y", include_amount=True)

        assert "amount" not in result
        assert set(result) == _DEFAULT_KEYS

    @pytest.mark.asyncio
    async def test_a_cached_default_payload_is_not_served_to_a_caller_that_asks(
        self, monkeypatch
    ) -> None:
        """Within the cache's lifetime the two calls must not share one payload:
        the second would silently lose its traded value."""
        fake = _FakeAk(em_frame=_em_frame(), tx_frame=_tx_frame())
        _install(monkeypatch, fake)

        plain = await fetch_historical("600519", "3y")
        with_amount = await fetch_historical("600519", "3y", include_amount=True)

        assert fake.em_calls == 2
        assert "amount" not in plain
        assert with_amount["amount"] == list(_AMOUNTS_YUAN)

    @pytest.mark.asyncio
    async def test_the_panel_trades_on_the_traded_value_not_close_times_lots(
        self, monkeypatch
    ) -> None:
        """The defect itself: average daily dollar volume was one hundredth of the truth."""
        fake = _FakeAk(em_frame=None, tx_frame=_tx_frame())
        _install(monkeypatch, fake)
        payload = await fetch_historical("600519", "3y", include_amount=True)

        panel = MarketPanel.from_symbol_histories({"600519": payload}, market="cn")

        traded = panel.dollar_volume()["600519"]
        assert traded.tolist() == pytest.approx(list(_AMOUNTS_YUAN))
        # What the same bars gave without the traded value.
        close_times_lots = 1640.0 * 26_500
        assert close_times_lots == pytest.approx(_AMOUNTS_YUAN[1] / 100)


@pytest.mark.asyncio
async def test_the_default_call_still_serves_from_the_cache(monkeypatch) -> None:
    fake = _FakeAk(em_frame=_em_frame(), tx_frame=_tx_frame())
    _install(monkeypatch, fake)

    await fetch_historical("600519", "3y")
    await fetch_historical("600519", "3y")

    assert fake.em_calls == 1
