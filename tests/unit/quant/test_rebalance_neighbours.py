"""The opt-in reading of a run at the other rebalance frequencies."""

from __future__ import annotations

import pytest

from app.quant.service import run_backtest_on_panel
from tests.unit.quant.rules_api_support import UNIVERSE
from tests.unit.quant.test_strategies import _make_multi_regime_panel


@pytest.fixture
def panel():
    return _make_multi_regime_panel(n_bars=320, seed=13)


FREQUENCIES = ("daily", "weekly", "biweekly", "monthly")


def _run(panel, **kwargs):
    return run_backtest_on_panel(panel, strategy_ids=["dual_momentum", "defensive"], **kwargs)


def test_a_run_that_does_not_ask_states_no_neighbours(panel):  # noqa: F811
    assert "rebalance_neighbours" not in _run(panel)


def test_the_neighbours_hold_the_run_and_the_other_three_frequencies(panel):  # noqa: F811
    reading = _run(panel, rebalance_freq="biweekly", rebalance_neighbours=True)[
        "rebalance_neighbours"
    ]
    assert reading["run"] == "biweekly"
    # The run's own frequency comes first; the others follow in calendar order.
    assert [row["rebalance_freq"] for row in reading["rows"]] == [
        "biweekly",
        "daily",
        "weekly",
        "monthly",
    ]


def test_the_run_row_is_the_run_itself_and_no_row_repeats_it(panel, monkeypatch):  # noqa: F811
    import app.quant.service as service

    plain = _run(panel, rebalance_freq="monthly")
    seen: list[str] = []
    real = service.backtest_multi_strategy

    def spy(_panel, _allocator, *, rebalance_freq, config):
        seen.append(rebalance_freq)
        return real(_panel, _allocator, rebalance_freq=rebalance_freq, config=config)

    monkeypatch.setattr(service, "backtest_multi_strategy", spy)
    reading = _run(panel, rebalance_freq="monthly", rebalance_neighbours=True)[
        "rebalance_neighbours"
    ]
    # The run's own row is read from the run, so its frequency is never run twice.
    assert seen.count("monthly") == 1
    assert seen == ["monthly", "daily", "weekly", "biweekly"]

    own = [row for row in reading["rows"] if row["rebalance_freq"] == "monthly"][0]
    assert own["sharpe"] == pytest.approx(float(plain["metrics"]["sharpe"]))
    assert own["total_return"] == pytest.approx(float(plain["metrics"]["total_return"]))


def test_every_row_carries_a_sharpe_and_a_return(panel):
    reading = _run(panel, rebalance_neighbours=True)["rebalance_neighbours"]
    assert [sorted(row) for row in reading["rows"]] == [
        ["rebalance_freq", "sharpe", "total_return"]
    ] * 4
    for row in reading["rows"]:
        assert isinstance(row["sharpe"], float)
        assert isinstance(row["total_return"], float)


class TestTheReadingAsARequest:
    """``/api/quant/backtest`` takes ``rebalance_neighbours``; unnamed, nothing is read."""

    ENDPOINT = "/api/quant/backtest"

    def _post(self, rules_client, **fields) -> dict:
        resp = rules_client.post(self.ENDPOINT, json={"universe": UNIVERSE, **fields})
        assert resp.status_code == 200, resp.text
        return resp.json()

    def test_a_request_that_does_not_ask_states_no_neighbours(self, rules_client):
        assert "rebalance_neighbours" not in self._post(rules_client)

    def test_a_request_that_asks_states_the_run_and_four_rows(self, rules_client):
        body = self._post(rules_client, rebalance_freq="weekly", rebalance_neighbours=True)

        assert body["rebalance_neighbours"]["run"] == "weekly"
        own = body["rebalance_neighbours"]["rows"][0]
        assert own["rebalance_freq"] == "weekly"
        assert own["sharpe"] == body["metrics"]["sharpe"]
        assert own["total_return"] == body["metrics"]["total_return"]
        assert len(body["rebalance_neighbours"]["rows"]) == 4
