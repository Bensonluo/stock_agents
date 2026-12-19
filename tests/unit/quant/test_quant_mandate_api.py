"""HTTP tests of the mandate endpoint: what a stored mandate may name and hold.

The daily cycle that follows a mandate is covered in ``test_quant_api.py``
and ``test_execution_daily_cycle.py``. This file is about the checks at the
boundary, where a mandate is saved.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

import app.api.routes.quant as quant_routes
from app.api.routes.quant import get_panel_loader, get_quant_ledger
from app.api.routes.quant_automation import PaperMandateRequest, _mandate_market
from app.main import app
from app.quant.execution.ledger import QuantLedger

ACCOUNT_URL = "/api/quant/oms/accounts/auto-1"
VALID_MANDATE = {"universe": "us_core_leaders"}


@pytest.fixture()
def client(tmp_path):
    """HTTP client over a fresh ledger. Saving a mandate loads no market panel."""
    ledger = QuantLedger(db_path=tmp_path / "mandate_api.db")
    app.dependency_overrides[get_quant_ledger] = lambda: ledger
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.pop(get_quant_ledger, None)


def _create_account(client: TestClient, account_id: str = "auto-1", market: str = "us") -> None:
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


class TestMandateEndpoint:
    def test_mandate_round_trip_and_account_detail(self, client):
        _create_account(client)
        url = f"{ACCOUNT_URL}/mandate"
        payload = {
            "universe": "us_core_leaders",
            "strategies": ["Cross_Sectional", "defensive"],
            "rebalance_freq": "weekly",
            "turnover_deadband": 0.01,
            "selection_buffer": 0.5,
        }

        put = client.put(url, json=payload)
        assert put.status_code == 200
        mandate = put.json()["mandate"]
        assert mandate["universe"] == "us_core_leaders"
        assert mandate["strategies"] == ["cross_sectional", "defensive"]
        assert mandate["rebalance_freq"] == "weekly"
        assert mandate["turnover_deadband"] == 0.01
        assert mandate["selection_buffer"] == 0.5
        assert mandate["allocation_method"] == "risk_parity"
        assert mandate["enabled"] is True

        assert client.get(ACCOUNT_URL).json()["mandate"] == mandate

        # Replacing pauses the mandate instead of adding a second one.
        paused = client.put(url, json={**payload, "enabled": False})
        assert paused.status_code == 200
        assert paused.json()["mandate"]["enabled"] is False

        removed = client.delete(url)
        assert removed.status_code == 200
        assert removed.json() == {"account_id": "auto-1", "mandate": None, "deleted": True}
        assert client.delete(url).json()["deleted"] is False
        assert client.get(ACCOUNT_URL).json()["mandate"] is None

    def test_mandate_rejects_invalid_configurations(self, client):
        _create_account(client)
        url = f"{ACCOUNT_URL}/mandate"
        rejected = [
            {"universe": None},  # neither a universe nor symbols
            {"symbols": ["AAPL"]},  # both at once
            {"universe": "not_a_universe"},
            {"strategies": ["not_a_strategy"]},
            {"allocation_method": "static"},  # needs weights the cycle cannot supply
            {"rebalance_freq": "biweekly"},
            {"soft_drawdown": None},  # only one of the drawdown pair
            {"soft_drawdown": 0.20, "hard_drawdown": 0.10},  # hard must exceed soft
            {"max_single_weight": 0.0},
            {"selection_buffer": 1.5},
            {"selection_buffer": -0.1},
            {"unexpected": True},
        ]
        for override in rejected:
            resp = client.put(url, json={**VALID_MANDATE, **override})
            assert resp.status_code == 422, override
        # A name that is no universe is told which ones are, of both kinds.
        detail = str(client.put(url, json={"universe": "not_a_universe"}).json()["detail"])
        assert "us_core_leaders" in detail
        assert "cn_csi300_index" in detail
        assert client.get(ACCOUNT_URL).json()["mandate"] is None

    def test_mandate_must_match_the_account_market(self, client):
        _create_account(client)
        url = f"{ACCOUNT_URL}/mandate"

        preset = client.put(url, json={"universe": "cn_csi300_leaders"})
        assert preset.status_code == 400
        assert "cn" in preset.json()["detail"]
        # A list mixing markets fits no single-market account either.
        assert client.put(url, json={"symbols": ["AAPL", "600519"]}).status_code == 400

        # A preset and a custom list are both accepted when their market lines up.
        assert client.put(url, json=VALID_MANDATE).status_code == 200
        custom = client.put(url, json={"symbols": ["aapl", "MSFT"]})
        assert custom.status_code == 200
        assert custom.json()["mandate"]["symbols"] == ["AAPL", "MSFT"]

    def test_an_index_universe_is_a_mandate_on_an_account_of_its_market(self, client):
        """An index universe trades the market of its index: here, not that of a US account."""
        _create_account(client)
        index = client.put(f"{ACCOUNT_URL}/mandate", json={"universe": "cn_csi300_index"})
        assert index.status_code == 400
        assert "cn" in index.json()["detail"]

        _create_account(client, account_id="cn-1", market="cn")
        put = client.put(
            "/api/quant/oms/accounts/cn-1/mandate", json={"universe": "cn_csi300_index"}
        )
        assert put.status_code == 200
        assert put.json()["mandate"]["universe"] == "cn_csi300_index"
        assert put.json()["mandate"]["symbols"] == []

    def test_the_market_of_a_name_that_is_no_universe_is_an_error(self):
        """Only a model built without validation gets here; the lookup itself stays total."""
        unvalidated = PaperMandateRequest.model_construct(universe="retired_universe", symbols=None)

        with pytest.raises(ValueError, match="Unknown universe 'retired_universe'"):
            _mandate_market(unvalidated)


class TestManualRebalanceSelectionBuffer:
    """A manual live-signal rebalance takes the buffer a backtest request takes."""

    @staticmethod
    def _arm(monkeypatch):
        class _Panel:
            symbols: list[str] = []
            sectors: dict[str, str] = {}

        async def _loader(**kwargs):
            return _Panel(), {}

        asked: list[dict[str, object]] = []

        def _signal(panel, **kwargs):
            asked.append(kwargs)
            return {}, {}, {}, {}, {}

        app.dependency_overrides[get_panel_loader] = lambda: _loader
        monkeypatch.setattr(quant_routes, "compute_live_target_weights", _signal)
        return asked

    def test_a_manual_rebalance_hands_its_buffer_to_the_signal(self, client, monkeypatch):
        _create_account(client)
        asked = self._arm(monkeypatch)
        try:
            response = client.post(
                f"{ACCOUNT_URL}/rebalance",
                json={
                    "rebalance_id": "reb-buffer",
                    "universe": "us_core_leaders",
                    "strategies": ["cross_sectional"],
                    "selection_buffer": 0.5,
                    "fit_target_to_capital": False,
                },
            )
        finally:
            app.dependency_overrides.pop(get_panel_loader, None)

        assert response.status_code == 200, response.text
        assert [call.get("selection_buffer") for call in asked] == [0.5]

    def test_a_manual_rebalance_that_names_no_buffer_sends_none(self, client, monkeypatch):
        _create_account(client)
        asked = self._arm(monkeypatch)
        try:
            response = client.post(
                f"{ACCOUNT_URL}/rebalance",
                json={
                    "rebalance_id": "reb-plain",
                    "universe": "us_core_leaders",
                    "strategies": ["cross_sectional"],
                    "fit_target_to_capital": False,
                },
            )
        finally:
            app.dependency_overrides.pop(get_panel_loader, None)

        assert response.status_code == 200, response.text
        assert [call.get("selection_buffer") for call in asked] == [0.0]

    def test_a_manual_rebalance_refuses_a_buffer_outside_0_to_1(self, client):
        _create_account(client)
        response = client.post(
            f"{ACCOUNT_URL}/rebalance",
            json={
                "rebalance_id": "reb-bad",
                "universe": "us_core_leaders",
                "strategies": ["cross_sectional"],
                "selection_buffer": 1.5,
            },
        )

        assert response.status_code == 422
