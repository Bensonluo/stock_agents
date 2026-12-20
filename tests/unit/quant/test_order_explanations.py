import pytest

from app.quant.execution.trace import REASON_CODES, explain_orders


@pytest.mark.parametrize("code", sorted(REASON_CODES - {"unexplained", "manual_intervention"}))
def test_recorded_reason_explains_difference(code):
    result = explain_orders([{
        "symbol": "600000", "target_weight": "0.125", "allocated_shares": 200,
        "final_shares": 100, "reasons": [{"code": code, "detail": "recorded event"}],
    }])[0]
    assert result["status"] == "explained"
    assert result["reasons"] == [{"code": code, "detail": "recorded event"}]
    assert result["target_weight"] == "0.125"


def test_unexplained_difference_and_missing_holding_need_review():
    result = explain_orders([
        {"symbol": "A", "allocated_shares": 100, "final_shares": 0},
        {"symbol": "B", "allocated_shares": 100, "final_shares": None},
    ])
    assert [item["status"] for item in result] == ["pending_review", "pending_review"]


def test_manual_intervention_alone_does_not_explain_difference():
    [result] = explain_orders([{
        "symbol": "A", "allocated_shares": 100, "final_shares": 0,
        "reasons": [{"code": "manual_intervention", "detail": "rebalance"}],
    }])
    assert result["status"] == "pending_review"


@pytest.mark.parametrize(
    ("weight", "minimum", "restricted", "expected"),
    [(0.05, 0, False, "lot_below_min"),
     (0.2, 3000, False, "min_trade_notional"),
     (0.2, 0, True, "risk_gate"),
     (1.0, 0, False, "cash_short")],
)
def test_real_planner_and_gate_reasons_are_recorded(tmp_path, weight, minimum, restricted, expected):
    from app.quant.execution.ledger import PaperOMS, QuantLedger
    from app.quant.execution.rebalancer import RebalanceConfig
    from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits
    from app.quant.execution.trace import execution_snapshot

    ledger = QuantLedger(tmp_path / "ledger.db")
    before = ledger.create_account("a", "Account", initial_cash=10000, market="cn")
    rules = RebalanceConfig(min_trade_notional=minimum, fit_target_to_capital=False)
    gate = PreTradeRiskGate(PreTradeRiskLimits(
        max_single_order_pct=1, max_single_weight=1, max_sector_weight=None,
        max_rebalance_turnover=2,
        restricted_symbols=frozenset({"600000"}) if restricted else frozenset(),
    ))
    oms = PaperOMS(ledger=ledger, risk_gate=gate, rebalance_config=rules)
    target = {"600000": weight}
    prices = {"600000": 10.0}
    outcome = oms.rebalance_to_weights("a", target, prices, rebalance_id="r", as_of="2026-12-01")
    snapshot = execution_snapshot(before, target, prices, rules, outcome, ledger.get_account("a"),
                                  "automatic")
    [row] = snapshot["explanations"]
    assert expected in [reason["code"] for reason in row["reasons"]]
    assert row["status"] == "explained"


def test_rejects_unrecognized_or_empty_reason():
    with pytest.raises(ValueError):
        explain_orders([{"symbol": "A", "reasons": [{"code": "risk_gate", "detail": ""}]}])
