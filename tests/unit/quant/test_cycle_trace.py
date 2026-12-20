import json
from dataclasses import replace
from datetime import datetime

import pytest

from app.quant.execution.daily_cycle import run_paper_daily_cycle
from app.quant.execution.ledger import QuantLedger
from app.quant.execution.ledger_migrations import migrate_cycle_traces
from app.quant.execution.mandate import PaperMandate
from app.quant.execution.trace import list_traces


@pytest.mark.asyncio
async def test_cycle_records_signal_close_and_idempotent_replay(tmp_path, make_panel):
    panel = make_panel(end="2026-12-01", last_open_ratio=0.98)
    ledger = QuantLedger(tmp_path / "ledger.db")
    ledger.create_account("a", "Account", initial_cash=200000)
    ledger.set_mandate("a", PaperMandate(universe="us_core_leaders", rebalance_freq="monthly"))

    async def loader(**kwargs):
        return panel, {}

    for _ in range(2):
        await run_paper_daily_cycle(ledger=ledger, loader=loader, marks_fetcher=None,
                                    actions_fetcher=None, now=datetime(2026, 12, 1, 16))
    [trace] = list_traces(ledger, "a")
    assert trace["data_cutoff"] == "2026-11-30"
    assert trace["rerun_count"] == 1
    assert trace["fills"]
    assert len(ledger.list_fills("a")) == len(trace["fills"])
    assert all(mark["price"] == pytest.approx(float(panel.close.iloc[-1][mark["symbol"]]))
               for mark in trace["close_marks"])


@pytest.mark.asyncio
async def test_after_close_binding_waits_for_next_session_open(tmp_path, make_panel):
    from app.quant.execution.ledger_migrations import migrate_paper_bindings

    ledger = QuantLedger(tmp_path / "ledger.db")
    ledger.create_account("a", "Account", initial_cash=200000)
    ledger.set_mandate("a", PaperMandate(universe="us_core_leaders", rebalance_freq="daily"))
    with ledger._connect() as conn:
        migrate_paper_bindings(conn)
        binding = {"binding": {"id": "b", "status": "active", "plan_version": 1,
                               "created_at": "2026-11-30T22:00:00+00:00"}}
        conn.execute("INSERT INTO quant_paper_bindings VALUES (?,?,?,?,?,?,?)",
                     ("b", "local", "a", "key", "{}", json.dumps(binding), 1))
    panel = make_panel(end="2026-11-30")

    async def loader(**kwargs):
        return panel, {}

    await run_paper_daily_cycle(ledger=ledger, loader=loader, marks_fetcher=None,
                                actions_fetcher=None, now=datetime(2026, 11, 30, 23))
    assert ledger.list_fills("a") == []
    panel = make_panel(end="2026-12-01", last_open_ratio=0.98)
    await run_paper_daily_cycle(ledger=ledger, loader=loader, marks_fetcher=None,
                                actions_fetcher=None, now=datetime(2026, 12, 1, 23))
    [trace] = list_traces(ledger, "a", "2026-12-01", "2026-12-01")
    assert trace["data_cutoff"] == "2026-11-30"
    assert trace["binding_id"] == "b"
    assert trace["fills"] and all(fill["filled_at"] == "2026-12-01" for fill in trace["fills"])


@pytest.mark.asyncio
async def test_pause_retains_holdings_and_continues_close_valuation(tmp_path, make_panel):
    from app.quant.execution.ledger_migrations import migrate_paper_bindings

    panel = make_panel(end="2026-12-01", last_open_ratio=0.98)
    ledger = QuantLedger(tmp_path / "ledger.db")
    ledger.create_account("a", "Account", initial_cash=200000)
    mandate = PaperMandate(universe="us_core_leaders", rebalance_freq="monthly")
    ledger.set_mandate("a", mandate)

    async def loader(**kwargs):
        return panel, {}

    await run_paper_daily_cycle(ledger=ledger, loader=loader, marks_fetcher=None,
                                actions_fetcher=None, now=datetime(2026, 12, 1, 16))
    before = ledger.get_account("a")
    fills = ledger.list_fills("a")
    ledger.set_mandate("a", replace(mandate, enabled=False))
    with ledger._connect() as conn:
        migrate_paper_bindings(conn)
        binding = {"binding": {"id": "b", "status": "paused", "plan_version": 1,
                               "created_at": "2026-11-29T12:00:00+00:00"}}
        conn.execute("INSERT INTO quant_paper_bindings VALUES (?,?,?,?,?,?,?)",
                     ("b", "local", "a", "key", "{}", json.dumps(binding), 1))
    await run_paper_daily_cycle(ledger=ledger, loader=loader, marks_fetcher=None,
                                actions_fetcher=None, now=datetime(2026, 12, 1, 17))
    after = ledger.get_account("a")
    [trace] = list_traces(ledger, "a")
    assert before.positions == after.positions
    assert ledger.list_fills("a") == fills
    assert trace["status"] == "paused"
    assert trace["close_marks"]
    assert trace["allowed_actions"] == ["valuation", "manual_rebalance", "kill_switch"]


@pytest.mark.asyncio
async def test_suspension_price_locks_and_missing_reference_are_explained(tmp_path, monkeypatch):
    import numpy as np
    import pandas as pd

    from app.quant.data.panel import MarketPanel
    from app.quant.execution import daily_cycle
    from app.quant.execution.ledger import PaperOMS
    from app.quant.execution.rebalancer import RebalanceConfig
    from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits

    symbols = ["000001", "000002", "000003", "000004"]
    dates = pd.to_datetime(["2026-11-30", "2026-12-01"])
    close = pd.DataFrame([[10, 10, 10, np.nan], [10, 11, 9, 10]], index=dates, columns=symbols)
    open_ = close.copy()
    high = close.copy()
    low = close.copy()
    volume = pd.DataFrame(10000.0, index=dates, columns=symbols)
    volume.loc[dates[-1], "000001"] = 0
    panel = MarketPanel(open=open_, high=high, low=low, close=close, volume=volume, market="cn")
    ledger = QuantLedger(tmp_path / "ledger.db")
    ledger.create_account("a", "Account", initial_cash=100000, market="cn")
    seed = PaperOMS(ledger=ledger, rebalance_config=RebalanceConfig(fit_target_to_capital=False),
                    risk_gate=PreTradeRiskGate(PreTradeRiskLimits(
                        max_single_weight=1, max_single_order_pct=1, max_sector_weight=None)))
    seed.rebalance_to_weights("a", {"000003": 0.1}, {"000003": 10},
                              rebalance_id="seed", as_of="2026-11-30")
    target = {"000001": 0.1, "000002": 0.1, "000003": 0, "000004": 0.1}
    monkeypatch.setattr(daily_cycle, "compute_live_target_weights",
                        lambda *args, **kwargs: (target, {}, {}, {}, {}))
    report = await daily_cycle._apply_rebalance(
        ledger, "a", ledger.get_account("a"), PaperMandate(symbols=tuple(symbols)), panel,
        {symbol: float(open_.iloc[-1][symbol]) for symbol in symbols},
        as_of="2026-12-01", rebalance_id="auto-2026-12-01",
    )
    explanations = {row["symbol"]: row for row in report["_trace"]["explanations"]}
    for symbol, code in zip(symbols, ["suspended", "price_limit_up", "price_limit_down",
                                     "missing_limit_reference"], strict=True):
        assert code in [reason["code"] for reason in explanations[symbol]["reasons"]]
        assert explanations[symbol]["status"] == "explained"


def test_fill_and_incomplete_trace_share_transaction(tmp_path):
    from app.quant.execution.ledger import PaperOMS
    from app.quant.execution.rebalancer import RebalanceConfig
    from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits

    ledger = QuantLedger(tmp_path / "ledger.db")
    ledger.create_account("a", "Account", initial_cash=10000)
    oms = PaperOMS(
        ledger=ledger,
        rebalance_config=RebalanceConfig(fit_target_to_capital=False),
        risk_gate=PreTradeRiskGate(PreTradeRiskLimits(max_single_weight=1,
                                                      max_single_order_pct=1,
                                                      max_sector_weight=None)),
    )
    with ledger._connect() as conn:
        # Opening a ledger creates no trace table; the first traced run does.
        migrate_cycle_traces(conn)
        conn.execute("CREATE TRIGGER reject_trace BEFORE INSERT ON paper_cycle_traces "
                     "BEGIN SELECT RAISE(ABORT, 'trace failed'); END")
    with pytest.raises(Exception, match="trace failed"):
        oms.rebalance_to_weights(
            "a", {"A": 0.2}, {"A": 10}, rebalance_id="r", as_of="2026-12-01",
            trace_payload={"account_id": "a", "cycle_date": "2026-12-01", "kind": "automatic"},
        )
    assert ledger.list_fills("a") == []
    assert ledger.get_account("a").cash == 10000


def test_interrupted_execution_leaves_incomplete_trace(tmp_path):
    from app.quant.execution.ledger import PaperOMS
    from app.quant.execution.rebalancer import RebalanceConfig
    from app.quant.execution.risk_gate import PreTradeRiskGate, PreTradeRiskLimits

    ledger = QuantLedger(tmp_path / "ledger.db")
    ledger.create_account("a", "Account", initial_cash=10000)
    oms = PaperOMS(
        ledger=ledger, rebalance_config=RebalanceConfig(fit_target_to_capital=False),
        risk_gate=PreTradeRiskGate(PreTradeRiskLimits(max_single_weight=1,
                                                      max_single_order_pct=1,
                                                      max_sector_weight=None)),
    )
    oms.rebalance_to_weights(
        "a", {"A": 0.2}, {"A": 10}, rebalance_id="r", as_of="2026-12-01",
        trace_payload={"account_id": "a", "cycle_date": "2026-12-01", "kind": "automatic"},
    )
    [trace] = list_traces(ledger, "a")
    assert trace["status"] == "incomplete"
    assert trace["review_reason"] == "trace_incomplete"
    assert len(trace["fills"]) == len(ledger.list_fills("a")) == 1


def test_trace_replay_preserves_execution_evidence(tmp_path):
    from app.quant.execution.trace import save_trace

    ledger = QuantLedger(tmp_path / "ledger.db")
    ledger.create_account("a", "Account")
    base = {"account_id": "a", "cycle_date": "2026-12-01", "kind": "automatic",
            "status": "completed", "target": {"A": "0.5"}, "fills": [{"symbol": "A"}]}
    save_trace(ledger, base)
    save_trace(ledger, {**base, "status": "paused", "target": None, "fills": []})
    [trace] = list_traces(ledger, "a")
    assert trace["status"] == "paused"
    assert trace["fills"] == [{"symbol": "A"}]
    assert trace["rerun_count"] == 1
