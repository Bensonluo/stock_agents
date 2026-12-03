"""Tests for multi-source corporate-action fetching and provider normalization."""

from __future__ import annotations

import datetime
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from app.quant.data.corporate_actions import (
    fetch_corporate_actions,
    parse_cninfo_actions,
    parse_yfinance_actions,
)


class TestParseYfinanceActions:
    def test_unsplits_historical_dividends_and_keeps_same_day_split_post_split(self) -> None:
        """Matches live BYD (002594.SZ) behavior: 2024 dividend was divided by the 2025 3x split."""
        frame = pd.DataFrame(
            {
                "Dividends": [1.032591, 1.324660, 0.358000],
                "Stock Splits": [0.0, 3.0, 0.0],
            },
            index=pd.DatetimeIndex(
                [
                    "2024-07-29 00:00:00+08:00",
                    "2025-07-29 00:00:00+08:00",
                    "2026-07-31 00:00:00+08:00",
                ]
            ),
        )
        events = parse_yfinance_actions(
            "002594", frame, start_date="2024-01-01", end_date="2026-12-03"
        )
        by_key = {(e.ex_date, e.action_type): e for e in events}

        assert set(by_key) == {
            ("2024-07-29", "dividend"),
            ("2025-07-29", "split"),
            ("2025-07-29", "dividend"),
            ("2026-07-31", "dividend"),
        }
        # 2024 dividend un-split by the strictly later 2025 3.0x split: 1.032591 * 3 = 3.097773
        assert by_key[("2024-07-29", "dividend")].value == pytest.approx(3.097773, rel=1e-5)
        # 2025 same-day split + post-split dividend (no split strictly after 2025-07-29)
        assert by_key[("2025-07-29", "split")].value == pytest.approx(3.0)
        assert by_key[("2025-07-29", "dividend")].value == pytest.approx(1.324660, rel=1e-5)
        assert by_key[("2026-07-31", "dividend")].value == pytest.approx(0.358)

    def test_window_filter_still_uses_splits_after_end_date_to_unsplit_dividends(self) -> None:
        frame = pd.DataFrame(
            {"Dividends": [0.004, 0.0], "Stock Splits": [0.0, 10.0]},
            index=pd.DatetimeIndex(["2024-03-05", "2024-06-10"]),
        )
        events = parse_yfinance_actions(
            "NVDA", frame, start_date="2024-03-01", end_date="2024-03-31"
        )
        assert len(events) == 1
        assert events[0].ex_date == "2024-03-05"
        assert events[0].action_type == "dividend"
        assert events[0].value == pytest.approx(0.04)

    def test_empty_or_malformed_frame_returns_empty(self) -> None:
        assert (
            parse_yfinance_actions(
                "AAPL", pd.DataFrame(), start_date="2026-01-01", end_date="2026-12-03"
            )
            == []
        )
        assert (
            parse_yfinance_actions("AAPL", None, start_date="2026-01-01", end_date="2026-12-03")
            == []
        )


class TestParseCninfoActions:
    def test_normalizes_combined_bonus_transfer_and_cash_dividend_per_ten_shares(self) -> None:
        frame = pd.DataFrame(
            [
                {
                    "除权日": datetime.date(2025, 7, 29),
                    "送股比例": 8.0,
                    "转增比例": 12.0,
                    "派息比例": 39.74,
                    "实施方案分红说明": "10送8转增12股派39.74元(含税)",
                },
                {
                    "除权日": pd.NaT,
                    "送股比例": np.nan,
                    "转增比例": np.nan,
                    "派息比例": 25.0,
                    "实施方案分红说明": "预案未除权",
                },
            ]
        )
        events = parse_cninfo_actions(
            "002594", frame, start_date="2025-01-01", end_date="2026-12-03"
        )
        by_type = {e.action_type: e for e in events}
        assert set(by_type) == {"split", "dividend"}
        assert by_type["split"].value == pytest.approx(3.0)
        # 39.74 per 10 pre-split shares = 3.974 / 3.0 = 1.32466667 per post-split share
        assert by_type["dividend"].value == pytest.approx(3.974 / 3.0, rel=1e-6)

    def test_aggregates_multiple_same_day_dividends(self) -> None:
        frame = pd.DataFrame(
            [
                {
                    "除权日": datetime.date(2026, 4, 22),
                    "送股比例": np.nan,
                    "转增比例": np.nan,
                    "派息比例": 21.78,
                    "实施方案分红说明": "10派21.78元(含税)",
                },
                {
                    "除权日": datetime.date(2026, 4, 22),
                    "送股比例": np.nan,
                    "转增比例": np.nan,
                    "派息比例": 47.79,
                    "实施方案分红说明": "10派47.79元(含税)",
                },
            ]
        )
        events = parse_cninfo_actions(
            "300750", frame, start_date="2026-01-01", end_date="2026-12-03"
        )
        assert len(events) == 1
        assert events[0].action_type == "dividend"
        assert events[0].value == pytest.approx(6.957, rel=1e-6)


class TestFetchCorporateActions:
    @pytest.mark.asyncio
    async def test_gates_providers_on_config_toggles_and_isolates_failures(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[tuple[str, str]] = []

        def fake_cninfo(sym: str) -> pd.DataFrame:
            calls.append(("cninfo", sym))
            if sym == "600000":
                raise RuntimeError("cninfo timeout")
            return pd.DataFrame(
                [{"除权日": "2026-06-26", "送股比例": 0.0, "转增比例": 0.0, "派息比例": 280.0}]
            )

        def fake_yf(sym: str) -> pd.DataFrame:
            calls.append(("yfinance", sym))
            return pd.DataFrame(
                {"Dividends": [0.25], "Stock Splits": [0.0]},
                index=pd.DatetimeIndex(["2026-12-02"]),
            )

        monkeypatch.setattr(
            "app.quant.data.corporate_actions.settings",
            SimpleNamespace(akshare_enabled=True, yfinance_enabled=True),
        )
        result = await fetch_corporate_actions(
            ["600519", "600000", "NVDA"],
            start_date="2026-01-01",
            end_date="2026-12-03",
            cninfo_fn=fake_cninfo,
            yfinance_fn=fake_yf,
            use_cache=False,
        )
        assert len(result["600519"]) == 1 and result["600519"][0].value == pytest.approx(28.0)
        # 600000 failed cninfo and fell back to yfinance cleanly
        assert len(result["600000"]) == 1 and result["600000"][0].value == pytest.approx(0.25)
        assert len(result["NVDA"]) == 1 and result["NVDA"][0].value == pytest.approx(0.25)
        assert ("cninfo", "600519") in calls and ("yfinance", "NVDA") in calls

    @pytest.mark.asyncio
    async def test_config_off_skips_both_providers_without_calling_either(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[str] = []
        monkeypatch.setattr(
            "app.quant.data.corporate_actions.settings",
            SimpleNamespace(akshare_enabled=False, yfinance_enabled=False),
        )
        result = await fetch_corporate_actions(
            ["600519", "NVDA"],
            start_date="2026-01-01",
            end_date="2026-12-03",
            cninfo_fn=lambda s: calls.append(f"cn:{s}") or pd.DataFrame(),
            yfinance_fn=lambda s: calls.append(f"yf:{s}") or pd.DataFrame(),
            use_cache=False,
        )
        assert calls == []
        assert result == {"600519": [], "NVDA": []}

    @pytest.mark.asyncio
    async def test_symbol_normalization_cache_hit_and_yfinance_error_isolation(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        from app.quant.data.corporate_actions import (
            _CA_CACHE,
            _normalize_date,
            _safe_float,
            _to_yfinance_symbol,
        )

        assert _to_yfinance_symbol("600519") == "600519.SS"
        assert _to_yfinance_symbol("002594") == "002594.SZ"
        assert _to_yfinance_symbol("830799") == "830799.BJ"
        assert _to_yfinance_symbol("0700.HK") == "0700.HK"
        assert _to_yfinance_symbol("600519.SH") == "600519.SS"
        assert _normalize_date("not-a-date") is None
        assert _normalize_date("2026-06-10") == "2026-06-10"
        assert _safe_float("bad") == 0.0
        assert _safe_float(float("nan")) == 0.0

        _CA_CACHE.clear()
        calls: list[str] = []

        def fake_yf(sym: str) -> pd.DataFrame:
            calls.append(sym)
            if sym == "BAD":
                raise RuntimeError("yf down")
            return pd.DataFrame(
                {"Dividends": [0.5], "Stock Splits": [0.0]},
                index=pd.DatetimeIndex(["2026-06-10"]),
            )

        monkeypatch.setattr(
            "app.quant.data.corporate_actions.settings",
            SimpleNamespace(akshare_enabled=False, yfinance_enabled=True),
        )
        first = await fetch_corporate_actions(
            ["AAPL", "BAD"],
            start_date="2026-01-01",
            end_date="2026-12-03",
            yfinance_fn=fake_yf,
            use_cache=True,
        )
        second = await fetch_corporate_actions(
            ["AAPL"],
            start_date="2026-01-01",
            end_date="2026-12-03",
            yfinance_fn=fake_yf,
            use_cache=True,
        )
        assert len(first["AAPL"]) == 1
        assert first["BAD"] == []
        assert len(second["AAPL"]) == 1
        # AAPL served from TTL cache on second call
        assert calls == ["AAPL", "BAD"]
        # Empty / inverted date window returns empty cleanly
        assert await fetch_corporate_actions(
            ["AAPL"], start_date="2026-12-03", end_date="2026-01-01", use_cache=False
        ) == {"AAPL": []}
        _CA_CACHE.clear()

    @pytest.mark.asyncio
    async def test_cninfo_calls_are_serialized_across_threads(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Guards against py_mini_racer/V8 process aborts under concurrent CNINFO calls."""
        import threading
        import time

        active = 0
        max_active = 0
        guard = threading.Lock()

        def slow_cninfo(sym: str) -> pd.DataFrame:
            nonlocal active, max_active
            with guard:
                active += 1
                max_active = max(max_active, active)
            time.sleep(0.02)
            with guard:
                active -= 1
            return pd.DataFrame()

        monkeypatch.setattr(
            "app.quant.data.corporate_actions.settings",
            SimpleNamespace(akshare_enabled=True, yfinance_enabled=False),
        )
        await fetch_corporate_actions(
            ["002594", "300750", "600519"],
            start_date="2026-01-01",
            end_date="2026-12-03",
            max_concurrency=4,
            cninfo_fn=slow_cninfo,
            use_cache=False,
        )
        assert max_active == 1
