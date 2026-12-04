"""Tests for fundamental/valuation/quality/growth/size factors and panel/loader/API wiring."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.routes.quant import get_panel_loader
from app.main import app
from app.quant.data.fundamentals import (
    FundamentalBundle,
    FundamentalRecord,
    SymbolValuationHistory,
    align_fundamentals_to_panel,
)
from app.quant.data.loader import load_market_panel
from app.quant.data.panel import MarketPanel
from app.quant.factors.combiner import combine_factors
from app.quant.factors.fundamental import FUNDAMENTAL_FACTOR_NAMES
from app.quant.factors.library import DEFAULT_REGISTRY, compute_factors
from app.quant.service import evaluate_factors_on_panel, get_quant_catalog
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy


def _panel_with_fundamentals(n_bars: int = 180, seed: int = 101) -> MarketPanel:
    """Create a 6-stock synthetic CN panel with distinct valuation/quality/growth profiles."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_bars)
    symbols = ("600001", "600002", "600003", "600004", "600005", "600006")
    sectors = {
        "600001": "Consumer",
        "600002": "Consumer",
        "600003": "Financials",
        "600004": "Financials",
        "600005": "Industrials",
        "600006": "Industrials",
    }

    frames: dict[str, pd.DataFrame] = {}
    mcap_cols: dict[str, pd.Series] = {}
    records_by_sym: dict[str, list[FundamentalRecord]] = {}

    for idx, sym in enumerate(symbols):
        # Higher idx -> larger market cap, lower earnings yield, lower ROE, higher leverage
        drift = 0.0005 - 0.0001 * idx
        close = (20.0 + 10.0 * idx) * np.exp(np.cumsum(rng.normal(drift, 0.012, size=n_bars)))
        frames[sym] = pd.DataFrame(
            {
                "Open": close * 0.999,
                "High": close * 1.01,
                "Low": close * 0.99,
                "Close": close,
                "Volume": np.full(n_bars, 2_000_000.0),
            },
            index=dates,
        )
        shares = 1.0e9 * (1.0 + 1.5 * idx)
        mcap_cols[sym] = pd.Series(close * shares, index=dates, dtype=float)

        is_bank = sectors[sym] == "Financials"
        ni_fy = 20.0e9 - 2.0e9 * idx
        rev_fy = 100.0e9 + 10.0e9 * idx
        ocf_fy = ni_fy * (1.25 - 0.08 * idx)
        bv_fy = 100.0e9 + 15.0e9 * idx
        records_by_sym[sym] = [
            FundamentalRecord(
                symbol=sym,
                period_end=pd.Timestamp("2023-12-31"),
                notice_date=pd.Timestamp("2024-01-01"),
                report_quarter=4,
                revenue=rev_fy,
                net_profit=ni_fy,
                deducted_net_profit=ni_fy * 0.95,
                operating_cash_flow=ocf_fy,
                book_equity=bv_fy,
                debt_to_asset=0.20 + 0.12 * idx,
                gross_margin=None if is_bank else (0.60 - 0.06 * idx),
                net_margin=0.25 - 0.02 * idx,
                roe_ytd=ni_fy / bv_fy,
                revenue_yoy=0.30 - 0.05 * idx,
                net_profit_yoy=0.35 - 0.06 * idx,
            )
        ]

    market_caps = pd.DataFrame(mcap_cols, index=dates, dtype=float)
    fundamentals = align_fundamentals_to_panel(dates, symbols, records_by_sym, lag_days=1)
    bench = pd.Series(
        3200.0 * np.exp(np.cumsum(rng.normal(0.0002, 0.009, size=n_bars))), index=dates
    )
    return MarketPanel.from_symbol_frames(
        frames,
        benchmark=bench,
        sectors=sectors,
        market_caps=market_caps,
        fundamentals=fundamentals,
        market="cn",
    )


class TestFundamentalFactorFormulas:
    def test_default_registry_registers_all_fundamental_factors_with_metadata(self):
        names = set(DEFAULT_REGISTRY.names())
        assert set(FUNDAMENTAL_FACTOR_NAMES).issubset(names)
        categories = {DEFAULT_REGISTRY.get(n).category for n in FUNDAMENTAL_FACTOR_NAMES}
        assert categories == {"value", "quality", "growth", "size"}
        for name in FUNDAMENTAL_FACTOR_NAMES:
            spec = DEFAULT_REGISTRY.get(name)
            assert spec.requires_fundamentals is True

        # Price-volume factors must remain requires_fundamentals=False
        assert DEFAULT_REGISTRY.get("momentum_6_1").requires_fundamentals is False

        catalog = get_quant_catalog()
        cat_map = {item["name"]: item for item in catalog["factors"]}
        assert cat_map["value_ep_ttm"]["requires_fundamentals"] is True
        assert cat_map["value_ep_ttm"]["family"] == "value"
        assert cat_map["momentum_6_1"]["requires_fundamentals"] is False

    def test_fundamental_factor_values_and_sign_conventions(self):
        panel = _panel_with_fundamentals(n_bars=40)
        raw = compute_factors(panel, names=FUNDAMENTAL_FACTOR_NAMES, preprocess=False)

        last_dt = panel.dates[-1]
        # 600001 has highest NI/MCAP, BP, ROE, cash earnings, lowest leverage, highest growth, smallest mcap
        assert (
            raw["value_ep_ttm"].loc[last_dt, "600001"] > raw["value_ep_ttm"].loc[last_dt, "600006"]
        )
        assert raw["value_bp"].loc[last_dt, "600001"] > raw["value_bp"].loc[last_dt, "600006"]
        assert (
            raw["value_sp_ttm"].loc[last_dt, "600001"] > raw["value_sp_ttm"].loc[last_dt, "600006"]
        )
        assert (
            raw["value_cfp_ttm"].loc[last_dt, "600001"]
            > raw["value_cfp_ttm"].loc[last_dt, "600006"]
        )
        assert (
            raw["size_small_cap"].loc[last_dt, "600001"]
            > raw["size_small_cap"].loc[last_dt, "600006"]
        )
        assert (
            raw["quality_roe_ttm"].loc[last_dt, "600001"]
            > raw["quality_roe_ttm"].loc[last_dt, "600006"]
        )
        assert (
            raw["quality_cash_earnings"].loc[last_dt, "600001"]
            > raw["quality_cash_earnings"].loc[last_dt, "600006"]
        )
        assert (
            raw["quality_low_leverage"].loc[last_dt, "600001"]
            > raw["quality_low_leverage"].loc[last_dt, "600006"]
        )
        assert (
            raw["growth_ni_yoy"].loc[last_dt, "600001"]
            > raw["growth_ni_yoy"].loc[last_dt, "600006"]
        )
        assert (
            raw["growth_rev_yoy"].loc[last_dt, "600001"]
            > raw["growth_rev_yoy"].loc[last_dt, "600006"]
        )

        # Banks (600003, 600004) have None gross margin -> must stay NaN, never fabricated 0
        assert pd.isna(raw["quality_gross_margin"].loc[last_dt, "600003"])
        assert raw["quality_gross_margin"].loc[last_dt, "600001"] == pytest.approx(0.60)

        # Exact formula check for value_ep_ttm and quality_cash_earnings
        expected_ep = (
            panel.fundamentals["ni_ttm"].loc[last_dt, "600001"]
            / panel.market_caps.loc[last_dt, "600001"]
        )
        assert raw["value_ep_ttm"].loc[last_dt, "600001"] == pytest.approx(expected_ep)

    def test_missing_fundamentals_and_negative_book_equity_yield_nan_not_zeros(self):
        dates = pd.bdate_range("2024-01-02", periods=20)
        frame = pd.DataFrame(
            {"Open": 10.0, "High": 10.5, "Low": 9.5, "Close": 10.0, "Volume": 1e6},
            index=dates,
        )
        plain_panel = MarketPanel.from_symbol_frames({"A": frame, "B": frame})
        raw = compute_factors(plain_panel, names=FUNDAMENTAL_FACTOR_NAMES, preprocess=False)
        for name, df in raw.items():
            assert df.shape == (20, 2)
            assert df.isna().all().all(), f"{name} must be all-NaN when fundamentals are absent"

        # Negative book equity must yield NaN for value_bp and quality_cash_earnings
        neg_bv = pd.DataFrame({"A": -50.0, "B": 100.0}, index=dates)
        mcap = pd.DataFrame({"A": 500.0, "B": 500.0}, index=dates)
        ocf = pd.DataFrame({"A": 20.0, "B": 20.0}, index=dates)
        ni = pd.DataFrame({"A": 10.0, "B": 10.0}, index=dates)
        edge_panel = MarketPanel.from_symbol_frames(
            {"A": frame, "B": frame},
            market_caps=mcap,
            fundamentals={"book_equity": neg_bv, "ocf_ttm": ocf, "ni_ttm": ni},
        )
        assert pd.isna(DEFAULT_REGISTRY.compute("value_bp", edge_panel).iloc[-1]["A"])
        assert pd.isna(DEFAULT_REGISTRY.compute("quality_cash_earnings", edge_panel).iloc[-1]["A"])
        assert DEFAULT_REGISTRY.compute("value_bp", edge_panel).iloc[-1]["B"] == pytest.approx(0.2)

    def test_panel_slicing_hashing_and_pit_invariance_with_fundamentals(self):
        panel = _panel_with_fundamentals(n_bars=80)
        cutoff = panel.dates[50]
        truncated = panel.slice_until(cutoff)

        assert set(truncated.fundamentals.keys()) == set(panel.fundamentals.keys())
        assert truncated.market_caps is not None and len(truncated.market_caps) == 51

        full_raw = compute_factors(panel, names=FUNDAMENTAL_FACTOR_NAMES, preprocess=False)
        trunc_raw = compute_factors(truncated, names=FUNDAMENTAL_FACTOR_NAMES, preprocess=False)
        for name in FUNDAMENTAL_FACTOR_NAMES:
            pd.testing.assert_frame_equal(full_raw[name].iloc[:51], trunc_raw[name])

        # content_hash must reflect changes to fundamentals, while OHLCV-only panels stay identical
        mutated_funds = {k: v.copy() for k, v in panel.fundamentals.items()}
        mutated_funds["ni_ttm"] = mutated_funds["ni_ttm"] * 2.0
        panel2 = MarketPanel(
            open=panel.open,
            high=panel.high,
            low=panel.low,
            close=panel.close,
            volume=panel.volume,
            amount=panel.amount,
            market_caps=panel.market_caps,
            fundamentals=mutated_funds,
            benchmark_close=panel.benchmark_close,
            sectors=panel.sectors,
            market=panel.market,
        )
        assert panel.content_hash() != panel2.content_hash()


class TestLoaderStrategyAndApiIntegration:
    @pytest.mark.asyncio
    async def test_load_market_panel_attaches_pit_fundamentals_and_market_caps(self):
        dates = pd.bdate_range("2024-01-02", periods=60)

        async def _mock_hist(symbol: str, period: str = "1y") -> dict:
            c = np.linspace(100.0, 120.0, len(dates))
            return {
                "symbol": symbol,
                "dates": [d.strftime("%Y-%m-%d") for d in dates],
                "open": c.tolist(),
                "high": (c * 1.01).tolist(),
                "low": (c * 0.99).tolist(),
                "close": c.tolist(),
                "volume": [1e6] * len(dates),
            }

        async def _mock_funds(symbols, **_kwargs) -> FundamentalBundle:
            recs = {
                sym: [
                    FundamentalRecord(
                        symbol=sym,
                        period_end=pd.Timestamp("2023-12-31"),
                        notice_date=pd.Timestamp("2024-01-10"),
                        report_quarter=4,
                        revenue=50.0e9,
                        net_profit=12.0e9,
                        operating_cash_flow=14.0e9,
                        book_equity=80.0e9,
                        gross_margin=0.45,
                        debt_to_asset=0.35,
                        revenue_yoy=0.12,
                        net_profit_yoy=0.15,
                    )
                ]
                for sym in symbols
            }
            vals = {
                sym: SymbolValuationHistory(
                    symbol=sym,
                    market_cap=pd.Series(np.full(len(dates), 200.0e9), index=dates),
                    total_shares=pd.Series(np.full(len(dates), 2.0e9), index=dates),
                    source="eastmoney",
                )
                for sym in symbols
            }
            return FundamentalBundle(
                records_by_symbol=recs,
                valuations_by_symbol=vals,
                failed_symbols=[],
                restated_records_count=0,
            )

        panel, meta = await load_market_panel(
            symbols=["600519", "000858"],
            period="1y",
            include_benchmark=False,
            include_fundamentals=True,
            pit_lag_days=1,
            fetch_history_fn=_mock_hist,
            fetch_fundamentals_fn=_mock_funds,
        )

        assert panel.market_caps is not None
        assert "ni_ttm" in panel.fundamentals
        # Before 2024-01-11 (notice 01-10 + lag 1d), ni_ttm must be NaN; on 01-11 it is 12B.
        assert pd.isna(panel.fundamentals["ni_ttm"].loc[pd.Timestamp("2024-01-10"), "600519"])
        assert panel.fundamentals["ni_ttm"].loc[
            pd.Timestamp("2024-01-11"), "600519"
        ] == pytest.approx(12.0e9)
        assert meta["fundamentals"]["enabled"] is True
        assert meta["fundamentals"]["loaded_symbols"] == ["000858", "600519"]
        assert meta["fundamentals"]["market_caps_symbols"] == ["000858", "600519"]

    def test_evaluation_combiner_and_cross_sectional_strategy_mix_price_and_fundamentals(self):
        panel = _panel_with_fundamentals(n_bars=160)
        mixed = ["momentum_6_1", "value_ep_ttm", "quality_roe_ttm", "quality_gross_margin"]

        report = evaluate_factors_on_panel(
            panel,
            factor_names=mixed,
            horizons=(5, 20),
            n_quantiles=3,
            neutralize_sectors=False,
        )
        assert set(report["tearsheets"].keys()) == set(mixed)
        assert report["tearsheets"]["value_ep_ttm"]["mean_coverage"] > 0.9
        # Gross margin has 4/6 non-bank symbols -> ~0.6667 coverage
        assert 0.60 < report["tearsheets"]["quality_gross_margin"]["mean_coverage"] < 0.72

        computed = compute_factors(panel, names=mixed, preprocess=True, neutralize_sectors=False)
        combined = combine_factors(computed, method="equal")
        assert combined.score.iloc[-1].notna().all()

        strat = CrossSectionalFactorStrategy(
            name="hybrid_value_quality_mom",
            factor_names=mixed,
            top_k=3,
            max_weight=0.40,
            max_sector_weight=None,
            min_history=140,
            neutralize_sector=False,
        )
        sig = strat.generate_weights(panel)
        assert sig.metadata["status"] == "ok"
        assert sig.target_weights.sum() == pytest.approx(1.0, abs=1e-4)
        assert sig.target_weights["600001"] > 0.0

    def test_api_factor_eval_auto_enables_include_fundamentals_only_when_needed(self):
        panel = _panel_with_fundamentals(n_bars=180)
        seen_flags: list[bool] = []

        async def _spy_loader(**kwargs):
            seen_flags.append(bool(kwargs.get("include_fundamentals", False)))
            return panel, {
                "universe": kwargs.get("universe"),
                "loaded_symbols": list(panel.symbols),
                "failed_symbols": [],
                "market": panel.market,
                "bars": panel.n_bars,
                "benchmark": "000001.SS",
            }

        app.dependency_overrides[get_panel_loader] = lambda: _spy_loader
        try:
            with TestClient(app) as client:
                r1 = client.post(
                    "/api/quant/factors/evaluate",
                    json={
                        "universe": "cn_csi300_leaders",
                        "factors": ["momentum_6_1"],
                        "horizons": [5],
                        "n_quantiles": 3,
                    },
                )
                assert r1.status_code == 200
                r2 = client.post(
                    "/api/quant/factors/evaluate",
                    json={
                        "universe": "cn_csi300_leaders",
                        "factors": ["momentum_6_1", "value_ep_ttm", "quality_roe_ttm"],
                        "horizons": [5],
                        "n_quantiles": 3,
                    },
                )
                assert r2.status_code == 200
                assert "value_ep_ttm" in r2.json()["tearsheets"]
        finally:
            app.dependency_overrides.pop(get_panel_loader, None)

        assert seen_flags == [False, True]


@pytest.mark.network
@pytest.mark.asyncio
async def test_live_cn_pit_fundamentals_and_factor_evaluation_smoke():
    """End-to-end live CN A-share smoke test (opt-in via ``pytest -m network``)."""
    symbols = ["600519", "000858", "600036", "300750", "600900"]
    panel, meta = await load_market_panel(
        symbols=symbols,
        period="2y",
        include_benchmark=True,
        include_fundamentals=True,
        pit_lag_days=1,
    )
    assert len(panel.symbols) >= 4
    assert panel.market_caps is not None
    assert "ni_ttm" in panel.fundamentals
    assert "book_equity" in panel.fundamentals
    assert meta["fundamentals"]["enabled"] is True
    assert len(meta["fundamentals"]["loaded_symbols"]) >= 4
    assert len(meta["fundamentals"]["market_caps_symbols"]) >= 4

    # Verify strict PIT slicing invariance on real CN data
    cutoff = panel.dates[-30]
    truncated = panel.slice_until(cutoff)
    eval_factors = [
        "value_ep_ttm",
        "value_bp",
        "size_small_cap",
        "quality_roe_ttm",
        "quality_cash_earnings",
        "growth_rev_yoy",
    ]
    full_raw = compute_factors(panel, names=eval_factors, preprocess=False)
    trunc_raw = compute_factors(truncated, names=eval_factors, preprocess=False)
    for name in eval_factors:
        pd.testing.assert_frame_equal(full_raw[name].loc[:cutoff], trunc_raw[name])

    report = evaluate_factors_on_panel(
        panel,
        factor_names=eval_factors,
        horizons=(5, 20),
        n_quantiles=3,
        neutralize_sectors=False,
    )
    for name in eval_factors:
        ts = report["tearsheets"][name]
        assert ts["mean_coverage"] > 0.7, f"{name} unexpectedly low live coverage: {ts}"
        assert ts["horizons"]["20"]["ic"] is not None
