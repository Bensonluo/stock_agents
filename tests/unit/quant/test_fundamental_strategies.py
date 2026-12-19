"""Tests for Iter 14: PIT fundamental strategies wired across backtest, walk-forward, OMS, and daily cycle."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.routes.quant import get_panel_loader, get_quant_ledger
from app.main import app
from app.quant.data.fundamentals import (
    FundamentalRecord,
    SymbolValuationHistory,
    align_fundamentals_to_panel,
    align_market_caps_to_panel,
)
from app.quant.data.loader import load_market_panel
from app.quant.data.panel import MarketPanel
from app.quant.execution.daily_cycle import run_paper_daily_cycle
from app.quant.execution.ledger import QuantLedger
from app.quant.execution.mandate import PaperMandate
from app.quant.service import (
    STRATEGY_CATALOG,
    build_allocator,
    build_strategy,
    compute_live_target_weights,
    get_quant_catalog,
    run_backtest_on_panel,
    run_walkforward_on_panel,
    strategies_require_fundamentals,
)
from app.quant.strategies.allocator import _TREND_TILTS, _VOL_TILTS

_CN_SYMBOLS = (
    "600519",
    "000858",
    "600036",
    "601318",
    "300750",
    "002594",
    "600276",
    "600900",
)
_CN_SECTORS = {
    "600519": "Consumer Staples",
    "000858": "Consumer Staples",
    "600036": "Financials",
    "601318": "Financials",
    "300750": "Industrials",
    "002594": "Consumer Discretionary",
    "600276": "Healthcare",
    "600900": "Utilities",
}


def _make_cn_pit_panel(
    *,
    n_bars: int = 320,
    seed: int = 42,
    include_fundamentals: bool = True,
    benchmark_drift: float = 0.0003,
    benchmark_vol: float = 0.010,
) -> MarketPanel:
    """Build a realistic 8-stock CN A-share panel with optional bitemporal PIT fundamentals."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_bars)

    # First 4 symbols have stronger earnings/cash-flow yield and ROE; financials omit gross margin.
    drifts = [0.0007, 0.0006, 0.0005, 0.0004, 0.0002, 0.0001, -0.0001, 0.0003]
    vols = [0.015, 0.017, 0.013, 0.014, 0.022, 0.021, 0.018, 0.011]

    histories: dict[str, dict[str, Any]] = {}
    valuations: dict[str, SymbolValuationHistory] = {}
    records_by_symbol: dict[str, list[FundamentalRecord]] = {}

    for idx, sym in enumerate(_CN_SYMBOLS):
        rets = rng.normal(drifts[idx], vols[idx], size=n_bars)
        close = 50.0 * np.exp(np.cumsum(rets))
        open_px = close * (1.0 + rng.normal(0.0, 0.003, size=n_bars))
        high = np.maximum(open_px, close) * (1.0 + np.abs(rng.normal(0.004, 0.002, size=n_bars)))
        low = np.minimum(open_px, close) * (1.0 - np.abs(rng.normal(0.004, 0.002, size=n_bars)))
        volume = rng.uniform(5e6, 2e7, size=n_bars)
        histories[sym] = {
            "dates": [d.strftime("%Y-%m-%d") for d in dates],
            "open": open_px.tolist(),
            "high": high.tolist(),
            "low": low.tolist(),
            "close": close.tolist(),
            "volume": volume.tolist(),
        }

        if include_fundamentals:
            shares = 1.0e9 * (1.0 + 0.15 * idx)
            mcap = pd.Series(close * shares, index=dates, dtype=float)
            valuations[sym] = SymbolValuationHistory(
                symbol=sym,
                market_cap=mcap,
                total_shares=pd.Series(shares, index=dates, dtype=float),
            )
            # Assign stronger value & quality to lower idx, higher leverage to higher idx
            quality_tier = 1.0 - idx * 0.10
            base_mcap = float(mcap.iloc[0])
            annual_ni = base_mcap * (0.04 + 0.08 * quality_tier)
            annual_ocf = annual_ni * (1.15 - 0.05 * idx)
            annual_rev = annual_ni * (3.5 + 0.4 * idx)
            book_eq = base_mcap * (0.35 + 0.30 * quality_tier)
            is_financial = _CN_SECTORS[sym] == "Financials"
            recs: list[FundamentalRecord] = []
            # Quarterly filings spanning 2022Q4 .. 2025Q1 so TTM is active from bar 0
            filing_schedule = [
                ("2022-12-31", "2023-04-20", 4, 1.00),
                ("2023-03-31", "2023-04-28", 1, 0.24),
                ("2023-06-30", "2023-08-25", 2, 0.49),
                ("2023-09-30", "2023-10-28", 3, 0.74),
                ("2023-12-31", "2024-04-22", 4, 1.05),
                ("2024-03-31", "2024-04-29", 1, 0.26),
                ("2024-06-30", "2024-08-26", 2, 0.52),
                ("2024-09-30", "2024-10-29", 3, 0.79),
                ("2024-12-31", "2025-04-21", 4, 1.12),
            ]
            for p_end, n_date, q, frac in filing_schedule:
                recs.append(
                    FundamentalRecord(
                        symbol=sym,
                        period_end=pd.Timestamp(p_end),
                        notice_date=pd.Timestamp(n_date),
                        report_quarter=q,
                        revenue=annual_rev * frac,
                        net_profit=annual_ni * frac,
                        deducted_net_profit=annual_ni * frac * 0.95,
                        operating_cash_flow=annual_ocf * frac,
                        book_equity=book_eq * (1.0 + 0.02 * q),
                        debt_to_asset=0.25 + 0.07 * idx,
                        gross_margin=None if is_financial else (0.55 - 0.04 * idx),
                        net_margin=0.22 - 0.015 * idx,
                        roe_ytd=(0.18 - 0.015 * idx) * frac,
                        revenue_yoy=0.14 - 0.02 * idx,
                        net_profit_yoy=0.18 - 0.025 * idx,
                    )
                )
            records_by_symbol[sym] = recs

    bm_rets = rng.normal(benchmark_drift, benchmark_vol, size=n_bars)
    bm_close = 3000.0 * np.exp(np.cumsum(bm_rets))
    bm_hist = {
        "dates": [d.strftime("%Y-%m-%d") for d in dates],
        "close": bm_close.tolist(),
    }

    panel = MarketPanel.from_symbol_histories(
        histories,
        benchmark_history=bm_hist,
        sectors=_CN_SECTORS,
        market="cn",
    )
    if not include_fundamentals:
        return panel

    mcaps = align_market_caps_to_panel(panel.dates, panel.symbols, valuations)
    funds = align_fundamentals_to_panel(panel.dates, panel.symbols, records_by_symbol, lag_days=1)
    return MarketPanel(
        open=panel.open,
        high=panel.high,
        low=panel.low,
        close=panel.close,
        volume=panel.volume,
        amount=panel.amount,
        market_caps=mcaps,
        fundamentals=funds,
        benchmark_close=panel.benchmark_close,
        sectors=panel.sectors,
        market=panel.market,
    )


class TestFundamentalStrategyCatalog:
    def test_catalog_exposes_fundamental_sleeves_with_flag(self) -> None:
        cat = get_quant_catalog()
        by_id = {s["id"]: s for s in cat["strategies"]}

        assert "fundamental_value_quality" in by_id
        assert "quality_value_momentum" in by_id
        assert by_id["fundamental_value_quality"]["family"] == "fundamental"
        assert by_id["fundamental_value_quality"]["requires_fundamentals"] is True
        assert by_id["quality_value_momentum"]["family"] == "fundamental"
        assert by_id["quality_value_momentum"]["requires_fundamentals"] is True

        for price_only_id in ("cross_sectional", "dual_momentum", "mean_reversion", "defensive"):
            assert by_id[price_only_id]["requires_fundamentals"] is False
            assert STRATEGY_CATALOG[price_only_id]["requires_fundamentals"] is False

    def test_strategies_require_fundamentals_helper(self) -> None:
        assert strategies_require_fundamentals(["cross_sectional", "defensive"]) is False
        assert strategies_require_fundamentals(["fundamental_value_quality"]) is True
        assert strategies_require_fundamentals(["  QUALITY_VALUE_MOMENTUM "]) is True
        assert (
            strategies_require_fundamentals(["cross_sectional", "quality_value_momentum"]) is True
        )
        assert strategies_require_fundamentals(["multi_risk_parity", "multi_hrp"]) is False
        assert strategies_require_fundamentals(["multi_fundamental_risk_parity"]) is True
        assert strategies_require_fundamentals(["unknown_strategy"]) is False

    def test_build_strategy_static_weights_sum_to_one(self) -> None:
        for sid in ("fundamental_value_quality", "quality_value_momentum"):
            strat = build_strategy(sid)
            assert strat.family == "fundamental"
            assert strat.require_fundamental_coverage is True
            assert strat.factor_weights is not None
            assert sum(strat.factor_weights.values()) == pytest.approx(1.0)


class TestFundamentalStrategyExecution:
    def test_fundamental_value_quality_generates_selective_pit_portfolio(self) -> None:
        panel = _make_cn_pit_panel(n_bars=260)
        strat = build_strategy("fundamental_value_quality")
        sig = strat.generate_weights(panel)

        assert sig.metadata["status"] == "ok"
        assert sig.metadata["selected_count"] == 4  # top 50% of 8 symbols
        assert len(sig.metadata["fundamental_factors_active"]) == 6
        # When two selected names share a sector, max_sector_weight (0.35) trims the excess to cash.
        assert 0.5 < float(sig.target_weights.sum()) <= 1.0 + 1e-6
        assert float(sig.target_weights.max()) <= 0.25 + 1e-6
        sector_totals = sig.target_weights.groupby(panel.sectors).sum()
        assert float(sector_totals.max()) <= strat.max_sector_weight + 1e-6
        assert (sig.target_weights > 0).sum() == 4
        # High-value/high-quality leader should outrank the weakest fundamental tail
        assert sig.target_weights["600519"] > 0.0
        assert sig.target_weights["600276"] == 0.0

    def test_quality_value_momentum_blends_fundamentals_and_price_factors(self) -> None:
        panel = _make_cn_pit_panel(n_bars=260)
        strat = build_strategy("quality_value_momentum")
        sig = strat.generate_weights(panel)

        assert sig.metadata["status"] == "ok"
        assert set(sig.metadata["fundamental_factors_active"]) == {
            "value_ep_ttm",
            "value_cfp_ttm",
            "quality_roe_ttm",
            "quality_cash_earnings",
        }
        assert "momentum_6_1" in sig.metadata["active_factors"]
        assert "low_volatility_60d" in sig.metadata["active_factors"]
        assert float(sig.target_weights.sum()) == pytest.approx(1.0, abs=1e-4)

    def test_every_stock_gets_its_own_score_instead_of_a_zero_tie(self) -> None:
        panel = _make_cn_pit_panel(n_bars=260)
        sig = build_strategy("fundamental_value_quality").generate_weights(panel)

        scores = sig.scores.reindex(panel.symbols).dropna()
        # Four of the eight sectors hold one stock each; each of them used to score exactly 0,
        # so half of the top-half selection was decided by a tie.
        assert sig.metadata["sector_neutralization"]["pooled_symbol_count"] == 4
        assert len(scores) == len(panel.symbols)
        assert (scores != 0.0).all()
        selected = set(sig.target_weights[sig.target_weights > 0].index)
        assert selected == set(scores.sort_values(ascending=False).iloc[:4].index)

    def test_missing_fundamentals_refuses_honestly_without_silent_fallback(self) -> None:
        price_only = _make_cn_pit_panel(n_bars=260, include_fundamentals=False)
        for sid in ("fundamental_value_quality", "quality_value_momentum"):
            strat = build_strategy(sid)
            sig = strat.generate_weights(price_only)
            assert sig.metadata["status"] == "cash"
            assert sig.metadata["reason"] == "missing_fundamentals"
            assert float(sig.target_weights.abs().sum()) == 0.0

    def test_fundamental_strategy_is_strictly_pit_invariant(self) -> None:
        panel = _make_cn_pit_panel(n_bars=260)
        cutoff = panel.dates[180]
        strat = build_strategy("fundamental_value_quality")

        sig_before = strat.generate_weights(panel.slice_until(cutoff))

        # Mutate future close prices and future fundamental values strictly after cutoff
        mutated_close = panel.close.copy()
        mutated_close.iloc[181:] = mutated_close.iloc[181:] * 3.0
        mutated_funds = {k: df.copy() for k, df in panel.fundamentals.items()}
        mutated_funds["ni_ttm"].iloc[181:] = -9.9e12
        mutated_panel = MarketPanel(
            open=panel.open,
            high=panel.high,
            low=panel.low,
            close=mutated_close,
            volume=panel.volume,
            amount=panel.amount,
            market_caps=panel.market_caps,
            fundamentals=mutated_funds,
            benchmark_close=panel.benchmark_close,
            sectors=panel.sectors,
            market=panel.market,
        )
        sig_after = strat.generate_weights(mutated_panel.slice_until(cutoff))
        pd.testing.assert_series_equal(sig_before.target_weights, sig_after.target_weights)


class TestAllocatorAndBacktestIntegration:
    def test_allocator_regime_tilts_and_inactive_sleeve_reporting(self) -> None:
        for regime_key in ("bull", "neutral", "bear"):
            assert "fundamental" in _TREND_TILTS[regime_key]
            assert 0.5 < _TREND_TILTS[regime_key]["fundamental"] < 1.5
        for vol_key in ("calm", "normal", "elevated"):
            assert "fundamental" in _VOL_TILTS[vol_key]
            assert 0.5 < _VOL_TILTS[vol_key]["fundamental"] < 1.5

        price_only = _make_cn_pit_panel(n_bars=260, include_fundamentals=False)
        allocator = build_allocator(
            ["cross_sectional", "fundamental_value_quality"],
            allocation_method="equal",
            target_vol=None,
        )
        res = allocator.allocate(price_only)
        assert res.overlay_meta.get("inactive_sleeves") == {
            "fundamental_value_quality": "missing_fundamentals"
        }
        assert float(res.combined_weights.sum()) > 0.0

        _, _, _, _, meta = compute_live_target_weights(
            price_only,
            strategy_ids=["cross_sectional", "fundamental_value_quality"],
            allocation_method="equal",
            target_vol=None,
        )
        assert meta["inactive_sleeves"] == {"fundamental_value_quality": "missing_fundamentals"}

    def test_multi_strategy_backtest_with_fundamental_sleeves(self) -> None:
        panel = _make_cn_pit_panel(n_bars=280)
        result = run_backtest_on_panel(
            panel,
            strategy_ids=["cross_sectional", "fundamental_value_quality", "defensive"],
            allocation_method="risk_parity",
            rebalance_freq="monthly",
            target_vol=0.14,
        )
        assert result["metrics"]["total_return"] is not None
        assert result["trades_total"] > 0
        sleeves = result["sleeve_attribution"]["sleeves"]
        assert "fundamental_value_quality" in sleeves
        assert sleeves["fundamental_value_quality"]["avg_weight"] > 0.1
        assert sum(result["latest_weights"].values()) > 0.2

    def test_purged_walkforward_supports_fundamental_and_composite_candidates(self) -> None:
        panel = _make_cn_pit_panel(n_bars=320)
        result = run_walkforward_on_panel(
            panel,
            candidates=["fundamental_value_quality", "multi_fundamental_risk_parity", "defensive"],
            train_bars=160,
            test_bars=40,
            purge_bars=5,
            embargo_bars=5,
            rebalance_freq="monthly",
        )
        assert len(result["folds"]) >= 2
        assert result["configs_tested"] == 3
        assert result["oos_metrics"]["total_return"] is not None
        assert result["deflated_sharpe"] is None
        assert any(
            fold["selected_candidate"] == "fundamental_value_quality"
            for fold in result["folds"]
        )
        assert all(
            fold["candidate_eligibility"]["multi_fundamental_risk_parity"]["status"]
            == "insufficient_history"
            for fold in result["folds"]
        )


class TestApiAndDailyCycleWiring:
    def test_api_endpoints_auto_enable_fundamentals_for_fundamental_strategies(
        self, tmp_path: Path
    ) -> None:
        panel = _make_cn_pit_panel(n_bars=280)
        loader_calls: list[dict[str, Any]] = []

        async def _fake_loader(**kwargs: Any) -> tuple[MarketPanel, dict[str, Any]]:
            loader_calls.append(dict(kwargs))
            meta: dict[str, Any] = {
                "universe": kwargs.get("universe"),
                "market": panel.market,
                "period": kwargs.get("period", "2y"),
                "bars": panel.n_bars,
                "start": panel.dates[0].strftime("%Y-%m-%d"),
                "end": panel.dates[-1].strftime("%Y-%m-%d"),
                "loaded_symbols": list(panel.symbols),
                "failed_symbols": [],
                "failed_reasons": {},
                "benchmark": "000001.SS",
                "data_sha256": panel.content_hash(),
            }
            if kwargs.get("include_fundamentals"):
                meta["fundamentals"] = {
                    "enabled": True,
                    "pit_lag_days": 1,
                    "loaded_symbols": list(panel.symbols),
                    "failed_symbols": [],
                    "market_caps_symbols": list(panel.symbols),
                    "fields": sorted(panel.fundamentals.keys()),
                    "restated_records_count": 0,
                    "restatement_caveat": "test caveat",
                }
            return panel, meta

        ledger = QuantLedger(db_path=tmp_path / "oms.db")
        app.dependency_overrides[get_panel_loader] = lambda: _fake_loader
        app.dependency_overrides[get_quant_ledger] = lambda: ledger
        try:
            client = TestClient(app)

            # 1. Backtest: price-only -> False; fundamental -> True; explicit override respected
            r_price = client.post(
                "/api/quant/backtest",
                json={
                    "universe": "cn_csi300_leaders",
                    "strategies": ["cross_sectional", "defensive"],
                },
            )
            assert r_price.status_code == 200
            assert loader_calls[-1]["include_fundamentals"] is False

            r_fund = client.post(
                "/api/quant/backtest",
                json={
                    "universe": "cn_csi300_leaders",
                    "strategies": ["fundamental_value_quality", "defensive"],
                },
            )
            assert r_fund.status_code == 200
            assert loader_calls[-1]["include_fundamentals"] is True
            assert r_fund.json()["data_meta"]["fundamentals"]["enabled"] is True

            r_override = client.post(
                "/api/quant/backtest",
                json={
                    "universe": "cn_csi300_leaders",
                    "strategies": ["fundamental_value_quality"],
                    "include_fundamentals": False,
                },
            )
            assert r_override.status_code == 200
            assert loader_calls[-1]["include_fundamentals"] is False

            # 2. Walk-forward: composite multi_fundamental_risk_parity -> True; multi_risk_parity -> False
            r_wf_fund = client.post(
                "/api/quant/walkforward",
                json={
                    "universe": "cn_csi300_leaders",
                    "candidates": ["multi_fundamental_risk_parity", "defensive"],
                    "train_bars": 160,
                    "test_bars": 40,
                },
            )
            assert r_wf_fund.status_code == 200
            assert loader_calls[-1]["include_fundamentals"] is True

            r_wf_price = client.post(
                "/api/quant/walkforward",
                json={
                    "universe": "cn_csi300_leaders",
                    "candidates": ["multi_risk_parity", "defensive"],
                    "train_bars": 160,
                    "test_bars": 40,
                },
            )
            assert r_wf_price.status_code == 200
            assert loader_calls[-1]["include_fundamentals"] is False

            # 3. Paper OMS signal rebalance auto-enables fundamentals
            r_acct = client.post(
                "/api/quant/oms/accounts",
                json={
                    "account_id": "cn-fund",
                    "name": "CN Fundamental Paper",
                    "initial_cash": 1_000_000.0,
                    "market": "cn",
                },
            )
            assert r_acct.status_code == 200

            r_reb = client.post(
                "/api/quant/oms/accounts/cn-fund/rebalance",
                json={
                    "rebalance_id": "cn-fund-init",
                    "universe": "cn_csi300_leaders",
                    "strategies": ["fundamental_value_quality", "defensive"],
                    "allocation_method": "risk_parity",
                },
            )
            assert r_reb.status_code == 200
            assert loader_calls[-1]["include_fundamentals"] is True
            body = r_reb.json()
            assert body["signal_meta"]["data_meta"]["fundamentals"]["enabled"] is True
            assert len(body["fills"]) > 0
        finally:
            app.dependency_overrides.clear()

    @pytest.mark.asyncio
    async def test_daily_cycle_requests_fundamentals_only_when_mandate_needs_them(
        self, tmp_path: Path
    ) -> None:
        panel = _make_cn_pit_panel(n_bars=260)
        ledger = QuantLedger(db_path=tmp_path / "cycle.db")
        ledger.create_account("cn-fund", "CN Fundamental", initial_cash=1_000_000.0, market="cn")
        ledger.create_account("cn-price", "CN Price Only", initial_cash=1_000_000.0, market="cn")

        ledger.set_mandate(
            "cn-fund",
            PaperMandate(
                universe="cn_csi300_leaders",
                strategies=("fundamental_value_quality", "defensive"),
                rebalance_freq="daily",
            ),
        )
        ledger.set_mandate(
            "cn-price",
            PaperMandate(
                universe="cn_csi300_leaders",
                strategies=("cross_sectional", "defensive"),
                rebalance_freq="daily",
            ),
        )

        calls: list[dict[str, Any]] = []

        async def _recording_loader(**kwargs: Any) -> tuple[MarketPanel, dict[str, Any]]:
            calls.append(dict(kwargs))
            return panel, {"bars": panel.n_bars}

        async def _no_marks(symbols: Any) -> dict[str, Any]:
            return {}

        async def _no_actions(symbols: Any, *, start: Any, end: Any) -> dict[str, Any]:
            return {}

        # Group contains both a fundamental mandate and a price-only mandate -> loads once WITH fundamentals
        res_mixed = await run_paper_daily_cycle(
            ledger=ledger,
            loader=_recording_loader,
            marks_fetcher=_no_marks,
            actions_fetcher=_no_actions,
            now=datetime(2025, 4, 25, 16, 0),
        )
        assert len(calls) == 1
        assert calls[0]["include_fundamentals"] is True
        assert res_mixed["summary"]["failed"] == 0
        assert res_mixed["summary"]["rebalanced"] == 2

        # Single price-only account -> omits include_fundamentals kwarg for backwards compatibility
        calls.clear()
        res_price = await run_paper_daily_cycle(
            ledger=ledger,
            account_id="cn-price",
            loader=_recording_loader,
            marks_fetcher=_no_marks,
            actions_fetcher=_no_actions,
            now=datetime(2025, 4, 28, 16, 0),
        )
        assert len(calls) == 1
        assert "include_fundamentals" not in calls[0]
        assert res_price["summary"]["failed"] == 0


@pytest.mark.network
@pytest.mark.asyncio
async def test_live_cn_fundamental_multi_strategy_backtest_smoke() -> None:
    """Live smoke test on real CN A-share Eastmoney PIT fundamentals + multi-strategy backtest."""
    panel, data_meta = await load_market_panel(
        universe="cn_csi300_leaders",
        period="1y",
        include_fundamentals=True,
    )
    assert data_meta["fundamentals"]["enabled"] is True
    assert len(data_meta["fundamentals"]["loaded_symbols"]) >= 6

    result = run_backtest_on_panel(
        panel,
        strategy_ids=[
            "cross_sectional",
            "fundamental_value_quality",
            "quality_value_momentum",
            "defensive",
        ],
        allocation_method="risk_parity",
        rebalance_freq="monthly",
        target_vol=0.14,
    )
    assert result["trades_total"] > 0
    assert result["metrics"]["total_return"] is not None
    sleeves = result["sleeve_attribution"]["sleeves"]
    assert sleeves["fundamental_value_quality"]["avg_weight"] > 0.05
    assert sleeves["quality_value_momentum"]["avg_weight"] > 0.05
