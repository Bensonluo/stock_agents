"""The paper order rules as a walk-forward request asks for them.

``/api/quant/walkforward`` takes the same three order rules a paper account
trades under, ``turnover_deadband``, ``min_trade_notional`` and
``cash_buffer_pct``, and the same ``fit_target_to_capital`` switch as
``/api/quant/backtest``, with a cap of its own on one kept name; the backtests
of every fold run under them. The tests here send them through the endpoint and
read what comes back: ``rules`` names the rules the run was held to, a request
that names none gets the run it had, a rule that bites changes the stitched
out-of-sample path, and a minimum no order can meet leaves the book where it
started.

The panel, the loader and the ledger come from the shared fixtures, so no test
leaves the machine. The panel is long enough for the candidates to trade inside
the out-of-sample windows, so a rule that bites can be told apart from one that
does not. The pair in ``CANDIDATES`` picks a book of about one name, which every
band tried on this panel left where it was; ``SEVERAL_NAMES`` picks a book of
several names, whose weights a band moves.
"""

from __future__ import annotations

from typing import Any

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from app.quant.backtest.engine import PortfolioBacktestConfig
from app.quant.backtest.walkforward import PurgedWalkForwardResult
from app.quant.service import run_walkforward_on_panel
from tests.unit.quant.rules_api_support import (
    CASH,
    PAPER_RULES,
    SMALL,
    UNIVERSE,
    synthetic_cn_panel,
)

ENDPOINT = "/api/quant/walkforward"
# Two candidates, so that each fold selects one; two folds fit the panel.
CANDIDATES = ["dual_momentum", "mean_reversion"]
# Two candidates whose folds select ``cross_sectional``, a book of several names.
# A deadband keeps a held name that stays in the target at the weight it has when
# the target moved by less than the band, so it moves this book and not the
# one-name book the pair above picks.
SEVERAL_NAMES = ["cross_sectional", "dual_momentum"]
# What a run that was asked for no rule is held to.
NO_RULES = {
    "turnover_deadband": 0.0,
    "min_trade_notional": 0.0,
    "cash_buffer_pct": 0.0,
    "fit_target_to_capital": False,
    "fit_max_weight": 0.25,
}


def _post(client: TestClient, *, candidates: list[str] = CANDIDATES, **rules: float | bool) -> dict:
    """One walk-forward of ``candidates`` at ``CASH`` under ``rules``; a 200 answer's body."""
    resp = client.post(
        ENDPOINT,
        json={
            "universe": UNIVERSE,
            "candidates": candidates,
            "initial_cash": CASH,
            **rules,
        },
    )
    assert resp.status_code == 200, resp.text
    return resp.json()


def _oos_returns(body: dict) -> list[float]:
    return [point["return"] for point in body["oos_equity"]]


def _capture_walk_forward(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Replace the walk-forward run with a capture of the backtest config it is handed."""
    captured: dict[str, Any] = {}

    def _fake(panel, candidates, *, wf_config=None, bt_config=None, estimate_pbo=False):
        captured["config"] = bt_config
        captured["estimate_pbo"] = estimate_pbo
        return PurgedWalkForwardResult(
            folds=[],
            oos_equity=pd.Series(dtype=float),
            oos_returns=pd.Series(dtype=float),
            oos_metrics={},
            trial_sharpes=[],
            configs_tested=len(candidates),
            deflated_sharpe=None,
            is_vs_oos_degradation=None,
        )

    monkeypatch.setattr("app.quant.service.run_purged_walk_forward", _fake)
    return captured


class TestTheRulesAsARequestStatesThem:
    def test_response_states_benchmark_calendar_coverage_and_source(self, walkforward_rules_client):
        body = _post(walkforward_rules_client)
        assert body["oos_benchmark_calendar"]["basis"] == "panel_dates"
        assert body["oos_benchmark_coverage"]["test_days"] == len(body["oos_equity"])
        source = body["input_snapshot"]["benchmark_source"]
        assert set(source) == {"symbol", "provider", "version", "fetched_at", "missing_reasons"}
        assert body["oos_benchmark_status"] in {
            "available", "not_provided", "incomplete_prices", "no_test_periods"
        }

    def test_a_request_that_names_no_rule_gets_the_run_it_had(self, walkforward_rules_client):
        body = _post(walkforward_rules_client)

        assert body["rules"] == NO_RULES
        assert len(body["folds"]) >= 1
        # The candidates trade out of sample, so the rules below have a book to act on.
        assert any(point["return"] != 0.0 for point in body["oos_equity"])

    def test_the_paper_rules_are_stated_as_the_run_holds_them(self, walkforward_rules_client):
        body = _post(walkforward_rules_client, **PAPER_RULES)

        assert body["rules"] == {**NO_RULES, **PAPER_RULES}
        assert len(body["folds"]) >= 1

    def test_a_buffer_that_cuts_the_book_reaches_every_fold(self, walkforward_rules_client):
        # The candidates hold less than the whole book, so only a buffer that
        # cuts into what they hold can be told apart from none.
        unruled = _post(walkforward_rules_client)
        body = _post(walkforward_rules_client, cash_buffer_pct=0.9)

        assert body["rules"]["cash_buffer_pct"] == 0.9
        assert [fold["fold"] for fold in body["folds"]] == [
            fold["fold"] for fold in unruled["folds"]
        ]
        assert _oos_returns(body) != _oos_returns(unruled)

    def test_a_deadband_that_moves_the_book_changes_the_stitched_path(
        self, walkforward_rules_client
    ):
        # With each fold starting from cash, this synthetic panel needs a
        # 2% band to keep a weight unchanged at the next rebalance.
        unruled = _post(walkforward_rules_client, candidates=SEVERAL_NAMES)
        body = _post(walkforward_rules_client, candidates=SEVERAL_NAMES, turnover_deadband=0.02)

        assert body["rules"]["turnover_deadband"] == 0.02
        assert len(body["folds"]) == len(unruled["folds"])
        assert _oos_returns(body) != _oos_returns(unruled)

    def test_a_minimum_no_order_can_meet_leaves_the_book_where_it_started(
        self, walkforward_rules_client
    ):
        body = _post(walkforward_rules_client, min_trade_notional=1e9)

        assert body["rules"]["min_trade_notional"] == 1e9
        assert body["oos_equity"] == []
        assert any(f["status"] == "no_rankable_candidate" for f in body["folds"])

    @pytest.mark.parametrize(
        "rule",
        [
            {"turnover_deadband": -0.01},
            {"turnover_deadband": 0.3},
            {"min_trade_notional": -1.0},
            {"cash_buffer_pct": -0.01},
            {"cash_buffer_pct": 1.0},
            {"fit_max_weight": 0.0},
            {"fit_max_weight": 1.5},
        ],
    )
    def test_a_rule_out_of_range_is_refused(self, walkforward_rules_client, rule):
        resp = walkforward_rules_client.post(ENDPOINT, json={"universe": UNIVERSE, **rule})

        assert resp.status_code == 422
        # Refused for the value, not for the name: the field is in the schema.
        assert list(rule)[0] in resp.text
        assert all(item["type"] != "extra_forbidden" for item in resp.json()["detail"])


class TestTheFitAsARequestAsksForIt:
    """The fit of a target to its equity, off unless a request asks for it."""

    def test_the_fit_changes_the_book_each_fold_holds(self, walkforward_rules_client):
        # At 20,000 a book of twelve names asks for less than a lot of many of
        # them, so the fit has names to pass over and scales the rest up.
        unfitted = _post(walkforward_rules_client, initial_cash=SMALL)
        body = _post(walkforward_rules_client, initial_cash=SMALL, fit_target_to_capital=True)

        assert body["rules"]["fit_target_to_capital"] is True
        assert body["rules"]["fit_max_weight"] == 0.25
        assert _oos_returns(body) != _oos_returns(unfitted)

    def test_a_cap_the_request_names_is_the_cap_the_fit_keeps(self, walkforward_rules_client):
        # A cap of 0.1 % of 100,000 is 100 CNY, less than any lot of this panel costs
        # (no share of it trades near 1 CNY), so the fit that keeps to it holds no
        # name and the book stays in cash.
        uncapped = _post(walkforward_rules_client, fit_target_to_capital=True)
        body = _post(walkforward_rules_client, fit_target_to_capital=True, fit_max_weight=0.001)

        assert body["rules"]["fit_max_weight"] == 0.001
        assert body["oos_equity"] == []
        assert any(f["status"] == "no_rankable_candidate" for f in body["folds"])
        assert any(point["return"] != 0.0 for point in uncapped["oos_equity"])
        assert _oos_returns(body) != _oos_returns(uncapped)


class TestTheRulesReachTheBacktestConfig:
    """The service hands one config to the walk-forward; the rules ride on it."""

    def test_a_service_call_without_the_arguments_hands_over_the_config_it_did(self, monkeypatch):
        captured = _capture_walk_forward(monkeypatch)

        response = run_walkforward_on_panel(synthetic_cn_panel(), candidates=("dual_momentum",))

        assert captured["config"] == PortfolioBacktestConfig(
            initial_cash=1_000_000.0, impact_coeff=0.25
        )
        assert response["rules"] == NO_RULES
        # Not asked for, the overfitting reading is not run and the response says so.
        assert captured["estimate_pbo"] is False
        assert response["pbo"] is None

    def test_a_service_call_with_the_rules_hands_them_over(self, monkeypatch):
        captured = _capture_walk_forward(monkeypatch)

        response = run_walkforward_on_panel(
            synthetic_cn_panel(),
            candidates=("dual_momentum",),
            turnover_deadband=0.005,
            min_trade_notional=500.0,
            cash_buffer_pct=0.01,
            fit_target_to_capital=True,
        )

        assert captured["config"] == PortfolioBacktestConfig(
            initial_cash=1_000_000.0,
            impact_coeff=0.25,
            turnover_deadband=0.005,
            min_trade_notional=500.0,
            cash_buffer_pct=0.01,
            fit_target_to_capital=True,
        )
        assert response["rules"] == {**NO_RULES, **PAPER_RULES, "fit_target_to_capital": True}

    def test_a_service_call_with_a_cap_hands_it_over(self, monkeypatch):
        captured = _capture_walk_forward(monkeypatch)

        response = run_walkforward_on_panel(
            synthetic_cn_panel(),
            candidates=("dual_momentum",),
            fit_target_to_capital=True,
            fit_max_weight=0.1,
        )

        assert captured["config"] == PortfolioBacktestConfig(
            initial_cash=1_000_000.0,
            impact_coeff=0.25,
            fit_target_to_capital=True,
            fit_max_weight=0.1,
        )
        assert response["rules"]["fit_max_weight"] == 0.1


def test_the_response_lists_the_deepest_out_of_sample_drawdowns(walkforward_rules_client):
    body = _post(walkforward_rules_client)

    episodes = body["oos_drawdown_episodes"]
    assert isinstance(episodes, list)
    assert len(episodes) <= 5
    # Listed deepest first, so the first is the max drawdown the metrics state.
    assert episodes[0]["depth"] == pytest.approx(body["oos_metrics"]["max_drawdown"], abs=1e-6)
    assert episodes[0]["recovery_date"] is None or episodes[0]["bars_to_recover"] >= 1
    if len(episodes) > 1:
        assert episodes[1]["depth"] <= episodes[0]["depth"]


def test_the_response_states_the_walk_forward_efficiency(walkforward_rules_client):
    body = _post(walkforward_rules_client)

    for fold in body["folds"]:
        assert fold["train_bars"] >= 1 and fold["test_bars"] >= 1
        if fold["status"] == "ok":
            assert isinstance(fold["train_return"], int | float)
        else:
            assert fold["train_return"] is None and fold["selected_candidate"] is None
    reading = body["walk_forward_efficiency"]
    if reading is not None:
        assert set(reading) == {"ratio", "folds_read", "folds_total"}
        assert reading["folds_total"] == len(body["folds"])
        assert 1 <= reading["folds_read"] <= reading["folds_total"]
