from collections import defaultdict

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes import quant, quant_binding, quant_plans, quant_trace
from app.config import settings
from app.quant.execution.ledger import QuantLedger
from app.storage import database
from tests.unit.quant.conftest import synthetic_panel

PANEL = synthetic_panel(end="2026-01-30", n_bars=300, market="cn")


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(database, "DB_PATH", tmp_path / "history.db")
    monkeypatch.setattr(database.Database, "_instance", None)
    monkeypatch.setattr(database, "_db_instance", None)
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    ledger = QuantLedger(tmp_path / "ledger.db")
    async def loader(**kwargs):
        return PANEL, {"market": "cn", "benchmark": "SYNTH", "loaded_symbols": list(PANEL.symbols)}
    app = FastAPI()
    for router in (quant.router, quant_plans.router, quant_binding.router, quant_trace.router):
        app.include_router(router, prefix="/api/quant")
    app.dependency_overrides[quant.get_quant_ledger] = lambda: ledger
    app.dependency_overrides[quant.get_panel_loader] = lambda: loader
    return TestClient(app)


def test_archived_fixed_run_previews_and_view_only_run_explains_limit(client):
    body = {"symbols": list(PANEL.symbols), "strategies": ["defensive"]}
    for archived in (False, True):
        run = client.post("/api/quant/backtest", json={**body, "export_inputs": archived})
        assert run.status_code == 200, run.text
        experiment = client.get(f'/api/quant/experiments/{run.json()["experiment_id"]}').json()
        assert experiment["view_only"] is not archived
        plan = client.post("/api/quant/plans", json={"name": "test", "source_experiment_id": experiment["id"], "idempotency_key": f"plan-{archived}"}).json()
        response = client.post("/api/quant/paper-previews", json={"plan_id": plan["id"], "plan_version": 1, "account_template": {"name": "paper", "market": "cn", "initial_cash": 100000}, "idempotency_key": f"preview-{archived}"})
        assert response.status_code == 200, response.text
        preview = response.json()
        if archived:
            assert preview["recompute"]["same_input"]["status"] == "completed"
        else:
            assert preview["recompute"]["blocking"][0]["detail"] == "仅能查看结果；勾选“保存本次输入”重跑后再用于模拟跟踪"


def test_archive_failure_preserves_reason_and_stays_view_only(client, monkeypatch):
    from app.quant.backtest import walkforward_archive

    monkeypatch.setattr(walkforward_archive, "MAX_RAW_BYTES", 1)
    run = client.post("/api/quant/backtest", json={"symbols": list(PANEL.symbols), "strategies": ["defensive"], "export_inputs": True})
    assert run.status_code == 200
    experiment = client.get(f'/api/quant/experiments/{run.json()["experiment_id"]}').json()
    assert experiment["view_only"]
    assert experiment["inputs"]["archive"] == "not_archived"
    assert experiment["inputs"]["archive_status"] == {"status": "too_large", "reason": "raw_size_limit"}


def test_confirm_retry_persists_one_account_and_reconciles_event(client):
    run = client.post("/api/quant/backtest", json={"symbols": list(PANEL.symbols), "strategies": ["defensive"], "export_inputs": True}).json()
    plan = client.post("/api/quant/plans", json={"name": "test", "source_experiment_id": run["experiment_id"], "idempotency_key": "plan"}).json()
    preview = client.post("/api/quant/paper-previews", json={"plan_id": plan["id"], "plan_version": 1, "account_template": {"name": "paper", "market": "cn", "initial_cash": 100000}, "idempotency_key": "preview"}).json()
    body = {"preview_id": preview["preview_id"], "idempotency_key": "confirm", "confirmed": {"plan_version": 1, "recompute_experiment_id": preview["recompute"]["account_conditions"]["experiment_id"], "first_effective_day_unknown": "由下一次例行调仓决定"}}
    first = client.post("/api/quant/paper-bindings", json=body)
    assert first.status_code == 200, first.text
    assert client.post("/api/quant/paper-bindings", json=body).json() == first.json()
    binding = first.json()["binding"]
    assert client.get(f'/api/quant/paper-bindings/{binding["id"]}').json() == first.json()
    assert len(client.get("/api/quant/paper-bindings").json()["items"]) == 1
    with database.get_database()._get_connection() as conn:
        assert conn.execute("SELECT count(*) FROM research_events WHERE kind='paper_bound' AND source='confirm'").fetchone()[0] == 1


def test_shared_workspace_denies_personal_writes(client, monkeypatch):
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    result = client.post("/api/quant/paper-previews", json={"plan_id": "x", "plan_version": 1, "account_template": {"name": "paper", "market": "cn", "initial_cash": 100000}, "idempotency_key": "x"})
    assert result.status_code == 403
    assert result.json()["detail"]["code"] == "personal_writes_disabled"
    assert client.get("/api/quant/paper-bindings").json() == {"items": []}


def _independent_metrics(result):
    """Rebuild pre-open equity from fills and previous cash, without using reported turnover."""
    path = result["equity_curve"]
    peak = path[0]["equity"]
    max_loss = 0
    turnover = 0
    costs = 0
    positions = defaultdict(int)
    trades = defaultdict(list)
    assert 0 < len(result["trades"]) == result["trades_total"]
    for trade in result["trades"]:
        trades[trade["date"]].append(trade)
    cash = path[0]["cash"]
    for i, point in enumerate(path):
        peak = max(peak, point["equity"])
        max_loss = max(max_loss, 1 - point["equity"] / peak)
        before = cash + sum(n * PANEL.open.iloc[i][s] for s, n in positions.items())
        for fill in trades[point["date"]]:
            positions[fill["symbol"]] += fill["shares"] * (1 if fill["action"] == "buy" else -1)
            costs += fill["commission_and_tax"] + fill["slippage_cost"] + fill["impact_cost"]
            turnover += fill["gross_value"] / (2 * before)
        cash = point["cash"]
    return {"total_return": path[-1]["equity"] / path[0]["equity"] - 1,
            "max_drawdown": max_loss, "annualized_turnover": turnover * 252 / len(path),
            "total_friction": costs}


def test_fixed_candidate_to_compared_frozen_version_binding_and_three_rebalances(client):
    def post(route, **payload):
        response = client.post("/api/quant/" + route, json=payload)
        assert response.is_success, response.text[:400]
        return response.json()

    common = {"symbols": list(PANEL.symbols), "period": "2y", "rebalance_freq": "weekly",
              "impact_coeff": 0, "turnover_deadband": 0, "export_inputs": True}
    fixed = post("backtest", **common, strategies=["defensive"])
    forward = post("walkforward", **common, candidates=["defensive"], train_bars=160, test_bars=50)
    assert len(forward["folds"]) >= 2
    draft = post("plans", name="候选", source_experiment_id=forward["experiment_id"],
                 candidate="defensive", idempotency_key="from-wf")["versions"][0]
    assert draft["experiment_id"] is None and draft["performance"] is None
    candidate = post("backtest", **draft["params"], plan_version_id=draft["id"],
                     expected_plan_version=1, idempotency_key="fixed-candidate")
    assert candidate["metrics"]["total_return"] == fixed["metrics"]["total_return"]
    monthly = post("backtest", **{**common, "rebalance_freq": "monthly"}, strategies=["defensive"])
    plan = post("plans", name="连续实验", source_experiment_id=monthly["experiment_id"],
                idempotency_key="create-fixed")
    path = f"plans/{plan['id']}"
    first = plan["versions"][0]
    second = post(f"{path}/versions", expected_version=1, idempotency_key="add-weekly",
                  params={**first["params"], "rebalance_freq": "weekly"})["versions"][1]

    def compare(pair):
        response = client.get(f"/api/quant/{path}/compare?versions={pair}")
        assert response.status_code == 200
        return response.json()

    unrun = compare("1,2")
    assert not unrun["comparable"] and unrun["metrics"]["total_return"]["right"] is None
    weekly = post("backtest", **second["params"], plan_version_id=second["id"],
                  expected_plan_version=2, idempotency_key="run-weekly")
    before, after = map(_independent_metrics, [monthly, weekly])
    direct, reverse = compare("1,2"), compare("2,1")
    assert direct["comparable"] and direct["single_variable"] == "rebalance_freq"
    assert list(direct["differences"]) == ["rebalance_freq"]
    for key, row in direct["metrics"].items():
        tolerance = 0.01 if key == "total_friction" else 1e-6
        assert float(row["left"]) == pytest.approx(before[key], abs=tolerance)
        assert float(row["right"]) == pytest.approx(after[key], abs=tolerance)
        assert float(row["delta"]) == pytest.approx(after[key] - before[key], abs=tolerance)
        assert float(reverse["metrics"][key]["delta"]) == -float(row["delta"])
    archive = client.get("/api/quant/plan-archives", params={"q": "连续实验 V2"}).json()
    assert len(archive["items"]) == 1
    assert archive["items"][0]["experiment_id"] == weekly["experiment_id"]
    assert "archive" not in archive["items"][0]
    template = {"name": "合成账户", "market": "cn", "initial_cash": 40000}
    preview = post("paper-previews", plan_id=plan["id"], plan_version=2,
                   account_template=template, idempotency_key="preview")
    assert preview["recompute"]["blocking"] == []
    assert preview["recompute"]["same_input"]["metrics"]["net_return"] == weekly["metrics"]["total_return"]
    adapted = preview["recompute"]["account_conditions"]
    assert adapted["metrics"]["capital"] == 40000
    confirmed = {"plan_version": 2, "recompute_experiment_id": adapted["experiment_id"],
                 "first_effective_day_unknown": "由下一次例行调仓决定"}
    binding = post("paper-bindings", preview_id=preview["preview_id"], confirmed=confirmed,
                   idempotency_key="confirm")["binding"]
    assert binding["plan_version"] == 2
    assert post("paper-bindings", preview_id=preview["preview_id"], confirmed=confirmed,
                idempotency_key="double-click")["binding"]["id"] == binding["id"]
    account = "oms/accounts/" + binding["account_id"]
    symbol = PANEL.symbols[0]
    for i, weight in enumerate([0.01, 0.18, 0.06]):
        response = post(account + "/rebalance", target_weights={symbol: weight}, prices={symbol: 4},
                        rebalance_id=f"reb-{i}", as_of=f"2026-02-0{i + 2}")
        if i == 0:
            assert not response["fills"]
        else:
            assert response["fills"]
    traces = client.get("/api/quant/" + account + "/trace").json()["traces"]
    assert len(traces) == 3 and all(t["plan_version"] == 2 for t in traces)
    blocked = traces[-1]["explanations"][0]
    assert blocked["allocated_shares"] == 100 and blocked["final_shares"] == 0
    reasons = {reason["code"]: reason["detail"] for reason in blocked["reasons"]}
    assert "400.00" in reasons["min_trade_notional"] and "500.00" in reasons["min_trade_notional"]
    assert "cash_short" not in reasons

    async def changed_panel(**kwargs):
        return synthetic_panel(end="2026-02-02", n_bars=300, market="cn"), {"benchmark": "SYNTH-2"}

    client.app.dependency_overrides[quant.get_panel_loader] = lambda: changed_panel
    third = post(f"{path}/versions", expected_version=2, idempotency_key="add-new-panel",
                 params=second["params"])["versions"][2]
    post("backtest", **third["params"], plan_version_id=third["id"],
         expected_plan_version=3, idempotency_key="run-third")
    changed = compare("2,3")
    assert not changed["comparable"] and "基准不同" in changed["reasons"]
    assert "行情面板不同" in changed["reasons"] and "结束日不同" in changed["reasons"]
    assert all(row["delta"] is None for row in changed["metrics"].values())
    assert client.get("/api/quant/paper-bindings").json()["items"][0]["binding"]["plan_version"] == 2
