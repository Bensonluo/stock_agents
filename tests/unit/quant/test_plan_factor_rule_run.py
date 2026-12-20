"""A factor plan runs through the saved-version backtest path."""

from app.api.routes import quant
from app.quant.service import build_strategy, run_backtest_on_panel
from app.quant.strategies.cross_sectional import CrossSectionalFactorStrategy
from tests.unit.api.test_quant_plans_api import client  # noqa: F401
from tests.unit.quant.conftest import synthetic_panel


def test_factor_plan_run_links_real_result(client, monkeypatch):  # noqa: F811
    panel = synthetic_panel(end="2026-01-30", n_bars=180)

    async def loader(**kwargs):
        return panel, {"market": panel.market, "loaded_symbols": list(panel.symbols)}

    client.app.dependency_overrides[quant.get_panel_loader] = lambda: loader
    monkeypatch.setattr(quant, "run_backtest_on_panel", run_backtest_on_panel)
    monkeypatch.setattr(quant, "evaluate_factors_on_panel", lambda *args, **kwargs: {
        "tearsheets": {"reversal_5d": {"mean_coverage": 0.9}},
    })
    factor = client.post('/api/quant/factors/evaluate', json={
        "symbols": list(panel.symbols), "factors": ["reversal_5d"], "period": "1y",
    })
    assert factor.status_code == 200, factor.text
    plan = client.post('/api/quant/plans', json={
        "name": "因子", "source_experiment_id": factor.json()["experiment_id"],
        "candidate": "reversal_5d", "idempotency_key": "create-factor",
    }).json()
    version = plan["versions"][0]
    payload = {**version["params"], "plan_version_id": version["id"],
               "expected_plan_version": 1, "idempotency_key": "run-factor"}
    result = client.post('/api/quant/backtest', json=payload)
    assert result.status_code == 200, result.text
    assert result.json()["manifest"]["config"]["factor_mapping"] == {
        "factor": "reversal_5d", "strategy": "factor_rule:reversal_5d",
        "direction": "assumed_higher",
    }
    linked = client.get(f'/api/quant/plans/{plan["id"]}').json()["versions"][0]
    assert linked["experiment_id"] == result.json()["experiment_id"]
    assert linked["performance"]["total_return"] is not None
    assert linked["experiment"]["configuration"]["factor_mapping"]["factor"] == "reversal_5d"
    assert client.post('/api/quant/backtest', json=payload).json() == result.json()


def test_unknown_factor_is_refused(client, monkeypatch):  # noqa: F811
    monkeypatch.setattr(quant, "evaluate_factors_on_panel", lambda *args, **kwargs: {
        "tearsheets": {"unknown": {}},
    })
    factor = client.post('/api/quant/factors/evaluate', json={"symbols": ["AAA"], "factors": ["unknown"]})
    plan = client.post('/api/quant/plans', json={
        "name": "因子", "source_experiment_id": factor.json()["experiment_id"],
        "candidate": "unknown", "idempotency_key": "unknown-plan",
    }).json()
    version = plan["versions"][0]
    assert version["factor_mapping"]["reason"] == "factor_not_registered"
    response = client.post('/api/quant/backtest', json={
        **version["params"], "plan_version_id": version["id"],
        "expected_plan_version": 1, "idempotency_key": "unknown-run",
    })
    assert response.status_code == 400
    assert response.json()["detail"]["code"] == "factor_not_registered"


def test_catalog_strategy_defaults_are_unchanged():
    assert build_strategy("cross_sectional") == CrossSectionalFactorStrategy(name="cross_sectional")
