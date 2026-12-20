from datetime import UTC, datetime

import pytest
from fastapi import HTTPException

from app.config import settings
from app.services.research import exec_reconciliation as subject

NOW = datetime(2026, 1, 5, tzinfo=UTC)


class Ledger:
    def get_account(self, account_id):
        return {"id": account_id}

    def list_nav_history(self, account_id):
        return [{"as_of": "2026-01-02", "equity": 1100},
                {"as_of": "2026-01-03", "equity": 1200}]

    def list_orders(self, account_id, *, limit):
        return []

    def list_fills(self, account_id, *, limit):
        return []

    def list_corporate_actions(self, account_id, *, limit):
        return []


def test_cumulative_reconciliation_preserves_unknown_and_missing_dates(monkeypatch):
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(subject, "list_bindings", lambda *a, **k: [{"binding": {"plan_version": 1}}])
    traces = [{"cycle_date": "2026-01-02", "plan_version": 1, "target": {"A": "0.5"}},
              {"cycle_date": "2026-01-03", "plan_version": 2, "manual_interventions": ["manual-1"]}]
    def reference(*args, **kwargs):
        return {"status": "available", "experiment_id": "exp",
                "initial_state_verified": True, "corporate_actions_verified": True, "days": [
            {"date": "2026-01-02", "equity": "1000", "target": {"A": "0.6"},
             "costs": "30", "unexecuted": "50", "evidence": {
                 "cost": {"fills": [{"id": "fill"}]},
                 "unexecuted": {"orders": [{"id": "order"}]}}}]}
    result = subject.reconcile("a", ledger=Ledger(), now=NOW, reference_loader=reference,
                               trace_loader=lambda *a: traces)
    day = result["days"][0]
    assert (day["difference"], day["costs"], day["unexecuted"], day["unexplained"]) == ("100", "30", "50", "20")
    assert result["items"][0]["fills"][0]["id"] == "fill"
    assert result["items"][1]["orders"][0]["id"] == "order"
    assert result["items"][2]["reason"] == "unknown"
    assert result["days"][1]["reason"] == "missing_side"
    assert result["totals"]["total"] is None
    assert {x["kind"] for x in result["curve"]["markers"]} == {"version_switch", "manual_intervention"}


def test_missing_binding_preserves_only_account_facts_and_shared_mode_hides(monkeypatch):
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(subject, "list_bindings", lambda *a, **k: [])
    result = subject.reconcile("a", ledger=Ledger(), now=NOW, trace_loader=lambda *a: [])
    assert result["reference"]["reason"] == "binding_not_found"
    assert result["totals"]["total"] is None
    assert result["days"][0]["account_equity"] == "1100"
    monkeypatch.setattr(settings, "research_workspace_mode", "shared")
    with pytest.raises(HTTPException) as exc:
        subject.reconcile("a", ledger=Ledger(), now=NOW)
    assert exc.value.status_code == 404


def test_recorded_corporate_action_keeps_difference_but_disables_attribution(monkeypatch):
    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(subject, "list_bindings", lambda *a, **k: [{"binding": {"plan_version": 1}}])
    book = Ledger()
    monkeypatch.setattr(book, "list_corporate_actions", lambda *a, **k: [{"ex_date": "2026-01-02"}])
    def reference(*args, **kwargs):
        return {
            "status": "available", "initial_state_verified": True,
            "days": [{"date": "2026-01-02", "equity": "1000", "costs": "30", "unexecuted": "50"}],
        }
    result = subject.reconcile("a", ledger=book, now=NOW, reference_loader=reference,
                               trace_loader=lambda *a: [])
    assert result["days"][0]["difference"] == "100"
    assert result["days"][0]["costs"] is None
    assert result["comparability"]["corporate_actions"] == "unverified"
    assert result["items"] == []


def test_archived_reference_replays_same_panel_and_effective_configuration(tmp_path, monkeypatch):
    import json
    import sqlite3
    from contextlib import contextmanager
    from types import SimpleNamespace

    import numpy as np
    import pandas as pd

    from app.quant.backtest.walkforward_archive import export_panel_archive
    from app.quant.backtest.walkforward_snapshot import panel_fingerprint
    from app.quant.data.panel import MarketPanel
    from app.quant.execution.ledger import QuantLedger
    from app.quant.strategies import allocator as allocator_module

    dates = pd.bdate_range(end="2026-01-05", periods=80)
    frames = {}
    for symbol in ("A", "B"):
        close = np.linspace(100, 120, len(dates))
        close[dates.get_loc("2025-12-30")] = 100
        close[dates.get_loc("2025-12-31")] = 99.99
        frames[symbol] = pd.DataFrame(
            {"open": close, "high": close, "low": close, "close": close, "volume": 100000},
            index=dates,
        )
    panel = MarketPanel.from_symbol_frames(frames, market="us")
    fingerprint = panel_fingerprint(panel)
    archive = export_panel_archive(panel, {"panel_fingerprint": fingerprint})
    assert archive["status"] == "ready"
    db = sqlite3.connect(tmp_path / "research.db")
    db.execute("CREATE TABLE quant_paper_previews (workspace_id TEXT, id TEXT, payload_json TEXT)")
    db.execute("CREATE TABLE quant_plan_versions (workspace_id TEXT, plan_id TEXT, version INTEGER, experiment_id TEXT)")
    db.execute("CREATE TABLE quant_experiments (workspace_id TEXT, id TEXT, payload TEXT)")
    preview = {"input_fingerprint": fingerprint, "recompute": {"account_conditions": {"experiment_id": "recompute"}}}
    source = {"inputs": {"archive": archive, "panel_fingerprint": fingerprint,
                          "corporate_actions_verified": True}}
    effective = {"request": {"strategies": ["defensive"], "initial_cash": 1000000}}
    db.execute("INSERT INTO quant_paper_previews VALUES (?,?,?)", ("local", "p", json.dumps(preview)))
    db.execute("INSERT INTO quant_plan_versions VALUES (?,?,?,?)", ("local", "plan", 1, "source"))
    db.executemany("INSERT INTO quant_experiments VALUES (?,?,?)", [
        ("local", "source", json.dumps(source)), ("local", "recompute", json.dumps(effective)),
    ])
    db.commit()

    @contextmanager
    def transaction():
        yield db

    monkeypatch.setattr(settings, "research_workspace_mode", "single")
    monkeypatch.setattr(subject, "transaction", transaction)
    def fixed_schedule(allocator, panel, rebalance_freq):
        del allocator, rebalance_freq
        weights = pd.DataFrame(0.0, index=[pd.Timestamp("2025-12-30")], columns=panel.symbols)
        weights.loc[:, "A"] = 0.5
        return SimpleNamespace(combined_weights=weights)
    monkeypatch.setattr(allocator_module, "run_multi_strategy_schedule", fixed_schedule)
    binding = {"plan_id": "plan", "plan_version": 1, "preview_id": "p",
               "created_at": "2025-12-30T00:00:00+00:00"}
    actual = subject.archived_reference(binding, start=None, end="2026-01-05", now=NOW)
    assert actual["status"] == "available", actual
    assert actual["experiment_id"] == "recompute"
    assert actual["days"][0]["date"] == "2025-12-30"
    assert actual["days"][-1]["date"] == "2026-01-05"
    assert actual["adjustment"] == "unknown"

    short = subject.archived_reference(binding, start=None, end="2025-12-31", now=NOW)
    ref_cost = sum(sum(float(trade[k]) for k in ("commission_and_tax", "slippage_cost", "impact_cost"))
                   for trade in short["trades"])
    assert ref_cost > 30
    book = QuantLedger(db_path=tmp_path / "ledger.db")
    first, second = short["days"]
    with book._connect() as conn:
        conn.execute("INSERT INTO quant_accounts VALUES (?,?,?,?,?,?,?,?,?)",
                     ("a", "sample", "us", 1000000, 1000000, 1000000, 0,
                      binding["created_at"], binding["created_at"]))
        for row, equity in ((first, float(first["equity"])),
                            (second, float(second["equity"]) + 100)):
            conn.execute("INSERT INTO quant_nav_history VALUES (?,?,?,?,?,?,?,?,?)",
                         ("a", row["date"], equity, equity, 0, 0, 0, 0, 0))
        conn.execute("INSERT INTO quant_orders VALUES (?,?,?,?,?,?,?,?,?,?)",
                     ("order", "rebalance", "a", "A", "buy", 1, 100, "filled",
                      "[]", "2025-12-31T12:00:00+00:00"))
        conn.execute("INSERT INTO quant_fills VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                     ("fill", "order", "rebalance", "a", "A", "buy", 1, 100, 100,
                      ref_cost - 30, 0, 0, 0, "2025-12-31T12:00:00+00:00"))
    traces = [
        {"cycle_date": first["date"], "target": {"A": "0.5"}, "close_marks": {"A": "100"},
         "explanations": [{"symbol": "A", "target_weight": "0.5", "allocated_shares": 5000,
                            "final_shares": 0}]},
        {"cycle_date": second["date"], "close_marks": [], "explanations": []},
    ]
    monkeypatch.setattr(subject, "list_bindings", lambda *a, **k: [{"binding": binding}])
    result = subject.reconcile("a", ledger=book, now=NOW, end="2025-12-31",
                               trace_loader=lambda *a: traces)
    totals = result["totals"]
    assert abs(float(totals["total"]) - 100) < 0.000001
    assert abs(float(totals["costs"]) - 30) < 0.000001
    assert abs(float(totals["unexecuted"]) - 50) < 0.000001
    assert abs(float(totals["unexplained"]) - 20) < 0.000001
    assert result["items"][-3]["orders"][0]["client_order_id"] == "order"
    assert result["items"][-3]["fills"][0]["fill_id"] == "fill"
    assert result["items"][-2]["reason"] == "computed_from_target_holdings_and_close_returns"
    assert result["items"][-1]["reason"] == "unknown"
    db.close()
