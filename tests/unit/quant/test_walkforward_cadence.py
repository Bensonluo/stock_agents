"""A walk-forward response states the rebalance frequency its folds ran at.

The request has always taken ``rebalance_freq``; the response stated nothing
about it, so a result read on its own did not say which cadence produced it.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.unit.quant.rules_api_support import UNIVERSE

ENDPOINT = "/api/quant/walkforward"
CANDIDATES = ["dual_momentum", "defensive"]


def _post(client: TestClient, **fields) -> dict:
    body = {
        "universe": UNIVERSE,
        "candidates": CANDIDATES,
        "train_bars": 60,
        "test_bars": 20,
        **fields,
    }
    resp = client.post(ENDPOINT, json=body)
    assert resp.status_code == 200, resp.text
    return resp.json()


class TestTheCadenceAResultStates:
    def test_a_request_that_names_no_cadence_states_monthly(self, rules_client):
        assert _post(rules_client)["rebalance_freq"] == "monthly"

    @pytest.mark.parametrize("freq", ["daily", "weekly", "biweekly"])
    def test_a_request_states_the_cadence_it_asked_for(self, rules_client, freq):
        assert _post(rules_client, rebalance_freq=freq)["rebalance_freq"] == freq

    def test_the_cadence_reaches_the_folds(self, rules_client):
        """The stated cadence is the one the folds ran at: another one reads differently."""
        weekly = _post(rules_client, rebalance_freq="weekly")
        monthly = _post(rules_client, rebalance_freq="monthly")

        assert weekly["oos_metrics"]["sharpe"] != monthly["oos_metrics"]["sharpe"]
