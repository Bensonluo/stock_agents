"""API integration tests for /api/quant/* endpoints (catalog, factors, backtest, walkforward, OMS).

The checks a mandate passes when it is saved are in ``test_quant_mandate_api.py``.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.routes.quant import get_panel_loader, get_quant_ledger
from app.api.routes.quant_automation import (
    get_benchmark_fetcher,
    get_corporate_actions_fetcher,
    get_marks_fetcher,
)
from app.config import settings
from app.main import app
from app.quant.data.marks import SymbolMark
from app.quant.data.panel import MarketPanel
from app.quant.data.universe import MEMBERSHIP_CAVEAT
from app.quant.execution import daily_cycle
from app.quant.execution.corporate_actions import CorporateActionEvent
from app.quant.execution.daily_cycle import PaperCycleState
from app.quant.execution.ledger import QuantLedger
from app.quant.execution.performance import MAX_ANALYTICS_ROWS
from app.quant.service import MEMBERSHIP_CAVEAT_ZH


def _synthetic_api_panel(n_bars: int = 280, seed: int = 314) -> MarketPanel:
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2024-01-02", periods=n_bars)
    symbols = ["AAPL", "MSFT", "NVDA", "JPM", "UNH", "XOM", "PG", "XLU"]
    sectors = {
        "AAPL": "Tech",
        "MSFT": "Tech",
        "NVDA": "Tech",
        "JPM": "Finance",
        "UNH": "Health",
        "XOM": "Energy",
        "PG": "Staples",
        "XLU": "Utilities",
    }
    frames = {}
    for idx, sym in enumerate(symbols):
        r = rng.normal(0.0006 - 0.0001 * idx, 0.011 + 0.002 * idx, size=n_bars)
        c = 100.0 * np.exp(np.cumsum(r))
        frames[sym] = pd.DataFrame(
            {
                "open": c * (1.0 + rng.normal(0.0, 0.001, size=n_bars)),
                "high": c * 1.01,
                "low": c * 0.99,
                "close": c,
                "volume": np.full(n_bars, 2_000_000.0),
            },
            index=dates,
        )
    bm = pd.Series(4500.0 * np.exp(np.cumsum(rng.normal(0.0003, 0.009, size=n_bars))), index=dates)
    return MarketPanel.from_symbol_frames(frames, market="us", sectors=sectors, benchmark=bm)


@pytest.fixture()
def quant_client(tmp_path):
    panel = _synthetic_api_panel()
    ledger = QuantLedger(db_path=tmp_path / "api_oms.db")

    async def _fake_loader(**kwargs):
        return panel, {
            "universe": kwargs.get("universe"),
            "loaded_symbols": list(panel.symbols),
            "failed_symbols": [],
            "market": panel.market,
            "bars": panel.n_bars,
            "benchmark": "^GSPC",
        }

    async def _no_actions(symbols, **kwargs):
        return {sym: [] for sym in symbols}

    async def _fake_benchmark(ticker: str):
        return {
            "symbol": ticker,
            "dates": [d.strftime("%Y-%m-%d") for d in panel.dates],
            "close": [float(v) for v in panel.benchmark_close.values],
        }

    app.dependency_overrides[get_quant_ledger] = lambda: ledger
    app.dependency_overrides[get_panel_loader] = lambda: _fake_loader
    app.dependency_overrides[get_corporate_actions_fetcher] = lambda: _no_actions
    app.dependency_overrides[get_benchmark_fetcher] = lambda: _fake_benchmark
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_quant_ledger, None)
        app.dependency_overrides.pop(get_panel_loader, None)
        app.dependency_overrides.pop(get_corporate_actions_fetcher, None)
        app.dependency_overrides.pop(get_benchmark_fetcher, None)


class TestQuantResearchEndpoints:
    def test_catalog_lists_factors_strategies_allocators_and_universes(self, quant_client):
        resp = quant_client.get("/api/quant/catalog")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["factors"]) >= 22
        assert len(body["strategies"]) >= 6
        assert "risk_parity" in body["allocation_methods"]
        assert "us_core_leaders" in body["universes"]

    def test_catalog_lists_index_universes_without_their_members(self, quant_client):
        """An index universe has no stored list: its members are read when a load runs."""
        body = quant_client.get("/api/quant/catalog").json()
        listed = body["index_universes"]

        assert sorted(listed) == ["cn_csi1000_index", "cn_csi300_index", "cn_csi500_index"]
        assert listed["cn_csi300_index"] == {
            "id": "cn_csi300_index",
            "name": "China A-Share CSI 300 Index Members",
            "name_zh": "沪深 300 指数成分股",
            "market": "cn",
            # No index spans every industry: on 2026-12-05 the stored CSI 300
            # membership had members in 26 of the 31 Shenwan level-1 industries.
            "description": (
                "The published members of the CSI 300: large, liquid A-shares, classified into "
                "Shenwan level-1 industries. Membership is the latest published list."
            ),
            "description_zh": (
                "沪深 300 的公布成分:规模大、流动性好的 A 股,按申万一级行业分类。成分取最新公布名单。"
            ),
            "benchmark": "000001.SS",
            "index_code": "000300",
            "point_in_time": False,
            "caveat": MEMBERSHIP_CAVEAT,
            "caveat_zh": MEMBERSHIP_CAVEAT_ZH,
        }
        assert "symbols" not in listed["cn_csi300_index"]
        # The presets keep their lists next to them.
        assert body["universes"]["us_core_leaders"]["symbols"]

    def test_factor_evaluation_endpoint_returns_tearsheets_and_correlation(self, quant_client):
        resp = quant_client.post(
            "/api/quant/factors/evaluate",
            json={
                "universe": "us_core_leaders",
                "factors": ["momentum_6_1", "low_volatility_60d", "trend_ma_ratio_20_60"],
                "horizons": [5, 20],
                "n_quantiles": 4,
                "neutralize_sectors": True,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert set(body["tearsheets"].keys()) == {
            "momentum_6_1",
            "low_volatility_60d",
            "trend_ma_ratio_20_60",
        }
        assert "5" in body["tearsheets"]["momentum_6_1"]["horizons"]
        assert "20" in body["tearsheets"]["momentum_6_1"]["horizons"]
        assert "correlation_matrix" in body
        assert body["sector_neutralization"]["pooled_symbol_count"] == 5

    def test_multi_strategy_backtest_endpoint_returns_equity_attribution_and_manifest(
        self, quant_client
    ):
        resp = quant_client.post(
            "/api/quant/backtest",
            json={
                "universe": "us_core_leaders",
                "strategies": ["cross_sectional", "dual_momentum", "mean_reversion", "defensive"],
                "allocation_method": "risk_parity",
                "rebalance_freq": "monthly",
                "regime_tilts": True,
                "target_vol": 0.12,
                "initial_cash": 1_000_000,
                "impact_coeff": 0.5,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["equity_curve"]) == 280
        assert body["metrics"]["sharpe"] is not None
        assert body["cost_attribution"]["total_trades_sides"] >= 1
        assert len(body["sleeve_attribution"]["sleeves"]) == 4
        assert body["manifest"]["data_sha256"]
        # The lot-fit readout reaches the page as the engine wrote it.
        assert set(body["lot_fit"]) == {
            "rebalances",
            "idle_rebalances",
            "first_target_date",
            "avg_target_names",
            "avg_below_lot_names",
            "avg_below_lot_weight",
            "avg_below_min_names",
            "avg_below_min_weight",
            "capital_fit_share_max",
            "fit_share",
            "last",
        } | {"warmup_rebalances"}
        assert body["lot_fit"]["rebalances"] >= 1
        # The strategies sit out their first rebalances for want of history
        assert body["lot_fit"]["warmup_rebalances"] >= 1
        for sleeve in body["sleeve_attribution"]["sleeves"].values():
            assert sleeve["rebalances_without_signal"] >= 1
            assert sleeve["inactive_reasons"]["insufficient_history"] >= 1
            assert isinstance(sleeve["first_signal_date"], str)

    def test_purged_walkforward_endpoint_returns_folds_oos_metrics_and_dsr(self, quant_client):
        resp = quant_client.post(
            "/api/quant/walkforward",
            json={
                "universe": "us_core_leaders",
                "candidates": ["cross_sectional", "defensive", "dual_momentum"],
                "train_bars": 150,
                "test_bars": 40,
                "purge_bars": 5,
                "embargo_bars": 5,
                "rebalance_freq": "monthly",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["folds"]) >= 2
        assert body["configs_tested"] == 3
        assert body["oos_equity"] == []
        assert all(fold["selected_candidate"] is None for fold in body["folds"])
        assert all(
            fold["candidate_eligibility"]["dual_momentum"]["status"] == "insufficient_history"
            for fold in body["folds"]
        )
        assert "oos_metrics" in body
        assert body["deflated_sharpe"] is None

        panel = _synthetic_api_panel(n_bars=500)

        async def long_panel_loader(**kwargs):
            return panel, {
                "universe": kwargs.get("universe"),
                "loaded_symbols": list(panel.symbols),
                "failed_symbols": [],
                "market": panel.market,
                "bars": panel.n_bars,
                "benchmark": "^GSPC",
            }

        app.dependency_overrides[get_panel_loader] = lambda: long_panel_loader
        resp = quant_client.post(
            "/api/quant/walkforward",
            json={
                "universe": "us_core_leaders",
                "candidates": ["cross_sectional", "defensive", "dual_momentum"],
                "train_bars": 150,
                "test_bars": 40,
                "purge_bars": 5,
                "embargo_bars": 5,
                "rebalance_freq": "monthly",
            },
        )
        assert resp.status_code == 200, resp.text
        longer = resp.json()
        assert len(longer["oos_equity"]) >= 80
        assert any(fold["selected_candidate"] for fold in longer["folds"])
        assert longer["oos_metrics"]["total_return"] is not None
        assert longer["deflated_sharpe"] is None


class TestQuantOMSEndpoints:
    def test_paper_oms_full_lifecycle_via_http(self, quant_client):
        # 1. Create account
        r_create = quant_client.post(
            "/api/quant/oms/accounts",
            json={
                "account_id": "desk-us-1",
                "name": "US Multi-Strat Desk",
                "initial_cash": 200_000,
                "market": "us",
            },
        )
        assert r_create.status_code == 200
        assert r_create.json()["account_id"] == "desk-us-1"

        # 2. List accounts
        r_list = quant_client.get("/api/quant/oms/accounts")
        assert r_list.status_code == 200
        assert len(r_list.json()["accounts"]) == 1

        # 3. Rebalance using live multi-strategy signal from loader
        r_reb = quant_client.post(
            "/api/quant/oms/accounts/desk-us-1/rebalance",
            json={
                "rebalance_id": "reb-api-1",
                "as_of": "2026-12-03",
                "universe": "us_core_leaders",
                "strategies": ["cross_sectional", "defensive"],
                "allocation_method": "risk_parity",
            },
        )
        assert r_reb.status_code == 200
        reb_body = r_reb.json()
        assert len(reb_body["fills"]) >= 1
        assert reb_body["nav_snapshot"]["equity"] > 0

        # 4. Toggle kill switch ON and verify subsequent buy rebalance is blocked
        r_ks = quant_client.post(
            "/api/quant/oms/accounts/desk-us-1/kill-switch",
            json={"active": True},
        )
        assert r_ks.status_code == 200
        assert r_ks.json()["kill_switch_active"] is True

        r_blocked = quant_client.post(
            "/api/quant/oms/accounts/desk-us-1/rebalance",
            json={
                "rebalance_id": "reb-api-2",
                "as_of": "2026-12-04",
                "target_weights": {"AAPL": 0.25, "MSFT": 0.25},
                "prices": {"AAPL": 100.0, "MSFT": 100.0},
            },
        )
        assert r_blocked.status_code == 200
        assert len(r_blocked.json()["rejected"]) >= 1

        # 5. Mark to market & fetch complete account detail
        r_mtm = quant_client.post(
            "/api/quant/oms/accounts/desk-us-1/mark-to-market",
            json={"as_of": "2026-12-05", "prices": {"AAPL": 105.0, "MSFT": 102.0}},
        )
        assert r_mtm.status_code == 200

        r_detail = quant_client.get("/api/quant/oms/accounts/desk-us-1")
        assert r_detail.status_code == 200
        detail = r_detail.json()
        assert detail["account"]["kill_switch_active"] is True
        assert len(detail["fills"]) >= 1
        assert len(detail["nav_history"]) >= 2

    def test_oms_error_codes_and_rebalance_idempotency(self, quant_client):
        # 404 on unknown account
        assert quant_client.get("/api/quant/oms/accounts/nonexistent").status_code == 404
        assert (
            quant_client.post(
                "/api/quant/oms/accounts/nonexistent/kill-switch", json={"active": True}
            ).status_code
            == 404
        )

        # 409 on duplicate account_id
        payload = {
            "account_id": "dup-acct",
            "name": "Duplicate Test",
            "initial_cash": 100_000,
            "market": "us",
        }
        assert quant_client.post("/api/quant/oms/accounts", json=payload).status_code == 200
        assert quant_client.post("/api/quant/oms/accounts", json=payload).status_code == 409

        # Idempotent retry of same rebalance_id produces zero duplicate fills
        reb_req = {
            "rebalance_id": "idem-reb-1",
            "as_of": "2026-12-03",
            "target_weights": {"AAPL": 0.20, "MSFT": 0.20},
            "prices": {"AAPL": 100.0, "MSFT": 100.0},
        }
        r1 = quant_client.post("/api/quant/oms/accounts/dup-acct/rebalance", json=reb_req)
        assert r1.status_code == 200
        assert len(r1.json()["fills"]) == 2

        r2 = quant_client.post("/api/quant/oms/accounts/dup-acct/rebalance", json=reb_req)
        assert r2.status_code == 200
        assert len(r2.json()["fills"]) == 0

        # 400 on unknown strategy in backtest
        r_bad = quant_client.post(
            "/api/quant/backtest",
            json={"universe": "us_core_leaders", "strategies": ["not_a_strategy"]},
        )
        assert r_bad.status_code == 400


@pytest.fixture()
def cycle_state(monkeypatch):
    """Fresh process-wide cycle state per test so run records never leak between tests."""
    state = PaperCycleState()
    monkeypatch.setattr(daily_cycle, "_CYCLE_STATE", state)
    return state


class TestQuantPaperAutomationEndpoints:
    """Account mandates, live mark-to-market, and the operator-triggered daily cycle."""

    ACCOUNT_URL = "/api/quant/oms/accounts/auto-1"
    VALID_MANDATE = {"universe": "us_core_leaders"}

    def _create_account(self, client, account_id="auto-1", market="us"):
        resp = client.post(
            "/api/quant/oms/accounts",
            json={
                "account_id": account_id,
                "name": f"Desk {account_id}",
                "initial_cash": 200_000,
                "market": market,
            },
        )
        assert resp.status_code == 200

    def test_unknown_account_is_reported_for_mandate_and_cycle(self, quant_client, cycle_state):
        assert (
            quant_client.put(
                "/api/quant/oms/accounts/ghost/mandate", json=self.VALID_MANDATE
            ).status_code
            == 404
        )
        assert quant_client.delete("/api/quant/oms/accounts/ghost/mandate").status_code == 404
        assert (
            quant_client.post("/api/quant/oms/accounts/ghost/mark-to-market/live").status_code
            == 404
        )
        assert (
            quant_client.post(
                "/api/quant/oms/daily-cycle", json={"account_id": "ghost"}
            ).status_code
            == 404
        )

    def test_live_mark_to_market_prices_holdings_from_fetched_marks(self, quant_client):
        self._create_account(quant_client)
        seeded = quant_client.post(
            f"{self.ACCOUNT_URL}/rebalance",
            json={
                "rebalance_id": "seed",
                "as_of": "2026-12-01",
                "target_weights": {"AAPL": 0.2, "MSFT": 0.2, "NVDA": 0.2},
                "prices": {"AAPL": 100.0, "MSFT": 100.0, "NVDA": 100.0},
            },
        )
        assert len(seeded.json()["fills"]) == 3
        marks = {
            "AAPL": SymbolMark("AAPL", "2026-12-02", 110.0),
            "MSFT": SymbolMark("MSFT", "2026-12-02", 95.0),
            # One session behind: still valued, and reported so the operator sees it.
            "NVDA": SymbolMark("NVDA", "2026-12-01", 88.0),
        }
        calls: list[tuple[list[str], dict]] = []

        async def _fetch(symbols, **kwargs):
            calls.append((sorted(symbols), dict(kwargs)))
            return {symbol: marks.get(symbol) for symbol in symbols}

        app.dependency_overrides[get_marks_fetcher] = lambda: _fetch

        resp = quant_client.post(f"{self.ACCOUNT_URL}/mark-to-market/live", json={"period": "3mo"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["as_of"] == "2026-12-02"
        assert body["prices"] == {"AAPL": 110.0, "MSFT": 95.0, "NVDA": 88.0}
        assert body["stale_symbols"] == ["NVDA"]
        assert calls == [(["AAPL", "MSFT", "NVDA"], {"period": "3mo"})]
        positions = quant_client.get(self.ACCOUNT_URL).json()["account"]["positions"]
        expected = sum(p["shares"] * marks[p["symbol"]].close for p in positions)
        assert body["market_value"] == pytest.approx(expected)
        nav_dates = [
            row["as_of"] for row in quant_client.get(self.ACCOUNT_URL).json()["nav_history"]
        ]
        assert nav_dates == ["2026-12-01", "2026-12-02"]

        # A holding without any mark is an error rather than a silently stale price.
        marks["NVDA"] = None
        missing = quant_client.post(f"{self.ACCOUNT_URL}/mark-to-market/live")
        assert missing.status_code == 400
        assert "NVDA" in missing.json()["detail"]
        nav_dates = [
            row["as_of"] for row in quant_client.get(self.ACCOUNT_URL).json()["nav_history"]
        ]
        assert nav_dates == ["2026-12-01", "2026-12-02"]

    def test_daily_cycle_runs_on_demand_and_reports_its_status(self, quant_client, cycle_state):
        self._create_account(quant_client)
        assert (
            quant_client.put(f"{self.ACCOUNT_URL}/mandate", json=self.VALID_MANDATE).status_code
            == 200
        )
        status_url = "/api/quant/oms/daily-cycle/status"

        idle = quant_client.get(status_url).json()
        assert idle["running"] is False
        assert idle["last_run_at"] is None and idle["last_result"] is None
        assert idle["scheduler"]["enabled"] is settings.quant_paper_daily_enabled
        assert idle["scheduler"]["time"] == settings.quant_paper_daily_time
        assert idle["scheduler"]["next_run_at"].endswith(f"T{settings.quant_paper_daily_time}:00")

        run = quant_client.post("/api/quant/oms/daily-cycle")  # no body: every mandated account
        assert run.status_code == 200
        body = run.json()
        # The mandate was saved a moment ago: the first cycle builds the book off schedule.
        assert body["summary"] == {
            "total": 1,
            "marked": 0,
            "rebalanced": 1,
            "skipped": 0,
            "failed": 0,
        }
        assert body["as_of"] == "2025-01-27"  # the loader panel's last bar
        [report] = body["accounts"]
        assert report["account_id"] == "auto-1"
        assert report["status"] == "rebalanced"
        assert report["rebalance_trigger"] == "mandate_saved"
        assert report["nav"]["as_of"] == "2025-01-27"
        assert report["nav"]["positions_count"] >= 1

        after = quant_client.get(status_url).json()
        assert after["last_run_at"] == body["ran_at"]
        assert after["last_result"] == body
        assert after["running"] is False

        # From then on the schedule alone decides: a settled account is only marked.
        settled = quant_client.post("/api/quant/oms/daily-cycle").json()
        assert settled["summary"]["marked"] == 1
        assert settled["accounts"][0]["rebalance_trigger"] is None

        # A second cycle while one is in flight is refused instead of trading twice.
        cycle_state.running = True
        assert quant_client.post("/api/quant/oms/daily-cycle").status_code == 409

    def test_only_an_overlapping_cycle_is_reported_as_a_conflict(self, quant_client, monkeypatch):
        # Any other failure of the cycle is a server error, not a "try again later":
        # a 409 would tell the operator to re-run a cycle that would fail the same way.
        async def _locked(*args, **kwargs):
            raise RuntimeError("database is locked")

        monkeypatch.setattr("app.api.routes.quant_automation.run_paper_daily_cycle", _locked)
        forgiving = TestClient(app, raise_server_exceptions=False)

        response = forgiving.post("/api/quant/oms/daily-cycle")

        assert response.status_code == 500

    def test_status_reports_no_next_run_for_a_malformed_time(self, quant_client, monkeypatch):
        monkeypatch.setattr(settings, "quant_paper_daily_time", "25:99")

        scheduler = quant_client.get("/api/quant/oms/daily-cycle/status").json()["scheduler"]

        assert scheduler == {
            "enabled": settings.quant_paper_daily_enabled,
            "time": "25:99",
            "next_run_at": None,
        }

    def test_manual_corporate_actions_and_live_mark_integration(self, quant_client):
        self._create_account(quant_client)
        rebal = quant_client.post(
            f"{self.ACCOUNT_URL}/rebalance",
            json={
                "rebalance_id": "seed-ca",
                "as_of": "2026-11-30",
                "target_weights": {"NVDA": 0.25},
                "prices": {"NVDA": 1000.0},
            },
        )
        assert rebal.status_code == 200
        nvda_pos = next(p for p in rebal.json()["account"]["positions"] if p["symbol"] == "NVDA")
        shares_before = nvda_pos["shares"]

        # Reject invalid split value (1.0) with 422 and unknown account with 404.
        bad = quant_client.post(
            f"{self.ACCOUNT_URL}/corporate-actions",
            json={
                "events": [
                    {
                        "symbol": "NVDA",
                        "ex_date": "2026-12-01",
                        "action_type": "split",
                        "value": 1.0,
                    }
                ]
            },
        )
        assert bad.status_code == 422
        missing = quant_client.post(
            "/api/quant/oms/accounts/ghost/corporate-actions",
            json={
                "events": [
                    {
                        "symbol": "NVDA",
                        "ex_date": "2026-12-01",
                        "action_type": "dividend",
                        "value": 1.0,
                    }
                ]
            },
        )
        assert missing.status_code == 404

        # Apply manual 10-for-1 split idempotently.
        res = quant_client.post(
            f"{self.ACCOUNT_URL}/corporate-actions",
            json={
                "as_of": "2026-12-01",
                "reference_prices": {"NVDA": 101.0},
                "events": [
                    {
                        "symbol": "NVDA",
                        "ex_date": "2026-12-01",
                        "action_type": "split",
                        "value": 10.0,
                        "description": "10-for-1 split",
                    }
                ],
            },
        )
        assert res.status_code == 200
        body = res.json()
        assert body["applied_count"] == 1
        after_nvda = next(p for p in body["account"]["positions"] if p["symbol"] == "NVDA")
        assert after_nvda["shares"] == shares_before * 10

        # Live mark automatically applies pending dividends on ex-date before valuation.
        async def _marks(symbols, **kwargs):
            return {"NVDA": SymbolMark("NVDA", "2026-12-02", 100.5)}

        async def _actions(symbols, **kwargs):
            return {
                "NVDA": [
                    CorporateActionEvent(
                        symbol="NVDA",
                        ex_date="2026-12-02",
                        action_type="dividend",
                        value=0.50,
                        source="yfinance",
                    )
                ]
            }

        prev_actions = app.dependency_overrides.get(get_corporate_actions_fetcher)
        app.dependency_overrides[get_marks_fetcher] = lambda: _marks
        app.dependency_overrides[get_corporate_actions_fetcher] = lambda: _actions
        try:
            marked = quant_client.post(f"{self.ACCOUNT_URL}/mark-to-market/live")
            assert marked.status_code == 200
            mb = marked.json()
            assert len(mb["corporate_actions"]) == 1
            assert mb["corporate_actions"][0]["action_type"] == "dividend"
            assert mb["corporate_actions"][0]["cash_delta"] == pytest.approx(
                shares_before * 10 * 0.50
            )
            assert mb["corporate_actions_unavailable"] is False
        finally:
            app.dependency_overrides.pop(get_marks_fetcher, None)
            if prev_actions is not None:
                app.dependency_overrides[get_corporate_actions_fetcher] = prev_actions

        detail = quant_client.get(self.ACCOUNT_URL).json()
        assert len(detail["corporate_actions"]) == 2
        assert {row["action_type"] for row in detail["corporate_actions"]} == {"split", "dividend"}

    def test_cycle_status_hydrates_after_restart_and_history_endpoint(
        self, quant_client, cycle_state, monkeypatch
    ):
        self._create_account(quant_client, "auto-1")
        self._create_account(quant_client, "auto-2")
        assert (
            quant_client.put(
                "/api/quant/oms/accounts/auto-1/mandate", json=self.VALID_MANDATE
            ).status_code
            == 200
        )

        # Empty history before any cycle runs.
        empty = quant_client.get("/api/quant/oms/daily-cycle/history")
        assert empty.status_code == 200
        assert empty.json() == {"runs": [], "count": 0, "limit": 20}

        # Run full-fleet cycle then a targeted single-account cycle.
        first = quant_client.post("/api/quant/oms/daily-cycle").json()
        second = quant_client.post(
            "/api/quant/oms/daily-cycle", json={"account_id": "auto-1"}
        ).json()

        # Simulate cold server restart: clear in-memory PaperCycleState.
        monkeypatch.setattr(daily_cycle, "_CYCLE_STATE", PaperCycleState())
        hydrated = quant_client.get("/api/quant/oms/daily-cycle/status").json()
        assert hydrated["running"] is False
        assert hydrated["last_run_at"] == second["ran_at"]
        assert hydrated["last_result"] == second

        # History endpoint lists newest first with audit metadata and bounded validation.
        hist = quant_client.get("/api/quant/oms/daily-cycle/history?limit=10").json()
        assert hist["count"] == 2
        assert hist["limit"] == 10
        assert hist["runs"][0]["account_filter"] == "auto-1"
        assert hist["runs"][0]["trigger_source"] == "manual"
        assert hist["runs"][0]["duration_ms"] >= 0
        assert hist["runs"][0]["result"] == second
        assert hist["runs"][1]["account_filter"] is None
        assert hist["runs"][1]["result"] == first

        # Filtering by account_id or trigger_source narrows the audit list accurately.
        for_other = quant_client.get("/api/quant/oms/daily-cycle/history?account_id=auto-2").json()
        assert for_other["count"] == 0
        sched = quant_client.get(
            "/api/quant/oms/daily-cycle/history?trigger_source=scheduled"
        ).json()
        assert sched["count"] == 0

        # Invalid query bounds return 422.
        assert quant_client.get("/api/quant/oms/daily-cycle/history?limit=0").status_code == 422
        assert quant_client.get("/api/quant/oms/daily-cycle/history?limit=101").status_code == 422

    def test_account_performance_attribution_and_graceful_benchmark_outage(self, quant_client):
        # Unknown account -> 404.
        assert quant_client.get("/api/quant/oms/accounts/missing/performance").status_code == 404

        self._create_account(quant_client, "perf-1")
        # Rebalance into 2 symbols on day 1 and mark across 6 business days so beta/alpha compute.
        reb = quant_client.post(
            "/api/quant/oms/accounts/perf-1/rebalance",
            json={
                "rebalance_id": "reb-init",
                "as_of": "2024-02-01",
                "target_weights": {"AAPL": 0.20, "MSFT": 0.15},
                "prices": {"AAPL": 100.0, "MSFT": 200.0},
            },
        )
        assert reb.status_code == 200

        marks = [
            ("2024-02-02", {"AAPL": 102.0, "MSFT": 203.0}),
            ("2024-02-05", {"AAPL": 101.0, "MSFT": 201.0}),
            ("2024-02-06", {"AAPL": 104.5, "MSFT": 206.0}),
            ("2024-02-07", {"AAPL": 105.0, "MSFT": 209.0}),
            ("2024-02-08", {"AAPL": 106.5, "MSFT": 211.0}),
            ("2024-02-09", {"AAPL": 108.0, "MSFT": 215.0}),
        ]
        for day, px in marks:
            r = quant_client.post(
                "/api/quant/oms/accounts/perf-1/mark-to-market",
                json={"as_of": day, "prices": px, "reset_t_plus_1": True},
            )
            assert r.status_code == 200

        resp = quant_client.get("/api/quant/oms/accounts/perf-1/performance")
        assert resp.status_code == 200
        body = resp.json()
        assert body["account_id"] == "perf-1"
        assert body["portfolio_metrics"]["observations"] == 7
        assert body["portfolio_metrics"]["total_return"] > 0.0
        assert body["benchmark_comparison"]["status"] == "ok"
        assert body["benchmark_comparison"]["benchmark_ticker"] == "^GSPC"
        assert body["benchmark_comparison"]["benchmark_source"] == "market_default"
        assert body["benchmark_comparison"]["overlap_observations"] == 6
        assert body["benchmark_comparison"]["beta"] is not None
        assert body["benchmark_comparison"]["tracking_error"] is not None
        assert body["pnl_bridge"]["reconciliation_residual"] == pytest.approx(0.0, abs=0.05)
        assert body["cost_attribution"]["total_trades_sides"] == 2
        assert body["symbol_attribution"]["total_symbols"] == 2
        # Bounded ledger reads disclose their row cap so aggregates are never silently truncated.
        assert body["ledger_history"] == {
            "rows_limit": MAX_ANALYTICS_ROWS,
            "complete": True,
            "truncated_tables": [],
        }
        assert body["equity_curve"][0]["benchmark"] == pytest.approx(
            body["equity_curve"][0]["equity"], abs=0.05
        )

        # Benchmark override and top_symbols bound are respected.
        override = quant_client.get(
            "/api/quant/oms/accounts/perf-1/performance?benchmark=xlk&top_symbols=1"
        )
        assert override.status_code == 200
        ov = override.json()
        assert ov["benchmark_comparison"]["benchmark_ticker"] == "XLK"
        assert ov["benchmark_comparison"]["benchmark_source"] == "override"
        assert len(ov["symbol_attribution"]["items"]) == 1
        assert ov["symbol_attribution"]["omitted_symbols"] == 1

        # Invalid top_symbols bounds return 422.
        assert (
            quant_client.get("/api/quant/oms/accounts/perf-1/performance?top_symbols=0").status_code
            == 422
        )
        assert (
            quant_client.get(
                "/api/quant/oms/accounts/perf-1/performance?top_symbols=51"
            ).status_code
            == 422
        )

        # Upstream benchmark outage degrades gracefully to 200 with benchmark_unavailable=True.
        async def _broken_benchmark(ticker: str):
            raise RuntimeError("upstream down")

        prev_bm = app.dependency_overrides.get(get_benchmark_fetcher)
        app.dependency_overrides[get_benchmark_fetcher] = lambda: _broken_benchmark
        try:
            degraded = quant_client.get("/api/quant/oms/accounts/perf-1/performance")
            assert degraded.status_code == 200
            dg = degraded.json()
            assert dg["benchmark_comparison"]["status"] == "unavailable"
            assert dg["benchmark_comparison"]["benchmark_unavailable"] is True
            assert dg["portfolio_metrics"]["observations"] == 7
            assert dg["pnl_bridge"]["reconciliation_residual"] == pytest.approx(0.0, abs=0.05)
        finally:
            if prev_bm is not None:
                app.dependency_overrides[get_benchmark_fetcher] = prev_bm
