"""API integration tests for /api/quant/* endpoints (catalog, factors, backtest, walkforward, OMS)."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.routes.quant import get_panel_loader, get_quant_ledger
from app.main import app
from app.quant.data.panel import MarketPanel
from app.quant.execution.ledger import QuantLedger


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

    app.dependency_overrides[get_quant_ledger] = lambda: ledger
    app.dependency_overrides[get_panel_loader] = lambda: _fake_loader
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.pop(get_quant_ledger, None)
        app.dependency_overrides.pop(get_panel_loader, None)


class TestQuantResearchEndpoints:
    def test_catalog_lists_factors_strategies_allocators_and_universes(self, quant_client):
        resp = quant_client.get("/api/quant/catalog")
        assert resp.status_code == 200
        body = resp.json()
        assert len(body["factors"]) >= 11
        assert len(body["strategies"]) == 4
        assert "risk_parity" in body["allocation_methods"]
        assert "us_core_leaders" in body["universes"]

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
        assert len(body["oos_equity"]) >= 80
        assert "oos_metrics" in body
        assert "deflated_sharpe" in body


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
