"""The paper order rules as a backtest request asks for them.

``/api/quant/backtest`` takes ``min_trade_notional`` and ``cash_buffer_pct``,
the rules a paper account trades under, and ``fit_target_to_capital``, the fit
of each target to the equity before any order is drawn. The tests here send
them through the endpoint and read what comes back: the manifest names the
rules the run was held to, the lot-fit reading counts the names the minimum
kept out, an order the minimum holds back comes back as a blocked row that
names the rule, and the capital-fit reading says what the fit kept.

The panel is built here and the loader and the ledger are replaced, so no test
leaves the machine.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.api.routes.quant import get_panel_loader, get_quant_ledger
from app.main import app
from app.quant.data.panel import MarketPanel
from app.quant.execution.ledger import QuantLedger
from app.quant.service import run_backtest_on_panel

ENDPOINT = "/api/quant/backtest"
UNIVERSE = "synthetic_twelve"
CASH = 100_000
# A book small enough that whole lots leave names of the panel out.
SMALL = 20_000
# The rules a paper account trades under; ``RebalanceConfig`` holds the same two.
PAPER_RULES = {"min_trade_notional": 500.0, "cash_buffer_pct": 0.01}


def _synthetic_cn_panel(n_bars: int = 280, seed: int = 23) -> MarketPanel:
    """Twelve A-shares whose prices span 2 to 60 CNY, on business days."""
    rng = np.random.default_rng(seed)
    dates = pd.bdate_range("2025-01-02", periods=n_bars)
    symbols = [f"{index:06d}" for index in range(1, 13)]
    frames = {}
    for sym in symbols:
        close = rng.uniform(2.0, 60.0) * np.exp(np.cumsum(rng.normal(0.0, 0.006, n_bars)))
        open_px = close * (1.0 + rng.normal(0.0, 0.001, n_bars))
        frames[sym] = pd.DataFrame(
            {
                "open": open_px,
                "high": close * 1.01,
                "low": close * 0.99,
                "close": close,
                "volume": np.full(n_bars, 5_000_000.0),
            },
            index=dates,
        )
    sectors = {sym: f"S{index // 3}" for index, sym in enumerate(symbols)}
    return MarketPanel.from_symbol_frames(frames, market="cn", sectors=sectors)


@pytest.fixture()
def client(tmp_path):
    panel = _synthetic_cn_panel()

    async def _fake_loader(**kwargs):
        return panel, {
            "universe": kwargs.get("universe"),
            "loaded_symbols": list(panel.symbols),
            "failed_symbols": [],
            "market": panel.market,
            "bars": panel.n_bars,
            "benchmark": None,
        }

    app.dependency_overrides[get_quant_ledger] = lambda: QuantLedger(
        db_path=tmp_path / "api_oms.db"
    )
    app.dependency_overrides[get_panel_loader] = lambda: _fake_loader
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_quant_ledger, None)
        app.dependency_overrides.pop(get_panel_loader, None)


def _post(client: TestClient, **rules: float) -> dict:
    """One backtest of ``CASH`` under ``rules``; the body of a 200 answer."""
    resp = client.post(ENDPOINT, json={"universe": UNIVERSE, "initial_cash": CASH, **rules})
    assert resp.status_code == 200, resp.text
    return resp.json()


class TestTheRulesAsARequestStatesThem:
    def test_a_request_that_names_no_rule_gets_the_run_it_had(self, client):
        body = _post(client)

        config = body["manifest"]["config"]
        assert config["min_trade_notional"] == 0.0
        assert config["cash_buffer_pct"] == 0.0
        last = body["lot_fit"]["last"]
        assert last["min_trade_notional"] == 0.0
        assert last["below_min_names"] == 0
        assert last["below_min_weight"] == 0.0
        assert body["lot_fit"]["avg_below_min_names"] == 0.0
        assert body["lot_fit"]["avg_below_min_weight"] == 0.0

    def test_the_paper_rules_reach_the_manifest_and_the_reading(self, client):
        body = _post(client, **PAPER_RULES)

        config = body["manifest"]["config"]
        assert config["min_trade_notional"] == 500.0
        assert config["cash_buffer_pct"] == 0.01
        last = body["lot_fit"]["last"]
        assert last["min_trade_notional"] == 500.0
        # The reading counts what the minimum keeps out among the names whose
        # lots it could hold, and the target was cut to what the buffer leaves.
        assert last["target_names"] >= 1
        assert last["below_lot_names"] + last["below_min_names"] <= last["target_names"]
        assert last["target_gross"] <= 0.99 + 1e-9

    def test_an_order_the_minimum_holds_back_comes_back_naming_the_rule(self, client):
        body = _post(client, min_trade_notional=1e9)

        assert body["trades_total"] == 0
        assert body["trades"] == []
        assert body["blocked_orders_total"] >= 1
        assert {row["reason"] for row in body["blocked_orders"]} == {"min_trade_notional"}
        assert body["metrics"]["blocked_order_count"] == body["blocked_orders_total"]
        # No lot is worth a billion, so every target name is one the minimum
        # keeps out, or one whose lots it cannot hold at all.
        last = body["lot_fit"]["last"]
        assert last["min_trade_notional"] == 1e9
        assert last["target_names"] >= 1
        assert last["below_lot_names"] + last["below_min_names"] == last["target_names"]
        # Nothing traded, so nothing was paid.
        assert body["equity_curve"][-1]["equity"] == float(CASH)

    @pytest.mark.parametrize(
        "rule",
        [{"min_trade_notional": -1.0}, {"cash_buffer_pct": -0.01}, {"cash_buffer_pct": 1.0}],
    )
    def test_a_rule_out_of_range_is_refused(self, client, rule):
        resp = client.post(ENDPOINT, json={"universe": UNIVERSE, "initial_cash": CASH, **rule})

        assert resp.status_code == 422


class TestTheFitAsARequestAsksForIt:
    """The fit of a target to its equity, off unless a request asks for it."""

    def test_a_request_that_does_not_ask_for_the_fit_says_it_did_not_run(self, client):
        body = _post(client)

        assert body["capital_fit"] == {"applied": False}
        assert body["manifest"]["config"]["fit_target_to_capital"] is False
        assert body["manifest"]["config"]["fit_max_weight"] == 0.25

    def test_the_fit_reaches_the_manifest_and_the_reading(self, client):
        # At 20,000 a book of twelve names asks for less than a lot of many of
        # them, so the fit has names to pass over and scales the rest up.
        unfitted = _post(client, initial_cash=SMALL)
        body = _post(client, initial_cash=SMALL, fit_target_to_capital=True)

        config = body["manifest"]["config"]
        assert config["fit_target_to_capital"] is True
        assert config["fit_max_weight"] == 0.25
        reading = body["capital_fit"]
        assert reading["applied"] is True
        assert reading["max_weight"] == 0.25
        assert reading["rebalances"] == body["lot_fit"]["rebalances"] >= 1
        assert reading["avg_kept_share"] < 1.0
        assert reading["avg_scale"] > 1.0
        # The lot-fit reading is taken on the fitted book, which leaves no name out.
        last = body["lot_fit"]["last"]
        assert last["target_names"] == reading["last"]["kept_names"]
        assert last["below_lot_names"] == 0
        assert body["lot_fit"]["avg_below_lot_names"] == 0.0
        # The same request without the fit left names below their lot.
        assert unfitted["capital_fit"] == {"applied": False}
        assert unfitted["lot_fit"]["avg_below_lot_names"] > 0.0

    def test_the_fit_keeps_to_the_cap_the_request_names(self, client):
        body = _post(client, initial_cash=SMALL, fit_target_to_capital=True, max_single_weight=0.10)

        assert body["manifest"]["config"]["fit_max_weight"] == 0.10
        assert body["capital_fit"]["max_weight"] == 0.10

    def test_the_service_asked_directly_without_the_argument_does_not_fit(self):
        # The endpoint names the switch in so many words. A caller of the
        # service may leave the argument out, and gets the run it had.
        response = run_backtest_on_panel(
            _synthetic_cn_panel(), strategy_ids=("dual_momentum",), initial_cash=SMALL
        )

        assert response["capital_fit"] == {"applied": False}
        assert response["manifest"]["config"]["fit_target_to_capital"] is False
